import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import requests

from crawler.adzuna import fetch_adzuna
from crawler.inz import EmployerCache, lookup_employer, match_status
from crawler.models import Job
from crawler.normalize import dedupe_key, is_anonymous, normalize_company
from crawler.seek import fetch_seek

log = logging.getLogger(__name__)

JOBS_PATH = "data/jobs.json"
CACHE_PATH = "data/employers.json"
INZ_DELAY = 1.0
STATUS_ORDER = {"accredited": 0, "check": 1, "not_found": 2}


def build(
    jobs: list[Job],
    cache: EmployerCache,
    lookup: Callable[[str], list[dict]],
    previous: dict[str, str],
    today: str,
) -> list[Job]:
    seen: set[str] = set()
    resolved: dict[str, dict | None] = {}
    result = []
    for job in jobs:
        key = dedupe_key(job)
        if key in seen:
            continue
        seen.add(key)
        job.first_seen = previous.get(job.key, today)
        norm = normalize_company(job.company)
        if not norm or is_anonymous(job.company):
            job.status = "not_found"
        else:
            if norm not in resolved:
                resolved[norm] = _resolve(job.company, norm, cache, lookup)
            entry = resolved[norm]
            if entry is not None:
                job.status = entry["status"]
                job.employer_name = entry["employer_name"]
                job.expiry = entry["expiry"]
        result.append(job)
    return result


def _resolve(company, norm, cache, lookup) -> dict | None:
    cached = cache.get(norm)
    if cached is not None:
        return cached
    try:
        records = lookup(company)
    except Exception as exc:
        log.warning("INZ lookup failed for %r: %s", company, exc)
        return None
    status, record = match_status(company, records)
    cache.set(norm, status, record)
    return cache.get(norm)


def load_previous(path: str) -> dict[str, str]:
    try:
        data = json.loads(Path(path).read_text())
        return {
            f"{j['source']}:{j['id']}": j["first_seen"]
            for j in data["jobs"]
            if j.get("first_seen")
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def write_output(jobs: list[Job], path: str, updated: str) -> None:
    ordered = sorted(jobs, key=lambda j: j.posted, reverse=True)
    ordered.sort(key=lambda j: STATUS_ORDER.get(j.status, len(STATUS_ORDER)))
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"updated": updated, "jobs": [j.to_dict() for j in ordered]}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_cache(path: str) -> EmployerCache:
    try:
        return EmployerCache(path)
    except ValueError:
        log.warning("Employer cache %s is corrupt; starting empty", path)
        Path(path).unlink()
        return EmployerCache(path)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    session = requests.Session()

    jobs: list[Job] = []
    try:
        jobs += fetch_adzuna(
            os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY"), session
        )
    except Exception:
        log.exception("Adzuna fetch failed; continuing without it")
    if os.environ.get("ENABLE_SEEK") == "1":
        jobs += fetch_seek(session)

    cache = _load_cache(CACHE_PATH)

    def lookup(company: str) -> list[dict]:
        time.sleep(INZ_DELAY)
        return lookup_employer(company, session)

    now = datetime.now(timezone.utc)
    result = build(jobs, cache, lookup, load_previous(JOBS_PATH), now.strftime("%Y-%m-%d"))
    write_output(result, JOBS_PATH, now.isoformat())
    cache.save()
    log.info("Wrote %d jobs to %s", len(result), JOBS_PATH)


if __name__ == "__main__":
    main()
