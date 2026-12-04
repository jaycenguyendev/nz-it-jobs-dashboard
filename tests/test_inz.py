import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

from crawler.inz import EmployerCache, InzResolver, lookup_employer, match_status, parse_inz_response


def _raw(column, value):
    return {"ID": 1, "Title": column, "APIColumn": column, "Value": value}


def _payload(*employers):
    items = []
    for name, trading, expiry in employers:
        items.append(
            {
                "field_schema": {
                    "raw": [
                        _raw("employerName", name),
                        _raw("tradingName", trading),
                        _raw("nzbn", "9429000000000"),
                        _raw("expiryDateOfAccreditation", expiry),
                    ]
                }
            }
        )
    return {"results": json.dumps(items)}


XERO = _payload(("XERO LIMITED", "Xero", "2028-06-17T00:00:00"))


def test_parse_returns_record():
    recs = parse_inz_response(XERO)
    assert recs == [
        {"employerName": "XERO LIMITED", "tradingName": "Xero", "expiry": "2028-06-17"}
    ]


def test_parse_empty_payload():
    assert parse_inz_response({}) == []


def test_match_accredited_exact():
    recs = parse_inz_response(XERO)
    status, rec = match_status("Xero", recs)
    assert status == "accredited"
    assert rec["employerName"] == "XERO LIMITED"


def test_match_check_partial():
    recs = parse_inz_response(XERO)
    assert match_status("Xero Payroll Team", recs)[0] == "check"


def test_match_not_found():
    recs = parse_inz_response(XERO)
    assert match_status("Acme", recs) == ("not_found", None)


def test_match_empty_normalized_company():
    recs = parse_inz_response(XERO)
    assert match_status("NZ Limited", recs) == ("not_found", None)


def test_match_short_containment_ignored():
    recs = [{"employerName": "ABC LIMITED", "tradingName": "", "expiry": "2028-01-01"}]
    assert match_status("ab", recs)[0] == "not_found"


def _cache_at(tmp_path, age_days):
    path = tmp_path / "cache.json"
    checked = datetime.now(timezone.utc) - timedelta(days=age_days)
    path.write_text(
        json.dumps(
            {
                "xero": {
                    "status": "accredited",
                    "employer_name": "XERO LIMITED",
                    "expiry": "2028-06-17",
                    "checked": checked.isoformat(),
                }
            }
        )
    )
    return EmployerCache(str(path))


def test_cache_stale_entry_returns_none(tmp_path):
    assert _cache_at(tmp_path, 8).get("xero") is None


def test_cache_fresh_entry_returned(tmp_path):
    assert _cache_at(tmp_path, 1).get("xero")["status"] == "accredited"


def test_cache_missing_file_is_empty(tmp_path):
    assert EmployerCache(str(tmp_path / "nope.json")).get("xero") is None


def test_cache_set_and_save_roundtrip(tmp_path):
    fixed = datetime(2026, 12, 4, 1, 2, 3, tzinfo=timezone.utc)
    path = tmp_path / "sub" / "cache.json"
    cache = EmployerCache(str(path), now=lambda: fixed)
    cache.set("xero", "accredited", {"employerName": "XERO LIMITED", "expiry": "2028-06-17"})
    cache.set("acme", "not_found", None)
    cache.save()
    data = json.loads(path.read_text())
    assert data["xero"] == {
        "status": "accredited",
        "employer_name": "XERO LIMITED",
        "expiry": "2028-06-17",
        "checked": fixed.isoformat(),
    }
    assert data["acme"]["employer_name"] is None
    assert data["acme"]["expiry"] is None
    assert EmployerCache(str(path), now=lambda: fixed).get("acme")["status"] == "not_found"


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.payload, self.status_code)


def test_lookup_employer_posts_and_parses():
    session = FakeSession(XERO)
    recs = lookup_employer("Xero", session)
    url, kwargs = session.calls[0]
    assert url == "https://www.immigration.govt.nz/list-api/getAPIResults/"
    assert kwargs["timeout"] == 20
    assert kwargs["files"]["query"] == (None, "Xero")
    assert kwargs["files"]["collection"] == (None, "2")
    assert kwargs["files"]["page"] == (None, "1")
    assert kwargs["headers"]["User-Agent"] == "nz-it-jobs-dashboard"
    assert recs[0]["employerName"] == "XERO LIMITED"


def test_lookup_no_results_400_returns_empty():
    body = {"Title": "No Results", "Message": "Your search found no results.", "BackgroundClass": "bg--grey"}
    assert lookup_employer("Acme", FakeSession(body, 400)) == []


def test_lookup_other_400_raises():
    with pytest.raises(requests.HTTPError):
        lookup_employer("Acme", FakeSession({"Title": "Bad Request"}, 400))


def test_lookup_500_raises():
    with pytest.raises(requests.HTTPError):
        lookup_employer("Acme", FakeSession({"Title": "No Results"}, 500))


def _rec(employer, trading="", expiry="2028-01-01"):
    return {"employerName": employer, "tradingName": trading, "expiry": expiry}


def test_match_containment_requires_whole_words():
    recs = [_rec("SPARKLE DIGITAL LIMITED")]
    assert match_status("Spark", recs) == ("not_found", None)
    assert match_status("Sparkle Digital Services", recs)[0] == "check"


