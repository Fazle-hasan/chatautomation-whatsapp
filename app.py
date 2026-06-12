"""Talnexa Consultant WhatsApp <-> Gemini bridge with Supabase persistence.

Flow:
  Meta WhatsApp Cloud API  -->  /webhook (this app)  -->  Gemini  -->  reply back via Meta

Features:
  - Persistent chat history via Supabase
  - Per-user chat sessions ("new chat" to start fresh)
  - Last 5 conversation pairs loaded as context
  - Automatic lead capture from LLM responses
  - Message deduplication (Meta webhook retries)
"""

import json
import logging
import os
import time
from collections import OrderedDict
from logging.handlers import TimedRotatingFileHandler

import requests
from flask import Flask, g, request, jsonify

import config
import db


# ---------------------------------------------------------------------------
# Logging Setup
# ---------------------------------------------------------------------------
log = logging.getLogger("wa-ai")
log.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))

if not config.LOGGING_ENABLED:
    # Master switch off: suppress everything by disabling the logger.
    log.disabled = True
else:
    _fmt = logging.Formatter("%(asctime)s  %(levelname)s  %(message)s")

    # Always log to console
    _console = logging.StreamHandler()
    _console.setFormatter(_fmt)
    log.addHandler(_console)

    # Optionally log to file (rotated daily at midnight, kept for LOG_BACKUP_DAYS days)
    if config.LOG_ENABLED:
        os.makedirs(config.LOG_DIR, exist_ok=True)
        _file = TimedRotatingFileHandler(
            config.LOG_FILE,
            when="midnight",
            interval=1,
            backupCount=config.LOG_BACKUP_DAYS,
            encoding="utf-8",
        )
        _file.suffix = "%Y-%m-%d"
        _file.setFormatter(_fmt)
        log.addHandler(_file)
        log.info("File logging enabled → %s (rotates daily)", config.LOG_FILE)

app = Flask(__name__)


@app.before_request
def _start_request_timer():
    g.request_start = time.time()


@app.after_request
def _log_request_time(response):
    start = getattr(g, "request_start", None)
    if start is not None:
        seconds = time.time() - start
        log.info("Request %s %s -> %d in %.2f s", request.method, request.path, response.status_code, seconds)
    return response


# ---------------------------------------------------------------------------
# Message Deduplication
# ---------------------------------------------------------------------------
_processed_messages: OrderedDict = OrderedDict()
MAX_PROCESSED_CACHE: int = 1000
MESSAGE_TTL: int = 300  # seconds


def _is_duplicate(message_id: str) -> bool:
    """Check if a message ID was already processed. Returns True if duplicate."""
    now = time.time()

    # Cleanup old entries
    while _processed_messages:
        oldest_id, ts = next(iter(_processed_messages.items()))
        if now - ts > MESSAGE_TTL:
            _processed_messages.pop(oldest_id)
        else:
            break

    if message_id in _processed_messages:
        log.info("Duplicate message ignored: %s", message_id)
        return True

    _processed_messages[message_id] = now

    while len(_processed_messages) > MAX_PROCESSED_CACHE:
        _processed_messages.popitem(last=False)

    return False


# ---------------------------------------------------------------------------
# "New Chat" Detection
# ---------------------------------------------------------------------------
def _is_new_chat_request(text: str) -> bool:
    """Check if the user wants to start a new conversation session."""
    return text.strip().lower() in config.NEW_CHAT_KEYWORDS


# ---------------------------------------------------------------------------
# Lead Extraction from LLM Response
# ---------------------------------------------------------------------------
def _extract_lead_from_reply(reply: str, phone: str) -> str:
    """
    Check if the LLM output contains a [LEAD_CAPTURED] block.
    If found, save the lead to Supabase and strip the block from the reply.
    """
    lead_marker = "[LEAD_CAPTURED]"
    if lead_marker not in reply:
        return reply

    try:
        parts = reply.split(lead_marker, 1)
        clean_reply = parts[0].strip()

        json_str = parts[1].strip()
        if "\n" in json_str:
            json_str = json_str.split("\n")[0].strip()

        lead_data = json.loads(json_str)
        db.save_lead(phone, lead_data)
        log.info("Lead auto-captured for %s", phone)

        # If there's text after the lead block, append it
        remaining = parts[1].strip()
        if "\n" in remaining:
            after_json = "\n".join(remaining.split("\n")[1:]).strip()
            if after_json:
                clean_reply = f"{clean_reply}\n\n{after_json}" if clean_reply else after_json

        return clean_reply if clean_reply else "Thank you! Our team will reach out to you within 24 hours."

    except (json.JSONDecodeError, IndexError) as e:
        log.warning("Failed to parse lead data from reply: %s", e)
        return reply


