from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


@dataclass
class Config:
    raw: dict[str, Any]
    data_dir: Path = field(default_factory=lambda: ROOT / "data")

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    @property
    def dry_run(self) -> bool:
        return bool(self.raw.get("dry_run", True))

    def approval(self, gate: str) -> bool:
        # Missing config means the gate is ON.
        return bool(self.raw.get("approvals", {}).get(gate, True))

    @staticmethod
    def env(name: str, default: str | None = None) -> str | None:
        return os.environ.get(name, default)

    def validate_for_live(self) -> list[str]:
        """Problems that must be fixed before dry_run can be turned off."""
        problems = []
        b = self.raw.get("business", {})
        if not b.get("physical_address"):
            problems.append("business.physical_address is required by CAN-SPAM for live email.")
        if not b.get("sender_email") or "yourdomain" in b.get("sender_email", ""):
            problems.append("business.sender_email must be a real address you control.")
        c = self.raw.get("search", {}).get("center", {})
        if not c or (c.get("lat") == 0 and c.get("lng") == 0):
            problems.append("search.center is not set.")
        for var in ["ANTHROPIC_API_KEY", "GOOGLE_MAPS_API_KEY", "STRIPE_SECRET_KEY",
                    "STRIPE_WEBHOOK_SECRET", "SMTP_USER", "SMTP_PASSWORD", "IMAP_USER", "IMAP_PASSWORD"]:
            if not os.environ.get(var):
                problems.append(f"{var} is not set in .env.")
        return problems


def load_config(path: str | Path | None = None, data_dir: str | Path | None = None) -> Config:
    _load_dotenv(ROOT / ".env")
    p = Path(path) if path else ROOT / "config.yaml"
    if not p.exists():
        p = ROOT / "config.example.yaml"
    cfg = Config(raw=yaml.safe_load(p.read_text()))
    if data_dir:
        cfg.data_dir = Path(data_dir)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    return cfg
