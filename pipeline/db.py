"""SQLite state. One row per lead; the `stage` column is the pipeline state machine."""
from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

STAGES = [
    "found",          # pulled from Places, no website
    "no_contact",     # no email: goes to a manual call/mail list (we never auto-call or auto-text)
    "queued",         # outreach drafted, waiting for approval or send window
    "contacted",      # first email sent
    "replied",        # reply received and classified
    "interested",     # wants a site
    "site_built",     # preview generated
    "invoiced",       # Stripe invoice sent
    "paid",           # invoice.paid webhook received
    "released",       # clean site + files delivered to owner
    "declined",       # said no
    "unsubscribed",   # opted out; never contact again
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
  id INTEGER PRIMARY KEY,
  place_id TEXT UNIQUE,
  name TEXT, category TEXT, address TEXT, phone TEXT, email TEXT,
  rating REAL, review_count INTEGER, maps_url TEXT,
  stage TEXT NOT NULL DEFAULT 'found',
  token TEXT UNIQUE NOT NULL,           -- unguessable id used in public links
  details TEXT DEFAULT '{}',            -- JSON: what we learned from replies
  hosting_choice TEXT DEFAULT 'undecided', -- host | transfer | undecided
  released_at TEXT,
  created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  lead_id INTEGER REFERENCES leads(id),
  direction TEXT,                       -- out | in
  kind TEXT,                            -- pitch | followup | reply | invoice_notice | release
  subject TEXT, body TEXT, to_addr TEXT, message_id TEXT,
  status TEXT,                          -- pending_approval | approved | sent | rejected | received
  classification TEXT,                  -- JSON for inbound
  created_at TEXT, sent_at TEXT
);
CREATE TABLE IF NOT EXISTS suppression (
  email TEXT PRIMARY KEY, reason TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY, lead_id INTEGER REFERENCES leads(id),
  kind TEXT DEFAULT 'build',            -- build | branding
  stripe_invoice_id TEXT UNIQUE, stripe_customer_id TEXT, amount_cents INTEGER, currency TEXT,
  status TEXT,                          -- pending_approval | sent | paid | void
  hosted_url TEXT, created_at TEXT, paid_at TEXT
);
CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY, lead_id INTEGER REFERENCES leads(id),
  stripe_subscription_id TEXT, monthly_cents INTEGER, status TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, lead_id INTEGER, type TEXT, data TEXT, created_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        for table, col, decl in [("leads", "hosting_choice", "TEXT DEFAULT 'undecided'"), ("leads", "released_at", "TEXT"),
                                 ("invoices", "stripe_customer_id", "TEXT"), ("invoices", "kind", "TEXT DEFAULT 'build'")]:
            cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        self.conn.commit()

    def set_hosting(self, lead_id: int, choice: str) -> None:
        assert choice in ("host", "transfer", "undecided"), choice
        self.conn.execute("UPDATE leads SET hosting_choice=?, updated_at=? WHERE id=?", (choice, now(), lead_id))
        self.log(lead_id, "hosting_choice", {"choice": choice})
        self.conn.commit()

    # ---- leads
    def upsert_lead(self, **f) -> int | None:
        f.setdefault("token", secrets.token_urlsafe(16))
        f["created_at"] = f["updated_at"] = now()
        cols = ",".join(f)
        q = ",".join("?" for _ in f)
        cur = self.conn.execute(f"INSERT OR IGNORE INTO leads ({cols}) VALUES ({q})", list(f.values()))
        self.conn.commit()
        return cur.lastrowid if cur.rowcount else None

    def lead(self, lead_id: int) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()

    def lead_by_token(self, token: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM leads WHERE token=?", (token,)).fetchone()

    def lead_by_email(self, email: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM leads WHERE lower(email)=lower(?)", (email,)).fetchone()

    def leads(self, stage: str | None = None) -> list[sqlite3.Row]:
        if stage:
            return self.conn.execute("SELECT * FROM leads WHERE stage=? ORDER BY id", (stage,)).fetchall()
        return self.conn.execute("SELECT * FROM leads ORDER BY id").fetchall()

    def set_stage(self, lead_id: int, stage: str) -> None:
        assert stage in STAGES, stage
        self.conn.execute("UPDATE leads SET stage=?, updated_at=? WHERE id=?", (stage, now(), lead_id))
        self.log(lead_id, "stage", {"stage": stage})
        self.conn.commit()

    def merge_details(self, lead_id: int, extra: dict) -> None:
        d = json.loads(self.lead(lead_id)["details"] or "{}")
        d.update({k: v for k, v in extra.items() if v})
        self.conn.execute("UPDATE leads SET details=?, updated_at=? WHERE id=?", (json.dumps(d), now(), lead_id))
        self.conn.commit()

    # ---- messages
    def add_message(self, **f) -> int:
        f["created_at"] = now()
        cols = ",".join(f)
        q = ",".join("?" for _ in f)
        cur = self.conn.execute(f"INSERT INTO messages ({cols}) VALUES ({q})", list(f.values()))
        self.conn.commit()
        return cur.lastrowid

    def messages(self, status: str | None = None, lead_id: int | None = None) -> list[sqlite3.Row]:
        q, a = "SELECT * FROM messages WHERE 1=1", []
        if status:
            q += " AND status=?"; a.append(status)
        if lead_id:
            q += " AND lead_id=?"; a.append(lead_id)
        return self.conn.execute(q + " ORDER BY id", a).fetchall()

    def set_message_status(self, msg_id: int, status: str) -> None:
        sent_at = now() if status == "sent" else None
        self.conn.execute("UPDATE messages SET status=?, sent_at=COALESCE(?, sent_at) WHERE id=?", (status, sent_at, msg_id))
        self.conn.commit()

    def sent_today(self) -> int:
        today = now()[:10]
        return self.conn.execute(
            "SELECT COUNT(*) FROM messages WHERE direction='out' AND status='sent' AND substr(sent_at,1,10)=?",
            (today,)).fetchone()[0]

    # ---- suppression
    def suppress(self, email: str, reason: str) -> None:
        self.conn.execute("INSERT OR IGNORE INTO suppression VALUES (lower(?),?,?)", (email, reason, now()))
        lead = self.lead_by_email(email)
        if lead:
            self.set_stage(lead["id"], "unsubscribed")
            self.conn.execute("UPDATE messages SET status='rejected' WHERE lead_id=? AND status IN ('pending_approval','approved')",
                              (lead["id"],))
        self.conn.commit()

    def is_suppressed(self, email: str) -> bool:
        return self.conn.execute("SELECT 1 FROM suppression WHERE email=lower(?)", (email,)).fetchone() is not None

    # ---- invoices
    def add_invoice(self, **f) -> int:
        f["created_at"] = now()
        cols = ",".join(f)
        q = ",".join("?" for _ in f)
        cur = self.conn.execute(f"INSERT INTO invoices ({cols}) VALUES ({q})", list(f.values()))
        self.conn.commit()
        return cur.lastrowid

    def invoice_for_lead(self, lead_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE lead_id=? AND kind='build' ORDER BY id DESC",
                                 (lead_id,)).fetchone()

    def invoice_by_stripe_id(self, sid: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE stripe_invoice_id=?", (sid,)).fetchone()

    def update_invoice(self, inv_id: int, **f) -> None:
        sets = ",".join(f"{k}=?" for k in f)
        self.conn.execute(f"UPDATE invoices SET {sets} WHERE id=?", [*f.values(), inv_id])
        self.conn.commit()

    def log(self, lead_id: int | None, type_: str, data: dict) -> None:
        self.conn.execute("INSERT INTO events (lead_id,type,data,created_at) VALUES (?,?,?,?)",
                          (lead_id, type_, json.dumps(data), now()))
        self.conn.commit()
