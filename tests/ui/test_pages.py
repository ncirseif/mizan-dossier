"""UI pages (owner: D): each page answers 200 to the right role, and redirect / 403 / 404 to the others.
The review screen shows the evidence the jury must see; the client never sees a draft."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.ui.i18n import TEXTS, tool_label
from tests.conftest import login
from tests.core.test_security import PDF
from tests.ui.demo_data import build_demo_case


@pytest.fixture()
def clients(seeded, make_client):
    out = {}
    for name in ("sami", "leila", "expert"):
        c = make_client()
        out[name] = (c, login(c, name))
    out["anon"] = (make_client(), None)
    return out


def _form_token(page: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)


# ---- Access: one test per page -----------------------------------------------------------
def test_login_page_public(clients):
    c, _ = clients["anon"]
    assert c.get("/login").status_code == 200


@pytest.mark.parametrize("path", ["/client", "/cabinet", "/cabinet/sent-data"])
def test_anonymous_redirected_to_login(clients, path):
    c, _ = clients["anon"]
    r = c.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_client_home_roles(clients):
    assert clients["sami"][0].get("/client").status_code == 200
    assert clients["expert"][0].get("/client").status_code == 403


def test_cabinet_pages_refuse_clients(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    sami = clients["sami"][0]
    for path in ("/cabinet", f"/cabinet/cases/{case.id}", f"/cabinet/cases/{case.id}/audit", "/cabinet/sent-data"):
        assert sami.get(path).status_code == 403, path
    expert = clients["expert"][0]
    for path in ("/cabinet", f"/cabinet/cases/{case.id}", f"/cabinet/cases/{case.id}/audit", "/cabinet/sent-data"):
        assert expert.get(path).status_code == 200, path
    assert expert.get("/cabinet/cases/999999").status_code == 404


def test_client_case_only_for_its_owner(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    assert clients["sami"][0].get(f"/client/cases/{case.id}").status_code == 200
    assert clients["leila"][0].get(f"/client/cases/{case.id}").status_code == 404   # same as "absent"
    assert clients["leila"][0].get("/client/cases/999999").status_code == 404
    assert clients["expert"][0].get(f"/client/cases/{case.id}").status_code == 403


# ---- Review screen content ---------------------------------------------------------------
def test_review_shows_headline_proof_and_red_calculation(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    assert "paiement justifié sur" in html
    assert re.search(r'class="giant num[^"]*">1</span>', html) and re.search(r'class="giant num">3</span>', html)
    # the conflict line is opened first, with its quote and the failing calculation in red
    assert "TOTAL A REGLER 696,000 TND" in html
    assert "500,000 + 95,000 = 595,000 ≠ 695,000" in html
    assert 'class="calc-line calc-bad"' in html
    assert "Lecture de la facture" in html and "extract_invoice" not in html  # plain sentences in the trace
    assert "Pièces manquantes — novembre 2026" in html                       # pending reminder, editable
    assert 'name="seen_content_hash"' in html and 'name="reason" required' in html


def test_review_line_selection_missing_document(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    line_ids = [int(x) for x in re.findall(r'href="\?line=(\d+)#proof"', html)]
    pages = [expert.get(f"/cabinet/cases/{case.id}?line={i}").text for i in set(line_ids)]
    assert any("Aucune pièce reçue pour ce débit" in p for p in pages)


def test_version_diff_and_stale_proposal(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"], stage=2)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    assert "Nouvelle version d" in html and "Écart résolu" in html
    assert "696,000" in html and "596,000" in html
    assert "Le dossier a changé depuis cette proposition" in html  # the old reminder is shown struck through
    assert "3</span>" in html and "paiements justifiés sur" in html


def test_approve_from_form_reaches_client_inbox(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert, sami = clients["expert"][0], clients["sami"][0]
    # the client never sees the pending draft
    assert "Pièces manquantes" not in sami.get(f"/client/cases/{case.id}").text
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}", data={
        "csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve",
        "subject": "Pièces manquantes — novembre 2026", "body": "Merci d'envoyer la facture Sahel."})
    assert r.status_code == 200 and "Message envoyé au client" in r.text
    page = sami.get(f"/client/cases/{case.id}").text
    assert "Merci d&#39;envoyer la facture Sahel." in page and 'aria-current="step"' in page
    assert "En attente de pièces" in page


def test_reject_requires_reason_and_stale_is_explained(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)
    tok = _form_token(html)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": tok, "seen_content_hash": h, "action": "reject", "reason": ""})
    assert "motif de refus est obligatoire" in r.text
    # the client adds a document: the draft the accountant is looking at becomes stale
    sami, cs = clients["sami"]
    sami.post(f"/api/cases/{case.id}/documents", files={"files": ("n.pdf", PDF, "application/pdf")},
              headers={"X-CSRF-Token": cs})
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": tok, "seen_content_hash": h, "action": "approve"})
    assert 'class="flash stale"' in r.text and "Recharger" in r.text


def test_post_without_csrf_refused(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    r = clients["expert"][0].post(f"/cabinet/cases/{case.id}/analyze")
    assert r.status_code == 403


# ---- Client portal -----------------------------------------------------------------------
def test_client_upload_errors_are_readable(clients):
    sami = clients["sami"][0]
    tok = _form_token(sami.get("/client").text)
    r = sami.post("/client/cases", data={"csrf_token": tok, "request_text": "Novembre", "period": "2026-11"},
                  files=[("files", ("virus.pdf", b"MZ\x90 not a pdf", "application/pdf")),
                         ("files", ("ok.pdf", PDF, "application/pdf"))])
    assert r.status_code == 200
    assert "« virus.pdf » refusé" in r.text and "1 pièce(s) reçue(s)" in r.text
    assert 'capture="environment"' in r.text and "stepper" in r.text


def test_client_home_empty_states(clients):
    html = clients["sami"][0].get("/client").text
    assert "Aucun dossier pour l" in html and "Aucun message pour l" in html


# ---- Languages ---------------------------------------------------------------------------
def test_arabic_is_rtl_and_english_translated(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    ar = expert.get(f"/cabinet/cases/{case.id}?lang=ar").text
    assert 'dir="rtl"' in ar and "الدفعات المبررة:" in ar and "500,000 + 95,000 = 595,000" in ar
    assert "فارق" in ar and "قيد التحليل" not in ar  # conflict wording; case is not analyzing
    en = expert.get(f"/cabinet/cases/{case.id}?lang=en").text
    assert 'lang="en"' in en and "payment justified out of" in en and "Reading the invoice" in en


def test_templates_respect_csp():
    """CSP is script-src/style-src 'self': inline styles, inline scripts and event handlers are blocked."""
    for tpl in (Path(__file__).resolve().parents[2] / "app" / "ui" / "templates").glob("*.html"):
        src = tpl.read_text(encoding="utf-8")
        assert not re.search(r"\sstyle=|<style|<script>|\son[a-z]+=", src), tpl.name


def test_every_text_has_three_languages_and_every_template_key_exists():
    for key, entry in TEXTS.items():
        assert all(entry.get(lang, "").strip() for lang in ("fr", "en", "ar")), key
    used: set[str] = set()
    for tpl in (Path(__file__).resolve().parents[2] / "app" / "ui" / "templates").glob("*.html"):
        used |= set(re.findall(r"""\bt\(\s*'([a-z_0-9]+)'\s*[,)]""", tpl.read_text(encoding="utf-8")))
    missing = sorted(k for k in used if k not in TEXTS)
    assert not missing, missing
    assert tool_label("extract_invoice") == "Lecture de la facture"
    assert "inconnu_xyz" in tool_label("inconnu_xyz")


def test_document_name_is_escaped_in_review_table(clients, db, seeded):
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    doc = service.add_document(db, seeded["users"]["sami"], case, "<img src=x onerror=alert(1)>_A.pdf", PDF)
    from app.core.models import BankLine, Link
    line = db.query(BankLine).filter_by(case_id=case.id, row_index=2).one()
    db.add(Link(case_id=case.id, bank_line_id=line.id, document_id=doc.id, status="review", reason="r",
                revision=case.revision))
    db.commit()
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    assert "<img src=x" not in html and "&lt;img src=x onerror=alert(1)&gt;_<wbr>A.pdf" in html


def test_ai_unavailable_is_shown_when_llm_not_used(clients, db, seeded, monkeypatch):
    """CaseSummary.llm_used == False (filled by B) -> « IA indisponible » on the review screen and the queue."""
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    real_view, real_list = service.build_case_view, service.list_cases

    def view_down(*a, **kw):
        v = real_view(*a, **kw)
        v.case.llm_used = False
        return v

    def list_down(*a, **kw):
        out = real_list(*a, **kw)
        for c in out:
            c.llm_used = False
        return out

    expert = clients["expert"][0]
    assert "IA indisponible" not in expert.get(f"/cabinet/cases/{case.id}").text   # None = unknown: no alarm
    monkeypatch.setattr(service, "build_case_view", view_down)
    monkeypatch.setattr(service, "list_cases", list_down)
    assert "IA indisponible" in expert.get(f"/cabinet/cases/{case.id}").text
    assert "IA indisponible" in expert.get("/cabinet").text
    assert "الذكاء الاصطناعي غير متاح" in expert.get(f"/cabinet/cases/{case.id}?lang=ar").text


def test_decision_during_analysis_says_wait_not_stale(clients, db, seeded, monkeypatch):
    """B's 409 « Analyse en cours : attendez la fin » must not be shown as « périmée, rechargez »."""
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)

    def busy(*a, **kw):
        raise service.Conflict("Analyse en cours : attendez la fin")
    monkeypatch.setattr(service, "decide", busy)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})
    flash = re.search(r'<div class="flash ([a-z]+)"[^>]*>(.*?)</div>', r.text, re.S)
    assert flash.group(1) == "error" and "attendez la fin" in flash.group(2)


def test_approved_export_offers_csv_and_excel(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    expert.post(f"/cabinet/cases/{case.id}/export", data={"csrf_token": _form_token(html)})
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.findall(r'/proposals/(\d+)"', html)[0]
    form = html[html.index(f"/proposals/{pid}\""):]
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', form).group(1)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})
    assert "Export comptable prêt" in r.text
    assert re.search(r'/exports/\d+">CSV</a>', r.text) and re.search(r'/exports/\d+\?format=xlsx">Excel</a>', r.text)
