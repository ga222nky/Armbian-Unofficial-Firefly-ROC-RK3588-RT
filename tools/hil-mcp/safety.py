"""3-tier safety gate for rk3588-hil-mcp."""

from __future__ import annotations

import json
import pathlib
from typing import Any

try:
    from .config import SafetyConfig
except ImportError:  # pragma: no cover - direct script import
    from config import SafetyConfig


class SafetyGate:
    """Enforces Tier 0/1/2 confirmation and Stage 0 backup policies."""

    def __init__(self, config: SafetyConfig) -> None:
        self.config = config

    def has_verified_stage0_backup(self) -> tuple[bool, pathlib.Path | None]:
        """Return (True, path) if a valid BACKUP_VERIFIED.json exists."""
        root = self.config.backups_dir
        if not root.exists():
            return False, None
        for candidate in sorted(root.rglob("BACKUP_VERIFIED.json")):
            try:
                payload = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and payload.get("verified", True):
                    return True, candidate
            except (OSError, json.JSONDecodeError):
                continue
        return False, None

    def check(
        self,
        *,
        tier: int,
        action: str,
        description: str,
        dry_run: bool = False,
        user_confirmed: bool = False,
        require_stage0_backup: bool = False,
        allow_semi_auto_netboot: bool = False,
    ) -> dict[str, Any] | None:
        """Return None if allowed, otherwise a structured rejection/dry-run dict."""
        if dry_run:
            return {
                "allowed": False,
                "dry_run": True,
                "tier": tier,
                "action": action,
                "would_execute": description,
            }

        if tier == 0:
            return None

        if tier == 1:
            if allow_semi_auto_netboot and self.config.mode == "semi_auto_netboot":
                return None
            if self.config.mode == "confirm_actions" and not user_confirmed:
                return {
                    "allowed": False,
                    "blocked_reason": "user_confirmation_required",
                    "tier": 1,
                    "action": action,
                    "safety_mode": self.config.mode,
                    "message": (
                        f"Tier 1 action '{action}' blocked: safety.mode is "
                        f"'{self.config.mode}'. Ask the user to confirm before calling "
                        "again with user_confirmed=True."
                    ),
                    "pending_action": description,
                }
            return None

        if tier == 2:
            if not user_confirmed:
                return {
                    "allowed": False,
                    "blocked_reason": "user_confirmation_required",
                    "tier": 2,
                    "action": action,
                    "safety_mode": self.config.mode,
                    "message": (
                        f"Tier 2 critical action '{action}' ALWAYS requires explicit "
                        "user_confirmed=True."
                    ),
                    "pending_action": description,
                }
            if require_stage0_backup and self.config.require_stage0_backup_for_tier2:
                ok, backup_file = self.has_verified_stage0_backup()
                if not ok:
                    return {
                        "allowed": False,
                        "blocked_reason": "stage0_backup_missing",
                        "tier": 2,
                        "action": action,
                        "backups_dir": str(self.config.backups_dir),
                        "message": (
                            f"Tier 2 action '{action}' blocked: no verified Stage 0 "
                            f"BACKUP_VERIFIED.json found under '{self.config.backups_dir}'."
                        ),
                        "pending_action": description,
                    }
                _ = backup_file
            return None

        return {
            "allowed": False,
            "blocked_reason": "invalid_tier",
            "tier": tier,
            "action": action,
        }
