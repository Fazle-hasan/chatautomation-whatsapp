"""Central configuration for the WhatsApp AI chatbot.

Edit this file to switch use cases (change SYSTEM_PROMPT), rotate tokens,
or point Meta's webhook at a new ngrok tunnel.
"""

import os
from dotenv import load_dotenv

load_dotenv()


# ---------------------------------------------------------------------------
# ngrok / public URL
# ---------------------------------------------------------------------------
# Run `ngrok http 5000` locally, then paste the https forwarding URL here
# (or set NGROK_URL in your .env). The webhook Meta calls is:
#     {NGROK_URL}/webhook
NGROK_URL = os.getenv("NGROK_URL", "https://your-ngrok-subdomain.ngrok-free.app")


# ---------------------------------------------------------------------------
# Meta WhatsApp Cloud API
# ---------------------------------------------------------------------------
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v21.0")

# Token Meta uses to verify the webhook on subscription (you choose this).
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "my-verify-token")


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")


# ---------------------------------------------------------------------------
# Behaviour
# ---------------------------------------------------------------------------
# Change this to repurpose the bot (support agent, tutor, sales assistant…).
SYSTEM_PROMPT = """You are a helpful, concise WhatsApp assistant.
- Reply in the same language the user wrote in.
- Keep answers short and friendly — WhatsApp messages should feel natural.
- If you do not know something, say so honestly.
"""

# How many prior turns to keep per user (rolling window).
MAX_HISTORY_TURNS = 8

# Flask
PORT = int(os.getenv("PORT", "5000"))
