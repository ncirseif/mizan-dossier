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
    assert r.status_code == 303 and r.headers["location"] == "/login?expired=1"   # login page says why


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
    assert "Deux versions de la même facture" in html and "Écart résolu" in html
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
    assert "Indiquez le motif du refus (obligatoire)" in r.text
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


def _approve_first_pending(expert, case_id):
    html = expert.get(f"/cabinet/cases/{case_id}").text
    pid = re.findall(r'/proposals/(\d+)"', html)[0]
    form = html[html.index(f"/proposals/{pid}\""):]
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', form).group(1)
    return expert.post(f"/cabinet/cases/{case_id}/proposals/{pid}",
                       data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})


def test_approved_export_offers_csv_and_excel(clients, db, seeded):
    # summary approved first: true under B's strict export_allowed (v1.9) and under the older rule
    case = build_demo_case(db, seeded["users"]["sami"], stage=2)
    expert = clients["expert"][0]
    _approve_first_pending(expert, case.id)
    html = expert.get(f"/cabinet/cases/{case.id}").text
    expert.post(f"/cabinet/cases/{case.id}/export", data={"csrf_token": _form_token(html)})
    r = _approve_first_pending(expert, case.id)
    assert "Export comptable prêt" in r.text
    assert re.search(r'/exports/\d+">CSV</a>', r.text) and re.search(r'/exports/\d+\?format=xlsx">Excel</a>', r.text)


def test_success_flash_has_a_single_check_mark(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})
    flash = re.search(r'<div class="flash ok"[^>]*>(.*?)</div>', r.text, re.S).group(1)
    assert flash.count("✓") == 1 and "Message envoyé au client" in flash


def test_live_trace_while_analyzing(clients, db, seeded):
    """During `analyzing` the review page shows the steps already finished and refreshes itself (also without JS)."""
    from app.core.models import AgentStep, Document
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    assert 'class="live-trace"' not in expert.get(f"/cabinet/cases/{case.id}").text
    doc = next(d for d in db.query(Document).filter_by(case_id=case.id) if "A-103" in d.original_name)
    case.revision += 1
    case.status = "analyzing"
    db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=1, tool="read_documents",
                     input_json='{"documents": 3}', output_summary="3 pièces lues"))
    db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=2, tool="extract_invoice",
                     input_json=f'{{"document_id": {doc.id}}}', output_summary="Écart trouvé : 100,000 TND"))
    db.commit()
    html = expert.get(f"/cabinet/cases/{case.id}").text
    live = html[html.index('class="live-trace"'):]
    live = live[:live.index("</ol>")]
    assert "Lecture des pièces reçues" in live and "Lecture de la facture" in live and doc.original_name in live
    assert "Écart trouvé : 100,000 TND" in live and "Étape suivante en cours" in live
    assert live.index("Lecture des pièces reçues") < live.index("Lecture de la facture")  # arrival order
    assert 'data-autorefresh="1"' in html and '<meta http-equiv="refresh"' in html
    # new revision, nothing matched yet: « … », never a false « 0 paiement justifié »
    assert 'giant num none" aria-hidden="true">…</span>' in html


@pytest.mark.parametrize("tool", ["read_documents", "classify_scope", "extract_invoice", "resolve_versions",
                                  "understand_request", "list_bank_lines", "find_candidates", "link", "get_alerts",
                                  "propose_reminder", "propose_summary", "propose_clarification", "security_alert",
                                  "outil_refuse", "reponse_sans_outil", "complete_par_regle", "read_journal",
                                  "check_journal", "actions_ouvertes", "controle_periode"])
def test_agent_tool_names_are_translated(tool):
    for lang in ("fr", "en", "ar"):
        label = tool_label(tool, lang)
        assert tool not in label and label.strip(), (tool, lang)


# ---- Journal (Excel) — CONTRACT §6. B fills CaseView.journal_lines / counters; here we inject them like B will ----
def _with_journal(monkeypatch, lines, journal_open, all_justified=False):
    from app.core.contracts import JournalLineOut
    from app.dossiers import service
    real_view = service.build_case_view

    def view(*a, **kw):
        v = real_view(*a, **kw)
        bank = {b.label: b for b in v.bank_lines}
        out = []
        for spec in lines:
            spec = dict(spec)
            label = spec.pop("bank_label", None)
            if label:
                spec["bank_line_id"] = next((b.id for lbl, b in bank.items() if label in lbl), None)
            out.append(JournalLineOut(**spec))
        v.journal_lines = out
        v.case.counters.journal_lines = sum(1 for j in out if j.active)
        v.case.counters.journal_open = journal_open
        if all_justified:
            for lk in v.links:
                lk.status = "justified"
            v.case.counters.justified = v.case.counters.bank_lines_in_scope
            v.case.counters.conflict = v.case.counters.missing = 0
        return v
    monkeypatch.setattr(service, "build_case_view", view)


JOURNAL_CAP = dict(id=901, sheet="Achats novembre", cell="D4", row_index=4, supplier="Cap Services",
                   reference="A-103", raw_amount="696,000", amount_millimes=696000, amount_display="696,000",
                   status="conflict", bank_label="CAP",
                   message="Journal 696,000 ≠ débit 596,000 (écart 100,000)")
