# NZ IT Jobs × Accredited Employer Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Daily job that collects NZ IT job ads (Adzuna + Seek), checks each advertiser against the INZ accredited employer list, and publishes a static dashboard.

**Architecture:** Python package `crawler/` run by GitHub Actions cron; writes `data/jobs.json` + `data/employers.json` (INZ cache) and commits them. `index.html` on GitHub Pages fetches `data/jobs.json` and renders filters/table client-side.

**Tech Stack:** Python 3.12, `requests`, `pytest`; vanilla HTML/CSS/JS; GitHub Actions; GitHub Pages.

**Spec:** `docs/design.md`

## Global Constraints

- Repo: `jaycenguyendev/nz-it-jobs-dashboard` (public, needed for free Pages).
- Cron: `0 0 * * *` (07:00 Vietnam time).
- INZ endpoint: `POST https://www.immigration.govt.nz/list-api/getAPIResults/` multipart form `query`, `collection=2`, `page=1`; response `{"results": "<JSON string>"}` or no `results` when empty; each item `field_schema.raw[]` with `APIColumn` ∈ `employerName`, `tradingName`, `nzbn`, `expiryDateOfAccreditation`.
- INZ: 1 request per unique normalized company, 1 s delay; cache re-check after 7 days.
- Adzuna: `GET https://api.adzuna.com/v1/api/jobs/nz/search/{page}` with `app_id`, `app_key`, `category=it-jobs`, `results_per_page=50`; max 10 pages. Secrets `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`.
- Seek: `GET https://www.seek.co.nz/api/jobsearch/v5/search` with `siteKey=NZ-Main`, `classification=6281` (ICT), `page`, `pageSize=50`; max 5 pages, 2 s delay; enabled only when env `ENABLE_SEEK=1`. A Seek failure must not fail the run.
- Status values: `accredited` (exact), `check` (partial), `not_found`.
- Normalization: lowercase, strip punctuation, drop tokens `limited`, `ltd`, `nz`, `new zealand`, `(nz)`, collapse spaces.
- No secrets in repo; User-Agent generic (`nz-it-jobs-dashboard`).

## Review Focus

1. Adzuna keys missing → skip Adzuna with a log line, continue with Seek; never crash.
2. INZ returns no `results` key (empty) → `not_found`, cached.
3. Company name empty/"Confidential"/"Private Advertiser" → status `not_found`, no INZ call.
4. Same job from both sources → kept once (dedupe key normalized company + lowercase title).
5. Dashboard with `jobs.json` missing or empty → shows "Chưa có dữ liệu", no JS error.

---

## File Structure

```
crawler/__init__.py
crawler/normalize.py      # normalize_company(), dedupe_key()
crawler/inz.py            # lookup_employer(), match_status(), EmployerCache
crawler/adzuna.py         # fetch_adzuna() -> list[Job]
crawler/seek.py           # fetch_seek() -> list[Job]
crawler/models.py         # Job dataclass
crawler/run.py            # main(): orchestrate, write data/*.json
tests/test_normalize.py
tests/test_inz.py
tests/test_adzuna.py
tests/test_seek.py
tests/test_run.py
index.html                # dashboard
data/.gitkeep
requirements.txt          # requests, pytest
.github/workflows/daily.yml
README.md                 # setup: secrets, Pages
```

### Task 1: Models + normalization

**Files:** Create `crawler/models.py`, `crawler/normalize.py`, `tests/test_normalize.py`, `requirements.txt`

**Interfaces — Produces:**
- `@dataclass Job: id:str, source:str ('adzuna'|'seek'), title:str, company:str, location:str, salary:str|None, url:str, posted:str (ISO date)`; plus mutable fields `status:str='not_found'`, `employer_name:str|None=None`, `expiry:str|None=None`, `first_seen:str|None=None`; `to_dict()`.
- `normalize_company(name:str) -> str`
- `dedupe_key(job:Job) -> str`
- `is_anonymous(name:str) -> bool` — true for empty, "confidential", "private advertiser", "anonymous".

- [ ] Test: `normalize_company("XERO LIMITED") == "xero"`, `normalize_company("Datacom Systems (NZ) Ltd") == "datacom systems"`, `normalize_company("Spark New Zealand Trading Limited") == "spark trading"`, `is_anonymous("Private Advertiser")`, two jobs with same company/title different source share `dedupe_key`.
- [ ] Run `pytest tests/test_normalize.py -v` → FAIL; implement; → PASS. Commit.

### Task 2: INZ lookup + cache

**Files:** Create `crawler/inz.py`, `tests/test_inz.py`

