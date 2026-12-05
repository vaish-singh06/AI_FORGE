"""The three AC-P2.1 cases (text, link, PDF), shared by the recorder script and the replay test.

Both build the agents' inputs the same way, so a replay finds the recorded fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from forge.agents.base import InputDoc
from forge.gateway.client import ModelTarget
from forge.gateway.providers.catalog import price_from
from forge.intake.pdf import extract_pdf_text
from forge.retrieval.extract import _html_to_text
from tests.pdfs import text_pdf

#: The local open model the fixtures were recorded with (Ollama, no key, US$0).
RECORDED_MODEL = "qwen2.5:7b"
#: Written by scripts/record_intake.py once every case recorded and replayed cleanly.
MANIFEST = "intake_cases.manifest.json"

TEXT_IDEA = (
    "A web app for college clubs to run event sign-ups. Club leads post an event with a seat "
    "limit; students sign up with their college email and get a reminder the day before. "
    "Leads see who came. Today we use Google Forms and WhatsApp and lose track of seats."
)
# Same page the mock server serves at /pages/idea.html (M2 P1 link tests).
IDEA_PAGE = (
    "<html><head><title>Hostel bill splitting</title></head><body><article>"
    "<h1>Hostel bill splitting</h1>"
    + "<p>Roommates in college hostels share the mess bill, groceries and electricity. "
    "Most groups track it on paper or in chats and argue about who still owes money.</p>"
    * 4
    + "</article></body></html>"
).encode()
PDF_LINES = [
    "Lost and found for our campus.",
    "Students who lose an ID card, bottle or charger have no single place to look.",
    "The idea: a small site where anyone can post a found item with a photo and where it is,",
    "and owners can claim it after answering one question only the owner would know.",
    "Security staff should be able to mark items as handed over.",
]


@dataclass(frozen=True)
class Case:
    name: str
    inputs: tuple[InputDoc, ...]


async def build_cases() -> list[Case]:
    page = _html_to_text(IDEA_PAGE)
    pdf = await extract_pdf_text(text_pdf(PDF_LINES))
    return [
        Case("text", (InputDoc("case-text", "text", "Idea description", TEXT_IDEA),)),
        Case("link", (InputDoc("case-link", "link", page.title, page.text),)),
        Case("pdf", (InputDoc("case-pdf", "file", "lost-and-found.pdf", pdf.text),)),
    ]


def local_target(base_url: str = "http://localhost:11434/v1") -> ModelTarget:
    return ModelTarget("ollama", RECORDED_MODEL, base_url, None, price_from(0, 0))


class TargetedGateway:
    """Agents call the gateway without a target (it comes from the run); pin one instead."""

    def __init__(self, gateway: Any, target: ModelTarget) -> None:
        self.gateway, self.target = gateway, target

    async def call(self, *args: Any, **kwargs: Any) -> Any:
        return await self.gateway.call(*args, target=self.target, **kwargs)


def default_answers(clarification: dict[str, Any]) -> dict[str, Any]:
    """The user accepts every default (the simplest Briefing input)."""
    answers = [
        {"question_id": q["id"], "source": "default", "value": q["default"]}
        for q in clarification["questions"]
    ]
    return {**clarification, "answers": answers}