JOURNAL_ATLAS = dict(id=902, sheet="Achats novembre", cell="D2", row_index=2, supplier="Atlas", reference="A-101",
                     raw_amount="1 190,000", amount_millimes=1190000, amount_display="1 190,000", status="ok",
                     bank_label="ATLAS")


def test_journal_column_and_separate_counter_at_3_of_3(clients, db, seeded, monkeypatch):
    """3/3 justified AND 1 open journal gap: two separate counters; the journal gap row is shown first."""
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    assert "Journal Excel : pas encore reçu" in expert.get(f"/cabinet/cases/{case.id}").text
    _with_journal(monkeypatch, [JOURNAL_CAP, JOURNAL_ATLAS], journal_open=1, all_justified=True)
    html = expert.get(f"/cabinet/cases/{case.id}").text
    hero = html[html.index('id="hero-title"'):html.index('class="hero-side"')]
    assert re.search(r'giant num ok">3</span>.*paiements justifiés sur.*giant num">3</span>', hero, re.S)
    assert re.search(r'jcount jcount-bad">.*<b class="num">1</b>\s*<span>écart du journal ouvert', hero, re.S)
    assert "<th scope=\"col\">Journal</th>" in html
    # default selection = the row with the journal gap, its proof shows sheet + cell + value read
    proof = html[html.index('id="proof"'):]
    assert "Achats novembre" in proof and ">D4<" in proof and "« 696,000 »" in proof
    assert "Journal 696,000 ≠ débit 596,000 (écart 100,000)" in proof
    assert '/journal/901/correction"' in proof and 'name="reason" required minlength="3"' in proof


def test_journal_cell_click_selects_its_proof_and_shows_struck_original(clients, db, seeded, monkeypatch):
    case = build_demo_case(db, seeded["users"]["sami"])
    original = dict(JOURNAL_CAP, active=False)
    corrected = dict(JOURNAL_CAP, id=903, raw_amount="596,000", amount_millimes=596000, amount_display="596,000",
                     status="ok", replaces_id=901, corrected_by="expert", correction_reason="Saisie erronée",
                     message=None)
    _with_journal(monkeypatch, [original, corrected, JOURNAL_ATLAS], journal_open=0, all_justified=True)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}?journal=903").text
    assert 'jcount jcount-ok' in html
    proof = html[html.index('id="journal-proof"'):]
    assert "« 596,000 »" in proof and "Saisie erronée" in proof
    assert re.search(r'<s class="amount num">696,000</s>', proof)          # original stays visible, struck through
    html = expert.get(f"/cabinet/cases/{case.id}?journal=902").text
    assert ">D2<" in html[html.index('id="journal-proof"'):]


