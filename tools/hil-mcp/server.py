#!/usr/bin/env python3
"""rk3588-hil-mcp: FastMCP server for RK3588 UART/Power/Maskrom HIL debugging."""

from __future__ import annotations

import pathlib
import re
import sys
import uuid
from typing import Any

from mcp.server.mcpserver import MCPServer

# Support both package import and direct script invocation
if __package__ in (None, ""):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from config import load_bench_config
    from maskrom import MaskromAdapter
    from power import create_power_controller
    from safety import SafetyGate
    from serial_worker import SerialWorker, extract_exec_output
else:
    from .config import load_bench_config
    from .maskrom import MaskromAdapter
    from .power import create_power_controller
    from .safety import SafetyGate
    from .serial_worker import SerialWorker, extract_exec_output

bench = load_bench_config()
safety = SafetyGate(bench.safety)
serial_worker = SerialWorker(bench.serial)
power = create_power_controller(bench.power)
maskrom = MaskromAdapter()

mcp = MCPServer("rk3588-hil-mcp")


# ---------------------------------------------------------------------------
# Tier 0 — Autonomous (read / observe / analyze)
# ---------------------------------------------------------------------------


@mcp.tool()
def serial_list_ports() -> list[dict[str, Any]]:
    """List available serial COM ports with VID/PID/description."""
    return serial_worker.list_ports()


@mcp.tool()
def serial_open(port: str | None = None, baud: int | None = None) -> dict[str, Any]:
    """Open persistent UART session (defaults from configs/bench.yaml)."""
    return serial_worker.open(port=port, baud=baud)


@mcp.tool()
def serial_close() -> dict[str, Any]:
    """Close the active UART session and flush log files."""
    return serial_worker.close()


@mcp.tool()
def serial_status() -> dict[str, Any]:
    """Return UART connection status, ring-buffer cursor, bytes RX/TX, and boot stage."""
    return serial_worker.status()


@mcp.tool()
def serial_read(
    since_seq: int | None = None,
    tail_lines: int = 200,
    strip_ansi: bool = True,
) -> dict[str, Any]:
    """Read lines from the UART ring buffer by cursor (since_seq) or tail."""
    return serial_worker.read(since_seq=since_seq, tail_lines=tail_lines, strip_ansi=strip_ansi)


@mcp.tool()
def serial_search_log(
    pattern: str,
    context_lines: int = 3,
    limit: int = 50,
) -> dict[str, Any]:
    """Search the UART ring buffer with a case-insensitive regular expression."""
    return serial_worker.search_log(pattern=pattern, context_lines=context_lines, limit=limit)


@mcp.tool()
def serial_wait_for(
    pattern: str,
    timeout_sec: float = 30.0,
    since_seq: int | None = None,
) -> dict[str, Any]:
    """Wait until a regex pattern appears on UART or timeout expires."""
    return serial_worker.wait_for(pattern=pattern, timeout_sec=timeout_sec, since_seq=since_seq)


@mcp.tool()
def serial_analyze_boot() -> dict[str, Any]:
    """Return structured RK3588 boot report: stage, panics, probe errors, IPs, interfaces."""
    return serial_worker.analyze_boot()


@mcp.tool()
def power_status() -> dict[str, Any]:
    """Return active power controller backend and status."""
    return power.status()


@mcp.tool()
def maskrom_list_devices() -> dict[str, Any]:
    """List connected Rockchip Maskrom/Loader USB devices (read-only)."""
    return maskrom.list_devices()


# ---------------------------------------------------------------------------
# Tier 1 — Protected (user_confirmed=True required in confirm_actions mode)
# ---------------------------------------------------------------------------


