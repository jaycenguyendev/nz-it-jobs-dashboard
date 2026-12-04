import logging

from crawler.models import MALFORMED_ERRORS, Job, require

log = logging.getLogger(__name__)

URL = "https://api.adzuna.com/v1/api/jobs/nz/search/{page}"
USER_AGENT = "nz-it-jobs-dashboard"
PAGE_SIZE = 50
TIMEOUT = 20


def _salary(item: dict) -> str | None:
    low, high = item.get("salary_min"), item.get("salary_max")
    if low is None and high is None:
        return None
    if low is None or high is None or round(low) == round(high):
        text = f"NZD {round(low if high is None else high):,}"
    else:
        text = f"NZD {round(low):,}–{round(high):,}"
    if item.get("salary_is_predicted") in ("1", 1, True):
        text += " (ước tính)"
    return text


def _parse_item(item: dict) -> Job:
    return Job(
        id=str(require(item["id"])),
        source="adzuna",
        title=require(item["title"]),
        company=(item.get("company") or {}).get("display_name") or "",
        location=(item.get("location") or {}).get("display_name") or "",
        salary=_salary(item),
        url=require(item["redirect_url"]),
        posted=require(item["created"])[:10],
    )


def parse_adzuna(payload: dict) -> list[Job]:
    jobs = []
    for item in payload.get("results", []):
        try:
            jobs.append(_parse_item(item))
        except MALFORMED_ERRORS as exc:
            log.debug("Skipping malformed Adzuna item %r: %s", item, exc)
    return jobs


def fetch_adzuna(
    app_id: str | None, app_key: str | None, session, max_pages: int = 10
) -> tuple[list[Job], bool]:
    if not app_id or not app_key:
        log.warning("Adzuna keys missing; skipping Adzuna")
        return [], True
    jobs: list[Job] = []
    try:
        for page in range(1, max_pages + 1):
            response = session.get(
                URL.format(page=page),
                params={
                    "app_id": app_id,
                    "app_key": app_key,
                    "category": "it-jobs",
                    "results_per_page": PAGE_SIZE,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            results = response.json().get("results", [])
            jobs.extend(parse_adzuna({"results": results}))
            if len(results) < PAGE_SIZE:
                break
    except Exception:
        log.exception("Adzuna fetch failed; returning %d jobs collected so far", len(jobs))
        return jobs, False
    return jobs, True
