"""Tamper-evident audit log (hash chain). Owner: A.

Every event stores hash = sha256(prev_hash + canonical_json(event)). If anyone edits or deletes a row
in the database, verify_chain() reports the first broken event. Limit (say it to the jury): somebody who
can rewrite the WHOLE table can recompute every hash; in a pilot we would anchor the last hash outside
the database (signed daily export / WORM storage).

Rules: never put document text, prompts, passwords or keys in `inputs` — only ids and short facts.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.models import Event

GENESIS = "0" * 64
_lock = threading.Lock()


def _canonical(seq: int, ts: str, case_id, actor: str, action: str, inputs_json: str, result: str) -> str:
    return json.dumps(
        {"seq": seq, "ts": ts, "case_id": case_id, "actor": actor, "action": action,
         "inputs": inputs_json, "result": result},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"),
    )


def _hash(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


def log_event(db: Session, *, actor: str, action: str, case_id: int | None = None,
              inputs: dict | None = None, result: str = "") -> Event:
    """Append one event. Flushes but does NOT commit: it commits with the caller's transaction,
    so an action and its audit line are saved together or not at all."""
    inputs_json = json.dumps(inputs or {}, sort_keys=True, ensure_ascii=False, default=str)
    result = (result or "")[:500]
    # Take SQLite's write lock BEFORE reading the last event: a no-op write starts the write transaction, so a
    # concurrent writer waits (busy_timeout) until this transaction commits and then reads the committed last
    # event. Without it two requests (e.g. two previews opened at once) computed the same seq -> IntegrityError.
    # The DB lock is taken before the thread lock, never the other way round (no deadlock).
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("UPDATE events SET seq = seq WHERE 0"))
    with _lock:
        last = db.execute(select(Event).order_by(Event.seq.desc()).limit(1)).scalar_one_or_none()
        seq = (last.seq + 1) if last else 1
        prev = last.hash if last else GENESIS
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        ev = Event(seq=seq, ts=ts, case_id=case_id, actor=actor, action=action,
                   inputs_json=inputs_json, result=result, prev_hash=prev,
                   hash=_hash(prev, _canonical(seq, ts, case_id, actor, action, inputs_json, result)))
        db.add(ev)
        db.flush()
    return ev


def verify_chain(db: Session) -> dict:
    """Recompute the chain. Returns {"ok": bool, "count": n, "broken_at_seq": seq|None, "reason": str}."""
    prev = GENESIS
    count = 0
    expected_seq = 1
    for ev in db.execute(select(Event).order_by(Event.seq)).scalars():
        count += 1
        if ev.seq != expected_seq:
            return {"ok": False, "count": count, "broken_at_seq": expected_seq, "reason": "événement manquant"}
        if ev.prev_hash != prev:
            return {"ok": False, "count": count, "broken_at_seq": ev.seq, "reason": "chaînage rompu"}
        h = _hash(prev, _canonical(ev.seq, ev.ts, ev.case_id, ev.actor, ev.action, ev.inputs_json, ev.result))
        if h != ev.hash:
            return {"ok": False, "count": count, "broken_at_seq": ev.seq, "reason": "contenu modifié"}
        prev = ev.hash
        expected_seq += 1
    return {"ok": True, "count": count, "broken_at_seq": None, "reason": "",
            "last_hash": prev if count else GENESIS}


def verify_rows(rows: list[dict]) -> dict:
    """Same check as verify_chain, on plain dicts (used to demonstrate tampering on a COPY, never the real log)."""
    prev, expected_seq = GENESIS, 1
    for r in rows:
        if r["seq"] != expected_seq:
            return {"ok": False, "broken_at_seq": expected_seq, "reason": "événement manquant"}
        if r["prev_hash"] != prev:
            return {"ok": False, "broken_at_seq": r["seq"], "reason": "chaînage rompu"}
        h = _hash(prev, _canonical(r["seq"], r["ts"], r["case_id"], r["actor"], r["action"], r["inputs_json"], r["result"]))
        if h != r["hash"]:
            return {"ok": False, "broken_at_seq": r["seq"], "reason": "contenu modifié"}
        prev, expected_seq = r["hash"], expected_seq + 1
    return {"ok": True, "broken_at_seq": None, "reason": ""}


def simulate_tampering(db: Session) -> dict:
    """Copy the log in memory, alter one event in the COPY, verify the copy. The real log is untouched."""
    rows = [{"seq": e.seq, "ts": e.ts, "case_id": e.case_id, "actor": e.actor, "action": e.action,
             "inputs_json": e.inputs_json, "result": e.result, "prev_hash": e.prev_hash, "hash": e.hash}
            for e in db.execute(select(Event).order_by(Event.seq)).scalars()]
    if len(rows) < 2:
        return {"ok": False, "detail": "Pas assez d'événements pour la démonstration"}
    target = rows[len(rows) // 2]
    before = target["result"]
    target["result"] = (before or "") + " [MODIFIÉ À LA MAIN]"
    copy_check = verify_rows(rows)
    return {"altered_seq": target["seq"], "altered_action": target["action"], "copy_check": copy_check,
            "real_check": verify_chain(db)}


def event_count(db: Session) -> int:
    return db.execute(select(func.count(Event.id))).scalar_one()