def test_journal_correction_form_calls_b_and_requires_reason(clients, db, seeded, monkeypatch):
    import sys
    import types
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    _with_journal(monkeypatch, [JOURNAL_CAP], journal_open=1)
    html = expert.get(f"/cabinet/cases/{case.id}").text
    tok = _form_token(html)
    url = f"/cabinet/cases/{case.id}/journal/901/correction"
    calls = []

    def correct_journal_line(db_, user, case_, line_id, amount_text, reason):
        calls.append((user.username, case_.id, line_id, amount_text, reason))
        return types.SimpleNamespace(id=903)
    # B's real module exists now: replace only the function (replacing the whole module broke checks.counters)
    import app.dossiers.journal as journal_mod
    monkeypatch.setattr(journal_mod, "correct_journal_line", correct_journal_line)

    r = expert.post(url, data={"csrf_token": tok, "amount": "596,000", "reason": ""})
    assert "motif" in r.text and not calls
    assert expert.post(url, data={"amount": "596,000", "reason": "Saisie erronée"}).status_code == 403  # no CSRF
    r = expert.post(url, data={"csrf_token": tok, "amount": "596,000", "reason": "Saisie erronée"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("?journal=903#proof")
    assert calls == [(calls[0][0], case.id, 901, "596,000", "Saisie erronée")]
    sami = clients["sami"][0]
    assert sami.post(url, data={"csrf_token": tok, "amount": "1", "reason": "abc"}).status_code == 403


def test_client_never_sees_journal_lines(clients, db, seeded, monkeypatch):
    case = build_demo_case(db, seeded["users"]["sami"])
    _with_journal(monkeypatch, [JOURNAL_CAP], journal_open=1)
    page = clients["sami"][0].get(f"/client/cases/{case.id}").text
    assert "696,000" not in page and "Achats novembre" not in page and "D4" not in page


def test_journal_review_in_arabic(clients, db, seeded, monkeypatch):
    case = build_demo_case(db, seeded["users"]["sami"])
    _with_journal(monkeypatch, [JOURNAL_CAP], journal_open=1, all_justified=True)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}?lang=ar").text
    assert "فارق مفتوح في الدفتر" in html and "تصحيح سطر الدفتر" in html


# ---- v1.6: corrections by the firm restart the analysis; one form for the 9 photo fields ----------------
def _no_agent(monkeypatch):
    """Record the analysis jobs the UI starts (no model in tests)."""
    from app.dossiers import service
    jobs = []
    monkeypatch.setattr(service, "run_analysis_job", lambda case_id, rev: jobs.append((case_id, rev)))
    return jobs


def test_journal_correction_restarts_the_analysis(clients, db, seeded, monkeypatch):
    import types
    import app.dossiers.journal as journal_mod
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    _with_journal(monkeypatch, [JOURNAL_CAP], journal_open=1)
    jobs = _no_agent(monkeypatch)
    monkeypatch.setattr(journal_mod, "correct_journal_line", lambda *a, **kw: types.SimpleNamespace(id=903))
    html = expert.get(f"/cabinet/cases/{case.id}").text
    r = expert.post(f"/cabinet/cases/{case.id}/journal/901/correction",
                    data={"csrf_token": _form_token(html), "amount": "596,000", "reason": "Saisie erronée"})
    assert jobs == [(case.id, case.revision)]
    assert "Ligne du journal corrigée" in r.text and "Analyse relancée" in r.text
    db.refresh(case)
    assert case.status == "analyzing"


def _photo_case(db, seeded):
    from app.core.models import ExtractedField
    from tests.ui.demo_data import _upload
    case = build_demo_case(db, seeded["users"]["sami"])
    photo = _upload(db, seeded["users"]["sami"], case, "02-reponse/Photo_facture_Sahel.jpg")
    photo.status_reason = ("À vérifier par le cabinet : photo non lue automatiquement (aucun modèle de vision local). "
                           "Saisissez les champs.")
    for name in ("supplier_name", "invoice_number", "invoice_date", "total_ht", "vat_rate", "vat_amount", "total_ttc",
                 "stamp_duty", "amount_payable", "currency"):
        db.add(ExtractedField(case_id=case.id, document_id=photo.id, name=name, quality="unreadable", source="llm",
                              revision=case.revision))
    db.commit()
    return case, photo


PHOTO_VALUES = {"supplier_name": "Sahel Papeterie", "invoice_number": "A-102", "invoice_date": "12/11/2026",
                "total_ht": "200,000", "vat_rate": "19", "vat_amount": "38,000", "total_ttc": "238,000",
                "stamp_duty": "1,000", "amount_payable": "239,000"}


def test_photo_entry_form_shows_photo_and_nine_fields(clients, db, seeded):
    case, photo = _photo_case(db, seeded)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    form = html[html.index(f'id="photo-{photo.id}"'):]
    form = form[:form.index("</section>")]
    assert "Saisir les champs de la photo" in form and f"/documents/{photo.id}/preview" in form
    assert len(re.findall(r'<input id="pf\d+-', form)) == 9
    assert 'name="reason" required minlength="3"' in form
    hero = html[:html.index('class="review-grid"')]   # reachable from the top, like a version to confirm
    assert f'<a href="#photo-{photo.id}">Ouvrir le formulaire' in hero


def test_photo_entry_rejects_badly_written_amount_and_writes_nothing(clients, db, seeded, monkeypatch):
    from app.core.models import ExtractedField
    case, photo = _photo_case(db, seeded)
    jobs = _no_agent(monkeypatch)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    bad = dict(PHOTO_VALUES, total_ht="2OO,000", invoice_date="31/02/2026", reason="Lu sur la photo")
    r = expert.post(f"/cabinet/cases/{case.id}/documents/{photo.id}/photo-fields",
                    data={"csrf_token": _form_token(html), **bad})
    assert "« Total HT » : montant mal écrit « 2OO,000 »" in r.text and "date mal écrite" in r.text
    assert not jobs
    assert not db.query(ExtractedField).filter_by(document_id=photo.id, source="manual").count()
    r = expert.post(f"/cabinet/cases/{case.id}/documents/{photo.id}/photo-fields",
                    data={"csrf_token": _form_token(html), **PHOTO_VALUES})          # no reason
    assert "motif" in r.text and not jobs


def test_photo_entry_saves_nine_fields_then_restarts_analysis(clients, db, seeded, monkeypatch):
    from app.core.models import ExtractedField
    case, photo = _photo_case(db, seeded)
    jobs = _no_agent(monkeypatch)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert clients["sami"][0].post(f"/cabinet/cases/{case.id}/documents/{photo.id}/photo-fields",
                                   data={"csrf_token": _form_token(html), **PHOTO_VALUES,
                                         "reason": "abc"}).status_code == 403
    r = expert.post(f"/cabinet/cases/{case.id}/documents/{photo.id}/photo-fields",
                    data={"csrf_token": _form_token(html), **PHOTO_VALUES, "reason": "Lu sur la photo du client"})
    manual = {f.name: f for f in db.query(ExtractedField).filter_by(document_id=photo.id, source="manual")}
    assert set(manual) == set(PHOTO_VALUES)
    assert manual["amount_payable"].value_millimes == 239000 and manual["invoice_date"].value_text == "12/11/2026"
    assert all(f.correction_reason == "Lu sur la photo du client" for f in manual.values())
    db.refresh(case)
    assert jobs == [(case.id, case.revision)] and case.status == "analyzing"
    assert "9 champ(s) de la photo enregistré(s)" in r.text and "Analyse relancée" in r.text


def test_trace_highlights_code_refusal_and_open_journal_gap(clients, db, seeded):
    from app.core.models import AgentStep
    case = build_demo_case(db, seeded["users"]["sami"])
    for n, tool, out in ((90, "outil_refuse", "Outil inconnu « send_email » refusé (liste fermée)"),
                         (91, "propose_summary", "Refusé : il reste 1 alerte(s) : utilise propose_reminder"),
                         (92, "check_journal", "Journal : 2 ligne(s) conforme(s), 1 écart(s) — D4 Cap : journal 696,000"),
                         (93, "check_journal", "Journal : 3 ligne(s) conforme(s), 0 écart(s)")):
        db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=n, tool=tool, input_json="{}",
                         output_summary=out))
    db.commit()
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    trace = html[html.index('id="t-trace"'):]
    assert trace.count("⛔ Le code a refusé") == 2 and "2 refus du code" in trace
    assert trace.count("Écart du journal encore ouvert à 1/3") == 1


