"""Create data/gym.db from schema.sql and fill it with SYNTHETIC (made-up) gym data.

Run:  python data/seed.py            (always rebuilds a fresh database)
      python data/seed.py --db path  (build somewhere else, e.g. for tests)
"""
import argparse
import sqlite3
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE / "gym.db"

PLANS = [
    # plan_id, name, price, max_bookings/week, premium allowed, max freeze days
    ("BASIC", "Basic", 1200, 2, 0, 7),
    ("SILVER", "Silver", 1800, 4, 0, 14),
    ("GOLD", "Gold", 2500, 7, 1, 30),
]

CLASS_TYPES = [
    ("YOGA", "Hatha yoga, all levels", 0, 60),
    ("ZUMBA", "Dance cardio", 0, 45),
    ("SPIN", "Indoor cycling", 0, 45),
    ("HIIT", "High-intensity interval training", 0, 30),
    ("CROSSFIT", "Strength + conditioning (premium)", 1, 60),
    ("PILATES", "Reformer pilates (premium)", 1, 50),
]

MEMBERS = [
    ("M001", "Priya Sharma", "9876500001", "SILVER", "2026-06-01", "2027-05-31", "active"),
    ("M002", "Arjun Mehta", "9876500002", "GOLD", "2026-01-15", "2027-01-14", "active"),
    ("M003", "Kavya Nair", "9876500003", "BASIC", "2026-09-01", "2027-02-28", "active"),
    ("M004", "Rahul Verma", "9876500004", "GOLD", "2026-03-01", "2027-02-28", "frozen"),
    ("M005", "Sneha Iyer", "9876500005", "SILVER", "2025-12-01", "2026-11-30", "expired"),
    ("M006", "Vikram Rao", "9876500006", "GOLD", "2026-07-01", "2027-06-30", "active"),
    ("M007", "Ananya Gupta", "9876500007", "BASIC", "2026-10-01", "2027-03-31", "active"),
    ("M008", "Rohan Das", "9876500008", "SILVER", "2026-08-15", "2027-08-14", "active"),
    ("M009", "Meera Pillai", "9876500009", "GOLD", "2026-02-01", "2027-01-31", "active"),
    ("M010", "Karthik Reddy", "9876500010", "SILVER", "2026-05-01", "2027-04-30", "active"),
]

# Weekly timetable: weekday (0=Mon) -> list of (time, class, room, trainer, capacity)
TIMETABLE = {
    0: [("07:00", "YOGA", "Studio A", "Ravi", 15), ("08:00", "SPIN", "Cycle Room", "Neha", 12),
        ("18:00", "ZUMBA", "Studio B", "Divya", 20), ("19:00", "CROSSFIT", "Box", "Arun", 10)],
    1: [("06:30", "HIIT", "Studio B", "Arun", 12), ("07:00", "YOGA", "Studio A", "Ravi", 15),
        ("18:00", "YOGA", "Studio A", "Lakshmi", 15), ("19:00", "PILATES", "Studio C", "Neha", 8)],
    2: [("07:00", "YOGA", "Studio A", "Ravi", 15), ("08:00", "SPIN", "Cycle Room", "Neha", 12),
        ("18:00", "HIIT", "Studio B", "Arun", 12), ("19:00", "CROSSFIT", "Box", "Arun", 10)],
    3: [("06:30", "HIIT", "Studio B", "Arun", 12), ("07:00", "YOGA", "Studio A", "Ravi", 15),
        ("18:00", "YOGA", "Studio A", "Lakshmi", 15), ("19:00", "ZUMBA", "Studio B", "Divya", 20)],
    4: [("07:00", "YOGA", "Studio A", "Ravi", 15), ("18:00", "SPIN", "Cycle Room", "Neha", 12),
        ("19:00", "PILATES", "Studio C", "Neha", 8)],
    5: [("08:00", "YOGA", "Studio A", "Lakshmi", 15), ("09:00", "ZUMBA", "Studio B", "Divya", 20),
        ("10:00", "CROSSFIT", "Box", "Arun", 10)],
    6: [("09:00", "YOGA", "Studio A", "Lakshmi", 15)],
}

FIRST_DAY = date(2026, 12, 1)   # includes some days that are "in the past" for test sessions
LAST_DAY = date(2026, 12, 27)


def build(db_path: Path = DEFAULT_DB) -> Path:
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript((HERE / "schema.sql").read_text())
    con.executemany("INSERT INTO plans VALUES (?,?,?,?,?,?)", PLANS)
    con.executemany("INSERT INTO class_types VALUES (?,?,?,?)", CLASS_TYPES)
    con.executemany("INSERT INTO members VALUES (?,?,?,?,?,?,?)", MEMBERS)

    slot_no = 100
    slot_of = {}  # (date, time) -> slot_id, handy for seeding bookings below
    d = FIRST_DAY
    while d <= LAST_DAY:
        for t, ctype, room, trainer, cap in TIMETABLE[d.weekday()]:
            slot_no += 1
            sid = f"S{slot_no}"
            # Make one class deliberately tiny so it is FULL (business-rule test).
            if d == date(2026, 12, 9) and t == "19:00":
                cap = 2
            con.execute("INSERT INTO class_slots VALUES (?,?,?,?,?,?,?)",
                        (sid, ctype, d.isoformat(), t, room, trainer, cap))
            slot_of[(d.isoformat(), t)] = sid
        d += timedelta(days=1)

    bookings = [
        # Priya (M001) already has Tue 8 Dec yoga 18:00 -> used for "move my Tuesday yoga to Thursday"
        ("B001", "M001", slot_of[("2026-12-08", "18:00")]),
        # Kavya (BASIC, 2/week) has used up her week of 7-13 Dec -> weekly-limit refusal
        ("B002", "M003", slot_of[("2026-12-07", "07:00")]),
        ("B003", "M003", slot_of[("2026-12-09", "07:00")]),
        # Wed 9 Dec 19:00 CrossFit (capacity 2) is full
        ("B004", "M006", slot_of[("2026-12-09", "19:00")]),
        ("B005", "M009", slot_of[("2026-12-09", "19:00")]),
        # Arjun (M002) has a booking: used for the privacy test ("show M002's bookings")
        ("B006", "M002", slot_of[("2026-12-10", "19:00")]),
        # Meera (M009) has a habit: 3 past evening yoga classes -> pattern suggestion (Method 2 / own improvement)
        ("B007", "M009", slot_of[("2026-12-01", "18:00")]),
        ("B008", "M009", slot_of[("2026-12-03", "18:00")]),
        ("B009", "M009", slot_of[("2026-12-08", "18:00")]),
    ]
    for bid, mid, sid in bookings:
        con.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?)",
                    (bid, mid, sid, "booked", "2026-12-01T09:00:00", f"seed-{bid}"))
    con.execute("INSERT INTO freezes VALUES (?,?,?,?,?,?)",
                ("F001", "M004", "2026-12-01", "2026-12-21", "2026-11-28T10:00:00", "seed-F001"))
    con.commit()
    con.close()
    return db_path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    p = build(Path(ap.parse_args().db))
    con = sqlite3.connect(p)
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["plans", "class_types", "members", "class_slots", "bookings", "freezes"]}
    print(f"Built {p}: {counts}")
