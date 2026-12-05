"""robots.txt (RFC 9309) for the research fetcher (M3 P2, AC-M3.6).

Rules come from ``/robots.txt`` of the page's origin, fetched once per run through the same safe
fetcher. RFC 9309 §2.3.1: a 4xx answer means no rules (allowed); a 5xx answer or an unreachable
server means **everything is disallowed** until it can be read. Rules are matched for FORGE's
product token, falling back to ``*``.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from forge.retrieval.fetch import REFUSALS, FetchError

ROBOTS_AGENT = "FORGE-research"
MAX_ROBOTS_BYTES = 500 * 1024  # RFC 9309 §2.5: parse at least 500 KiB


@dataclass(frozen=True)
class RobotsRules:
    parser: RobotFileParser | None  # None: no rules (4xx)
    disallow_all: bool = False
    note: str = ""

    def allows(self, url: str) -> bool:
        if self.disallow_all:
            return False
        return True if self.parser is None else self.parser.can_fetch(ROBOTS_AGENT, url)


def robots_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))


def origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.lower()}"


def parse(text: str) -> RobotsRules:
    parser = RobotFileParser()
    parser.parse(text[:MAX_ROBOTS_BYTES].splitlines())
    return RobotsRules(parser)


def from_error(exc: FetchError) -> RobotsRules:
    """What a failed robots.txt fetch means for the pages of that site."""
    if exc.reason == "http_error" and exc.status is not None and 400 <= exc.status < 500:
        return RobotsRules(None, note=f"robots.txt {exc.status}: no rules")
    if exc.reason in {"media_type", "too_large"}:
        # Served something other than a text file (often an HTML page): no usable rules.
        return RobotsRules(None, note=f"robots.txt unreadable ({exc.reason}): no rules")
    if exc.reason in REFUSALS:
        return RobotsRules(None, disallow_all=True, note=f"robots.txt refused ({exc.reason})")
    return RobotsRules(None, disallow_all=True, note=f"robots.txt unreachable ({exc.reason})")
