# Sauna AI Bridge 🧖‍♂️

OpenAI-совместимый прокси для Sauna AI через Slack.

Позволяет использовать Sauna AI в OpenCode, Cursor, Cline и любых других инструментах, поддерживающих OpenAI API.

## Как это работает

```
OpenCode → Sauna Bridge (:8800) → Slack API → Sauna AI в Slack DM
         ← OpenAI-совместимый ответ ← ответ Sauna ←
```

## Установка

```bash
# Клонируем
git clone https://github.com/Asati-Privatka/sauna-bridge.git
cd sauna-bridge

# Виртуальное окружение
python3 -m venv .venv
source .venv/bin/activate   # Linux/macOS
# .venv\Scripts\activate    # Windows

# Зависимости
pip install -r requirements.txt
```

## Настройка

### 1. Данные Slack

Открой **Slack** в браузере → `F12` (DevTools):

**SLACK_TOKEN (xoxc-...):**
```
// Вкладка Console:
Object.keys(localStorage).filter(k => /config|token/i.test(k));
// Если есть localConfig_v2:
const cfg = JSON.parse(localStorage.localConfig_v2).teams;
const team = Object.keys(cfg)[0];
console.log("SLACK_TOKEN =", cfg[team].token, "\nSLACK_TEAM_ID =", team);
```

**SLACK_COOKIE_D (xoxd-...):**
Вкладка **Application** → **Cookies** → `https://app.slack.com` → строка `d` → скопируй **Value**

**SAUNA_DM (D...):**
Напиши Sauna любое сообщение в Slack DM → скопируй ID канала из URL (последний сегмент, начинается с `D`)

### 2. Заполни `.env`

```bash
cp .env.example .env
# Вставь SLACK_TOKEN, SLACK_COOKIE_D, SAUNA_DM
```

## Запуск

```bash
source .venv/bin/activate
python -m sauna_bridge.sauna_proxy
# или двойной клик по start_proxy.cmd (Windows)
```

Прокси поднимется на `http://127.0.0.1:8800`.

Проверка:
```bash
curl http://127.0.0.1:8800/health
# → {"status":"ok"}
```

## Настройка в OpenCode

В конфиг (`~/.config/opencode/opencode.jsonc`):

```json
"sauna": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Sauna AI",
  "options": {
    "baseURL": "http://127.0.0.1:8800/v1",
    "apiKey": "sauna"
  },
  "models": {
    "sauna": { "name": "Sauna AI" }
  }
}
```

Или через интерфейс:
- **Base URL:** `http://127.0.0.1:8800/v1`
- **API Key:** `sauna`
- **Model:** `sauna`

## Настройка в других инструментах

Любой OpenAI-совместимый клиент:
- **Base URL:** `http://127.0.0.1:8800/v1`
- **API Key:** `sauna`
- **Model:** `sauna`

## Структура проекта

```
sauna-bridge/
├── sauna_bridge/
│   ├── __init__.py
│   ├── slack_connector.py    # Коннектор к Slack API
│   └── sauna_proxy.py        # OpenAI-совместимый прокси
├── .env.example              # Шаблон конфига
├── requirements.txt           # Python-зависимости
├── start_proxy.cmd            # Запуск на Windows
├── start_proxy.sh             # Запуск на Linux/macOS
└── README.md
```

## Как Sauna AI круче Viktor

- **$120 на старте** вместо 16-26к токенов
- **20 кредитов = $1** — дешевле Viktor
- **+$5 за каждый подключённый сервис**
- **+$20 за рефку**
- Работает через Slack DM, как Viktor
- Можно менять модель в настройках Sauna

## License

MIT
