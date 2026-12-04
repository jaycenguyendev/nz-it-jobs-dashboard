import re
import unicodedata

from crawler.models import Job

_ANONYMOUS = {"", "confidential", "private advertiser", "anonymous"}
_DROP_TOKENS = {"limited", "ltd", "nz"}

RECRUITERS = (
    "robert half",
    "robert walters",
    "hays",
    "randstad",
    "absolute it",
    "potentia",
    "talent",
    "talent international",
    "placeme it recruitment",
    "beyond recruitment",
    "sourced it",
    "frog recruitment",
    "adecco",
    "michael page",
    "people2people",
    "recruitment edge",
    "salt",
    "the talent hive",
    "madison",
    "enterprise recruitment",
    "talegent",
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_company(name: str) -> str:
    text = re.sub(r"[^\w\s]", " ", _fold(name).lower())
    text = re.sub(r"\bnew\s+zealand\b", " ", text)
    return " ".join(t for t in text.split() if t not in _DROP_TOKENS)


def is_anonymous(name: str) -> bool:
    return name.strip().lower() in _ANONYMOUS


def is_recruiter(norm: str) -> bool:
    return any(norm == r or norm.startswith(r + " ") for r in RECRUITERS)


def dedupe_key(job: Job) -> str:
    norm = normalize_company(job.company)
    if not norm or is_anonymous(job.company):
        return job.key
    return f"{norm}|{job.title.strip().lower()}"
