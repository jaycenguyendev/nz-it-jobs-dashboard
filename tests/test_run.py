import json

from crawler.inz import EmployerCache
from crawler.models import Job
from crawler.run import build, load_previous, write_output

TODAY = "2026-12-04"
RECORD = {"employerName": "Acme Limited", "tradingName": "", "expiry": "2027-01-01"}


def _job(id="1", source="adzuna", title="Dev", company="Acme Ltd", posted="2026-12-01"):
    return Job(id=id, source=source, title=title, company=company, location="Auckland",
               salary=None, url="http://x", posted=posted)


class Recorder:
    def __init__(self, records=None, error=None):
        self.calls = []
        self.records = [RECORD] if records is None else records
        self.error = error

    def __call__(self, company):
        self.calls.append(company)
        if self.error:
            raise self.error
        return self.records


def _cache(tmp_path):
    return EmployerCache(str(tmp_path / "employers.json"))


def test_duplicate_across_sources_kept_once(tmp_path):
    jobs = [_job(id="1", source="adzuna"), _job(id="9", source="seek", company="ACME Limited")]
    result = build(jobs, _cache(tmp_path), Recorder(), {}, TODAY)
    assert [j.key for j in result] == ["adzuna:1"]


def test_anonymous_company_not_found_without_lookup(tmp_path):
    lookup = Recorder()
    result = build([_job(company="Confidential")], _cache(tmp_path), lookup, {}, TODAY)
    assert result[0].status == "not_found"
    assert lookup.calls == []


def test_same_company_looked_up_once(tmp_path):
    lookup = Recorder()
    jobs = [_job(id="1", title="Dev"), _job(id="2", title="QA")]
    result = build(jobs, _cache(tmp_path), lookup, {}, TODAY)
    assert len(lookup.calls) == 1
    assert [j.status for j in result] == ["accredited", "accredited"]
    assert result[0].employer_name == "Acme Limited"
    assert result[0].expiry == "2027-01-01"


def test_cached_company_not_looked_up(tmp_path):
    cache = _cache(tmp_path)
    cache.set("acme", "accredited", RECORD)
    lookup = Recorder()
    result = build([_job()], cache, lookup, {}, TODAY)
    assert lookup.calls == []
    assert result[0].status == "accredited"
    assert result[0].expiry == "2027-01-01"


def test_first_seen_preserved_from_previous(tmp_path):
    jobs = [_job(id="1"), _job(id="2", title="QA")]
    result = build(jobs, _cache(tmp_path), Recorder(), {"adzuna:1": "2026-11-20"}, TODAY)
    assert result[0].first_seen == "2026-11-20"
    assert result[1].first_seen == TODAY


def test_lookup_failure_marks_not_found_and_is_not_cached(tmp_path):
    cache = _cache(tmp_path)
    result = build([_job()], cache, Recorder(error=RuntimeError("boom")), {}, TODAY)
    assert result[0].status == "not_found"
    assert cache.get("acme") is None


def test_no_match_is_cached_as_not_found(tmp_path):
    cache = _cache(tmp_path)
    lookup = Recorder(records=[])
    build([_job()], cache, lookup, {}, TODAY)
    assert cache.get("acme")["status"] == "not_found"


def test_write_output_sorts_by_status_then_posted_desc(tmp_path):
    jobs = [
        _job(id="a", posted="2026-12-03"),
        _job(id="b", posted="2026-12-01"),
        _job(id="c", posted="2026-12-02"),
        _job(id="d", posted="2026-12-04"),
    ]
    jobs[0].status = "not_found"
    jobs[1].status = "accredited"
    jobs[2].status = "check"
    jobs[3].status = "accredited"
    path = tmp_path / "data" / "jobs.json"
    write_output(jobs, str(path), "2026-12-04T00:00:00+00:00")
    data = json.loads(path.read_text())
    assert data["updated"] == "2026-12-04T00:00:00+00:00"
    assert [j["id"] for j in data["jobs"]] == ["d", "b", "c", "a"]


def test_load_previous(tmp_path):
    path = tmp_path / "jobs.json"
    assert load_previous(str(path)) == {}
    path.write_text("not json")
    assert load_previous(str(path)) == {}
    path.write_text(json.dumps({"jobs": [{"source": "seek", "id": "5", "first_seen": "2026-11-01"}]}))
    assert load_previous(str(path)) == {"seek:5": "2026-11-01"}


def test_load_cache_recovers_from_corrupt_file(tmp_path):
    from crawler.run import _load_cache

    path = tmp_path / "employers.json"
    path.write_text("{oops")
    cache = _load_cache(str(path))
    cache.set("acme", "accredited", RECORD)
    cache.save()
    assert json.loads(path.read_text())["acme"]["status"] == "accredited"
