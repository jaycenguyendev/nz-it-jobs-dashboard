import logging

from crawler.models import Job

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
        return f"NZD {round(low if high is None else high):,}"
    return f"NZD {round(low):,}–{round(high):,}"


def parse_adzuna(payload: dict) -> list[Job]:
    return [
        Job(
            id=str(item["id"]),
            source="adzuna",
            title=item["title"],
            company=(item.get("company") or {}).get("display_name", ""),
            location=(item.get("location") or {}).get("display_name", ""),
            salary=_salary(item),
            url=item["redirect_url"],
            posted=item["created"][:10],
        )
        for item in payload.get("results", [])
    ]


def fetch_adzuna(app_id: str | None, app_key: str | None, session, max_pages: int = 10) -> list[Job]:
    if not app_id or not app_key:
        log.warning("Adzuna keys missing; skipping Adzuna")
        return []
    jobs: list[Job] = []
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
    return jobs
