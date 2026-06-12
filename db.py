"""Database module — all Supabase interactions for chat history, sessions, and leads."""

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from supabase import create_client, Client

import config

log = logging.getLogger("wa-ai")

# ---------------------------------------------------------------------------
# Supabase client (initialized once at import time)
# ---------------------------------------------------------------------------
_supabase: Client = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def get_or_create_user(phone: str) -> dict:
    """Upsert a user by phone number. Returns the user row."""
    result = _supabase.table("users").select("*").eq("phone_number", phone).execute()

    if result.data:
        # Update last seen
        _supabase.table("users").update(
            {"updated_at": datetime.now(timezone.utc).isoformat()}
        ).eq("phone_number", phone).execute()
        return result.data[0]

    # Create new user
    new_user = {
        "phone_number": phone,
        "name": "",
        "business": "",
    }
    result = _supabase.table("users").insert(new_user).execute()
    log.info("New user created: %s", phone)
    return result.data[0]


def update_user_profile(phone: str, name: str = "", business: str = "") -> None:
    """Update user's name and business when captured from conversation."""
    updates = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if name:
        updates["name"] = name
    if business:
        updates["business"] = business
    _supabase.table("users").update(updates).eq("phone_number", phone).execute()
    log.info("User profile updated: %s (name=%s, business=%s)", phone, name, business)


# ---------------------------------------------------------------------------
# Chat Sessions
# ---------------------------------------------------------------------------
def get_active_session(phone: str) -> Optional[str]:
    """
    Get the active session ID for a user.
    Returns the session UUID string, or None if no active session.
    """
    result = (
        _supabase.table("chat_sessions")
        .select("id")
        .eq("phone_number", phone)
        .eq("is_active", True)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if result.data:
        return result.data[0]["id"]
    return None


def create_session(phone: str) -> str:
    """Create a new chat session for the user. Returns the new session ID."""
    result = (
        _supabase.table("chat_sessions")
        .insert({"phone_number": phone, "is_active": True})
        .execute()
    )
    session_id = result.data[0]["id"]
    log.info("New chat session created for %s: %s", phone, session_id)
    return session_id


def end_session(phone: str) -> None:
    """Deactivate all existing sessions for this user."""
    _supabase.table("chat_sessions").update(
        {"is_active": False}
    ).eq("phone_number", phone).eq("is_active", True).execute()
    log.info("All previous sessions deactivated for %s", phone)


def start_new_session(phone: str) -> str:
    """
    Deactivate all existing sessions for this user and create a fresh one.
    """
    end_session(phone)
    return create_session(phone)


def get_or_create_session(phone: str) -> str:
    """Get the active session or create a new one. Returns session ID."""
    session_id = get_active_session(phone)
    if session_id:
        return session_id
    return create_session(phone)


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
def save_message(session_id: str, phone: str, role: str, content: str, generation_time_ms: Optional[int] = None) -> None:
    """Save a single message to the database."""
    data = {
        "session_id": session_id,
        "phone_number": phone,
        "role": role,
        "content": content,
    }
    if generation_time_ms is not None:
        data["generation_time_ms"] = generation_time_ms
        
    _supabase.table("messages").insert(data).execute()


def get_recent_messages(session_id: str, limit: int = 10) -> list[dict]:
    """
    Fetch the most recent messages from a session.
    Default limit=10 means 5 conversation pairs (user + model).
    Returns messages in chronological order (oldest first).
    """
    result = (
        _supabase.table("messages")
        .select("role, content")
        .eq("session_id", session_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    # Reverse to get chronological order (oldest first)
    return list(reversed(result.data)) if result.data else []


# ---------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------
def save_lead(phone: str, data: dict[str, Any]) -> None:
    """Save a captured lead to the leads table and enrich user profile."""
    lead = {
        "phone_number": phone,
        "name": data.get("name", ""),
        "business": data.get("business", ""),
        "service_interest": data.get("service_interest", ""),
        "requirements": data.get("requirements", ""),
        "contact_preference": data.get("contact_preference", ""),
    }
    _supabase.table("leads").insert(lead).execute()
    log.info("Lead saved for %s: %s", phone, lead.get("name", "unknown"))

    # Enrich user profile with name and business
    update_user_profile(phone, name=lead["name"], business=lead["business"])


def get_all_leads() -> list[dict]:
    """Return all captured leads, newest first."""
    result = (
        _supabase.table("leads")
        .select("*")
        .order("created_at", desc=True)
        .execute()
    )
    return result.data if result.data else []
