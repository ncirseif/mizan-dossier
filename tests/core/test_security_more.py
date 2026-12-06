"""More security proofs (owner: A). Each test backs a sentence said to the cyber/network jurors."""
from __future__ import annotations

import csv
import io

from app.core.config import settings
from app.core.models import ProposalKind, User
from app.dossiers import service
from app.dossiers.export import _safe
from tests.conftest import login
from tests.core.test_security import PDF


def _case(c, cs):
    return c.post("/api/cases", data={"request_text": "x", "period": "2026-11"}, headers={"X-CSRF-Token": cs}).json()["id"]


def test_client_cannot_reach_cabinet_pages_audit_or_exports(seeded, make_client):
    c = make_client()
    cs = login(c, "sami")
    cid = _case(c, cs)
    assert c.get(f"/api/cases/{cid}/audit").status_code == 403
    assert c.get(f"/api/cases/{cid}/exports/1").status_code == 404   # v1.9: no approved export of hers
    assert c.get("/api/audit/verify").status_code == 403
    assert c.get("/cabinet").status_code == 403
    assert c.get("/cabinet/security").status_code == 403
    assert c.get("/cabinet/sent-data").status_code == 403


def test_document_of_another_case_cannot_be_reached_through_own_case(seeded, make_client):
    """Sami owns case 1; Leila owns case 2 with a document. Sami asks /cases/1/documents/<leila_doc>."""
    sami, leila = make_client(), make_client()
    cs, cl = login(sami, "sami"), login(leila, "leila")
    sami_case = _case(sami, cs)
    leila_case = _case(leila, cl)
    doc = leila.post(f"/api/cases/{leila_case}/documents", files={"files": ("f.pdf", PDF, "application/pdf")},
                     headers={"X-CSRF-Token": cl}).json()["saved"][0]["id"]
    assert sami.get(f"/api/cases/{sami_case}/documents/{doc}/preview").status_code == 404


def test_forged_cookie_is_refused(seeded, make_client):
    c = make_client()
    c.cookies.set("mizan_session", "eyJ1aWQiOiAzfQ==.forged.signature")
    assert c.get("/api/me").status_code == 401


def test_logout_ends_session(seeded, make_client):
    c = make_client()
    cs = login(c, "sami")
    c.post("/logout", data={"csrf_token": cs})
    assert c.get("/api/me").status_code == 401


def test_csrf_token_of_another_session_is_refused(seeded, make_client):
    sami, leila = make_client(), make_client()
    login(sami, "sami")
    cl = login(leila, "leila")
    r = sami.post("/api/cases", data={"request_text": "x"}, headers={"X-CSRF-Token": cl})
    assert r.status_code == 403


def test_too_big_upload_is_rejected(seeded, make_client):
    c = make_client()
    cs = login(c, "sami")
    cid = _case(c, cs)
    big = PDF + b"0" * (settings.max_upload_bytes + 10)
    r = c.post(f"/api/cases/{cid}/documents", files={"files": ("big.pdf", big, "application/pdf")},
               headers={"X-CSRF-Token": cs})
    assert r.json()["saved"] == [] and "volumineux" in r.json()["rejected"][0]["reason"]


def test_csv_formula_is_neutralized():
    assert _safe("=HYPERLINK(\"http://x\")").startswith("'=")
    assert _safe("+1+1").startswith("'") and _safe("@SUM(A1)").startswith("'") and _safe("-2").startswith("'")
    assert _safe("Papier Sahel Démo") == "Papier Sahel Démo"
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerow([_safe("=1+1"), "ok"])
    assert out.getvalue().startswith("'=1+1;")


def test_no_route_can_modify_the_audit_log():
    from app.main import app
    for r in app.routes:
        methods = getattr(r, "methods", set()) or set()
        if methods & {"POST", "PUT", "PATCH", "DELETE"}:
            assert "audit" not in r.path and "events" not in r.path, r.path


def test_export_needs_its_own_approval_and_client_gets_only_her_own(seeded, make_client, db):
    sami, expert = make_client(), make_client()
    cs, ce = login(sami, "sami"), login(expert, "expert")
    cid = _case(sami, cs)
    from app.core.models import Case
    case = db.get(Case, cid)
    from tests.dossiers.factory import approve_summary
    approve_summary(db, case)                         # v1.9 strict: export only after an approved summary
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "CSV", revision=case.revision,
                                created_by="user:3")
    db.commit()
    r = expert.post(f"/api/cases/{cid}/proposals/{p.id}/decision",
                    json={"action": "approve", "seen_content_hash": p.content_hash}, headers={"X-CSRF-Token": ce})
    exp_id = r.json()["export_id"]
    assert exp_id
    assert expert.get(f"/api/cases/{cid}/exports/{exp_id}").status_code == 200
    assert sami.get(f"/api/cases/{cid}/exports/{exp_id}").status_code == 200   # v1.9: approved, her own case
    db.expire_all()                                   # the approval went through the route (another session)
    users = {u.username: u for u in db.query(User).all()}
    assert [e.id for e in service.client_exports(db, users["sami"], case)] == [exp_id]   # the link D shows
    assert service.client_exports(db, users["leila"], case) == []
    assert service.client_exports(db, users["expert"], case) == []
    leila = make_client()
    login(leila, "leila")
    assert leila.get(f"/api/cases/{cid}/exports/{exp_id}").status_code == 404


def test_security_page_and_tamper_simulation_leave_real_log_intact(seeded, make_client, db):
    from app.core.audit import log_event
    for i in range(3):
        log_event(db, actor="test", action=f"demo.{i}", result="ok")
    db.commit()
    c = make_client()
    ce = login(c, "expert")
    assert c.get("/cabinet/security").status_code == 200
    r = c.post("/cabinet/security/simulate-tamper", data={"csrf_token": ce})
    assert r.status_code == 200 and "détecté" in r.text
    assert c.get("/api/audit/verify").json()["ok"] is True


def test_back_button_after_logout_shows_no_case_page(make_client, seeded):
    """After « Déconnexion », Back must not show a cached case page: pages are no-store, and the server
    answers with the login page « session expirée »."""
    import re as _re
    from tests.conftest import login
    c = make_client()
    login(c, "expert")
    page = c.get("/cabinet")
    assert page.status_code == 200 and "no-store" in page.headers["cache-control"]
    tok = _re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    r = c.post("/logout", data={"csrf_token": tok}, follow_redirects=False)
    assert r.headers["location"] == "/login?logout=1"
    assert "Vous êtes déconnecté" in c.get("/login?logout=1").text
    back = c.get("/cabinet", follow_redirects=False)                 # what Back now requests
    assert back.status_code == 303 and back.headers["location"] == "/login?expired=1"
    assert "Session expirée" in c.get("/login?expired=1").text
    assert c.get("/static/mizan.css").headers.get("cache-control", "") != "no-store, private"