**Interfaces — Consumes:** `normalize_company`. **Produces:**
- `parse_inz_response(payload:dict) -> list[dict]` (keys `employerName`, `tradingName`, `expiry`)
- `match_status(company:str, records:list[dict]) -> tuple[str, dict|None]` — `accredited` if normalized company equals normalized employerName or tradingName; `check` if one contains the other (min 4 chars); else `not_found`.
- `class EmployerCache(path:str)`: `get(norm:str) -> dict|None` (None if missing or `checked` older than 7 days), `set(norm, status, record)`, `save()`. Stored shape `{norm: {"status","employer_name","expiry","checked"}}`.
- `lookup_employer(company:str, session) -> list[dict]` (POST per Global Constraints, `timeout=20`).

- [ ] Tests with fixture payload (one with `results` string containing XERO LIMITED, one `{}`): parse returns 1 / 0 records; `match_status("Xero", recs)[0]=="accredited"`; `match_status("Xero Payroll Team", recs)[0]=="check"`; `match_status("Acme", recs)[0]=="not_found"`; cache entry 8 days old → `get` returns None; 1 day old → returns entry.
- [ ] FAIL → implement → PASS. Commit.

### Task 3: Adzuna + Seek fetchers

**Files:** Create `crawler/adzuna.py`, `crawler/seek.py`, `tests/test_adzuna.py`, `tests/test_seek.py`

**Interfaces — Produces:** `fetch_adzuna(app_id:str|None, app_key:str|None, session, max_pages=10) -> list[Job]`; `fetch_seek(session, max_pages=5, delay=2.0) -> list[Job]`; `parse_adzuna(payload) -> list[Job]`; `parse_seek(payload) -> list[Job]`.

- Adzuna mapping: `id`, `title`, `company.display_name`, `location.display_name`, salary from `salary_min/salary_max` ("NZD 90,000–120,000" or None), `redirect_url`, `created[:10]`. Stop when a page returns < 50 results.
- Seek mapping: `id`, `title`, `companyName` or `advertiser.description`, first `locations[].label`, `salaryLabel` or None, url `https://www.seek.co.nz/job/{id}`, `listingDate[:10]`. Stop on empty `data`. Any exception → log and return what was collected.

- [ ] Tests: fixture payloads (2 items each) map to expected Job fields; `fetch_adzuna(None, None, s)` returns `[]` without calling `s`; `fetch_seek` with a session whose `get` raises returns `[]`.
- [ ] FAIL → implement → PASS. Commit.

### Task 4: Orchestrator

**Files:** Create `crawler/run.py`, `tests/test_run.py`

**Interfaces — Consumes:** all above. **Produces:** `build(jobs:list[Job], cache:EmployerCache, lookup:Callable[[str], list[dict]], previous:dict[str,str], today:str) -> list[Job]` (dedupe, set status/employer/expiry, `first_seen` from `previous` map id→date else today); `main()` reads env, fetches, calls `build`, writes `data/jobs.json` as `{"updated": ISO datetime, "jobs": [...]}` sorted accredited first then `posted` desc, saves cache.

- [ ] Tests: duplicate across sources kept once; anonymous company → `not_found` and `lookup` not called; same company twice → `lookup` called once; cached company → not called; `first_seen` preserved from `previous`.
- [ ] FAIL → implement → PASS. Commit.

### Task 5: Dashboard

**Files:** Create `index.html`

- Fetch `data/jobs.json`; cards: total jobs, jobs at accredited companies, new today (`first_seen == updated date`); filters: status (default "Chỉ accredited ✅"), source, city (from location), text search; table/cards: title (link), company, location, salary, source, status badge ✅/⚠️/❌ + expiry, first_seen with "Mới" badge. Note under header: tin do recruiter đăng thường ra ❌. Vietnamese UI. Light/dark, mobile-friendly. Missing/empty data → "Chưa có dữ liệu".
- [ ] Verify locally: `python3 -m http.server` with a sample `data/jobs.json`, check filters in browser. Commit.

### Task 6: Workflow + README + publish

**Files:** Create `.github/workflows/daily.yml`, `README.md`, `.gitignore`

- Workflow: triggers `schedule` + `workflow_dispatch`; `permissions: contents: write`; setup-python 3.12, `pip install -r requirements.txt`, `pytest -q`, `python -m crawler.run` with env `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` from secrets and `ENABLE_SEEK: "1"`; commit `data/` if changed as `github-actions[bot]`.
- README: how to add Adzuna secrets, enable Pages (branch `main`, root).
- [ ] Run full suite `pytest -q` → all pass; run `python -m crawler.run` locally once (Seek only if no keys) to produce real data.
- [ ] With user's go-ahead: create repo under `jaycenguyendev`, push, enable Pages, trigger workflow.
