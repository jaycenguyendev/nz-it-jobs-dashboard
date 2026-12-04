import json

import pytest

import crawler.run as run
from crawler.inz import EmployerCache, InzResolver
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


def _build(jobs, cache, lookup, ledger=None, previous=None):
    return build(jobs, InzResolver(cache, lookup), {} if ledger is None else ledger,
                 previous or {}, TODAY)


def test_duplicate_across_sources_kept_once(tmp_path):
    jobs = [_job(id="1", source="adzuna"), _job(id="9", source="seek", company="ACME Limited")]
    result = _build(jobs, _cache(tmp_path), Recorder())
    assert [j.key for j in result] == ["adzuna:1"]


def test_anonymous_ads_are_check_kept_per_ad_without_lookup(tmp_path):
    lookup = Recorder()
    jobs = [_job(id="1", company="Confidential"), _job(id="2", company="NZ Limited")]
    result = _build(jobs, _cache(tmp_path), lookup)
    assert [j.status for j in result] == ["check", "check"]
    assert lookup.calls == []


def test_same_company_looked_up_once(tmp_path):
    lookup = Recorder()
    jobs = [_job(id="1", title="Dev"), _job(id="2", title="QA")]
    result = _build(jobs, _cache(tmp_path), lookup)
    assert len(lookup.calls) == 1
    assert [j.status for j in result] == ["accredited", "accredited"]
    assert result[0].employer_name == "Acme Limited"
    assert result[0].expiry == "2027-01-01"
    assert result[0].recruiter is False


def test_cached_company_not_looked_up(tmp_path):
    cache = _cache(tmp_path)
    cache.set("acme", "accredited", RECORD)
    lookup = Recorder()
    result = _build([_job()], cache, lookup)
    assert lookup.calls == []
    assert result[0].status == "accredited"
    assert result[0].expiry == "2027-01-01"


def test_failed_company_looked_up_once_per_run(tmp_path):
    lookup = Recorder(error=RuntimeError("boom"))
    jobs = [_job(id="1", title="Dev"), _job(id="2", title="QA")]
    result = _build(jobs, _cache(tmp_path), lookup)
    assert len(lookup.calls) == 1
    assert [j.status for j in result] == ["check", "check"]


def test_lookup_failure_marks_check_and_is_not_cached(tmp_path):
    cache = _cache(tmp_path)
    result = _build([_job()], cache, Recorder(error=RuntimeError("boom")))
    assert result[0].status == "check"
    assert cache.get("acme", allow_stale=True) is None


def test_no_match_is_cached_as_not_found(tmp_path):
    cache = _cache(tmp_path)
    _build([_job()], cache, Recorder(records=[]))
    assert cache.get("acme")["status"] == "not_found"


def test_recruiter_accredited_downgraded_to_check_but_cache_keeps_truth(tmp_path):
    cache = _cache(tmp_path)
    hays = {"employerName": "Hays Specialist Recruitment Limited", "tradingName": "", "expiry": "2027-01-01"}
    result = _build([_job(company="Hays Specialist Recruitment")], cache, Recorder(records=[hays]))
    assert result[0].recruiter is True
    assert result[0].status == "check"
    assert result[0].employer_name == "Hays Specialist Recruitment Limited"
    assert cache.get("hays specialist recruitment")["status"] == "accredited"


def test_recruiter_downgraded_when_status_from_cache(tmp_path):
    cache = _cache(tmp_path)
    cache.set("robert half", "accredited", {"employerName": "Robert Half", "expiry": "2027-01-01"})
    result = _build([_job(company="Robert Half")], cache, Recorder())
    assert (result[0].recruiter, result[0].status) == (True, "check")


def test_recruiter_not_found_stays_not_found(tmp_path):
    result = _build([_job(company="Salt Recruitment")], _cache(tmp_path), Recorder(records=[]))
    assert (result[0].recruiter, result[0].status) == (True, "not_found")


def test_first_seen_from_ledger_and_previous(tmp_path):
    ledger = {"acme|qa": {"first_seen": "2026-11-01", "last_seen": "2026-12-03"}}
    jobs = [_job(id="1"), _job(id="2", title="QA"), _job(id="3", title="Ops")]
    result = _build(jobs, _cache(tmp_path), Recorder(), ledger, {"adzuna:1": "2026-11-20"})
    assert [j.first_seen for j in result] == ["2026-11-20", "2026-11-01", TODAY]
    assert ledger["acme|ops"] == {"first_seen": TODAY, "last_seen": TODAY}
    assert ledger["acme|qa"]["last_seen"] == TODAY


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
    write_output(jobs, str(path), "2026-12-04T00:00:00+00:00", ["cảnh báo"])
    data = json.loads(path.read_text())
    assert data["updated"] == "2026-12-04T00:00:00+00:00"
    assert data["warnings"] == ["cảnh báo"]
    assert [j["id"] for j in data["jobs"]] == ["d", "b", "c", "a"]


