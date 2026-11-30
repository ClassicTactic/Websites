"""Sending and receiving email. Dry run writes .eml files to data/outbox and reads data/inbox/*.json."""
from __future__ import annotations

import email
import imaplib
import json
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from .config import Config


def build(cfg: Config, to: str, subject: str, body: str, unsubscribe_url: str | None = None,
          in_reply_to: str | None = None) -> EmailMessage:
    b = cfg["business"]
    m = EmailMessage()
    m["From"] = f'{b["sender_name"]} <{b["sender_email"]}>'
    m["To"] = to
    m["Reply-To"] = b.get("reply_to") or b["sender_email"]
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain=b["sender_email"].split("@")[-1])
    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
        m["References"] = in_reply_to
    if unsubscribe_url:
        # RFC 8058 one-click unsubscribe; Gmail/Yahoo bulk-sender rules expect this.
        m["List-Unsubscribe"] = f"<{unsubscribe_url}>, <mailto:{m['Reply-To']}?subject=unsubscribe>"
        m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m.set_content(body)
    return m


def send(cfg: Config, msg: EmailMessage) -> None:
    if cfg.dry_run:
        out = cfg.data_dir / "outbox"
        out.mkdir(parents=True, exist_ok=True)
        name = msg["Message-ID"].strip("<>").split("@")[0]
        (out / f"{name}.eml").write_bytes(bytes(msg))
        return
    with smtplib.SMTP(cfg.env("SMTP_HOST"), int(cfg.env("SMTP_PORT", "587"))) as s:
        s.starttls()
        s.login(cfg.env("SMTP_USER"), cfg.env("SMTP_PASSWORD"))
        s.send_message(msg)


def fetch_unread(cfg: Config) -> list[dict]:
    """Returns [{from, subject, body, message_id, in_reply_to}] and marks them read."""
    if cfg.dry_run:
        inbox = cfg.data_dir / "inbox"
        out = []
        for f in sorted(inbox.glob("*.json")) if inbox.exists() else []:
            out.append(json.loads(f.read_text()))
            f.rename(f.with_suffix(".done"))
        return out
    out = []
    im = imaplib.IMAP4_SSL(cfg.env("IMAP_HOST"))
    im.login(cfg.env("IMAP_USER"), cfg.env("IMAP_PASSWORD"))
    im.select("INBOX")
    _, ids = im.search(None, "UNSEEN")
    for i in ids[0].split():
        _, data = im.fetch(i, "(RFC822)")
        msg = email.message_from_bytes(data[0][1])
        part = msg.get_body(preferencelist=("plain", "html")) if hasattr(msg, "get_body") else None
        if part is None and msg.is_multipart():
            part = next((p for p in msg.walk() if p.get_content_type() == "text/plain"), None)
        body = (part or msg).get_payload(decode=True) or b""
        out.append({
            "from": parseaddr(msg.get("From", ""))[1],
            "subject": msg.get("Subject", ""),
            "body": _strip_quoted(body.decode(errors="replace")),
            "message_id": msg.get("Message-ID"),
            "in_reply_to": msg.get("In-Reply-To"),
        })
    im.logout()
    return out


def _strip_quoted(text: str) -> str:
    keep = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        keep.append(line)
    return "\n".join(keep).strip()
