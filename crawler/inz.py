import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from crawler.normalize import normalize_company

INZ_URL = "https://www.immigration.govt.nz/list-api/getAPIResults/"
USER_AGENT = "nz-it-jobs-dashboard"
CACHE_TTL = timedelta(days=7)
MIN_PARTIAL_LEN = 4


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_inz_response(payload: dict) -> list[dict]:
    raw_results = payload.get("results")
    if not raw_results:
        return []
    records = []
    for item in json.loads(raw_results):
        values = {
            entry.get("APIColumn"): entry.get("Value")
            for entry in item.get("field_schema", {}).get("raw", [])
        }
        records.append(
            {
                "employerName": values.get("employerName") or "",
                "tradingName": values.get("tradingName") or "",
                "expiry": (values.get("expiryDateOfAccreditation") or "")[:10],
            }
        )
    return records


def match_status(company: str, records: list[dict]) -> tuple[str, dict | None]:
    norm = normalize_company(company)
    if not norm:
        return "not_found", None
    partial = None
    for record in records:
        for field in ("employerName", "tradingName"):
            candidate = normalize_company(record.get(field) or "")
            if not candidate:
                continue
            if candidate == norm:
                return "accredited", record
            shorter = min(len(candidate), len(norm))
            if partial is None and shorter >= MIN_PARTIAL_LEN and (
                candidate in norm or norm in candidate
            ):
                partial = record
    if partial is not None:
        return "check", partial
    return "not_found", None


class EmployerCache:
    def __init__(self, path: str, now: Callable[[], datetime] = _utc_now):
        self._path = Path(path)
        self._now = now
        self._data: dict[str, dict] = {}
        if self._path.exists():
            self._data = json.loads(self._path.read_text())

    def get(self, norm: str) -> dict | None:
        entry = self._data.get(norm)
        if entry is None:
            return None
        checked = datetime.fromisoformat(entry["checked"])
        if self._now() - checked > CACHE_TTL:
            return None
        return entry

    def set(self, norm: str, status: str, record: dict | None) -> None:
        self._data[norm] = {
            "status": status,
            "employer_name": record.get("employerName") if record else None,
            "expiry": record.get("expiry") if record else None,
            "checked": self._now().isoformat(),
        }

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._data, indent=2, sort_keys=True))


def _is_no_results(response) -> bool:
    try:
        body = response.json()
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("Title") == "No Results"


def lookup_employer(company: str, session) -> list[dict]:
    response = session.post(
        INZ_URL,
        files={
            "query": (None, company),
            "collection": (None, "2"),
            "page": (None, "1"),
        },
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    if response.status_code == 400 and _is_no_results(response):
        return []
    response.raise_for_status()
    return parse_inz_response(response.json())
