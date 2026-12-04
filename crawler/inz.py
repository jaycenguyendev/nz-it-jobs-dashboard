import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from crawler.normalize import normalize_company

log = logging.getLogger(__name__)

INZ_URL = "https://www.immigration.govt.nz/list-api/getAPIResults/"
USER_AGENT = "nz-it-jobs-dashboard"
CACHE_TTL = timedelta(days=7)
MIN_PARTIAL_LEN = 4
MIN_TRADING_ONLY_LEN = 5
MAX_CONSECUTIVE_FAILURES = 5
MIN_ATTEMPTS_FOR_WARNING = 5
UNKNOWN = {"status": "check", "employer_name": None, "expiry": None}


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


def _contains_words(a: str, b: str) -> bool:
    return f" {a} " in f" {b} " or f" {b} " in f" {a} "


def _is_weak_name(norm: str) -> bool:
    return len(norm) < MIN_TRADING_ONLY_LEN or " " not in norm


def match_status(company: str, records: list[dict]) -> tuple[str, dict | None]:
    norm = normalize_company(company)
    if not norm:
        return "not_found", None
    weak = partial = None
    for record in records:
        for field in ("employerName", "tradingName"):
            candidate = normalize_company(record.get(field) or "")
            if not candidate:
                continue
            if candidate == norm:
                if field == "employerName" or not _is_weak_name(norm):
                    return "accredited", record
                weak = weak or record
            elif (
                partial is None
                and min(len(candidate), len(norm)) >= MIN_PARTIAL_LEN
                and _contains_words(candidate, norm)
            ):
                partial = record
    if weak is not None or partial is not None:
        return "check", weak or partial
    return "not_found", None


class EmployerCache:
    def __init__(self, path: str, now: Callable[[], datetime] = _utc_now):
        self._path = Path(path)
        self._now = now
        self._data: dict[str, dict] = {}
        if self._path.exists():
            self._data = json.loads(self._path.read_text())

    def get(self, norm: str, allow_stale: bool = False) -> dict | None:
        entry = self._data.get(norm)
        if entry is None or allow_stale:
            return entry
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


class InzResolver:
    def __init__(self, cache: EmployerCache, lookup: Callable[[str], list[dict]]):
        self._cache = cache
        self._lookup = lookup
        self._streak = 0
        self.attempted = 0
        self.failed = 0

    @property
    def tripped(self) -> bool:
        return self._streak >= MAX_CONSECUTIVE_FAILURES

    @property
    def warning(self) -> str | None:
        if self.tripped or (
            self.attempted >= MIN_ATTEMPTS_FOR_WARNING and self.failed * 2 > self.attempted
        ):
            return (
                f"Tra cứu INZ lỗi {self.failed}/{self.attempted} lần; "
                "một số trạng thái có thể cũ hoặc ⚠️"
            )
        return None

    def resolve(self, company: str, norm: str) -> dict:
        cached = self._cache.get(norm)
        if cached is not None:
            return cached
        if not self.tripped:
            self.attempted += 1
            try:
                records = self._lookup(company)
            except Exception as exc:
                self.failed += 1
                self._streak += 1
                log.warning("INZ lookup failed for %r: %s", company, exc)
                if self.tripped:
                    log.error("INZ failed %d times in a row; skipping further lookups", self._streak)
            else:
                self._streak = 0
                status, record = match_status(company, records)
                self._cache.set(norm, status, record)
                return self._cache.get(norm)
        return self._cache.get(norm, allow_stale=True) or dict(UNKNOWN)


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
