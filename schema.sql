-- =============================================================================
-- Supabase Schema for Talnexa Consultant WhatsApp Chatbot
-- Run this in your Supabase SQL Editor (https://supabase.com/dashboard)
-- =============================================================================

-- 1. Users table: track unique WhatsApp users
CREATE TABLE IF NOT EXISTS users (
    phone_number TEXT PRIMARY KEY,
    name TEXT DEFAULT '',
    business TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- 2. Chat sessions: each user can have multiple sessions
CREATE TABLE IF NOT EXISTS chat_sessions (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    phone_number TEXT REFERENCES users(phone_number) ON DELETE CASCADE,
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 3. Messages: every message in every session
CREATE TABLE IF NOT EXISTS messages (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
    phone_number TEXT REFERENCES users(phone_number) ON DELETE CASCADE,
    role TEXT CHECK (role IN ('user', 'model')) NOT NULL,
    content TEXT NOT NULL,
    generation_time_ms INTEGER DEFAULT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 4. Leads: captured from conversation flow
CREATE TABLE IF NOT EXISTS leads (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    phone_number TEXT REFERENCES users(phone_number) ON DELETE CASCADE,
    name TEXT DEFAULT '',
    business TEXT DEFAULT '',
    service_interest TEXT DEFAULT '',
    requirements TEXT DEFAULT '',
    contact_preference TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_active ON chat_sessions(phone_number, is_active);
CREATE INDEX IF NOT EXISTS idx_messages_phone ON messages(phone_number, created_at DESC);

-- Disable RLS for server-side access (using service role key)
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE leads ENABLE ROW LEVEL SECURITY;

-- Allow full access for authenticated/service role
CREATE POLICY "Allow all for service role" ON users FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow all for service role" ON chat_sessions FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow all for service role" ON messages FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow all for service role" ON leads FOR ALL USING (true) WITH CHECK (true);