def test_decision_panel_shows_what_changed_and_why_stale(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"], stage=2)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    prop = html[html.index('id="proposal"'):]
    assert "Pourquoi : le dossier est passé de la révision" in prop


def test_queue_shows_a_priority_reason(clients, db, seeded):
    build_demo_case(db, seeded["users"]["sami"])
    html = clients["expert"][0].get("/cabinet").text
    assert "attend votre validation" in html                       # B's reason (checks.prioritize)
    assert '<div class="prio-why">1 écart(s) · 1 pièce(s) manquante(s)</div>' in html


def test_new_step_names_translated():
    assert tool_label("controle_periode", "fr") == "Contrôle de la période"
    assert tool_label("actions_ouvertes", "fr") == "Le code autorise la proposition"


def test_live_trace_shows_only_the_run_in_progress(clients, db, seeded):
    """« Relancer » keeps the revision: the end of the previous run must not appear in the live trace."""
    from app.core.models import AgentStep
    case = build_demo_case(db, seeded["users"]["sami"])
    case.status = "analyzing"
    for n, tool in ((80, "read_documents"), (81, "complete_par_regle"), (82, "read_documents"), (83, "classify_scope")):
        db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=n, tool=tool, input_json="{}",
                         output_summary=f"étape {n}"))
    db.commit()
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    live = html[html.index('class="live-trace"'):]
    live = live[:live.index("</ol>")]
    assert "étape 82" in live and "étape 83" in live and "étape 81" not in live


# ---- v1.7: version to confirm, rejection -> new proposal, export check, F9, client AR/EN, upload errors -----
def _two_active_versions(db, seeded):
    """Stage 1 + A-103-R received, both versions still active: the firm has to confirm the one kept."""
    from tests.ui.demo_data import INVOICES, _fields, _upload
    sami = seeded["users"]["sami"]
    case = build_demo_case(db, sami)
    new = _upload(db, sami, case, INVOICES["A-103-R"]["file"])
    db.refresh(case)
    _fields(db, case, new.id, "A-103-R")
    db.commit()
    from app.core.models import Document
    old = db.query(Document).filter(Document.case_id == case.id, Document.original_name.like("%A-103_Cap%")).one()
    return case, old, new


def test_versions_side_by_side_with_differences_and_confirm_button(clients, db, seeded):
    case, old, new = _two_active_versions(db, seeded)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    card = html[html.index(f'id="version-{new.id}"'):]
    card = card[:card.index("</section>")]
    assert "À vérifier — rectificatif à confirmer" in card and "Rien n&#39;est demandé au client" in card
    # field by field: TTC and net payable changed (highlighted), HT unchanged
    assert re.search(r"TTC hors timbre.*<s>695,000</s>.*<mark>595,000</mark>", card, re.S)
    assert re.search(r"Net à payer.*<s>696,000</s>.*<mark>596,000</mark>", card, re.S)
    assert re.search(r"Total HT</th>\s*<td class=\"amount\">500,000</td>", card) and "= inchangé" in card
    # both PDFs previewed, and the button names the version kept
    assert f"/documents/{old.id}/preview" in card and f"/documents/{new.id}/preview" in card
    assert "Confirmer A-103-R comme version retenue" in card and 'name="reason" required minlength="3"' in card


def test_confirm_version_calls_b_with_reason_then_restarts(clients, db, seeded, monkeypatch):
    from app.core.models import DocStatus
    from app.dossiers import service
    case, old, new = _two_active_versions(db, seeded)
    expert = clients["expert"][0]
    url = f"/cabinet/cases/{case.id}/documents/{new.id}/confirm-version"
    calls = []

    def confirm(db_, user, case_, keep_doc_id, reason):
        calls.append((keep_doc_id, reason))
        o = db_.get(type(old), old.id)
        o.status, o.status_reason = DocStatus.SUPERSEDED, f"Remplacée par décision du cabinet : {reason}"
        case_.revision += 1
    monkeypatch.setattr(service, "confirm_version", confirm, raising=False)
    jobs = _no_agent(monkeypatch)
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert expert.post(url, data={"csrf_token": _form_token(html), "reason": ""}).status_code == 200 and not calls
    assert clients["sami"][0].post(url, data={"csrf_token": _form_token(html), "reason": "abc"}).status_code == 403
    r = expert.post(url, data={"csrf_token": _form_token(html), "reason": "Rectificatif du fournisseur"})
    db.refresh(case)
    assert calls == [(new.id, "Rectificatif du fournisseur")] and jobs == [(case.id, case.revision)]
    assert "Version retenue : Facture_A-103-R_Cap_rectificative.pdf" in r.text and "Analyse relancée" in r.text
    card = r.text[r.text.index(f'id="version-{new.id}"'):]
    assert "<s>Facture_A-103_Cap.pdf</s> — remplacée par décision du cabinet" in card     # old stays visible
    assert "Confirmer A-103-R" not in card


