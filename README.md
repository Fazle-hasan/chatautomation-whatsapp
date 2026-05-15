# WhatsApp Chat AI

A lightweight WhatsApp chatbot that routes incoming messages to **Google Gemini** and replies back through the **Meta WhatsApp Cloud API**. Designed for local development with **ngrok**.

```
User → WhatsApp → Meta Cloud API → ngrok → Flask (app.py) → Gemini → reply back to user
```

---

## Features

- Two-way WhatsApp messaging via Meta's official Cloud API
- LLM replies powered by Gemini (`gemini-3.1-flash-lite` by default)
- Per-user rolling chat history for contextual conversations
- Single `config.py` for all tunables — swap the `SYSTEM_PROMPT` to repurpose the bot (support agent, tutor, sales assistant, etc.) without touching code
- Minimal stack: Flask + requests + python-dotenv

---

## Project structure

```
whatsappchat_with_AI/
├── app.py             # Flask webhook + Gemini + Meta send logic
├── config.py          # All tunables (env-backed)
├── requirements.txt   # flask, requests, python-dotenv
├── .env.example       # Template for secrets
└── .gitignore
```

---

## Prerequisites

1. **Python 3.10+**
2. **ngrok** account ([https://ngrok.com](https://ngrok.com)) and CLI installed
3. **Meta Developer account** with a WhatsApp Business app — you'll need:
   - `WHATSAPP_TOKEN` (temporary 24h token or permanent system-user token)
   - `WHATSAPP_PHONE_NUMBER_ID`
4. **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey)

---

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Copy env template and fill in real values
cp .env.example .env
```

Edit `.env`:

```env
NGROK_URL=https://your-subdomain.ngrok-free.app
WHATSAPP_TOKEN=EAAG...
WHATSAPP_PHONE_NUMBER_ID=1234567890
WHATSAPP_API_VERSION=v21.0
VERIFY_TOKEN=my-verify-token
GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-3.1-flash-lite
PORT=5000
```

---

## Run

In **terminal 1** — start the Flask app:

```bash
python app.py
```

In **terminal 2** — start ngrok:

```bash
ngrok http 5000
```

Copy the `https://...ngrok-free.app` forwarding URL and paste it into `.env` as `NGROK_URL`.

---

## Configure Meta webhook

1. Go to [Meta for Developers](https://developers.facebook.com) → your app → **WhatsApp → Configuration**
2. Click **Edit** under *Webhook*
3. **Callback URL:** `{NGROK_URL}/webhook`
4. **Verify token:** must match `VERIFY_TOKEN` in `.env`
5. Click **Verify and save**
6. Under *Webhook fields*, subscribe to **messages**

Send a WhatsApp message to your test number — Gemini's reply should land back in your chat.

---

## Customizing the bot

Open `config.py` and change `SYSTEM_PROMPT`:

```python
SYSTEM_PROMPT = """You are a polite customer-support agent for Acme Inc.
- Only answer questions related to Acme products.
- Escalate to a human if the user asks for a refund.
"""
```

Restart `app.py` and the new persona is live. No other code changes needed.

Other knobs in `config.py`:
- `GEMINI_MODEL` — switch to `gemini-2.5-flash-lite`, `gemini-2.0-flash`, etc.
- `MAX_HISTORY_TURNS` — how many prior turns to retain per user (default 8)

---

## Endpoints

| Method | Path        | Purpose                                  |
| ------ | ----------- | ---------------------------------------- |
| GET    | `/`         | Health check (returns model + ngrok URL) |
| GET    | `/webhook`  | Meta verification handshake              |
| POST   | `/webhook`  | Inbound WhatsApp messages                |

---

## Troubleshooting

- **`Forbidden` on webhook verify** — `VERIFY_TOKEN` in `.env` doesn't match what you entered in Meta's dashboard.
- **404 from Gemini** — model name is wrong. Try `gemini-2.5-flash-lite` or `gemini-2.0-flash`.
- **No reply on WhatsApp** — check `app.py` logs; common causes: expired `WHATSAPP_TOKEN`, recipient number not added to your app's allowed testers list, or webhook not subscribed to `messages`.
- **ngrok URL keeps changing** — free ngrok tunnels get a new URL on each restart. Update `.env` and re-save the webhook URL in Meta dashboard, or upgrade to a reserved domain.

---

## Notes

- Chat history is held in-memory (`dict` keyed by WhatsApp ID). Restarting the app clears it. For persistence, swap the `_history` deque in `app.py` for Redis or SQLite.
- This is a development setup. For production, replace ngrok with a real host (Cloud Run, Fly.io, EC2, etc.) and use a permanent Meta access token.
