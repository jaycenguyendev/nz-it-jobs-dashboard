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
    assert fetch_adzuna(None, None, session) == []
    assert fetch_adzuna("id", None, session) == []
    assert session.calls == []


def test_fetch_stops_on_short_page():
    session = FakeSession([FIXTURE])
    jobs = fetch_adzuna("id", "key", session)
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
    jobs = fetch_adzuna("id", "key", session, max_pages=3)
    assert len(jobs) == 150
    assert [c[0][-1] for c in session.calls] == ["1", "2", "3"]
