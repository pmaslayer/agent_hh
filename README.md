# Telegram AI-агент

Проект реализует Telegram-бота с AI-агентом на базе Pydantic AI. Бот работает через long polling, использует `aiogram 3`, хранит историю диалога в PostgreSQL и подключается к OpenRouter как к OpenAI-compatible API.

## Быстрый запуск

1. Создайте виртуальное окружение и установите зависимости:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements/dev.txt
```

2. Заполните `.env`. Пример есть в `.env.example`.

3. Запустите PostgreSQL:

```powershell
docker compose up -d postgres
```

4. Примените миграции:

```powershell
alembic upgrade head
```

5. Запустите бота:

```powershell
python -m src.main
```

## Переменные окружения

- `TELEGRAM_BOT_TOKEN` - токен Telegram-бота.
- TELEGRAM_PROXY_URL - необязательный прокси для Telegram API, например socks5://127.0.0.1:1080.
- `DATABASE_URL` - строка подключения к PostgreSQL. Поддерживаются `postgresql://...` и `postgresql+asyncpg://...`.
- `OPENROUTER_API_KEY` или `LLM_API_KEY` - ключ OpenRouter.
- `OPENROUTER_BASE_URL` или `LLM_BASE_URL` - базовый URL OpenRouter. Обычно `https://openrouter.ai/api/v1`.
- `OPENROUTER_MODEL` или `LLM_MODEL` - имя модели в OpenRouter.
- `LANGFUSE_ENABLED` - включает отправку трассировок в Langfuse. По умолчанию `true`, но без ключей и URL трассировка не запускается.
- `LANGFUSE_PUBLIC_KEY` - публичный ключ проекта Langfuse.
- `LANGFUSE_SECRET_KEY` - секретный ключ проекта Langfuse.
- `LANGFUSE_BASE_URL` - адрес вашего self-hosted Langfuse, например `https://langfuse.example.local`. Облачный URL по умолчанию не используется.

## Команды бота

- `/start` - приветствие.
- `/reset` - очистить память текущего чата.
- Любое текстовое сообщение - отправить запрос AI-агенту.

## Проверки

Основной запуск перед релизом:

```powershell
python -m scripts.commands verify:release
```

Отдельные команды:

```powershell
python -m scripts.commands lint
python -m scripts.commands lint:architecture
python -m scripts.commands lint:architecture:imports
python -m scripts.commands lint:architecture:filesystem
```

Если доступен `make`, можно запускать короткие цели:

```powershell
make lint
make lint:architecture
make lint:architecture:imports
make lint:architecture:filesystem
make verify:release
```

## Архитектурный линтер

Правила настроены в `pyproject.toml`, секция `[tool.architecture]`. Линтер запрещает:

- импорт во внутренние файлы чужого модуля вместо публичного входа `src.<module>`;
- прямые импорты между соседними бизнес-модулями;
- импорт бизнес-логики из общей технической части;
- зависимость бизнес-правил от интерфейсного слоя;
- циклические зависимости между верхнеуровневыми модулями;
- отсутствие обязательных файлов модуля;
- объявление схемы базы вне единственного источника правды;
- Python-файлы длиннее 500 строк.

## Браузерный агент

Проект поддерживает browser-tool для основного Pydantic AI-агента. Инструмент выключен по умолчанию, чтобы бот не запускал браузер без явного разрешения.

1. Установите зависимости проекта:

```powershell
pip install -r requirements/dev.txt
```

2. Установите Chromium для Playwright:

```powershell
python -m playwright install chromium
```

3. Включите инструмент в `.env`:

```dotenv
BROWSER_AGENT_ENABLED=true
BROWSER_HEADLESS=false
BROWSER_MAX_STEPS=20
BROWSER_ALLOWED_DOMAINS=
```

`BROWSER_ALLOWED_DOMAINS` можно оставить пустым, тогда агент сможет открывать любые сайты. Для ограничения доступа укажите домены через запятую, например `hh.ru,*.example.com`.
