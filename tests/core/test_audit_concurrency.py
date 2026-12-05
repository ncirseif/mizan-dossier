"""Two requests logging at the same time (e.g. two previews) must get distinct seq values and a valid chain."""
import threading
import time

from app.core import audit
from app.core.db import SessionLocal


def test_concurrent_log_events_get_distinct_seq_and_valid_chain(seeded):
    errors, barrier = [], threading.Barrier(4)

    def worker(i):
        try:
            with SessionLocal() as db:
                barrier.wait()
                audit.log_event(db, actor=f"user:{i}", action="document.viewed", inputs={"i": i})
                time.sleep(0.05)          # the caller's work between the audit line and the commit
                db.commit()
        except Exception as e:            # pragma: no cover - reported below
            errors.append(repr(e))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with SessionLocal() as db:
        assert audit.verify_chain(db)["ok"]
