"""Deterministic RK3588 boot-stage analyzer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

STAGES = ("IDLE", "DDR", "SPL", "BL31", "UBOOT", "KERNEL", "SYSTEMD", "LOGIN")

STAGE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("DDR", re.compile(r"(DDR\s+[Vv]\d|DDR\s+Version|LPDDR[45]|dfs DDR)", re.I)),
    ("SPL", re.compile(r"(U-Boot SPL|Trying to boot from MMC|spl:\s+partition)", re.I)),
    ("BL31", re.compile(r"(NOTICE:\s+BL31:|INFO:\s+Preloader serial:)", re.I)),
    ("UBOOT", re.compile(r"(U-Boot\s+20\d\d\.|Hit any key to stop autoboot|^=>\s*$)", re.I)),
    ("KERNEL", re.compile(r"(Starting kernel\s*\.\.\.|Linux version \d+\.\d+|Booting Linux on physical CPU)", re.I)),
    ("SYSTEMD", re.compile(r"(systemd\[\d+\]:|Starting systemd-udevd|\[  OK  \] Started)", re.I)),
    ("LOGIN", re.compile(r"(\blogin:\s*$|root@[^\s:#]+:[^\n#]*#\s*$|\(initramfs\))", re.I)),
]

PANIC_RE = re.compile(r"(Kernel panic|Unable to handle kernel|Internal error:\s*Oops|BUG:)", re.I)
PROBE_ERR_RE = re.compile(r"(probe of .+ failed|failed to initialize host|can't get clock|no regulator .+ found)", re.I)
ALERT_RE = re.compile(r"(ALERT!\s+.+does not exist|Gave up waiting for root)", re.I)
WARN_RE = re.compile(r"(supply .+ not found|PCIe Link Fail|error -\w+)", re.I)
IP_RE = re.compile(r"\b(?:10|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b")
IFACE_RE = re.compile(r"\b(end\d+|eth\d+|enP\dp\d+s\d+|wlx[0-9a-f]{12}|wlan\d+)\b")


@dataclass
class BootReport:
    stage: str = "IDLE"
    stage_timestamps: dict[str, str] = field(default_factory=dict)
    panics: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    probe_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ip_addresses: set[str] = field(default_factory=set)
    network_interfaces: set[str] = field(default_factory=set)
    lines_seen: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "stage_timestamps": dict(self.stage_timestamps),
            "lines_seen": self.lines_seen,
            "panics": self.panics[-30:],
            "alerts": self.alerts[-30:],
            "probe_errors": self.probe_errors[-40:],
            "warnings": self.warnings[-40:],
            "ip_addresses": sorted(self.ip_addresses),
            "network_interfaces": sorted(self.network_interfaces),
        }


class BootAnalyzer:
    """Tracks RK3588 boot progression and extracts diagnostic events."""

    def __init__(self) -> None:
        self.report = BootReport()

    def reset(self) -> None:
        self.report = BootReport()

    def feed_line(self, line: str, timestamp: str = "") -> str:
        self.report.lines_seen += 1
        current_idx = STAGES.index(self.report.stage)
        for stage_name, pat in STAGE_PATTERNS:
            if pat.search(line):
                idx = STAGES.index(stage_name)
                if idx >= current_idx:
                    self.report.stage = stage_name
                    current_idx = idx
                self.report.stage_timestamps.setdefault(stage_name, timestamp)
                break

        if PANIC_RE.search(line):
            self.report.panics.append(line)
        elif ALERT_RE.search(line):
            self.report.alerts.append(line)
        elif PROBE_ERR_RE.search(line):
            self.report.probe_errors.append(line)
        elif WARN_RE.search(line):
            self.report.warnings.append(line)

        for ip in IP_RE.findall(line):
            self.report.ip_addresses.add(ip)
        for iface in IFACE_RE.findall(line):
            self.report.network_interfaces.add(iface)

        return self.report.stage
