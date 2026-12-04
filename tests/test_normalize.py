from crawler.models import Job
from crawler.normalize import dedupe_key, is_anonymous, is_recruiter, normalize_company


def make_job(source="adzuna", company="Xero Limited", title="Software Engineer"):
    return Job(
        id="1",
        source=source,
        title=title,
        company=company,
        location="Auckland",
        salary=None,
        url="https://example.com/1",
        posted="2026-12-01",
    )


def test_normalize_strips_limited():
    assert normalize_company("XERO LIMITED") == "xero"


def test_normalize_strips_nz_ltd_in_parens():
    assert normalize_company("Datacom Systems (NZ) Ltd") == "datacom systems"


def test_normalize_strips_new_zealand_phrase():
    assert normalize_company("Spark New Zealand Trading Limited") == "spark trading"


def test_normalize_strips_punctuation_and_collapses_spaces():
    assert normalize_company("  Foo,   Bar & Co.  Ltd ") == "foo bar co"


def test_is_anonymous():
    assert is_anonymous("Private Advertiser")
    assert is_anonymous("Confidential")
    assert is_anonymous("anonymous")
    assert is_anonymous("")
    assert is_anonymous("   ")
    assert not is_anonymous("Xero")


def test_dedupe_key_shared_across_sources():
    a = make_job(source="adzuna", company="Xero Limited", title=" Software Engineer ")
    b = make_job(source="seek", company="XERO", title="software engineer")
    assert dedupe_key(a) == dedupe_key(b) == "xero|software engineer"


def test_job_key_and_defaults():
    job = make_job()
    assert job.key == "adzuna:1"
    assert job.status == "not_found"
    assert job.employer_name is None
    assert job.to_dict()["title"] == "Software Engineer"


def test_normalize_folds_macrons_and_diacritics():
    assert normalize_company("Ngā Mātāpuna Oranga") == "nga matapuna oranga"
    assert normalize_company("Café Société Ltd") == "cafe societe"


def test_dedupe_key_for_anonymous_or_empty_company_is_job_key():
    assert dedupe_key(make_job(company="Confidential")) == "adzuna:1"
    assert dedupe_key(make_job(company="NZ Limited")) == "adzuna:1"
    assert dedupe_key(make_job(company="")) == "adzuna:1"


def test_is_recruiter_matches_whole_name_or_word_prefix():
    assert is_recruiter("robert half")
    assert is_recruiter("salt recruitment")
    assert is_recruiter("talent international")
    assert not is_recruiter("saltwater")
    assert not is_recruiter("talented devs")
    assert not is_recruiter("xero")
    assert not is_recruiter("")
