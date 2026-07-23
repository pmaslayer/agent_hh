from __future__ import annotations

import asyncio
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.hh.page import get_body_text, get_page_content


async def save_hh_response_debug_artifact(
    page: Any,
    url: str,
    reason: str,
    root_dir: Path,
) -> Path | None:
    try:
        page_text = await get_body_text(page)
        page_html = await get_page_content(page)
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, root_dir, url)
        report = "\n".join(
            [
                "HH response debug report",
                f"URL: {url}",
                f"current_url: {getattr(page, 'url', '')}",
                f"reason: {reason}",
                "",
                "page_text:",
                page_text[:4_000],
                "",
            ]
        )
        report_path = debug_dir / "response-report.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        if page_html:
            await asyncio.to_thread(
                (debug_dir / "response-source.html").write_text,
                page_html,
                encoding="utf-8",
            )
        return report_path
    except Exception:  # noqa: BLE001
        return None


async def save_hh_match_debug_artifact(
    *,
    url: str,
    resume_text: str,
    vacancy_text: str,
    reason: str,
    root_dir: Path,
) -> Path | None:
    try:
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, root_dir, url)
        report = "\n".join(
            [
                "HH match debug report",
                f"URL: {url}",
                f"reason: {reason}",
                "",
                "resume_text:",
                resume_text,
                "",
                "vacancy_text:",
                vacancy_text,
                "",
            ]
        )
        report_path = debug_dir / "hh-match-input.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        return report_path
    except Exception:  # noqa: BLE001
        return None


async def save_hh_cover_letter_debug_artifact(
    *,
    url: str,
    resume_text: str,
    vacancy_text: str,
    cover_letter_text: str,
    root_dir: Path,
    reason: str | None = None,
) -> Path | None:
    try:
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, root_dir, url)
        report = "\n".join(
            [
                "HH cover letter debug report",
                f"URL: {url}",
                f"reason: {reason or 'сопроводительное письмо HH сгенерировано'}",
                "",
                "resume_text:",
                resume_text,
                "",
                "vacancy_text:",
                vacancy_text,
                "",
                "cover_letter_text:",
                cover_letter_text,
                "",
            ]
        )
        report_path = debug_dir / "hh-cover-letter-input.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        return report_path
    except Exception:  # noqa: BLE001
        return None


async def save_hh_question_answer_debug_artifact(
    *,
    url: str,
    resume_text: str,
    vacancy_text: str,
    questions: list[str],
    answers: list[str],
    reason: str,
    root_dir: Path,
    details: list[str] | None = None,
) -> Path | None:
    try:
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, root_dir, url)
        question_lines = [f"{index}. {question}" for index, question in enumerate(questions, 1)]
        answer_lines = [f"{index}. {answer}" for index, answer in enumerate(answers, 1)]
        report = "\n".join(
            [
                "HH questions debug report",
                f"URL: {url}",
                f"reason: {reason}",
                "",
                "resume_text:",
                resume_text,
                "",
                "vacancy_text:",
                vacancy_text,
                "",
                "questions:",
                "\n".join(question_lines),
                "",
                "answers:",
                "\n".join(answer_lines),
                "",
                "details:",
                "\n".join(details or []),
                "",
            ]
        )
        report_path = debug_dir / "hh-questions-input.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        return report_path
    except Exception:  # noqa: BLE001
        return None


def _create_response_debug_dir(root_dir: Path, url: str) -> Path:
    root = root_dir / "responses"
    root.mkdir(parents=True, exist_ok=True)
    vacancy_id = _debug_vacancy_id(url)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for index in range(100):
        suffix = "" if index == 0 else f"-{index + 1}"
        debug_dir = root / f"{timestamp}-{vacancy_id}{suffix}"
        try:
            debug_dir.mkdir()
        except FileExistsError:
            continue
        return debug_dir
    raise FileExistsError(f"Cannot create unique HH response debug directory: {root}")


def _debug_vacancy_id(url: str) -> str:
    match = re.search(r"/vacancy/(\d+)", url)
    if match is not None:
        return f"vacancy-{match.group(1)}"
    return "vacancy"
