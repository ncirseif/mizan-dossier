"""Live security proof page for the jury: /cabinet/security (accountant only). Owner: A.

Lives in app/core (not app/ui) so it never collides with D's merges. It reuses D's base.html for the look.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from jinja2 import ChoiceLoader, FileSystemLoader
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import log_event, simulate_tampering, verify_chain
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Case, Client, Document, User
from app.core.security import actor_of, csrf_protect, csrf_token, require_accountant

router = APIRouter()
_here = Path(__file__).parent
templates = Jinja2Templates(directory=str(_here / "templates"))
templates.env.loader = ChoiceLoader([FileSystemLoader(str(_here / "templates")),
                                     FileSystemLoader(str(_here.parent / "ui" / "templates"))])


def _globals():
    try:
        from app.ui.i18n import t
    except Exception:  # noqa: BLE001  (UI module missing during a merge: keep the page alive)
        def t(key, lang="fr"):
            return key
    from app.core.money import format_tnd
    templates.env.globals.update(t=t, format_tnd=format_tnd)


CONTROLS = [
    ("Lecture croisée entre clients", "contrôle serveur sur chaque route, 404 identique", "test_client_cannot_see_other_client_case"),
    ("L'IA envoie seule", "aucun outil d'envoi ; seul decide() par un comptable écrit un message", "test_client_cannot_decide"),
    ("Double clic / course", "compare-and-set + contrainte d'unicité message/proposition", "test_approve_twice_gives_one_message"),
    ("Valider un contenu périmé", "proposition liée à la révision et à l'empreinte du texte", "test_new_document_makes_proposal_stale"),
    ("Injection dans une facture", "texte des pièces = donnée ; outils fermés ; validation humaine", "Facture_A-201_injection.pdf"),
    ("Fichier malveillant", "type réel (octets magiques), taille, pages, nom aléatoire hors web", "test_upload_rejects_fake_pdf"),
    ("CSRF / XSS", "jeton CSRF sur toute mutation, échappement Jinja, CSP stricte", "test_mutation_without_csrf_is_refused"),
    ("Vol de session", "cookie signé HttpOnly SameSite, cookie falsifié refusé", "test_forged_cookie_is_refused"),
    ("Journal falsifié", "journal chaîné par hachage, vérification à la demande", "test_audit_chain_detects_tampering"),
    ("Injection de formule CSV", "préfixe ' sur = + - @", "test_csv_formula_is_neutralized"),
    ("Fuite de secrets", ".env hors Git, aucun texte de pièce dans les journaux", "pack.ps1 bloque les clés"),
]


def _is_private_host(url: str) -> bool:
    """True for localhost and private LAN addresses (10/8, 172.16/12, 192.168/16): no Internet flow."""
    import ipaddress
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def _llm_info() -> dict:
    try:
        from app.agent.llm import OUTGOING, endpoint_label
        calls, endpoint = len(OUTGOING), endpoint_label()
    except Exception:  # noqa: BLE001
        calls, endpoint = 0, settings.llm_base_url
    local = settings.llm_provider == "ollama" and _is_private_host(endpoint)
    return {"provider": settings.llm_provider, "endpoint": endpoint, "model": settings.llm_model, "calls": calls,
            "internet": "aucun (modèle sur le réseau privé de l'équipe)" if local
            else f"oui : {endpoint} (données fictives, identifiants masqués)"}


def _render(request: Request, user: User, db: Session, sim: dict | None = None) -> HTMLResponse:
    _globals()
    lang = request.session.get("lang") or user.lang
    stats = {"clients": db.execute(select(func.count(Client.id))).scalar_one(),
             "users": db.execute(select(func.count(User.id))).scalar_one(),
             "cases": db.execute(select(func.count(Case.id))).scalar_one(),
             "documents": db.execute(select(func.count(Document.id))).scalar_one()}
    return templates.TemplateResponse(request, "security.html", {
        "user": user, "lang": lang, "dir": "rtl" if lang == "ar" else "ltr", "csrf": csrf_token(request),
        "flash": request.session.pop("flash", None), "chain": verify_chain(db), "sim": sim, "controls": CONTROLS,
        "llm": _llm_info(), "stats": stats, "app_bind": f"{request.url.netloc} (poste local uniquement)"})


@router.get("/cabinet/security", response_class=HTMLResponse)
def security_page(request: Request, user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    return _render(request, user, db)


@router.post("/cabinet/security/simulate-tamper", response_class=HTMLResponse, dependencies=[Depends(csrf_protect)])
def simulate(request: Request, user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    sim = simulate_tampering(db)
    log_event(db, actor=actor_of(user), action="security.tamper_simulation",
              inputs={"altered_seq_in_copy": sim.get("altered_seq")}, result="copie seulement")
    db.commit()
    return _render(request, user, db, sim)
