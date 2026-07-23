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
- `OPENROUTER_MODEL` или `LLM_MODEL` - имя основной модели в OpenRouter.
- `OPENROUTER_FALLBACK_MODEL` или `LLM_FALLBACK_MODEL` - запасная модель, которая используется при ошибке API основной модели. По умолчанию `qwen3.6-35b-a3b`.
- `LANGFUSE_ENABLED` - включает отправку трассировок в Langfuse. По умолчанию `true`, но без ключей и URL трассировка не запускается.
- `LANGFUSE_PUBLIC_KEY` - публичный ключ проекта Langfuse.
- `LANGFUSE_SECRET_KEY` - секретный ключ проекта Langfuse.
- `LANGFUSE_BASE_URL` - адрес вашего self-hosted Langfuse, например `https://langfuse.example.local`. Облачный URL по умолчанию не используется.

## Команды бота

- `/start` - приветствие.
- `/help` - краткая справка по работе бота.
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

## Поиск вакансий на HH.ru

Если включен браузерный агент, основной AI-агент получает отдельный инструмент `search_hh_vacancies` для поиска вакансий на hh.ru. Обычный `use_browser` остается запасным инструментом для других сайтов и нестандартных действий.

Включите браузерный агент и при необходимости настройте профиль HH в `.env`:

```dotenv
BROWSER_AGENT_ENABLED=true
BROWSER_HEADLESS=false
HH_BROWSER_PROFILE_DIR=.browser/hh
HH_VACANCY_LIMIT=100
HH_RESUME_PATH=resume.md
HH_HUMAN_SCROLL_ENABLED=true
HH_HUMAN_DELAY_MIN_MS=2000
HH_HUMAN_DELAY_MAX_MS=5000
HH_SCROLL_STEP_MIN_PX=450
HH_SCROLL_STEP_MAX_PX=900
HH_MANUAL_CHECK_ENABLED=true
HH_MANUAL_CHECK_TIMEOUT_MS=600000
HH_MANUAL_CHECK_POLL_MS=2000
```

Перед первым поиском выполните ручной вход в HH:

```powershell
python -m scripts.hh_login
```

Откроется видимый Chromium. Войдите в аккаунт hh.ru вручную, пройдите капчу, SMS или 2FA, если сайт попросит. После входа вернитесь в консоль и нажмите Enter. Если консольный ввод недоступен и окно не реагирует на Enter, просто закройте Chromium после входа. Сессия сохранится только в локальном browser profile `HH_BROWSER_PROFILE_DIR`; логин и пароль не сохраняются в `.env` и не передаются модели.


Если во время поиска HH.ru покажет капчу, DDOS-GUARD или другую ручную проверку, парсер не завершит работу сразу. Он будет ждать в уже открытом Chromium. Решите проверку вручную в этом окне; когда страница перестанет показывать проверку, сбор вакансий продолжится сам. Для этого браузер должен быть видимым: `BROWSER_HEADLESS=false`. Время ожидания задаётся через `HH_MANUAL_CHECK_TIMEOUT_MS`, частота проверки страницы - через `HH_MANUAL_CHECK_POLL_MS`.

После этого можно писать боту обычный запрос, например: `Найди на hh.ru удаленные вакансии Python developer в Москве`. Для поиска поддерживаются: текст запроса, регион, удаленка, опыт, давность публикации вакансий и лимит результатов от 10 без верхнего ограничения. Давность можно просить словами: "за сутки", "за три дня", "за неделю" или "за всё время". Глубокий сбор идет спокойнее: агент прокручивает выдачу шагами, делает паузы между действиями и останавливается, когда достигнут лимит, закончились страницы или новые уникальные вакансии больше не появляются. Если HH снова попросит вход или проверку, агент вернет подсказку повторить `python -m scripts.hh_login`.

## Отклики на вакансии из markdown-файла HH.ru

После поиска вакансий агент сохраняет отчет в папку `vacancy/`. Если нужно откликнуться по уже созданному отчету, сначала убедитесь, что выполнен ручной вход в HH:

```powershell
python -m scripts.hh_login
```

Пример запроса боту:

```text
Откликнись на вакансии из файла vacancy/2026.07.17_19-19_python_разработчик.md
```

Входной файл должен быть markdown-файлом `.md` и содержать строки такого вида:

```markdown
- URL: https://hh.ru/vacancy/123456789
```

Инструмент `respond_hh_vacancies_from_file` открывает ссылки через сохраненный HH-профиль Playwright, проверяет вакансию по резюме из `HH_RESUME_PATH`, генерирует сопроводительное письмо и заполняет текстовые вопросы работодателя, если они есть в форме отклика. Вакансии с выбором резюме, тестовым заданием, файлами, списками, чекбоксами, radio-кнопками или другой нетекстовой обязательной формой он пропускает и пишет причину в итоговом отчете.

Перед откликами задайте `HH_RESUME_PATH`, например `HH_RESUME_PATH=resume.md`. Путь можно указать абсолютный или относительный от корня проекта. Агент прочитает это резюме один раз, сравнит с текстом каждой вакансии через текущую LLM-модель и пропустит только явно неподходящие вакансии. Если файл не задан, не найден или пустой, отклики не начнутся.

Если HH.ru попросит вход, капчу, DDOS-GUARD или другую ручную проверку, отклики остановятся. Пройдите проверку через `python -m scripts.hh_login`, затем повторите запрос.