def test_confirm_version_with_b_real_function_end_to_end(clients, db, seeded, monkeypatch):
    """No fake: 7nech's confirm_version keeps A-103-R, A-103 becomes superseded « Écartée par décision du cabinet »."""
    from app.core.models import DocStatus
    case, old, new = _two_active_versions(db, seeded)
    jobs = _no_agent(monkeypatch)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert "Confirmer A-103-R comme version retenue" in html
    r = expert.post(f"/cabinet/cases/{case.id}/documents/{new.id}/confirm-version",
                    data={"csrf_token": _form_token(html), "reason": "Rectificatif du fournisseur"})
    db.refresh(case)
    db.refresh(old)
    assert old.status == DocStatus.SUPERSEDED and old.status_reason.startswith("Écartée par décision du cabinet")
    assert jobs == [(case.id, case.revision)] and "Analyse relancée" in r.text
    card = r.text[r.text.index(f'id="version-{new.id}"'):]
    assert "remplacée par décision du cabinet" in card and "Confirmer A-103-R" not in card
    # twice -> B's 409, said in words, nothing restarted
    case.status = "manual_review"
    db.commit()
    r = expert.post(f"/cabinet/cases/{case.id}/documents/{new.id}/confirm-version",
                    data={"csrf_token": _form_token(html), "reason": "encore"})
    assert "Aucune version à confirmer" in r.text and len(jobs) == 1


def test_confirm_version_of_another_case_is_404(clients, db, seeded, monkeypatch):
    from app.dossiers import service
    case, _old, new = _two_active_versions(db, seeded)
    other = build_demo_case(db, seeded["users"]["leila"])
    monkeypatch.setattr(service, "confirm_version", lambda *a: None, raising=False)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{other.id}").text
    r = expert.post(f"/cabinet/cases/{other.id}/documents/{new.id}/confirm-version",
                    data={"csrf_token": _form_token(html), "reason": "abcd"})
    assert r.status_code == 404


def test_reject_with_reason_prepares_new_proposal_and_client_inbox_stays_empty(clients, db, seeded, monkeypatch):
    from app.core.models import Message
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    jobs = _no_agent(monkeypatch)
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "reject",
                          "reason": "Trop long, une phrase d'intro suffit"})
    assert "Refusée — aucun envoi au client. Nouvelle proposition en préparation" in r.text
    db.refresh(case)
    assert jobs == [(case.id, case.revision)] and case.status == "analyzing"
    assert db.query(Message).filter_by(case_id=case.id).count() == 0
    assert "Aucun message" in clients["sami"][0].get(f"/client/cases/{case.id}").text
    assert "Motif du refus : « <span dir=\"auto\">Trop long, une phrase d&#39;intro suffit</span> »" in r.text


def test_new_proposal_after_rejection_shows_reason_and_trace_step(clients, db, seeded):
    from app.core.models import AgentStep, CaseStatus
    from app.core.contracts import DecisionIn
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    expert_user = seeded["users"]["expert"]
    p = [x for x in service.build_case_view(db, expert_user, case).proposals if x.status == "pending"][0]
    service.decide(db, expert_user, case, p.id, DecisionIn(action="reject", seen_content_hash=p.content_hash,
                                                            reason="Trop long"))
    db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=40, tool="motif_refus", input_json="{}",
                     output_summary="L'expert a refusé la proposition précédente : « Trop long »"))
    service.create_proposal(db, case, "reminder", "Pièces manquantes — novembre 2026", "Bonjour,\nCourt.",
                            revision=case.revision)
    case.status = CaseStatus.WAITING_VALIDATION
    db.commit()
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    prop = html[html.index('id="proposal"'):html.index('id="t-trace"')]
    assert prop.count('name="seen_content_hash"') == 2          # one new pending proposal (approve + reject forms)
    assert "Refusée, révision" in prop and "Motif du refus : « <span dir=\"auto\">Trop long</span> »" in prop
    trace = html[html.index('id="t-trace"'):]
    assert "↩ Motif du refus pris en compte" in trace and "Prise en compte du motif de refus" in trace


