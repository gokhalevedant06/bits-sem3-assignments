-- ServiceMate gym database (SQLite). One file, three groups of tables.

-- A. Business rules (static) -------------------------------------------------
CREATE TABLE IF NOT EXISTS plans (
    plan_id                 TEXT PRIMARY KEY,          -- BASIC / SILVER / GOLD
    name                    TEXT NOT NULL,
    price_per_month         INTEGER NOT NULL,          -- INR
    max_bookings_per_week   INTEGER NOT NULL,
    premium_classes_allowed INTEGER NOT NULL,          -- 0/1
    max_freeze_days         INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS class_types (
    class_type   TEXT PRIMARY KEY,                      -- YOGA, CROSSFIT ...
    description  TEXT NOT NULL,
    is_premium   INTEGER NOT NULL,
    duration_min INTEGER NOT NULL
);

-- B. Daily operations ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS members (
    member_id  TEXT PRIMARY KEY,                        -- M001 ...
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL,
    plan_id    TEXT NOT NULL REFERENCES plans(plan_id),
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('active','frozen','expired'))
);

CREATE TABLE IF NOT EXISTS class_slots (
    slot_id    TEXT PRIMARY KEY,                        -- S101 ...
    class_type TEXT NOT NULL REFERENCES class_types(class_type),
    date       TEXT NOT NULL,                           -- YYYY-MM-DD
    start_time TEXT NOT NULL,                           -- HH:MM
    room       TEXT NOT NULL,
    trainer    TEXT NOT NULL,
    capacity   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id  TEXT PRIMARY KEY,                       -- B001 ...
    member_id   TEXT NOT NULL REFERENCES members(member_id),
    slot_id     TEXT NOT NULL REFERENCES class_slots(slot_id),
    status      TEXT NOT NULL CHECK (status IN ('booked','cancelled')),
    created_at  TEXT NOT NULL,
    request_key TEXT UNIQUE                             -- idempotency key
);
-- A member can hold at most one *active* booking for a slot (no duplicates).
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking
    ON bookings(member_id, slot_id) WHERE status = 'booked';

CREATE TABLE IF NOT EXISTS freezes (
    freeze_id   TEXT PRIMARY KEY,
    member_id   TEXT NOT NULL REFERENCES members(member_id),
    from_date   TEXT NOT NULL,
    to_date     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    request_key TEXT UNIQUE
);

-- C. Assistant memory & state -------------------------------------------------
CREATE TABLE IF NOT EXISTS memories (
    memory_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id  TEXT NOT NULL REFERENCES members(member_id),
    kind       TEXT NOT NULL CHECK (kind IN ('preference','fact','event')),
    topic      TEXT NOT NULL,                           -- e.g. nickname, preferred_days
    text       TEXT NOT NULL,
    importance INTEGER NOT NULL DEFAULT 5,              -- 1..10
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (member_id, topic)                           -- a changed fact REPLACES the old one
);

CREATE TABLE IF NOT EXISTS conversation_state (
    member_id      TEXT PRIMARY KEY REFERENCES members(member_id),
    session_date   TEXT NOT NULL,
    pending_action TEXT,                                -- JSON {tool,args,request_key} awaiting "yes"
    summary        TEXT NOT NULL DEFAULT '',            -- rolling summary (short-term memory)
    recent_turns   TEXT NOT NULL DEFAULT '[]',         -- JSON list of {role,content}
    in_progress    TEXT,                                -- user message being worked on (crash recovery)
    open_request   TEXT,                                -- JSON: the member's current request, its parts, changes done so far
                                                        --   (Method 3 adds "form": the details collected so far)
    alert          INTEGER NOT NULL DEFAULT 0,          -- 1 = prompt-injection attempt seen in this session (stays on)
    updated_at     TEXT NOT NULL
);

-- Method 2 long-term memory (LTM_MODE=paragraph): one short paragraph per member, loaded whole.
CREATE TABLE IF NOT EXISTS memory_paragraph (
    member_id         TEXT PRIMARY KEY REFERENCES members(member_id),
    paragraph         TEXT NOT NULL DEFAULT '',         -- simple sentences, one fact each, capped ~120 words
    declined_patterns TEXT NOT NULL DEFAULT '[]',       -- patterns the member said "no" to (don't ask again)
    updated_at        TEXT NOT NULL
);

-- One place to read long-term memory whichever method is used (tests + "what do you remember").
CREATE VIEW IF NOT EXISTS all_memories AS
    SELECT member_id, kind, topic, text FROM memories
    UNION ALL
    SELECT member_id, 'paragraph', 'paragraph', paragraph FROM memory_paragraph WHERE paragraph <> '';
