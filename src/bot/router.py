from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import FSInputFile, Message

from src.agents import AgentReplyError, AgentReplyService, AgentReplyTimeoutError, AgentRequest
from src.bot.utils import answer_long_rich_message
from src.common import TelegramUserData
from src.config import Settings

logger = logging.getLogger(__name__)
router = Router(name=__name__)

HELP_TEXT = (
    "Я AI-ассистент в Telegram.\n"
    "\n"
    "Что можно делать:\n"
    "- Напишите обычное текстовое сообщение, и я отвечу на вопрос.\n"
    "- Используйте /reset, чтобы очистить память текущего чата.\n"
    "- Используйте /start, чтобы снова увидеть приветствие.\n"
    "\n"
    "Поиск вакансий на hh.ru:\n"
    "Если в боте включён браузерный агент, я могу использовать инструмент search_hh_vacancies.\n"
    "\n"
    "Параметры поиска:\n"
    '- query - обязательный текст запроса, например "Python developer".\n'
    '- area - регион. По умолчанию ищем везде. Поддерживаются "Москва", '
    '"Санкт-Петербург", "СПБ", "Россия".\n'
    "региона.\n"
    "- only_remote - только удалённые вакансии. По умолчанию не задан, "
    "значит ищутся любые вакансии.\n"
    '- experience - опыт. По умолчанию не задан. Поддерживаются "без опыта", '
    '"1-3", "3-6", "более 6".\n'
    "- published_period - давность публикации. По умолчанию ищем за всё время. "
    'Поддерживаются "за сутки", "за три дня", "за неделю", "за всё время".\n'
    '- limit - количество результатов. Минимум 10. Если попросить "все вакансии", '
    "бот пройдет выдачу до конца.\n"
    "\n"
    "Пример поиска:\n"
    "Найди на hh.ru 10 удалённых вакансий Python developer в Москве с опытом 1-3 года за неделю.\n"
    "\n"
    "Отклики по готовому отчёту:\n"
    "После поиска бот прикладывает два markdown-файла: с релевантными и нерелевантными вакансиями. "
    "Для откликов обычно используйте файл с суффиксом _relevant.md. "
    "Можно попросить откликнуться по полному пути, "
    "относительному пути или просто по имени файла из папки logs/reports/.\n"
    "Инструмент respond_hh_vacancies_from_file заполняет сопроводительное письмо "
    "и текстовые вопросы работодателя, если они есть. Он пропускает вакансии, "
    "где HH просит выбрать резюме, пройти тест или заполнить нетекстовую форму.\n"
    "\n"
    "Пример отклика:\n"
    "Откликнись по отчёту 2026.07.18_00-18_python_разработчик_relevant.md"
)


@router.message(CommandStart())
async def handle_start(message: Message) -> None:
    await message.answer(
        "Привет. Я AI-ассистент. Напишите вопрос обычным сообщением.\n\n"
        "Команда /reset очистит память этого чата."
    )


@router.message(Command("reset"))
async def handle_reset(message: Message, reply_service: AgentReplyService) -> None:
    try:
        await reply_service.reset(message.chat.id)
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось очистить память этого чата.")
        await message.answer("Не смог очистить память этого чата. Попробуйте ещё раз чуть позже.")
        return
    await message.answer("Память этого чата очищена.")


@router.message(Command("help"))
async def handle_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


@router.message(F.text)
async def handle_text(
    message: Message,
    reply_service: AgentReplyService,
    settings: Settings,
) -> None:
    text = (message.text or "").strip()
    if not text:
        await message.answer("Пришлите текстовое сообщение.")
        return

    try:
        await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    except Exception:  # noqa: BLE001
        logger.info("Telegram не принял chat action, продолжаю без индикатора.")

    try:
        reply = await reply_service.answer(
            AgentRequest(
                chat_id=message.chat.id,
                user=_build_user_data(message),
                text=text,
            )
        )
    except AgentReplyTimeoutError as exc:
        logger.warning("Модель не успела ответить: %s", exc)
        await message.answer(
            "Модель не успела ответить за отведённое время. "
            "Попробуйте короче сформулировать запрос или повторите позже."
        )
        return
    except AgentReplyError:
        logger.exception("Ошибка при генерации ответа агента.")
        await message.answer("Не смог получить ответ от модели. Попробуйте ещё раз.")
        return

    await answer_long_rich_message(
        message,
        reply.text,
        chunk_size=settings.telegram_message_chunk_size,
    )
    for attachment in getattr(reply, "attachments", []):
        try:
            await message.answer_document(
                FSInputFile(attachment.path, filename=attachment.filename or attachment.path.name)
            )
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось отправить Telegram-документ: %s", attachment.path)


@router.message()
async def handle_unsupported_message(message: Message) -> None:
    await message.answer("Пока я понимаю только текстовые сообщения.")


def _build_user_data(message: Message) -> TelegramUserData | None:
    if message.from_user is None:
        return None
    return TelegramUserData(
        telegram_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        last_name=message.from_user.last_name,
    )
