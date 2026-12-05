"""Security proofs for the jury (owner: A). Each test = one claim we make on stage."""
from __future__ import annotations

from sqlalchemy import text

from app.core.audit import log_event, verify_chain
from app.core.money import AmountFormatError, format_tnd, parse_tnd
from tests.conftest import login

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj " \
      b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"


def _new_case(c, csrf, text_="Mes paiements de novembre"):
    r = c.post("/api/cases", data={"request_text": text_, "period": "2026-11"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_client_cannot_see_other_client_case(seeded, make_client):
    sami, leila = make_client(), make_client()
    cs = login(sami, "sami")
    login(leila, "leila")
    case_id = _new_case(sami, cs)
    assert sami.get(f"/api/cases/{case_id}").status_code == 200
    # Leila gets the same 404 as for a case that does not exist
    assert leila.get(f"/api/cases/{case_id}").status_code == 404
    assert leila.get("/api/cases/999999").status_code == 404
    assert all(c["id"] != case_id for c in leila.get("/api/cases").json())


def test_client_cannot_open_other_client_document(seeded, make_client):
    sami, leila = make_client(), make_client()
    cs = login(sami, "sami")
    login(leila, "leila")
    case_id = _new_case(sami, cs)
    r = sami.post(f"/api/cases/{case_id}/documents", files={"files": ("f.pdf", PDF, "application/pdf")},
                  headers={"X-CSRF-Token": cs})
    doc_id = r.json()["saved"][0]["id"]
    assert sami.get(f"/api/cases/{case_id}/documents/{doc_id}/preview").status_code == 200
    assert leila.get(f"/api/cases/{case_id}/documents/{doc_id}/preview").status_code == 404


def test_mutation_without_csrf_is_refused(seeded, make_client):
    c = make_client()
    login(c, "sami")
    r = c.post("/api/cases", data={"request_text": "x"})
    assert r.status_code == 403


def test_anonymous_is_refused(make_client):
    c = make_client()
    assert c.get("/api/cases").status_code == 401


def test_client_cannot_decide(seeded, make_client):
    c = make_client()
    cs = login(c, "sami")
    case_id = _new_case(c, cs)
    r = c.post(f"/api/cases/{case_id}/proposals/1/decision", json={"action": "approve", "seen_content_hash": "x"},
               headers={"X-CSRF-Token": cs})
    assert r.status_code == 403


def test_upload_rejects_fake_pdf(seeded, make_client):
    c = make_client()
    cs = login(c, "sami")
    case_id = _new_case(c, cs)
    r = c.post(f"/api/cases/{case_id}/documents", files={"files": ("virus.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")},
               headers={"X-CSRF-Token": cs})
    assert r.json()["saved"] == [] and r.json()["rejected"]


def test_wrong_password_and_security_headers(seeded, make_client):
    c = make_client()
    page = c.get("/login")
    assert "Content-Security-Policy" in page.headers
    import re
    tok = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    r = c.post("/login", data={"username": "sami", "password": "wrong", "csrf_token": tok}, follow_redirects=False)
    assert r.headers["location"].startswith("/login?error")


def test_audit_chain_detects_tampering(db):
    for i in range(3):
        log_event(db, actor="system", action="test.event", inputs={"i": i})
    db.commit()
    assert verify_chain(db)["ok"]
    db.execute(text("UPDATE events SET result='modifié' WHERE seq=2"))
    db.commit()
    res = verify_chain(db)
    assert not res["ok"] and res["broken_at_seq"] == 2


def test_money_parsing():
    assert parse_tnd("1 191,000") == 1_191_000
    assert parse_tnd("596,000 TND") == 596_000
    assert parse_tnd("1.191,000") == 1_191_000
    assert parse_tnd("695.000") == 695_000
    assert parse_tnd("0,5") == 500
    assert format_tnd(2_026_000) == "2 026,000"
    for bad in ["", "abc", "1,2345", "1.2.3,4.5"]:
        try:
            parse_tnd(bad)
            raise AssertionError(bad)
        except AmountFormatError:
            pass