@mcp.tool()
def serial_send(
    data: str,
    append_newline: bool = True,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Send text/command over UART2 (Tier 1, requires confirmation)."""
    blocked = safety.check(
        tier=1,
        action="serial_send",
        description=f"Send UART data: {data!r} (append_newline={append_newline})",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
    )
    if blocked is not None:
        return blocked
    return serial_worker.send(data=data, append_newline=append_newline)


@mcp.tool()
def uboot_interrupt_and_run(
    commands: list[str],
    timeout_sec: float = 15.0,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Interrupt U-Boot autoboot prompt ('=>') and execute commands (Tier 1)."""
    allow_netboot = all(c.strip() == "run netboot" for c in commands) and bool(commands)
    blocked = safety.check(
        tier=1,
        action="uboot_interrupt_and_run",
        description=f"Interrupt U-Boot and run commands: {commands}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
        allow_semi_auto_netboot=allow_netboot,
    )
    if blocked is not None:
        return blocked

    hit = serial_worker.wait_for(r"Hit any key to stop autoboot|^=>\s*$", timeout_sec=timeout_sec)
    if not hit.get("matched"):
        return {"ok": False, "reason": "uboot_prompt_not_seen", "details": hit}

    serial_worker.send("", append_newline=True)
    prompt = serial_worker.wait_for(r"=>\s*$", timeout_sec=5.0, since_seq=hit["next_seq"])
    if not prompt.get("matched"):
        return {"ok": False, "reason": "uboot_shell_not_reached", "details": prompt}

    outputs: list[dict[str, Any]] = []
    cursor = prompt["next_seq"]
    for cmd in commands:
        serial_worker.send(cmd, append_newline=True)
        res = serial_worker.wait_for(r"=>\s*$", timeout_sec=timeout_sec, since_seq=cursor)
        data = serial_worker.read(since_seq=cursor, strip_ansi=True)
        outputs.append({"command": cmd, "prompt_seen": res["matched"], "output": data["lines"]})
        cursor = data["next_seq"]
    return {"ok": True, "results": outputs}


@mcp.tool()
def linux_serial_exec(
    command: str,
    timeout_sec: float = 30.0,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Execute a shell command on the board Linux console over UART2 (Tier 1)."""
    blocked = safety.check(
        tier=1,
        action="linux_serial_exec",
        description=f"Execute Linux shell command over UART: {command}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
    )
    if blocked is not None:
        return blocked

    token = uuid.uuid4().hex[:8]
    start_m = f"__MCP_BEGIN_{token}__"
    end_m = f"__MCP_END_{token}__"
    cursor = serial_worker.status()["next_seq"]
    wrapped = f"echo {start_m}; {command}; echo {end_m}:$?"
    serial_worker.send(wrapped, append_newline=True)
    wait = serial_worker.wait_for(
        rf"(?:^|\s){re.escape(end_m)}:\d+",
        timeout_sec=timeout_sec,
        since_seq=cursor,
    )
    chunk = serial_worker.read(since_seq=cursor, strip_ansi=True)
    output, exit_code = extract_exec_output(chunk["lines"], start_m, end_m)
    return {
        "ok": wait.get("matched", False),
        "command": command,
        "exit_code": exit_code,
        "output": output,
    }


@mcp.tool()
def power_cycle(
    off_duration_sec: float | None = None,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Power-cycle the target board (Tier 1, requires confirmation)."""
    dur = off_duration_sec if off_duration_sec is not None else bench.power.off_duration_sec
    blocked = safety.check(
        tier=1,
        action="power_cycle",
        description=f"Power cycle board (off for {dur}s) via backend={bench.power.backend}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
        allow_semi_auto_netboot=True,
    )
    if blocked is not None:
        return blocked
    return power.cycle(off_duration_sec=dur)


@mcp.tool()
def power_set(
    state: str,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Turn board power 'on' or 'off' (Tier 1, requires confirmation)."""
    norm = state.lower().strip()
    if norm not in ("on", "off"):
        return {"allowed": False, "message": "state must be 'on' or 'off'"}
    blocked = safety.check(
        tier=1,
        action="power_set",
        description=f"Set board power {norm.upper()} via backend={bench.power.backend}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
    )
    if blocked is not None:
        return blocked
    return power.set_power(norm)


# ---------------------------------------------------------------------------
# Tier 2 — Critical (always requires confirmation + Stage 0 backup gate)
# ---------------------------------------------------------------------------


@mcp.tool()
def maskrom_backup_emmc(
    target_dir: str,
    mode: str = "bootloader",
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Backup eMMC partitions via Rockchip Maskrom (Tier 2)."""
    blocked = safety.check(
        tier=2,
        action="maskrom_backup_emmc",
        description=f"Backup eMMC ({mode}) into {target_dir}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
        require_stage0_backup=False,
    )
    if blocked is not None:
        return blocked
    return maskrom.backup_emmc(target_dir=target_dir, mode=mode)


@mcp.tool()
def flash_sd_image(
    image_path: str,
    disk_id: str,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Flash GPT image to removable microSD card (Tier 2, gated)."""
    blocked = safety.check(
        tier=2,
        action="flash_sd_image",
        description=f"Flash image {image_path} onto removable disk {disk_id}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
        require_stage0_backup=False,
    )
    if blocked is not None:
        return blocked
    return {
        "ok": False,
        "image_path": image_path,
        "disk_id": disk_id,
        "message": (
            "Safety gate passed. Execute raw disk write explicitly via Rufus/BalenaEtcher "
            "on Windows or dd on Linux after confirming target disk ID."
        ),
    }


@mcp.tool()
def maskrom_flash_emmc(
    image_path: str,
    dry_run: bool = False,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Flash image to internal eMMC via Maskrom (Tier 2, requires BACKUP_VERIFIED.json)."""
    blocked = safety.check(
        tier=2,
        action="maskrom_flash_emmc",
        description=f"FLASH INTERNAL eMMC with {image_path}",
        dry_run=dry_run,
        user_confirmed=user_confirmed,
        require_stage0_backup=True,
    )
    if blocked is not None:
        return blocked
    return maskrom.flash_emmc(image_path=image_path)


if __name__ == "__main__":
    mcp.run()
