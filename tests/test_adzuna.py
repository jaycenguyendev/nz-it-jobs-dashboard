import json
from pathlib import Path

from crawler.adzuna import fetch_adzuna, parse_adzuna

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "adzuna_page.json").read_text())


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.payloads.pop(0))


def test_parse_maps_fields():
    first, second = parse_adzuna(FIXTURE)
    assert first.id == "5001"
    assert first.source == "adzuna"
    assert first.title == "Backend Developer"
    assert first.company == "Acme Ltd"
    assert first.location == "Auckland"
    assert first.salary == "NZD 90,000–120,000"
    assert first.url == "https://www.adzuna.co.nz/land/ad/5001"
    assert first.posted == "2026-12-02"
    assert second.id == "5002"
    assert second.salary == "NZD 70,000"


def test_salary_variants():
    def salary(lo, hi):
        item = dict(FIXTURE["results"][0], salary_min=lo, salary_max=hi)
        return parse_adzuna({"results": [item]})[0].salary

    assert salary(None, None) is None
    assert salary(80000, 80000) == "NZD 80,000"
    assert salary(None, 95000) == "NZD 95,000"


def test_missing_keys_returns_empty_without_request():
    session = FakeSession([])
    assert fetch_adzuna(None, None, session) == ([], True)
    assert fetch_adzuna("id", None, session) == ([], True)
    assert session.calls == []


def test_fetch_stops_on_short_page():
    session = FakeSession([FIXTURE])
    jobs, ok = fetch_adzuna("id", "key", session)
    assert ok
    assert len(jobs) == 2
    assert len(session.calls) == 1
    url, kwargs = session.calls[0]
    assert url == "https://api.adzuna.com/v1/api/jobs/nz/search/1"
    assert kwargs["params"] == {
        "app_id": "id",
        "app_key": "key",
        "category": "it-jobs",
        "results_per_page": 50,
    }
    assert kwargs["headers"]["User-Agent"] == "nz-it-jobs-dashboard"
    assert kwargs["timeout"] == 20


def test_fetch_pages_until_max_pages():
    full = {"results": [FIXTURE["results"][0]] * 50}
    session = FakeSession([full, full, full])
    jobs, ok = fetch_adzuna("id", "key", session, max_pages=3)
    assert ok
    assert len(jobs) == 150
    assert [c[0][-1] for c in session.calls] == ["1", "2", "3"]


def test_predicted_salary_marked_as_estimate():
    for flag in ("1", 1, True):
        item = dict(FIXTURE["results"][0], salary_is_predicted=flag)
        assert parse_adzuna({"results": [item]})[0].salary == "NZD 90,000–120,000 (ước tính)"
    item = dict(FIXTURE["results"][0], salary_is_predicted="0")
    assert parse_adzuna({"results": [item]})[0].salary == "NZD 90,000–120,000"
    item = dict(FIXTURE["results"][0], salary_min=None, salary_max=None, salary_is_predicted="1")
    assert parse_adzuna({"results": [item]})[0].salary is None


def test_parse_skips_malformed_items():
    good = FIXTURE["results"][0]
    bad = [
        {k: v for k, v in good.items() if k != "id"},
        dict(good, title=""),
        {k: v for k, v in good.items() if k != "redirect_url"},
        dict(good, created=None),
        "not a dict",
    ]
    jobs = parse_adzuna({"results": bad + [good]})
    assert [j.id for j in jobs] == ["5001"]


def test_fetch_failure_keeps_collected_jobs_and_reports_not_ok():
    full = {"results": [FIXTURE["results"][0]] * 50}

    class Flaky(FakeSession):
        def get(self, url, **kwargs):
            if self.calls:
                self.calls.append((url, kwargs))
                raise RuntimeError("boom")
            return super().get(url, **kwargs)

    jobs, ok = fetch_adzuna("id", "key", Flaky([full]))
    assert len(jobs) == 50
    assert not ok


def test_fetch_bad_json_reports_not_ok():
    class BadJson(FakeResponse):
        def json(self):
            raise ValueError("bad json")

    class Session(FakeSession):
        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return BadJson(None)

    assert fetch_adzuna("id", "key", Session([])) == ([], False)


def test_parse_null_company_and_location_become_empty():
    item = dict(FIXTURE["results"][0], company={"display_name": None}, location={"display_name": None})
    job = parse_adzuna({"results": [item]})[0]
    assert (job.company, job.location) == ("", "")