# ---------------------------------------------------------------------------
# Gemini — with Supabase-backed history
# ---------------------------------------------------------------------------
def ask_gemini(phone: str, session_id: str, user_text: str) -> str:
    """
    Send the user's message (plus recent DB history) to Gemini and return the reply.
    Saves both user message and model reply to Supabase.
    """
    # Save user message to DB
    db.save_message(session_id, phone, "user", user_text)

    # Fetch recent conversation history from DB
    recent = db.get_recent_messages(session_id, limit=config.MAX_HISTORY_MESSAGES)

    contents = [
        {"role": msg["role"], "parts": [{"text": msg["content"]}]}
        for msg in recent
    ]

    payload = {
        "system_instruction": {"parts": [{"text": config.SYSTEM_PROMPT}]},
        "contents": contents,
    }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
    )

    start_time = time.time()
    try:
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
        data = r.json()
        reply = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        log.exception("Gemini call failed: %s", e)
        return "Sorry, I ran into an error generating a reply. Please try again."

    generation_seconds = time.time() - start_time
    generation_time_ms = int(generation_seconds * 1000)
    log.info("Gemini generation time: %.2f s (phone=%s)", generation_seconds, phone)

    # Save model reply to DB (column stores milliseconds as integer)
    db.save_message(session_id, phone, "model", reply, generation_time_ms=generation_time_ms)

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
        log.info("Message sent to %s (status: %d)", to, r.status_code)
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
    log.info("Incoming payload received")

    try:
        entry = data["entry"][0]["changes"][0]["value"]
        messages = entry.get("messages")
        if not messages:
            return jsonify(status="ignored"), 200

        msg = messages[0]
        msg_id = msg.get("id", "")
        sender = msg["from"]
        msg_type = msg.get("type")

        # Deduplicate
        if msg_id and _is_duplicate(msg_id):
            return jsonify(status="duplicate"), 200

        # Extract text from different message types
        if msg_type == "text":
            user_text = msg["text"]["body"]
        elif msg_type == "button":
            user_text = msg.get("button", {}).get("text", "")
        elif msg_type == "interactive":
            interactive = msg.get("interactive", {})
            interactive_type = interactive.get("type", "")
            if interactive_type == "button_reply":
                user_text = interactive.get("button_reply", {}).get("title", "")
            elif interactive_type == "list_reply":
                user_text = interactive.get("list_reply", {}).get("title", "")
            else:
                user_text = ""
        else:
            send_whatsapp_message(sender, "I can only read text messages right now.")
            return jsonify(status="non-text"), 200

        if not user_text:
            return jsonify(status="empty"), 200

        log.info("Message from %s: %s", sender, user_text[:100])

        # Ensure user exists in DB
        db.get_or_create_user(sender)

        # Handle "new chat" / close chat requests first
        if _is_new_chat_request(user_text):
            db.end_session(sender)
            send_whatsapp_message(sender, "Thank you!")
            return jsonify(status="chat_closed"), 200

        # Check for active session
        session_id = db.get_active_session(sender)
        is_new_session = False

        if not session_id:
            # Brand new user or their previous session was deactivated
            session_id = db.create_session(sender)
            is_new_session = True

        # FAST PATH: Cached Welcome Message
        if is_new_session:
            # Save the user's trigger message (e.g. "hi" or "new chat")
            db.save_message(session_id, sender, "user", user_text)
            
            # Send cached welcome instantly (0ms LLM generation time)
            welcome = config.WELCOME_MESSAGE
            db.save_message(session_id, sender, "model", welcome, generation_time_ms=0)
            send_whatsapp_message(sender, welcome)
            log.info("Sent cached welcome message to %s", sender)
            return jsonify(status="cached_welcome"), 200

        # Normal Flow: Get Gemini reply with DB-backed history
        reply = ask_gemini(sender, session_id, user_text)

        # Extract and save lead if present
        reply = _extract_lead_from_reply(reply, sender)

        send_whatsapp_message(sender, reply)

    except (KeyError, IndexError) as e:
        log.warning("Unexpected payload shape: %s", e)

    return jsonify(status="ok"), 200


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------
@app.get("/")
def health():
    return {
        "ok": True,
        "company": "Talnexa Consultant",
        "ngrok_url": config.NGROK_URL,
        "model": config.GEMINI_MODEL,
        "database": "Supabase",
    }


@app.get("/leads")
def list_leads():
    """Return all captured leads from Supabase."""
    try:
        leads = db.get_all_leads()
        return jsonify(leads)
    except Exception as e:
        log.error("Failed to fetch leads: %s", e)
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    log.info("Starting Talnexa Consultant Bot on port %s", config.PORT)
    log.info("Webhook URL: %s/webhook", config.NGROK_URL)
    log.info("Model: %s | DB: Supabase", config.GEMINI_MODEL)
    app.run(host="0.0.0.0", port=config.PORT)
