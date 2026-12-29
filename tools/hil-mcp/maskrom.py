"""Rockchip Maskrom / Loader adapter wrapper."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
from typing import Any


class MaskromAdapter:
    """Thin wrapper around upgrade_tool / rkdeveloptool for Tier 0/2 operations."""

    def __init__(self) -> None:
        self.tool = self._detect_tool()

    @staticmethod
    def _detect_tool() -> str | None:
        for name in ("upgrade_tool", "rkdeveloptool", "RKDevTool"):
            found = shutil.which(name)
            if found:
                return found
        return None

    def list_devices(self) -> dict[str, Any]:
        if not self.tool:
            return {
                "tool_found": False,
                "devices": [],
                "message": (
                    "No Rockchip flashing tool found on PATH (upgrade_tool, "
                    "rkdeveloptool, or RKDevTool)."
                ),
            }
        arg = "LD" if pathlib.Path(self.tool).stem.lower() == "upgrade_tool" else "ld"
        proc = subprocess.run(
            [self.tool, arg],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return {
            "tool_found": True,
            "tool": self.tool,
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }

    def backup_emmc(self, target_dir: str, mode: str = "bootloader") -> dict[str, Any]:
        if not self.tool:
            return {
                "ok": False,
                "message": "Maskrom tool not found on PATH; cannot run backup automatically.",
            }
        out = pathlib.Path(target_dir)
        out.mkdir(parents=True, exist_ok=True)
        return {
            "ok": False,
            "tool": self.tool,
            "target_dir": str(out),
            "mode": mode,
            "message": (
                "Automated Maskrom dump command is ready to be executed manually "
                "for your specific tool version (verify sectors before running)."
            ),
        }

    def flash_emmc(self, image_path: str) -> dict[str, Any]:
        if not self.tool:
            return {
                "ok": False,
                "message": "Maskrom tool not found on PATH.",
            }
        img = pathlib.Path(image_path)
        if not img.is_file():
            return {"ok": False, "message": f"Image not found: {img}"}
        return {
            "ok": False,
            "tool": self.tool,
            "image_path": str(img),
            "message": (
                "Safety gate passed, but automatic raw eMMC flashing is disabled "
                "until Maskrom sector table is confirmed on bench."
            ),
        }
