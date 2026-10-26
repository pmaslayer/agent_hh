from __future__ import annotations

from src.agents.hh.response.cover_letter import HhCoverLetter


class FakeCoverLetterGenerator:
    def __init__(self, text: str | Exception | HhCoverLetter = "Cover letter text.") -> None:
        self.text = text
        self.calls: list[tuple[str, str]] = []

    async def generate(
        self, *, resume_text: str, vacancy_text: str, form_questions: list[str] | None = None
    ) -> HhCoverLetter:
        self.calls.append((resume_text, vacancy_text))
        if isinstance(self.text, Exception):
            raise self.text
        if isinstance(self.text, HhCoverLetter):
            return self.text
        return HhCoverLetter(text=self.text)
