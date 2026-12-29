"""Configuration loader for rk3588-hil-mcp."""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field
from typing import Any

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


@dataclass
class SerialConfig:
    port: str = "COM3"
    baud: int = 1500000
    data_bits: int = 8
    parity: str = "N"
    stop_bits: int = 1
    rtscts: bool = False
    ring_buffer_lines: int = 50000
    log_dir: pathlib.Path = field(default_factory=lambda: REPO_ROOT / "logs" / "serial")


@dataclass
class PowerConfig:
    backend: str = "manual"
    off_duration_sec: float = 3.0
    usb_relay_port: str = ""
    usb_relay_protocol: str = "lcus"
    http_url_on: str = ""
    http_url_off: str = ""
    http_url_status: str = ""


@dataclass
class SafetyConfig:
    mode: str = "confirm_actions"
    require_stage0_backup_for_tier2: bool = True
    backups_dir: pathlib.Path = field(default_factory=lambda: REPO_ROOT / "backups" / "factory")
    allow_autonomous_tiers: list[int] = field(default_factory=lambda: [0])


@dataclass
class BenchConfig:
    serial: SerialConfig = field(default_factory=SerialConfig)
    power: PowerConfig = field(default_factory=PowerConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    config_path: pathlib.Path | None = None


def _resolve_path(value: str | pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(value)
    return p if p.is_absolute() else (REPO_ROOT / p)


def load_bench_config(path: str | pathlib.Path | None = None) -> BenchConfig:
    """Load bench.yaml from explicit path, RK3588_BENCH_CONFIG, or repo defaults."""
    candidates: list[pathlib.Path] = []
    if path is not None:
        candidates.append(pathlib.Path(path))
    env_path = os.environ.get("RK3588_BENCH_CONFIG")
    if env_path:
        candidates.append(pathlib.Path(env_path))
    candidates.extend([
        REPO_ROOT / "configs" / "bench.yaml",
        REPO_ROOT / "configs" / "bench.yaml.example",
    ])

    selected: pathlib.Path | None = None
    for cand in candidates:
        if cand.is_file():
            selected = cand
            break

    data: dict[str, Any] = {}
    if selected is not None:
        loaded = yaml.safe_load(selected.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded

    s = data.get("serial") or {}
    p = data.get("power") or {}
    relay = p.get("usb_relay") or {}
    smart = p.get("http_smartplug") or {}
    sf = data.get("safety") or {}

    return BenchConfig(
        serial=SerialConfig(
            port=str(s.get("port", "COM3")),
            baud=int(s.get("baud", 1500000)),
            data_bits=int(s.get("data_bits", 8)),
            parity=str(s.get("parity", "N")),
            stop_bits=int(s.get("stop_bits", 1)),
            rtscts=bool(s.get("rtscts", False)),
            ring_buffer_lines=int(s.get("ring_buffer_lines", 50000)),
            log_dir=_resolve_path(s.get("log_dir", "logs/serial")),
        ),
        power=PowerConfig(
            backend=str(p.get("backend", "manual")),
            off_duration_sec=float(p.get("off_duration_sec", 3)),
            usb_relay_port=str(relay.get("port", "")),
            usb_relay_protocol=str(relay.get("protocol", "lcus")),
            http_url_on=str(smart.get("url_on", "")),
            http_url_off=str(smart.get("url_off", "")),
            http_url_status=str(smart.get("url_status", "")),
        ),
        safety=SafetyConfig(
            mode=str(sf.get("mode", "confirm_actions")),
            require_stage0_backup_for_tier2=bool(sf.get("require_stage0_backup_for_tier2", True)),
            backups_dir=_resolve_path(sf.get("backups_dir", "backups/factory")),
            allow_autonomous_tiers=[int(x) for x in sf.get("allow_autonomous_tiers", [0])],
        ),
        config_path=selected,
    )
