import json
import logging
from datetime import date, timedelta
from pathlib import Path

from crawler.models import Job
from crawler.normalize import dedupe_key

log = logging.getLogger(__name__)

RETENTION = timedelta(days=30)


def load_seen(path: str) -> dict[str, dict]:
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("Seen ledger %s is unreadable; starting empty", path)
        return {}
    return data if isinstance(data, dict) else {}


def save_seen(ledger: dict[str, dict], path: str) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ledger, indent=2, sort_keys=True))


def record_seen(jobs: list[Job], ledger: dict[str, dict], previous: dict[str, str], today: str) -> None:
    for job in jobs:
        key = dedupe_key(job)
        entry = ledger.get(key) or {}
        job.first_seen = entry.get("first_seen") or previous.get(job.key, today)
        ledger[key] = {"first_seen": job.first_seen, "last_seen": today}


def prune_seen(ledger: dict[str, dict], today: str) -> dict[str, dict]:
    cutoff = date.fromisoformat(today) - RETENTION
    kept = {}
    for key, entry in ledger.items():
        try:
            last_seen = date.fromisoformat(entry["last_seen"])
        except (KeyError, TypeError, ValueError):
            continue
        if last_seen >= cutoff:
            kept[key] = entry
    return kept
