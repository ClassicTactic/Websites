"""Step 4b: Stripe invoicing. Payment confirmation arrives by webhook (invoice.paid)."""
from __future__ import annotations

from . import terms
from .config import Config
from .db import DB, now


def _stripe(cfg: Config):
    import stripe
    stripe.api_key = cfg.env("STRIPE_SECRET_KEY")
    return stripe


def create_invoice(cfg: Config, db: DB, lead_id: int) -> int:
    existing = db.invoice_for_lead(lead_id)
    if existing and existing["status"] in ("pending_approval", "sent", "paid"):
        return existing["id"]
    p = cfg["pricing"]
    inv_id = db.add_invoice(lead_id=lead_id, amount_cents=p["setup_fee_cents"], currency=p["currency"],
                            status="pending_approval")
    if not cfg.approval("invoice"):
        send_invoice(cfg, db, inv_id)
    return inv_id


def send_invoice(cfg: Config, db: DB, inv_id: int) -> str:
    inv = db.conn.execute("SELECT * FROM invoices WHERE id=?", (inv_id,)).fetchone()
    lead = db.lead(inv["lead_id"])
    base = cfg["business"]["public_base_url"].rstrip("/")
    if cfg.dry_run:
        sid, cust_id = f"in_dry_{inv_id}", f"cus_dry_{lead['id']}"
        url = f"{base}/dev/pay/{sid}"
    else:
        stripe = _stripe(cfg)
        meta = {"lead_id": str(lead["id"]), "lead_token": lead["token"]}
        cust = stripe.Customer.create(name=lead["name"], email=lead["email"], metadata=meta)
        cust_id = cust.id
        si = stripe.Invoice.create(customer=cust_id, collection_method="send_invoice",
                                   days_until_due=cfg["pricing"]["invoice_days_until_due"], metadata=meta,
                                   description=f"Website design and build for {lead['name']}",
                                   footer=terms.invoice_footer(cfg, f"{base}/terms"))
        stripe.InvoiceItem.create(customer=cust_id, invoice=si.id, amount=inv["amount_cents"],
                                  currency=inv["currency"], description="Website design and build (one-time)")
        si = stripe.Invoice.finalize_invoice(si.id)
        stripe.Invoice.send_invoice(si.id)  # Stripe emails the owner a hosted payment page
        sid, url = si.id, si.hosted_invoice_url
    db.update_invoice(inv_id, stripe_invoice_id=sid, stripe_customer_id=cust_id, hosted_url=url, status="sent")
    db.set_stage(lead["id"], "invoiced")
    return url


def start_hosting_subscription(cfg: Config, db: DB, lead_id: int) -> str:
    """Monthly hosting & maintenance, billed by Stripe invoice each month (no card stored by us)."""
    existing = db.conn.execute("SELECT * FROM subscriptions WHERE lead_id=? AND status='active'", (lead_id,)).fetchone()
    if existing:
        return existing["stripe_subscription_id"]
    inv = db.invoice_for_lead(lead_id)
    monthly = cfg["pricing"]["hosting_monthly_cents"]
    if cfg.dry_run:
        sub_id = f"sub_dry_{lead_id}"
    else:
        stripe = _stripe(cfg)
        product = stripe.Product.create(name="Website hosting & maintenance")
        sub = stripe.Subscription.create(
            customer=inv["stripe_customer_id"],
            items=[{"price_data": {"currency": cfg["pricing"]["currency"], "product": product.id,
                                   "unit_amount": monthly, "recurring": {"interval": "month"}}}],
            collection_method="send_invoice", days_until_due=cfg["pricing"]["invoice_days_until_due"],
            metadata={"lead_id": str(lead_id)})
        sub_id = sub.id
    db.conn.execute("INSERT INTO subscriptions (lead_id, stripe_subscription_id, monthly_cents, status, created_at) "
                    "VALUES (?,?,?,?,?)", (lead_id, sub_id, monthly, "active", now()))
    db.conn.commit()
    db.log(lead_id, "hosting_subscription", {"id": sub_id, "monthly_cents": monthly})
    return sub_id


def parse_webhook(cfg: Config, payload: bytes, sig: str | None) -> dict:
    """Verifies the Stripe signature. Never trust an unsigned 'paid' event."""
    import stripe
    return stripe.Webhook.construct_event(payload, sig, cfg.env("STRIPE_WEBHOOK_SECRET"))


def mark_paid(cfg: Config, db: DB, stripe_invoice_id: str) -> int | None:
    inv = db.invoice_by_stripe_id(stripe_invoice_id)
    if not inv or inv["status"] == "paid":
        return None  # unknown (e.g. a monthly hosting invoice) or already handled
    db.update_invoice(inv["id"], status="paid", paid_at=now())
    db.set_stage(inv["lead_id"], "paid")
    from .delivery import on_paid
    on_paid(cfg, db, inv["lead_id"])
    return inv["lead_id"]
