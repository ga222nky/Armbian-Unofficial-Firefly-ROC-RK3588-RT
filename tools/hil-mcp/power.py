"""Power controller abstraction (manual / usb_relay / http_smartplug)."""

from __future__ import annotations

import abc
import time
import urllib.request
from typing import Any

import serial

try:
    from .config import PowerConfig
except ImportError:  # pragma: no cover - direct script import
    from config import PowerConfig


class PowerController(abc.ABC):
    def __init__(self, config: PowerConfig) -> None:
        self.config = config

    @abc.abstractmethod
    def status(self) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def set_power(self, state: str) -> dict[str, Any]:
        raise NotImplementedError

    def cycle(self, off_duration_sec: float | None = None) -> dict[str, Any]:
        duration = off_duration_sec if off_duration_sec is not None else self.config.off_duration_sec
        off_res = self.set_power("off")
        time.sleep(max(0.1, duration))
        on_res = self.set_power("on")
        return {"cycled": True, "off_duration_sec": duration, "off": off_res, "on": on_res}


class ManualPowerController(PowerController):
    def status(self) -> dict[str, Any]:
        return {"backend": "manual", "state": "unknown", "automated": False}

    def set_power(self, state: str) -> dict[str, Any]:
        return {
            "backend": "manual",
            "automated": False,
            "requested_state": state,
            "instruction": f"Please manually turn board power {state.upper()}.",
        }

    def cycle(self, off_duration_sec: float | None = None) -> dict[str, Any]:
        duration = off_duration_sec if off_duration_sec is not None else self.config.off_duration_sec
        return {
            "backend": "manual",
            "automated": False,
            "off_duration_sec": duration,
            "instruction": (
                f"Please manually unplug board power, wait {duration:.0f}s, "
                "and reconnect power to capture boot log."
            ),
        }


class UsbRelayPowerController(PowerController):
    """LCUS-1 / CH340 USB relay serial protocol."""

    CMD_ON = bytes([0xA0, 0x01, 0x01, 0xA2])
    CMD_OFF = bytes([0xA0, 0x01, 0x00, 0xA1])

    def status(self) -> dict[str, Any]:
        return {
            "backend": "usb_relay",
            "port": self.config.usb_relay_port,
            "protocol": self.config.usb_relay_protocol,
            "automated": bool(self.config.usb_relay_port),
        }

    def set_power(self, state: str) -> dict[str, Any]:
        if not self.config.usb_relay_port:
            raise RuntimeError("power.usb_relay.port is empty in bench.yaml")
        cmd = self.CMD_ON if state == "on" else self.CMD_OFF
        with serial.Serial(self.config.usb_relay_port, 9600, timeout=1.0) as relay:
            relay.write(cmd)
            relay.flush()
        return {"backend": "usb_relay", "port": self.config.usb_relay_port, "state": state}


class HttpSmartPlugPowerController(PowerController):
    """Local LAN smart plug (Tasmota / Shelly HTTP GET endpoint)."""

    def _get(self, url: str) -> str:
        with urllib.request.urlopen(url, timeout=5.0) as resp:
            return resp.read().decode("utf-8", errors="replace")[:500]

    def status(self) -> dict[str, Any]:
        if not self.config.http_url_status:
            return {"backend": "http_smartplug", "automated": False, "configured": False}
        body = self._get(self.config.http_url_status)
        return {"backend": "http_smartplug", "automated": True, "response": body}

    def set_power(self, state: str) -> dict[str, Any]:
        url = self.config.http_url_on if state == "on" else self.config.http_url_off
        if not url:
            raise RuntimeError(f"power.http_smartplug.url_{state} is empty in bench.yaml")
        body = self._get(url)
        return {"backend": "http_smartplug", "state": state, "response": body}


def create_power_controller(config: PowerConfig) -> PowerController:
    backend = config.backend.lower().strip()
    if backend == "usb_relay":
        return UsbRelayPowerController(config)
    if backend == "http_smartplug":
        return HttpSmartPlugPowerController(config)
    return ManualPowerController(config)
