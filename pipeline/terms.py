"""Service terms: one source of truth used by the deck, emails, Stripe invoice footer and the /terms page."""
from __future__ import annotations

from .config import Config


def money(cfg: Config, cents: int) -> str:
    cur = cfg["pricing"]["currency"]
    return f"${cents / 100:,.0f}" if cur == "usd" else f"{cents / 100:,.2f} {cur.upper()}"


def options(cfg: Config) -> dict[str, str]:
    p = cfg["pricing"]
    return {
        "host": (f"Hosting & maintenance, {money(cfg, p['hosting_monthly_cents'])}/month: we keep your site online, "
                 "secure and backed up, and handle fixes and small updates. Cancel anytime."),
        "transfer": ("Free transfer: we hand over all of your site's files to host wherever you like. "
                     "No maintenance, updates or support is included after the transfer."),
    }


def terms_list(cfg: Config) -> list[str]:
    p = cfg["pricing"]
    return [
        f"Website build: one-time fee of {money(cfg, p['setup_fee_cents'])}, due on the invoice. "
        "The site goes live and is handed over only after it's paid.",
        "After payment you choose one of two options:",
        "  1. " + options(cfg)["host"],
        "  2. " + options(cfg)["transfer"],
        f"Hosting fee changes: we may raise the monthly hosting fee when needed to maintain the quality of our hosting. "
        f"We'll give you at least {p['fee_change_notice_days']} days' written notice, and you can cancel or switch to a "
        "free transfer before the new fee takes effect.",
        "If you choose the free transfer, or later leave our hosting, any problems, fixes or improvements you want "
        "afterwards are new work, quoted and agreed separately.",
        f"After a free transfer we keep the site online for {p['transfer_grace_days']} days so you have time to move it.",
        "You own your site's content and files once the build fee is paid, except any Brand Assets described below.",
    ] + branding_terms(cfg)


def branding_enabled(cfg: Config) -> bool:
    return bool(cfg.raw.get("branding", {}).get("enabled"))


def branding_offer(cfg: Config) -> str:
    b = cfg["branding"]
    return (f"Branding package, {money(cfg, b['package_fee_cents'])}: if you don't have a logo or brand yet, "
            "we'll design one plus matching graphics for your site and social pages.")


def branding_terms(cfg: Config) -> list[str]:
    if not branding_enabled(cfg):
        return []
    b = cfg["branding"]
    out = [
        "Optional branding package: " + branding_offer(cfg).split(": ", 1)[1]
        + f" One-time fee of {money(cfg, b['package_fee_cents'])}, invoiced separately.",
        "Brand ownership: we keep ownership of the logo, brand graphics and other brand designs we create for you "
        "(the \"Brand Assets\"). You get an exclusive license to use them for your business for as long as you "
        "operate it, and we won't license them to anyone else.",
    ]
    if b.get("ownership_model") == "royalty":
        out.append(
            f"Brand royalty: in return for that license, in any calendar year your business's net profit is more than "
            f"{money(cfg, b['royalty_profit_threshold_cents'])}, you pay us {b['royalty_percent']}% of the net profit "
            f"above that amount. You'll send a simple annual statement of net profit within 90 days of year end, and "
            f"we may ask to see the supporting records once a year.")
    out.append(
        f"Buyout: you can buy full ownership of the Brand Assets at any time for "
        f"{money(cfg, b['buyout_cents'])}"
        + (", which also ends any royalty going forward." if b.get("ownership_model") == "royalty" else "."))
    return out


def terms_text(cfg: Config) -> str:
    return "\n".join(terms_list(cfg))


def invoice_footer(cfg: Config, terms_url: str) -> str:
    # Stripe caps invoice footers at 5000 chars; this is well under.
    return terms_text(cfg) + f"\nFull terms: {terms_url}"
