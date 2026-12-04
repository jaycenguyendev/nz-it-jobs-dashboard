import json

from crawler.models import Job
from crawler.seen import load_seen, prune_seen, record_seen, save_seen

TODAY = "2026-12-04"


def _job(id="1", company="Acme Ltd", title="Dev"):
    return Job(id=id, source="adzuna", title=title, company=company, location="Auckland",
               salary=None, url="http://x", posted="2026-12-01")


def test_new_job_first_seen_today_and_recorded():
    ledger = {}
    job = _job()
    record_seen([job], ledger, {}, TODAY)
    assert job.first_seen == TODAY
    assert ledger == {"acme|dev": {"first_seen": TODAY, "last_seen": TODAY}}


def test_ledger_first_seen_wins_over_previous_jobs_json():
    ledger = {"acme|dev": {"first_seen": "2026-11-01", "last_seen": "2026-11-20"}}
    job = _job()
    record_seen([job], ledger, {"adzuna:1": "2026-11-15"}, TODAY)
    assert job.first_seen == "2026-11-01"
    assert ledger["acme|dev"] == {"first_seen": "2026-11-01", "last_seen": TODAY}


def test_reposted_ad_with_new_id_keeps_first_seen_by_dedupe_key():
    ledger = {"acme|dev": {"first_seen": "2026-11-01", "last_seen": "2026-12-03"}}
    job = _job(id="99")
    record_seen([job], ledger, {}, TODAY)
    assert job.first_seen == "2026-11-01"


def test_migration_falls_back_to_previous_by_job_key():
    ledger = {}
    job = _job(company="Ngā Tahi Ltd")
    record_seen([job], ledger, {"adzuna:1": "2026-11-15"}, TODAY)
    assert job.first_seen == "2026-11-15"
    assert ledger["nga tahi|dev"]["first_seen"] == "2026-11-15"


def test_anonymous_jobs_tracked_per_ad():
    ledger = {}
    a, b = _job(id="1", company="Confidential"), _job(id="2", company="Confidential")
    record_seen([a, b], ledger, {}, TODAY)
    assert set(ledger) == {"adzuna:1", "adzuna:2"}


def test_prune_drops_entries_unseen_for_more_than_30_days():
    ledger = {
        "old": {"first_seen": "2026-10-01", "last_seen": "2026-11-03"},
        "edge": {"first_seen": "2026-10-01", "last_seen": "2026-11-04"},
        "fresh": {"first_seen": "2026-12-01", "last_seen": TODAY},
        "bad": {"first_seen": "x"},
    }
    assert set(prune_seen(ledger, TODAY)) == {"edge", "fresh"}


def test_load_and_save_roundtrip(tmp_path):
    path = tmp_path / "data" / "seen.json"
    assert load_seen(str(path)) == {}
    ledger = {"acme|dev": {"first_seen": "2026-11-01", "last_seen": TODAY}}
    save_seen(ledger, str(path))
    assert load_seen(str(path)) == ledger


def test_load_corrupt_or_wrong_shape_is_empty(tmp_path):
    path = tmp_path / "seen.json"
    path.write_text("{oops")
    assert load_seen(str(path)) == {}
    path.write_text(json.dumps(["not", "a", "dict"]))
    assert load_seen(str(path)) == {}