def test_verify_export_reads_back_the_file(clients, db, seeded, monkeypatch):
    from app.dossiers import export as export_mod
    case = build_demo_case(db, seeded["users"]["sami"])
    from tests.dossiers.factory import approve_summary
    approve_summary(db, case)                         # v1.9: export only after an approved summary
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    expert.post(f"/cabinet/cases/{case.id}/export", data={"csrf_token": _form_token(html)})
    html = expert.get(f"/cabinet/cases/{case.id}").text
    pid = re.findall(r'/proposals/(\d+)"', html)[0]
    form = html[html.index(f"/proposals/{pid}\""):]
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', form).group(1)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})
    url = re.search(r'href="(/cabinet/cases/\d+/exports/\d+/verify)"', r.text).group(1)
    assert "Vérifier l&#39;export" in r.text or "Vérifier l'export" in r.text
    r = expert.get(url)
    flash = re.search(r'<div class="flash ([a-z]+)"[^>]*>(.*?)</div>', r.text, re.S)
    assert flash.group(1) == "ok" and re.search(r"1 ligne\(s\) relue\(s\) · total payé 1.191,000 TND", flash.group(2))
    assert flash.group(2).count("✓") == 1
    assert re.search(r'class="state state-ok small export-check" role="status">✓ Export vérifié : 1 ligne', r.text)
    # B's verify_export when merged: its problems are listed
    monkeypatch.setattr(export_mod, "verify_export", lambda db_, case_, eid: {
        "lines": 2, "totals": {"total_payable": 1430000}, "ok": False,
        "problems": ["ligne 3 : net_a_payer absent"]}, raising=False)
    r = expert.get(url)
    assert "Export à revoir (2 ligne(s) relue(s)) : ligne 3 : net_a_payer absent" in r.text
    assert clients["sami"][0].get(url, follow_redirects=False).status_code == 403


def test_sent_data_shows_accents_and_stays_escaped(clients, monkeypatch):
    from app.agent import llm
    monkeypatch.setattr(llm, "OUTGOING", [{"ts": "23:59:00", "case_id": 1,
                                           "payload": {"text": "Écart réglé <script>x</script>"}}])
    html = clients["expert"][0].get("/cabinet/sent-data").text
    assert "Écart réglé &lt;script&gt;x&lt;/script&gt;" in html and "\\u00c9" not in html and "<script>x" not in html


def test_f9_journal_cell_shows_the_calculation(clients, db, seeded, monkeypatch):
    case = build_demo_case(db, seeded["users"]["sami"])
    _with_journal(monkeypatch, [JOURNAL_CAP], journal_open=1)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}?journal=901").text
    proof = html[html.index('id="proof"'):]
    assert re.search(r"Journal <span dir=\"ltr\">D4</span> <bdi>696,000</bdi>\s*≠ Débit banque <bdi>596,000</bdi>"
                     r" · Net à payer \(facture\) <bdi>696,000</bdi>", proof)


def test_f9_each_anomaly_leads_to_its_proof_and_calculation(clients, db, seeded, monkeypatch):
    from app.core.models import BankLine
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    cap = db.query(BankLine).filter_by(case_id=case.id, label="VIR CAP SERVICES").one()
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert f'href="?line={cap.id}#proof"' in html                         # the conflict row is a link
    proof = expert.get(f"/cabinet/cases/{case.id}?line={cap.id}").text
    proof = proof[proof.index('id="proof"'):]
    assert "500,000 + 95,000 = 595,000 ≠ 695,000" in proof                 # A-103 addition
    assert "Net à payer <bdi>696,000</bdi> ≠ Débit bancaire <bdi>596,000</bdi>" in proof or \
        re.search(r"<bdi>696,000</bdi> ≠ .*<bdi>596,000</bdi>", proof)      # debit vs net payable
    assert "p.1 — « TTC hors timbre 695,000 TND »" in proof                 # page + zone quoted


def test_f9_photo_typed_by_the_firm_shows_its_calculation(clients, db, seeded, monkeypatch):
    from app.core.models import CheckResult as Check
    case, photo = _photo_case(db, seeded)
    _no_agent(monkeypatch)
    expert = clients["expert"][0]
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert f'href="?doc={photo.id}#proof">Voir la preuve et le calcul' in html
    expert.post(f"/cabinet/cases/{case.id}/documents/{photo.id}/photo-fields",
                data={"csrf_token": _form_token(html), **PHOTO_VALUES, "reason": "Lu sur la photo"})
    db.add(Check(case_id=case.id, document_id=photo.id, code="TTC_EQUALS_HT_PLUS_VAT", ok=True, expected="238,000",
                 observed="238,000", message="TTC = HT + TVA", revision=case.revision + 9))
    db.commit()
    db.refresh(case)
    db.query(Check).filter_by(document_id=photo.id).update({"revision": case.revision})
    db.commit()
    proof = expert.get(f"/cabinet/cases/{case.id}?doc={photo.id}").text
    proof = proof[proof.index('id="proof"'):]
    assert "200,000 + 38,000 = 238,000" in proof and "✎" in proof and "preview" in proof


@pytest.mark.parametrize("who,lang,words", [("leila", "ar", ["ملفاتي", "إرسال", "لا توجد رسائل"]),
                                            ("sami", "en", ["My files", "Send", "No message"])])
def test_client_portal_in_arabic_and_english(clients, db, seeded, who, lang, words):
    from app.core.contracts import DecisionIn
    from app.dossiers import service
    c = clients[who][0]
    home = c.get(f"/client?lang={lang}").text
    assert f'lang="{lang}"' in home and ('dir="rtl"' in home) == (lang == "ar")
    assert all(w in home for w in words[:2]), lang
    r = c.post("/client/cases", data={"csrf_token": _form_token(home), "request_text": "x", "period": "2026-11"},
               files=[("files", ("vide.pdf", b"", "application/pdf"))])
    assert ("ملف فارغ" if lang == "ar" else "Empty file") in r.text            # readable error, translated
    case = build_demo_case(db, seeded["users"][who])
    expert = seeded["users"]["expert"]
    p = [x for x in service.build_case_view(db, expert, case).proposals if x.status == "pending"][0]
    service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    page = c.get(f"/client/cases/{case.id}").text
    assert 'aria-current="step"' in page and "Pièces manquantes — novembre 2026" in page   # progress + message
    assert TEXTS["st_waiting_documents"][lang] in page


