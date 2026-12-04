import json
from pathlib import Path

from crawler.seek import fetch_seek, parse_seek

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "seek_page.json").read_text())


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


class RaisingSession:
    def get(self, url, **kwargs):
        raise RuntimeError("boom")


def test_parse_maps_fields():
    first, second = parse_seek(FIXTURE)
    assert first.id == "96266615"
    assert first.source == "seek"
    assert first.title == "IT Support"
    assert first.company == "Nga Mataapuna Oranga Limited"
    assert first.location == "Tauranga South, Bay of Plenty"
    assert first.salary is None
    assert first.url == "https://nz.seek.com/job/96266615"
    assert first.posted == "2026-12-03"
    assert second.company == "Grinding Gear Games"
    assert second.posted == "2026-11-29"


def test_company_falls_back_to_advertiser():
    item = dict(FIXTURE["data"][0], companyName="")
    assert parse_seek({"data": [item]})[0].company == "Nga Mataapuna Oranga Limited"


def test_salary_label_kept_when_present():
    item = dict(FIXTURE["data"][0], salaryLabel="$100k - $120k")
    assert parse_seek({"data": [item]})[0].salary == "$100k - $120k"


def test_fetch_stops_on_empty_data_and_sleeps_between_pages():
    session = FakeSession([FIXTURE, {"data": []}])
    sleeps = []
    jobs, ok = fetch_seek(session, sleep=sleeps.append)
    assert ok
    assert len(jobs) == 2
    assert len(session.calls) == 2
    assert sleeps == [2.0]
    url, kwargs = session.calls[0]
    assert url == "https://nz.seek.com/api/jobsearch/v5/search"
    assert kwargs["params"] == {
        "siteKey": "NZ-Main",
        "classification": 6281,
        "page": 1,
        "pageSize": 50,
    }
    assert kwargs["timeout"] == 20
    assert session.calls[1][1]["params"]["page"] == 2


def test_fetch_respects_max_pages():
    session = FakeSession([FIXTURE] * 5)
    jobs, ok = fetch_seek(session, max_pages=2, sleep=lambda _: None)
    assert ok
    assert len(jobs) == 4
    assert len(session.calls) == 2


def test_failure_returns_empty():
    assert fetch_seek(RaisingSession(), sleep=lambda _: None) == ([], False)


def test_failure_keeps_collected_jobs():
    class Flaky(FakeSession):
        def get(self, url, **kwargs):
            if self.calls:
                raise RuntimeError("boom")
            return super().get(url, **kwargs)

    jobs, ok = fetch_seek(Flaky([FIXTURE]), sleep=lambda _: None)
    assert len(jobs) == 2
    assert not ok


def test_parse_skips_malformed_items():
    good = FIXTURE["data"][0]
    bad = [
        {k: v for k, v in good.items() if k != "id"},
        dict(good, title=None),
        {k: v for k, v in good.items() if k != "listingDate"},
        dict(good, locations="oops"),
        None,
    ]
    jobs = parse_seek({"data": bad + [good]})
    assert [j.id for j in jobs] == ["96266615"]


def test_parse_null_location_label_becomes_empty():
    item = dict(FIXTURE["data"][0], locations=[{"label": None}])
    assert parse_seek({"data": [item]})[0].location == ""
