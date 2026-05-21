"""Local terminal tester for the Talnexa WhatsApp chatbot.

Run:  python test_chat.py

This bypasses WhatsApp entirely and talks to the SAME functions the real
webhook uses (ask_gemini, _is_new_chat_request, _extract_lead_from_reply
and the db.* helpers). So if you edit app.py, config.py (SYSTEM_PROMPT /
WELCOME_MESSAGE) or db.py, the behaviour here changes automatically — no
duplication.

Commands inside the REPL:
  /quit         exit
  /new          force a new chat session (same as typing "new chat")
  /phone <num>  switch to a different test phone number
  /history      print the messages currently stored for this session
  /leads        print leads captured so far
"""

import sys
import time

import app
import config
import db


DEFAULT_TEST_PHONE = "test_user_local"


def _print_bot(text: str) -> None:
    print(f"\n\033[92mBot:\033[0m {text}\n")


def _print_sys(text: str) -> None:
    print(f"\033[93m[{text}]\033[0m")


def _handle_message(phone: str, user_text: str) -> None:
    """Mirror the webhook flow from app.incoming() — minus the WhatsApp send."""
    request_start = time.time()
    gen_seconds = 0.0

    db.get_or_create_user(phone)

    session_id = db.get_active_session(phone)
    is_new_session = False

    if not session_id:
        session_id = db.create_session(phone)
        is_new_session = True

    if app._is_new_chat_request(user_text):
        session_id = db.start_new_session(phone)
        is_new_session = True

    if is_new_session:
        db.save_message(session_id, phone, "user", user_text)
        welcome = config.WELCOME_MESSAGE
        db.save_message(session_id, phone, "model", welcome, generation_time_ms=0)
        _print_bot(welcome)
    else:
        gen_start = time.time()
        reply = app.ask_gemini(phone, session_id, user_text)
        gen_seconds = time.time() - gen_start
        reply = app._extract_lead_from_reply(reply, phone)
        _print_bot(reply)

    total_seconds = time.time() - request_start
    _print_sys(f"generation: {gen_seconds:.2f} s  |  total: {total_seconds:.2f} s")


def _show_history(phone: str) -> None:
    session_id = db.get_active_session(phone)
    if not session_id:
        _print_sys("no active session")
        return
    msgs = db.get_recent_messages(session_id, limit=config.MAX_HISTORY_MESSAGES)
    if not msgs:
        _print_sys("session is empty")
        return
    for m in msgs:
        who = "You" if m["role"] == "user" else "Bot"
        print(f"  {who}: {m['content']}")


def _show_leads() -> None:
    leads = db.get_all_leads()
    if not leads:
        _print_sys("no leads yet")
        return
    for lead in leads:
        print(f"  - {lead.get('name','?')} | {lead.get('business','?')} "
              f"| {lead.get('service_interest','?')} | {lead.get('phone_number','?')}")


def main() -> None:
    phone = DEFAULT_TEST_PHONE
    print("Talnexa chatbot — local tester")
    print(f"Model: {config.GEMINI_MODEL}   Test phone: {phone}")
    print("Type '/quit' to exit, '/new' to reset, '/phone <num>' to switch user.\n")

    while True:
        try:
            user_text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_text:
            continue

        if user_text == "/quit":
            break
        if user_text == "/new":
            user_text = "new chat"
        elif user_text.startswith("/phone "):
            phone = user_text.split(" ", 1)[1].strip() or phone
            _print_sys(f"switched to phone={phone}")
            continue
        elif user_text == "/history":
            _show_history(phone)
            continue
        elif user_text == "/leads":
            _show_leads()
            continue

        _handle_message(phone, user_text)


if __name__ == "__main__":
    sys.exit(main())