def test_upload_errors_too_big_wrong_type_empty(clients, monkeypatch):
    from app.core.config import settings
    big = PDF + b"0" * settings.max_upload_bytes
    mb = settings.max_upload_bytes // (1024 * 1024)
    sami = clients["sami"][0]
    tok = _form_token(sami.get("/client").text)
    r = sami.post("/client/cases", data={"csrf_token": tok, "request_text": "Novembre", "period": "2026-11"},
                  files=[("files", ("gros.pdf", big, "application/pdf")),
                         ("files", ("setup.pdf", b"MZ\x90\x00\x03 exe renamed", "application/pdf")),
                         ("files", ("vide.pdf", b"", "application/pdf"))])
    text = re.sub(r"\s+", " ", r.text)
    assert f"« gros.pdf » refusé : Fichier trop volumineux (max {mb} Mo)." in text
    assert "« setup.pdf » refusé : Type de fichier non pris en charge" in text
    assert "« vide.pdf » refusé : Fichier vide." in text
    tok = _form_token(r.text)
    r = sami.post("/client/cases?lang=en", data={"csrf_token": tok, "request_text": "x", "period": ""},
                  files=[("files", ("gros.pdf", big, "application/pdf"))])
    assert f"File too large (max {mb} MB)." in r.text


def test_rules_completed_banner_instead_of_ai_unavailable(clients, db, seeded, monkeypatch):
    from app.core.models import AgentStep
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    for n, tool in ((50, "read_documents"), (51, "complete_par_regle")):
        db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=n, tool=tool, input_json="{}",
                         output_summary="ok"))
    db.commit()
    real_view = service.build_case_view

    def view(*a, **kw):
        v = real_view(*a, **kw)
        v.case.llm_used = False
        return v
    monkeypatch.setattr(service, "build_case_view", view)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    assert "Complété par les règles du cabinet" in html and "IA indisponible" not in html


def test_v17_step_names_translated():
    assert tool_label("attente_cabinet", "fr").startswith("En attente d'une action du cabinet")
    assert tool_label("cout_modele", "fr").startswith("Coût du modèle")
    assert tool_label("motif_refus", "ar") and "Tool" not in tool_label("motif_refus", "en")


# ---- v1.8: real functions of 7nech -------------------------------------------------------------------------
def test_version_to_confirm_is_decided_from_the_top_of_the_page(clients, db, seeded):
    case, _old, new = _two_active_versions(db, seeded)
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    hero = html[:html.index('class="review-grid"')]                      # the hero card, before any table
    assert f'action="/cabinet/cases/{case.id}/documents/{new.id}/confirm-version"' in hero
    assert "Confirmer A-103-R comme version retenue" in hero and 'name="reason" required' in hero
    assert f'href="#version-{new.id}"' in hero


def test_export_blocked_is_shown_as_is(clients, db, seeded, monkeypatch):
    from app.dossiers import service
    case = build_demo_case(db, seeded["users"]["sami"])
    expert = clients["expert"][0]
    why = "Export bloqué : la synthèse approuvée porte sur une version antérieure du dossier"
    monkeypatch.setattr(service, "export_allowed", lambda db_, case_: (False, why))
    html = expert.get(f"/cabinet/cases/{case.id}").text
    assert re.search(r'<button class="btn btn-ghost" type="submit" disabled>⇩ Préparer', html) and f"⊘ {why}" in html
    r = expert.post(f"/cabinet/cases/{case.id}/export", data={"csrf_token": _form_token(html)})
    assert re.search(r'class="flash error"[^>]*>⚠ ' + why, r.text)
    pid = re.search(r'/proposals/(\d+)"', html).group(1)
    h = re.search(r'name="seen_content_hash" value="([0-9a-f]+)"', html).group(1)

    def blocked(*a, **kw):
        raise service.Conflict(why + " (révision 9)")
    monkeypatch.setattr(service, "decide", blocked)
    r = expert.post(f"/cabinet/cases/{case.id}/proposals/{pid}",
                    data={"csrf_token": _form_token(html), "seen_content_hash": h, "action": "approve"})
    assert re.search(r'class="flash error"[^>]*>⚠ ' + why + r" \(révision 9\)", r.text) and "flash stale" not in r.text


def test_closed_case_keeps_the_upload_form_open(clients, db, seeded):
    case = build_demo_case(db, seeded["users"]["sami"])
    case.status = "done"
    db.commit()
    page = clients["sami"][0].get(f"/client/cases/{case.id}").text
    assert f'action="/client/cases/{case.id}/documents"' in page and "le cabinet rouvrira le dossier" in page


def test_bilel_rejection_step_name():
    from app.ui.review import _highlight
    assert _highlight("refus_precedent", "L'expert a refusé : « trop long »") == "rejection"
    assert "motif de refus" in tool_label("refus_precedent", "fr")


