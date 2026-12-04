from dataclasses import asdict, dataclass

MALFORMED_ERRORS = (KeyError, TypeError, ValueError, AttributeError, IndexError)


def require(value):
    if value is None or value == "":
        raise ValueError("missing required field")
    return value


@dataclass
class Job:
    id: str
    source: str
    title: str
    company: str
    location: str
    salary: str | None
    url: str
    posted: str
    status: str = "not_found"
    employer_name: str | None = None
    expiry: str | None = None
    first_seen: str | None = None
    recruiter: bool = False

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    def to_dict(self) -> dict:
        return asdict(self)
