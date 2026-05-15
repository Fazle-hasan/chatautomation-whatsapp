"""Lightweight WhatsApp <-> Gemini bridge.

Flow:
  Meta WhatsApp Cloud API  -->  /webhook (this app)  -->  Gemini  -->  reply back via Meta
"""

import logging
from collections import defaultdict, deque

import requests
from flask import Flask, request, jsonify

import config


logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("wa-ai")

app = Flask(__name__)

# Per-user rolling chat history: { wa_id: deque([{role, text}, ...]) }
_history: dict[str, deque] = defaultdict(lambda: deque(maxlen=config.MAX_HISTORY_TURNS * 2))


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------
def ask_gemini(user_id: str, user_text: str) -> str:
    """Send the user's message (plus rolling history) to Gemini and return the reply."""
    history = _history[user_id]
    history.append({"role": "user", "text": user_text})

    contents = [
        {"role": turn["role"], "parts": [{"text": turn["text"]}]}
        for turn in history
    ]

    payload = {
        "system_instruction": {"parts": [{"text": config.SYSTEM_PROMPT}]},
        "contents": contents,
    }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
    )

    try:
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
        data = r.json()
        reply = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        log.exception("Gemini call failed: %s", e)
        # Roll back the user turn we optimistically appended so history stays clean.
        if history and history[-1]["text"] == user_text:
            history.pop()
        return "Sorry, I ran into an error generating a reply. Please try again."

    history.append({"role": "model", "text": reply})
    return reply


# ---------------------------------------------------------------------------
# Meta WhatsApp Cloud API
# ---------------------------------------------------------------------------
def send_whatsapp_message(to: str, text: str) -> None:
    url = (
        f"https://graph.facebook.com/{config.WHATSAPP_API_VERSION}/"
        f"{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "text",
        "text": {"preview_url": False, "body": text},
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=15)
        r.raise_for_status()
    except requests.HTTPError:
        log.error("WhatsApp send failed: %s  body=%s", r.status_code, r.text)
    except Exception as e:
        log.exception("WhatsApp send error: %s", e)


# ---------------------------------------------------------------------------
# Webhook
# ---------------------------------------------------------------------------
@app.get("/webhook")
def verify():
    """Meta verification handshake."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == config.VERIFY_TOKEN:
        log.info("Webhook verified")
        return challenge, 200
    return "Forbidden", 403


@app.post("/webhook")
def incoming():
    """Handle inbound WhatsApp messages."""
    data = request.get_json(silent=True) or {}
    log.info("Incoming: %s", data)

    try:
        entry = data["entry"][0]["changes"][0]["value"]
        messages = entry.get("messages")
        if not messages:
            # Status update (delivered/read) — ignore.
            return jsonify(status="ignored"), 200

        msg = messages[0]
        sender = msg["from"]
        msg_type = msg.get("type")

        if msg_type != "text":
            send_whatsapp_message(sender, "I can only read text messages right now.")
            return jsonify(status="non-text"), 200

        user_text = msg["text"]["body"]
        reply = ask_gemini(sender, user_text)
        send_whatsapp_message(sender, reply)
    except (KeyError, IndexError) as e:
        log.warning("Unexpected payload shape: %s", e)

    return jsonify(status="ok"), 200


@app.get("/")
def health():
    return {"ok": True, "ngrok_url": config.NGROK_URL, "model": config.GEMINI_MODEL}


if __name__ == "__main__":
    log.info("Starting on port %s — set Meta webhook to %s/webhook", config.PORT, config.NGROK_URL)
    app.run(host="0.0.0.0", port=config.PORT)