# ---- v1.9 -------------------------------------------------------------------------------------
def test_photo_to_type_in_without_proposal_shows_reason_and_form(clients, db, seeded):
    """B v1.9: waiting_validation WITHOUT proposal, reason « photo à saisir par le cabinet ». The review says so at
    the top, links to the 9-field form (even when the photo has no field at all), never an empty proposal block."""
    from app.core.models import Proposal
    from tests.ui.demo_data import _upload
    case = build_demo_case(db, seeded["users"]["sami"])
    photo = _upload(db, seeded["users"]["sami"], case, "02-reponse/Photo_facture_Sahel.jpg")
    db.query(Proposal).filter(Proposal.case_id == case.id).delete()
    case.status, case.status_reason = "waiting_validation", "photo à saisir par le cabinet"
    db.commit()
    html = clients["expert"][0].get(f"/cabinet/cases/{case.id}").text
    hero = html[:html.index('class="review-grid"')]
    assert "En attente de la décision du cabinet" in hero and "photo à saisir par le cabinet" in hero
    assert "Rien n&#39;est demandé au client" in hero and f'href="#photo-{photo.id}"' in hero
    form = html[html.index(f'id="photo-{photo.id}"'):]
    form = form[:form.index("</section>")]
    assert len(re.findall(r'<input id="pf\d+-', form)) == 9 and "/photo-fields" in form
    prop = html[html.index('id="proposal"'):]
    prop = prop[:prop.index("</section>")]
    assert "Aucune proposition en attente." not in prop and "rien n&#39;est demandé au client" in prop
    assert 'name="seen_content_hash"' not in prop


def test_client_export_link_only_when_b_allows_it(clients, db, seeded, monkeypatch):
    from app.core.models import Export, Proposal
    from app.dossiers import checks, export, service
    case = build_demo_case(db, seeded["users"]["sami"])
    pid = db.query(Proposal.id).filter(Proposal.case_id == case.id).scalar()
    exp = Export(case_id=case.id, proposal_id=pid, filename="export_dossier.csv", stored_name="x.csv")
    db.add(exp)
    db.commit()
    sami = clients["sami"][0]
    for mod in (service, checks, export):
        monkeypatch.delattr(mod, "client_exports", raising=False)
    assert "/exports/" not in sami.get(f"/client/cases/{case.id}").text   # B not merged: no link
    monkeypatch.setattr(service, "client_exports", lambda db_, user, case_: [], raising=False)
    assert "/exports/" not in sami.get(f"/client/cases/{case.id}").text   # nothing approved: no link
    seen = []
    monkeypatch.setattr(service, "client_exports", lambda db_, user, case_: seen.append(user.role) or [exp],
                        raising=False)
    page = sami.get(f"/client/cases/{case.id}").text
    assert seen == ["client"] and "Export comptable" in page and "export_dossier.csv" in page
    assert f'href="/api/cases/{case.id}/exports/{exp.id}">CSV</a>' in page
    assert f'href="/api/cases/{case.id}/exports/{exp.id}?format=xlsx">Excel</a>' in page


def test_received_document_opens_its_proof_even_without_a_debit(clients, db, seeded):
    from app.core.models import Document
    from sqlalchemy import select
    case = build_demo_case(db, seeded["users"]["sami"])
    doc = db.execute(select(Document).where(Document.case_id == case.id,
                                            Document.original_name.like("Facture_A-101%"))).scalars().first()
    expert = clients["expert"][0]
    page = expert.get(f"/cabinet/cases/{case.id}").text
    assert f'href="?doc={doc.id}#proof"' in page and "Voir la preuve et le calcul →" in page
    html = expert.get(f"/cabinet/cases/{case.id}?doc={doc.id}").text      # linked: opens on its debit
    assert "Pièce consultée seule" not in html and "VIR ATLAS ATEL" in html[html.index('id="proof"'):]
    from app.core.models import Link
    from sqlalchemy import delete
    db.execute(delete(Link).where(Link.case_id == case.id, Link.document_id == doc.id))
    db.commit()
    html = expert.get(f"/cabinet/cases/{case.id}?doc={doc.id}").text      # no debit: the document alone
    assert "Pièce consultée seule" in html and "Calculs (faits par le code" in html


def test_totals_explain_a_zero_and_list_invoices_not_counted(clients, db, seeded):
    from app.dossiers import service
    from tests.agent.test_agent_scenario import DEMO
    expert = clients["expert"][0]
    case = build_demo_case(db, seeded["users"]["sami"])            # 1/3: A-103 has a 100,000 gap
    html = expert.get(f"/cabinet/cases/{case.id}").text
    box = html[html.index('class="uncounted"'):]
    assert "Pièces reçues non comptées" in box and "A-103" in box and "écart à régler" in box
    assert "A-101" not in box[:box.index("</div>")]                  # justified: it is in the totals
    sami = seeded["users"]["sami"]
    alone = service.create_case(db, sami, "Ma facture", period="2026-11", lang="fr")
    service.add_document(db, sami, alone, "Facture_A-101_Atlas.pdf",
                         (DEMO / "01-depart" / "Facture_A-101_Atlas.pdf").read_bytes())
    html = expert.get(f"/cabinet/cases/{alone.id}").text
    assert "car le relevé bancaire n&#39;a pas été reçu" in html and "Pièces reçues non comptées (1)" in html
