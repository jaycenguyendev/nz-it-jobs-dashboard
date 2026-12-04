import re

from crawler.models import Job

_ANONYMOUS = {"", "confidential", "private advertiser", "anonymous"}
_DROP_TOKENS = {"limited", "ltd", "nz"}


def normalize_company(name: str) -> str:
    text = re.sub(r"[^\w\s]", " ", name.lower())
    text = re.sub(r"\bnew\s+zealand\b", " ", text)
    return " ".join(t for t in text.split() if t not in _DROP_TOKENS)


def dedupe_key(job: Job) -> str:
    return f"{normalize_company(job.company)}|{job.title.strip().lower()}"


def is_anonymous(name: str) -> bool:
    return name.strip().lower() in _ANONYMOUS
