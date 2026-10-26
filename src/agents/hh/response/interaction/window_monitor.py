# ruff: noqa: E501
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.hh.response.interaction.debug import _create_response_debug_dir
from src.agents.hh.response.interaction.page import _MANUAL_FORM_MARKERS, contains_any

_MONITOR_SCRIPT = r"""
(() => {
  if (window.__hhResponseWindowMonitor) return;
  const state = { events: [], known: [], sequence: 0 };
  window.__hhResponseWindowMonitor = state;
  const visible = el => {
    if (!(el instanceof Element)) return false;
    const style = getComputedStyle(el), rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      Number(style.opacity || 1) > 0 && rect.width > 0 && rect.height > 0;
  };
  const scan = () => {
    const candidates = document.querySelectorAll('[role="dialog"], [aria-modal="true"], dialog, [data-qa*="modal"], [class*="modal"], [class*="popup"]');
    for (const el of candidates) {
      if (!visible(el) || el.dataset.hhResponseWindowSeen === '1') continue;
      el.dataset.hhResponseWindowSeen = '1';
      const html = el.outerHTML.slice(0, 30000);
      const text = (el.innerText || el.textContent || '').trim().slice(0, 10000);
      const known = !!el.querySelector('button[data-qa="relocation-warning-confirm"]') ||
        (!!el.querySelector('form, input, textarea, select') && /resume|резюме|тест|отклик/i.test(text));
      state.events.push({id: ++state.sequence, text, html, known, selector: el.tagName.toLowerCase() + (el.getAttribute('role') ? '[role="' + el.getAttribute('role') + '"]' : '')});
    }
  };
  new MutationObserver(scan).observe(document, {subtree: true, childList: true, attributes: true, attributeFilter: ['class','style','hidden','aria-hidden','open']});
  document.addEventListener('DOMContentLoaded', scan);
  scan();
})();
"""


class UnknownResponseWindow(RuntimeError):
    def __init__(self, message: str, debug_path: Path) -> None:
        super().__init__(message)
        self.debug_path = debug_path


class HhResponseWindowMonitor:
    def __init__(self, page: Any, root_dir: Path) -> None:
        self.page = page
        self.root_dir = root_dir
        self.stage = "инициализация"
        self._dialog_text: str | None = None
        self._dialog_handler = self._handle_dialog

    async def start(self) -> None:
        add_init_script = getattr(self.page, "add_init_script", None)
        if add_init_script is not None:
            await add_init_script(_MONITOR_SCRIPT)
        on = getattr(self.page, "on", None)
        if on is not None:
            on("dialog", self._dialog_handler)

    def set_stage(self, stage: str) -> None:
        self.stage = stage

    async def check(self, url: str) -> None:
        events: list[dict[str, Any]] = []
        evaluate = getattr(self.page, "evaluate", None)
        if evaluate is not None:
            try:
                found = await evaluate(
                    "() => { const m=window.__hhResponseWindowMonitor; if(!m) return []; const e=m.events; m.events=[]; return e; }"
                )
                if isinstance(found, list):
                    events = found
            except Exception:  # noqa: BLE001
                pass
        if self._dialog_text is not None:
            events.append(
                {
                    "id": "dialog",
                    "text": self._dialog_text,
                    "html": "",
                    "known": False,
                    "selector": "JavaScript dialog",
                }
            )
            self._dialog_text = None
        for event in events:
            if event.get("known") or _is_known_window(
                str(event.get("text", "")), str(event.get("html", ""))
            ):
                continue
            path = await self._save_event(url, event)
            raise UnknownResponseWindow(
                "Обнаружено неизвестное окно HH. Отклики остановлены без нажатия элементов окна.",
                path,
            )

    async def _handle_dialog(self, dialog: Any) -> None:
        self._dialog_text = str(getattr(dialog, "message", ""))
        # JavaScript-диалог блокирует страницу до закрытия; закрываем его, не подтверждая действие.
        await dialog.dismiss()

    async def _save_event(self, url: str, event: dict[str, Any]) -> Path:
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, self.root_dir, url)
        report = "\n".join(
            (
                "Диагностика неизвестного окна HH",
                f"Время: {datetime.now().astimezone().isoformat()}",
                f"URL вакансии: {url}",
                f"Текущий URL: {getattr(self.page, 'url', '')}",
                f"Этап сценария: {self.stage}",
                f"Тип окна: {event.get('selector', 'диалог')}",
                f"Текст окна: {event.get('text', '')}",
                "",
            )
        )
        report_path = debug_dir / "unknown-window.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        html = str(event.get("html", ""))
        await asyncio.to_thread(
            (debug_dir / "unknown-window.html").write_text, html, encoding="utf-8"
        )
        screenshot = getattr(self.page, "screenshot", None)
        if screenshot is not None:
            try:
                await screenshot(path=str(debug_dir / "unknown-window.png"), full_page=False)
            except Exception:  # noqa: BLE001
                pass
        return report_path


def _is_known_window(text: str, html: str) -> bool:
    combined = f"{text} {html}"
    if "relocation-warning-confirm" in combined:
        return True
    return contains_any(text, _MANUAL_FORM_MARKERS) and any(
        marker in html.lower() for marker in ("<form", 'role="dialog"', "aria-modal")
    )
