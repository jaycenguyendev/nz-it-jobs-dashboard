import logging
import time

from crawler.models import Job

log = logging.getLogger(__name__)

URL = "https://nz.seek.com/api/jobsearch/v5/search"
JOB_URL = "https://nz.seek.com/job/{id}"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
PAGE_SIZE = 50
TIMEOUT = 20


def parse_seek(payload: dict) -> list[Job]:
    jobs = []
    for item in payload.get("data", []):
        locations = item.get("locations") or [{}]
        company = item.get("companyName") or (item.get("advertiser") or {}).get("description") or ""
        jobs.append(
            Job(
                id=str(item["id"]),
                source="seek",
                title=item["title"],
                company=company,
                location=locations[0].get("label", ""),
                salary=item.get("salaryLabel") or None,
                url=JOB_URL.format(id=item["id"]),
                posted=item["listingDate"][:10],
            )
        )
    return jobs


def fetch_seek(session, max_pages: int = 5, delay: float = 2.0, sleep=time.sleep) -> list[Job]:
    jobs: list[Job] = []
    try:
        for page in range(1, max_pages + 1):
            if page > 1:
                sleep(delay)
            response = session.get(
                URL,
                params={
                    "siteKey": "NZ-Main",
                    "classification": 6281,
                    "page": page,
                    "pageSize": PAGE_SIZE,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            batch = parse_seek(response.json())
            if not batch:
                break
            jobs.extend(batch)
    except Exception:
        log.exception("Seek fetch failed; returning %d jobs collected so far", len(jobs))
    return jobs
