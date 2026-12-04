import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from crawler.adzuna import fetch_adzuna
from crawler.inz import UNKNOWN, EmployerCache, InzResolver, lookup_employer
from crawler.models import Job
from crawler.normalize import dedupe_key, is_anonymous, is_recruiter, normalize_company
from crawler.seek import fetch_seek
from crawler.seen import load_seen, prune_seen, record_seen, save_seen

log = logging.getLogger(__name__)

JOBS_PATH = "data/jobs.json"
CACHE_PATH = "data/employers.json"
SEEN_PATH = "data/seen.json"
INZ_DELAY = 1.0
STATUS_ORDER = {"accredited": 0, "check": 1, "not_found": 2}


def build(
    jobs: list[Job],
    resolver: InzResolver,
    ledger: dict[str, dict],
    previous: dict[str, str],
    today: str,
) -> list[Job]:
    seen: set[str] = set()
    resolved: dict[str, dict] = {}
    result = []
    for job in jobs:
        key = dedupe_key(job)
        if key in seen:
            continue
        seen.add(key)
        norm = normalize_company(job.company)
        if not norm or is_anonymous(job.company):
            entry = UNKNOWN
        else:
            if norm not in resolved:
                resolved[norm] = resolver.resolve(job.company, norm)
            entry = resolved[norm]
            job.recruiter = is_recruiter(norm)
        job.status = entry["status"]
        job.employer_name = entry["employer_name"]
        job.expiry = entry["expiry"]
        if job.recruiter and job.status == "accredited":
            job.status = "check"
        result.append(job)
    record_seen(result, ledger, previous, today)
    return result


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


def write_output(jobs: list[Job], path: str, updated: str, warnings: list[str]) -> None:
    ordered = sorted(jobs, key=lambda j: j.posted, reverse=True)
    ordered.sort(key=lambda j: STATUS_ORDER.get(j.status, len(STATUS_ORDER)))
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"updated": updated, "warnings": warnings, "jobs": [j.to_dict() for j in ordered]}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_cache(path: str) -> EmployerCache:
    try:
        return EmployerCache(path)
    except ValueError:
        log.warning("Employer cache %s is corrupt; starting empty", path)
        Path(path).unlink()
        return EmployerCache(path)


def _source_warning(name: str, jobs: list[Job], ok: bool) -> str | None:
    if not ok:
        return f"{name} bị lỗi khi lấy tin, dữ liệu có thể thiếu"
    if not jobs:
        return f"{name} không trả về tin nào"
    return None


def fetch_all(session) -> tuple[list[Job], list[str]]:
    jobs: list[Job] = []
    warnings: list[str] = []
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if app_id and app_key:
        adzuna, ok = fetch_adzuna(app_id, app_key, session)
        log.info("Adzuna: %d jobs", len(adzuna))
        warnings.append(_source_warning("Adzuna", adzuna, ok))
        jobs += adzuna
    else:
        log.warning("Adzuna keys missing; skipping Adzuna")
        warnings.append("Thiếu Adzuna API key, không lấy tin từ Adzuna")
    if os.environ.get("ENABLE_SEEK") == "1":
        seek, ok = fetch_seek(session)
        log.info("Seek: %d jobs", len(seek))
        warnings.append(_source_warning("Seek", seek, ok))
        jobs += seek
    return jobs, [w for w in warnings if w]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    session = requests.Session()

    jobs, warnings = fetch_all(session)
    if not jobs:
        log.error("No jobs collected from any source; keeping existing data")
        sys.exit(1)

    cache = _load_cache(CACHE_PATH)

    def lookup(company: str) -> list[dict]:
        time.sleep(INZ_DELAY)
        return lookup_employer(company, session)

    resolver = InzResolver(cache, lookup)
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    ledger = load_seen(SEEN_PATH)
    result = build(jobs, resolver, ledger, load_previous(JOBS_PATH), today)
    if resolver.warning:
        warnings.append(resolver.warning)
    write_output(result, JOBS_PATH, now.isoformat(), warnings)
    save_seen(prune_seen(ledger, today), SEEN_PATH)
    cache.save()
    log.info("Wrote %d jobs to %s (INZ lookups: %d, failed: %d)",
             len(result), JOBS_PATH, resolver.attempted, resolver.failed)


if __name__ == "__main__":
    main()