def test_load_previous(tmp_path):
    path = tmp_path / "jobs.json"
    assert load_previous(str(path)) == {}
    path.write_text("not json")
    assert load_previous(str(path)) == {}
    path.write_text(json.dumps({"jobs": [{"source": "seek", "id": "5", "first_seen": "2026-11-01"}]}))
    assert load_previous(str(path)) == {"seek:5": "2026-11-01"}


def test_load_cache_recovers_from_corrupt_file(tmp_path):
    path = tmp_path / "employers.json"
    path.write_text("{oops")
    cache = run._load_cache(str(path))
    cache.set("acme", "accredited", RECORD)
    cache.save()
    assert json.loads(path.read_text())["acme"]["status"] == "accredited"


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = {name: tmp_path / "data" / f"{name}.json" for name in ("jobs", "employers", "seen")}
    monkeypatch.setattr(run, "JOBS_PATH", str(paths["jobs"]))
    monkeypatch.setattr(run, "CACHE_PATH", str(paths["employers"]))
    monkeypatch.setattr(run, "SEEN_PATH", str(paths["seen"]))
    monkeypatch.setattr(run, "INZ_DELAY", 0)
    monkeypatch.setattr(run, "lookup_employer", lambda company, session: [RECORD])
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    monkeypatch.setenv("ENABLE_SEEK", "1")
    return monkeypatch, paths


def _sources(monkeypatch, adzuna=([], True), seek=([], True)):
    monkeypatch.setattr(run, "fetch_adzuna", lambda *a, **k: adzuna)
    monkeypatch.setattr(run, "fetch_seek", lambda *a, **k: seek)


def test_main_zero_jobs_exits_without_touching_data(env):
    monkeypatch, paths = env
    _sources(monkeypatch, adzuna=([], False), seek=([], True))
    paths["jobs"].parent.mkdir(parents=True)
    for p in paths.values():
        p.write_text("{sentinel")
    with pytest.raises(SystemExit) as exc:
        run.main()
    assert exc.value.code == 1
    assert all(p.read_text() == "{sentinel" for p in paths.values())


def test_main_writes_jobs_seen_and_cache(env):
    monkeypatch, paths = env
    _sources(monkeypatch, adzuna=([_job(id="1")], True), seek=([_job(id="7", source="seek", title="QA")], True))
    run.main()
    data = json.loads(paths["jobs"].read_text())
    assert [j["id"] for j in data["jobs"]] == ["1", "7"]
    assert data["warnings"] == []
    assert set(json.loads(paths["seen"].read_text())) == {"acme|dev", "acme|qa"}
    assert json.loads(paths["employers"].read_text())["acme"]["status"] == "accredited"


def test_main_warns_on_source_problems(env):
    monkeypatch, paths = env
    monkeypatch.delenv("ADZUNA_APP_KEY")
    _sources(monkeypatch, seek=([_job(id="7", source="seek")], False))
    run.main()
    warnings = json.loads(paths["jobs"].read_text())["warnings"]
    assert any("Adzuna" in w and "key" in w for w in warnings)
    assert any("Seek" in w for w in warnings)


def test_main_warns_when_source_returns_nothing(env):
    monkeypatch, paths = env
    _sources(monkeypatch, adzuna=([_job()], True), seek=([], True))
    run.main()
    warnings = json.loads(paths["jobs"].read_text())["warnings"]
    assert len(warnings) == 1 and "Seek" in warnings[0]


def test_main_warns_when_inz_mostly_fails(env):
    monkeypatch, paths = env

    def boom(company, session):
        raise RuntimeError("down")

    monkeypatch.setattr(run, "lookup_employer", boom)
    jobs = [_job(id=str(i), company=f"Company {i}") for i in range(6)]
    _sources(monkeypatch, adzuna=(jobs, True), seek=([_job(id="9", source="seek", title="QA")], True))
    run.main()
    data = json.loads(paths["jobs"].read_text())
    assert any("INZ" in w for w in data["warnings"])
    assert {j["status"] for j in data["jobs"]} == {"check"}


def test_main_prunes_old_seen_entries(env):
    monkeypatch, paths = env
    paths["seen"].parent.mkdir(parents=True)
    paths["seen"].write_text(json.dumps({"gone|x": {"first_seen": "2026-01-01", "last_seen": "2026-01-02"}}))
    _sources(monkeypatch, adzuna=([_job()], True), seek=([_job(id="7", source="seek", title="QA")], True))
    run.main()
    assert "gone|x" not in json.loads(paths["seen"].read_text())
