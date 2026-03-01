# aviaru_bot 🛫

Telegram-бот для автоматической публикации авиационных новостей с сайта [aviaru.net](https://www.aviaru.net) с AI-рерайтом через DeepSeek.

## Как это работает

```
aviaru.net (7 категорий)
        │
        ▼
  Список новостей
        │
        ▼
  aex.ru — полный текст статьи
        │
        ▼
  DeepSeek (через OpenRouter)
  — рерайт в формат Telegram-поста
        │
        ▼
  Telegram-канал
```

Бот опрашивает 7 категорий сайта каждые 15 минут, загружает полный текст новых статей, делает рерайт через LLM и публикует в Telegram. Уже опубликованные статьи не дублируются — ID хранятся в базе данных.

## Категории

| Категория | URL |
|---|---|
| Гражданская авиация | `/news/civil/` |
| Путешественникам | `/news/travel/` |
| Техника/Технологии | `/news/tech/` |
| ВВС/ПВО | `/news/military/` |
| Космос | `/news/space/` |
| Происшествия | `/news/incident/` |
| Беспилотная авиация | `/news/uav/` |

## Структура проекта

```
aviaru_bot/
├── app/
│   ├── ai/
│   │   ├── prompt_templates.py   # Промпт и примеры для LLM
│   │   ├── rewriter.py           # Клиент OpenRouter/DeepSeek
│   │   └── validator.py          # Валидация готового поста
│   ├── collector/
│   │   └── aviaru.py             # Парсер aviaru.net + aex.ru
│   ├── domain/
│   │   └── models.py             # Модель Article
│   ├── observability/
│   │   └── __init__.py
│   ├── publisher/
│   │   └── telegram_client.py    # Публикация в Telegram
│   ├── storage/
│   │   └── repository.py         # БД: SQLite (локально) / PostgreSQL (Railway)
│   ├── config.py                 # Настройки из переменных окружения
│   └── main.py                   # Главный цикл воркера
├── tests/
│   ├── test_collector.py         # Тесты парсера
│   ├── test_repository.py        # Тесты БД и retry-логики
│   └── test_validator.py         # Тесты валидатора постов
├── data/                         # SQLite база (локально, в .gitignore)
├── .env.example                  # Пример переменных окружения
├── .gitignore
├── docker-compose.yml            # Локальный запуск
├── Dockerfile
├── railway.toml                  # Конфиг для Railway
└── requirements.txt
```

## Быстрый старт (локально)

### 1. Клонировать репозиторий

```bash
git clone https://github.com/sgmy7777/aviaru_bot.git
cd aviaru_bot
```

### 2. Создать виртуальное окружение и установить зависимости

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Создать `.env` из примера

```bash
cp .env.example .env
```

Заполнить обязательные поля:

```env
TELEGRAM_BOT_TOKEN=ваш_токен
TELEGRAM_CHANNEL=@ваш_канал
OPENROUTER_API_KEY=sk-or-...
```

### 4. Запустить

```bash
# Обычный запуск
python3 -m app.main

# Dry-run — парсит и делает рерайт, но не публикует
DRY_RUN=true python3 -m app.main
```

### 5. Через Docker

```bash
docker compose up --build
```

## Деплой на Railway (бесплатно)

### Шаг 1 — Залить на GitHub

```bash
git init
git add .
git commit -m "init"
git remote add origin https://github.com/ВАШ_НИКНЕЙМ/aviaru_bot.git
git push -u origin main
```

### Шаг 2 — Создать проект на Railway

1. Открыть [railway.app](https://railway.app) → Login with GitHub
2. **New Project** → **Deploy from GitHub repo** → выбрать `aviaru_bot`
3. Railway найдёт `Dockerfile` и начнёт сборку

### Шаг 3 — Добавить PostgreSQL

В проекте: **+ New** → **Database** → **PostgreSQL**

`DATABASE_URL` подставится автоматически.

### Шаг 4 — Добавить переменные окружения

В сервисе: вкладка **Variables**

| Переменная | Значение |
|---|---|
| `TELEGRAM_BOT_TOKEN` | токен от @BotFather |
| `TELEGRAM_CHANNEL` | `@ваш_канал` |
| `OPENROUTER_API_KEY` | ключ с openrouter.ai |
| `LLM_PROVIDER` | `openrouter` |
| `OPENROUTER_MODEL` | `deepseek/deepseek-chat` |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` |
| `OPENROUTER_APP_NAME` | `aviaru_bot` |
| `POLL_INTERVAL_MINUTES` | `15` |
| `MAX_PUBLICATIONS_PER_CYCLE` | `5` |
| `DRY_RUN` | `false` |
| `LOG_LEVEL` | `INFO` |
| `LOG_FORMAT_JSON` | `true` |

### Шаг 5 — Проверить логи

Вкладка **Deployments** → **Logs**:

```
INFO aviaru_bot starting worker | interval=15 min
INFO aviaru_bot feed fetched | url=.../civil/ items=20
INFO aviaru_bot total fetched | count=120
INFO aviaru_bot published | id=af3950da category=uav
INFO aviaru_bot cycle complete | fetched=120 | new=8 | published=5 | skipped_dedup=112 | failed=0
```

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | Токен бота от @BotFather |
| `TELEGRAM_CHANNEL` | — | Канал для публикации (`@channel` или числовой ID) |
| `TELEGRAM_ALERT_CHAT_ID` | — | Чат для служебных алертов (опционально) |
| `OPENROUTER_API_KEY` | — | API-ключ OpenRouter |
| `OPENROUTER_MODEL` | `deepseek/deepseek-chat` | Модель LLM |
| `DATABASE_URL` | `sqlite:///./data/aviaru.db` | URL базы данных |
| `POLL_INTERVAL_MINUTES` | `15` | Интервал опроса в минутах |
| `MAX_PUBLICATIONS_PER_CYCLE` | `5` | Максимум постов за один цикл |
| `DRY_RUN` | `false` | Если `true` — не публикует в Telegram |
| `LOG_LEVEL` | `INFO` | Уровень логирования (`DEBUG`, `INFO`, `WARNING`) |
| `LOG_FORMAT_JSON` | `false` | JSON-логи для Railway/ELK |

## Формат поста

Бот публикует посты в следующем формате:

```
✈️ Россия испытала новый региональный самолёт SJ-100

Опытный образец импортозамещённого Superjet 100 совершил очередной
тестовый полёт с аэродрома ЛИИ Громова в Жуковском. Самолёт оснащён
двигателями ПД-8 вместо французско-российских SaM146.

По данным ОАК, программа лётных испытаний идёт в штатном режиме.
Сертификацию планируется завершить в текущем году.

#авиация #небонаграни #авиапром #SJ100 #импортозамещение
```

Эмодзи выбирается по категории:
- ✈️ гражданская авиация и путешествия
- 🚀 космос
- 🛸 БПЛА
- 🔧 техника
- ⚠️ происшествия
- 🛡️ военная авиация

## Запуск тестов

```bash
pip install pytest
pytest tests/ -v
```

## Как остановить бота на Railway

**Settings** → **Scale** → поставить **Replicas = 0** → **Scale**

Для возобновления: **Replicas = 1** → **Scale**

## Архитектура

```
AviaruCollector          ArticleRepository
     │                         │
     │  fetch_articles()       │  exists()
     │  fetch_full_text()      │  save_discovered()
     │                         │  mark_published()
     ▼                         │  mark_failed()
   Article ──────────────────► │
                                │
Rewriter                       │
     │                         │
     │  rewrite(article)       │
     │                         │
     ▼                         │
  rewritten_text               │
     │                         │
     ▼                         │
TelegramPublisher              │
     │                         │
     │  publish(text)          │
     └─────────────────────────┘
```

### Дедупликация

Каждая статья идентифицируется по SHA-256 от URL (`article_id`). Статусы в БД:

| Статус | Описание |
|---|---|
| `discovered` | Найдена, ещё не опубликована |
| `published` | Успешно опубликована |
| `skipped` | Пропущена (dry-run) |
| `failed` | Ошибка, будет повторная попытка (до 3 раз) |

### Retry-логика

При ошибке публикации статья получает статус `failed` и счётчик `retry_count` увеличивается. После 3 неудачных попыток статья считается окончательно failed и больше не обрабатывается.

## Зависимости

| Пакет | Назначение |
|---|---|
| `httpx` | HTTP-клиент для запросов |
| `beautifulsoup4` + `lxml` | Парсинг HTML |
| `psycopg2-binary` | PostgreSQL (для Railway) |
| `python-dotenv` | Загрузка `.env` файла |