def test_match_weak_trading_name_exact_is_check():
    recs = [_rec("ABC HOLDINGS LIMITED", "Kiwi")]
    assert match_status("Kiwi", recs)[0] == "check"
    recs = [_rec("ABC HOLDINGS LIMITED", "IBM")]
    assert match_status("IBM", recs)[0] == "check"


def test_match_strong_trading_name_exact_is_accredited():
    recs = [_rec("ABC HOLDINGS LIMITED", "Kiwi Cloud Services")]
    assert match_status("Kiwi Cloud Services", recs)[0] == "accredited"


def test_match_short_employer_name_exact_is_accredited():
    assert match_status("IBM", [_rec("IBM NEW ZEALAND LIMITED")])[0] == "accredited"


def test_match_employer_name_beats_earlier_weak_trading_match():
    recs = [_rec("OTHER CO LIMITED", "Kiwi"), _rec("KIWI LIMITED")]
    status, rec = match_status("Kiwi", recs)
    assert status == "accredited"
    assert rec["employerName"] == "KIWI LIMITED"


def test_match_folds_macrons():
    recs = [_rec("NGĀ MĀTĀPUNA ORANGA LIMITED")]
    assert match_status("Nga Matapuna Oranga", recs)[0] == "accredited"


def test_cache_get_allow_stale_returns_old_entry(tmp_path):
    cache = _cache_at(tmp_path, 30)
    assert cache.get("xero") is None
    assert cache.get("xero", allow_stale=True)["status"] == "accredited"


class Lookup:
    def __init__(self, records=None, error=None):
        self.calls = []
        self.records = records or []
        self.error = error

    def __call__(self, company):
        self.calls.append(company)
        if self.error:
            raise self.error
        return self.records


def test_resolver_uses_fresh_cache_without_lookup(tmp_path):
    lookup = Lookup()
    resolver = InzResolver(_cache_at(tmp_path, 1), lookup)
    assert resolver.resolve("Xero", "xero")["status"] == "accredited"
    assert lookup.calls == []


def test_resolver_caches_lookup_result(tmp_path):
    cache = EmployerCache(str(tmp_path / "c.json"))
    resolver = InzResolver(cache, Lookup(records=[_rec("ACME LIMITED")]))
    assert resolver.resolve("Acme", "acme")["status"] == "accredited"
    assert cache.get("acme")["employer_name"] == "ACME LIMITED"
    assert resolver.warning is None


def test_resolver_failure_uses_stale_entry_without_refreshing(tmp_path):
    cache = _cache_at(tmp_path, 8)
    before = json.loads((tmp_path / "cache.json").read_text())["xero"]["checked"]
    resolver = InzResolver(cache, Lookup(error=RuntimeError("boom")))
    entry = resolver.resolve("Xero", "xero")
    assert entry["status"] == "accredited"
    assert entry["employer_name"] == "XERO LIMITED"
    assert entry["expiry"] == "2028-06-17"
    cache.save()
    assert json.loads((tmp_path / "cache.json").read_text())["xero"]["checked"] == before


def test_resolver_failure_without_cache_is_check_and_not_cached(tmp_path):
    cache = EmployerCache(str(tmp_path / "c.json"))
    resolver = InzResolver(cache, Lookup(error=RuntimeError("boom")))
    assert resolver.resolve("Acme", "acme") == {"status": "check", "employer_name": None, "expiry": None}
    assert cache.get("acme", allow_stale=True) is None


def test_resolver_circuit_breaker_stops_after_five_failures(tmp_path):
    lookup = Lookup(error=RuntimeError("boom"))
    resolver = InzResolver(EmployerCache(str(tmp_path / "c.json")), lookup)
    statuses = [resolver.resolve(f"Co {i}", f"co {i}")["status"] for i in range(7)]
    assert len(lookup.calls) == 5
    assert statuses == ["check"] * 7
    assert resolver.attempted == 5
    assert resolver.failed == 5
    assert resolver.warning


def test_resolver_breaker_resets_on_success(tmp_path):
    class Alternating(Lookup):
        def __call__(self, company):
            self.calls.append(company)
            if len(self.calls) % 2:
                raise RuntimeError("boom")
            return []

    lookup = Alternating()
    resolver = InzResolver(EmployerCache(str(tmp_path / "c.json")), lookup)
    for i in range(10):
        resolver.resolve(f"Co {i}", f"co {i}")
    assert len(lookup.calls) == 10
    assert resolver.warning is None


def test_resolver_warns_when_most_lookups_fail(tmp_path):
    class MostlyFailing(Lookup):
        def __call__(self, company):
            self.calls.append(company)
            if len(self.calls) % 3 == 0:
                return []
            raise RuntimeError("boom")

    resolver = InzResolver(EmployerCache(str(tmp_path / "c.json")), MostlyFailing())
    for i in range(6):
        resolver.resolve(f"Co {i}", f"co {i}")
    assert (resolver.attempted, resolver.failed) == (6, 4)
    assert resolver.warning


def test_resolver_no_warning_below_minimum_attempts(tmp_path):
    resolver = InzResolver(EmployerCache(str(tmp_path / "c.json")), Lookup(error=RuntimeError("x")))
    for i in range(4):
        resolver.resolve(f"Co {i}", f"co {i}")
    assert resolver.warning is None
