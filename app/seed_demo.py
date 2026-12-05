"""Create the fictitious demo accounts. Idempotent. Owner: A.

    python -m app.seed_demo            # create missing accounts, keep the database
    python -m app.seed_demo --reset    # DELETE the demo database and uploads, then recreate (asks no question!)

Passwords: taken from MIZAN_DEMO_PASSWORD if set, otherwise generated randomly and written to
data/demo_credentials.txt (git-ignored). No password is ever published in the repository.
"""
from __future__ import annotations

import os
import secrets
import shutil
import sys

from sqlalchemy import select

from app.core.config import settings


def main() -> None:
    if "--reset" in sys.argv:
        from app.core.db import engine
        engine.dispose()
        for p in (settings.db_path, settings.db_path.with_suffix(".sqlite3-wal"),
                  settings.db_path.with_suffix(".sqlite3-shm")):
            if p.exists():
                p.unlink()
        for d in (settings.upload_dir, settings.export_dir):
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True, exist_ok=True)
        print("Base de démonstration réinitialisée.")

    from app.core.audit import log_event
    from app.core.db import SessionLocal, init_db
    from app.core.models import Client, Role, User
    from app.core.security import hash_password

    init_db()
    db = SessionLocal()
    created = []
    try:
        clients = {}
        for key, name, mf in [("sahel", "Atelier Sami Démo SARL", "9990001ZAM000"),
                              ("cap", "Boutique Leila Démo SUARL", "9990002ZAM000")]:
            c = db.execute(select(Client).where(Client.name == name)).scalar_one_or_none()
            if c is None:
                c = Client(name=name, matricule_fiscal=mf)
                db.add(c)
                db.flush()
            clients[key] = c
        accounts = [
            ("sami", "Sami (client démo)", Role.CLIENT, clients["sahel"].id, "fr"),
            ("leila", "Leila (cliente démo)", Role.CLIENT, clients["cap"].id, "ar"),
            ("expert", "Expert-comptable (démo)", Role.ACCOUNTANT, None, "fr"),
        ]
        fixed = os.environ.get("MIZAN_DEMO_PASSWORD")
        for username, display, role, client_id, lang in accounts:
            if db.execute(select(User).where(User.username == username)).scalar_one_or_none():
                continue
            pw = fixed or secrets.token_urlsafe(9)
            db.add(User(username=username, display_name=display, role=role, client_id=client_id, lang=lang,
                        password_hash=hash_password(pw)))
            created.append((username, pw))
        if created:
            log_event(db, actor="system", action="seed.accounts", inputs={"usernames": [u for u, _ in created]})
        db.commit()
    finally:
        db.close()

    if created:
        cred = settings.data_dir / "demo_credentials.txt"
        with cred.open("a", encoding="utf-8") as f:
            for u, p in created:
                f.write(f"{u}\t{p}\n")
        print("Comptes créés (aussi écrits dans data/demo_credentials.txt, fichier ignoré par Git) :")
        for u, p in created:
            print(f"  {u:8s} {p}")
    else:
        print("Comptes déjà présents. Mots de passe : data/demo_credentials.txt")


if __name__ == "__main__":
    main()
