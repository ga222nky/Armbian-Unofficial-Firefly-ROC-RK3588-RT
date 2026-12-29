"""Background UART reader with thread-safe ring buffer and session logging."""

from __future__ import annotations

import collections
import datetime as dt
import pathlib
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import serial
from serial.tools import list_ports

try:
    from .boot_analyzer import BootAnalyzer
    from .config import SerialConfig
except ImportError:  # pragma: no cover - direct script import
    from boot_analyzer import BootAnalyzer
    from config import SerialConfig

ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|P[^\x1b]*\x1b\\|[@-Z\\-_])"
)


def strip_ansi_codes(text: str) -> str:
    return ANSI_RE.sub("", text).replace("\r", "")


def extract_exec_output(
    lines: list[dict[str, Any]],
    start_m: str,
    end_m: str,
) -> tuple[str, int | None]:
    output_lines: list[str] = []
    inside = False
    exit_code: int | None = None
    end_re = re.compile(rf"(?:^|\s){re.escape(end_m)}:(\d+)\b")
    for item in lines:
        raw_text = item["text"]
        text = raw_text.strip()
        # Skip echoed wrapped command line
        if f"echo {start_m}" in text and f"echo {end_m}:" in text:
            continue
        if not inside:
            if text == start_m or text.endswith(start_m):
                inside = True
            continue
        m = end_re.search(text)
        if m:
            exit_code = int(m.group(1))
            prefix = text[: m.start()].rstrip()
            if prefix:
                output_lines.append(prefix)
            break
        output_lines.append(raw_text)
    return "\n".join(output_lines), exit_code


@dataclass(frozen=True)
class LogEntry:
    seq: int
    ts: str
    raw: str
    clean: str


class SerialWorker:
    """Manages a persistent pyserial connection and 50k-line ring buffer."""

    def __init__(self, config: SerialConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._buffer: collections.deque[LogEntry] = collections.deque(
            maxlen=config.ring_buffer_lines
        )
        self._next_seq = 1
        self._bytes_rx = 0
        self._bytes_tx = 0
        self._ser: serial.Serial | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._raw_file: Any = None
        self._clean_file: Any = None
        self._log_path: pathlib.Path | None = None
        self._raw_path: pathlib.Path | None = None
        self._partial = bytearray()
        self._analyzer = BootAnalyzer()
        self._last_error: str | None = None

    @staticmethod
    def list_ports() -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for p in sorted(list_ports.comports(), key=lambda x: x.device):
            result.append({
                "device": p.device,
                "description": p.description,
                "hwid": p.hwid,
                "vid": f"0x{p.vid:04x}" if p.vid is not None else None,
                "pid": f"0x{p.pid:04x}" if p.pid is not None else None,
                "manufacturer": p.manufacturer,
            })
        return result

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._ser is not None and self._ser.is_open

    def open(self, port: str | None = None, baud: int | None = None) -> dict[str, Any]:
        target_port = port or self.config.port
        target_baud = baud or self.config.baud

        with self._lock:
            if self._ser is not None and self._ser.is_open:
                if self._ser.port == target_port and self._ser.baudrate == target_baud:
                    return {
                        "opened": True,
                        "already_open": True,
                        "port": target_port,
                        "baud": target_baud,
                        "log_path": str(self._log_path) if self._log_path else None,
                    }
        self.close()

        self.config.log_dir.mkdir(parents=True, exist_ok=True)
        ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        log_path = self.config.log_dir / f"session-{ts}.log"
        raw_path = self.config.log_dir / f"session-{ts}.raw.bin"

        parity_map = {
            "N": serial.PARITY_NONE,
            "E": serial.PARITY_EVEN,
            "O": serial.PARITY_ODD,
        }
        ser = serial.Serial(
            port=target_port,
            baudrate=target_baud,
            bytesize=self.config.data_bits,
            parity=parity_map.get(self.config.parity.upper(), serial.PARITY_NONE),
            stopbits=self.config.stop_bits,
            rtscts=self.config.rtscts,
            xonxoff=False,
            dsrdtr=False,
            timeout=0.1,
        )

        with self._lock:
            self._ser = ser
            self._raw_file = raw_path.open("ab")
            self._clean_file = log_path.open("a", encoding="utf-8", newline="\n")
            self._log_path = log_path
            self._raw_path = raw_path
            self._partial.clear()
            self._last_error = None
            self._analyzer.reset()
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._reader_loop, name="rk3588-uart-rx", daemon=True)
            self._thread.start()

        return {
            "opened": True,
            "already_open": False,
            "port": target_port,
            "baud": target_baud,
            "log_path": str(log_path),
            "raw_path": str(raw_path),
        }

    def close(self) -> dict[str, Any]:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
        with self._lock:
            was_open = self._ser is not None
            if self._ser is not None:
                try:
                    self._ser.close()
                except Exception:
                    pass
                self._ser = None
            for fh in (self._raw_file, self._clean_file):
                if fh is not None:
                    try:
                        fh.flush()
                        fh.close()
                    except Exception:
                        pass
            self._raw_file = None
            self._clean_file = None
            self._thread = None
        return {"closed": True, "was_open": was_open}

    def ingest_bytes(self, chunk: bytes) -> None:
        """Process raw UART bytes (also callable directly from unit tests)."""
        if not chunk:
            return
        with self._lock:
            self._bytes_rx += len(chunk)
            if self._raw_file is not None:
                self._raw_file.write(chunk)
                self._raw_file.flush()
            self._partial.extend(chunk)
            while True:
                idx = self._partial.find(b"\n")
                if idx < 0:
                    break
                line_bytes = bytes(self._partial[:idx]).rstrip(b"\r")
                del self._partial[: idx + 1]
                self._append_line_locked(line_bytes.decode("utf-8", errors="replace"))

    def _append_line_locked(self, raw_line: str) -> None:
        ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        clean = strip_ansi_codes(raw_line)
        seq = self._next_seq
        self._next_seq += 1
        self._buffer.append(LogEntry(seq=seq, ts=ts, raw=raw_line, clean=clean))
        self._analyzer.feed_line(clean, timestamp=ts)
        if self._clean_file is not None:
            self._clean_file.write(f"[{ts}] {clean}\n")
            self._clean_file.flush()

    def _reader_loop(self) -> None:
        while not self._stop_event.is_set():
            ser = self._ser
            if ser is None or not ser.is_open:
                break
            try:
                waiting = ser.in_waiting
                data = ser.read(waiting or 1)
                if data:
                    self.ingest_bytes(data)
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
                break

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "open": self._ser is not None and self._ser.is_open,
                "port": self._ser.port if self._ser is not None else self.config.port,
                "baud": self._ser.baudrate if self._ser is not None else self.config.baud,
                "next_seq": self._next_seq,
                "buffered_lines": len(self._buffer),
                "bytes_rx": self._bytes_rx,
                "bytes_tx": self._bytes_tx,
                "boot_stage": self._analyzer.report.stage,
                "log_path": str(self._log_path) if self._log_path else None,
                "last_error": self._last_error,
            }

    def read(
        self,
        since_seq: int | None = None,
        tail_lines: int = 200,
        strip_ansi: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            entries = list(self._buffer)
            next_seq = self._next_seq
            if since_seq is not None:
                selected = [e for e in entries if e.seq >= since_seq]
            else:
                selected = entries[-max(1, tail_lines):]
            lines = [
                {"seq": e.seq, "ts": e.ts, "text": e.clean if strip_ansi else e.raw}
                for e in selected
            ]
        return {
            "count": len(lines),
            "next_seq": next_seq,
            "lines": lines,
        }

    def search_log(self, pattern: str, context_lines: int = 3, limit: int = 50) -> dict[str, Any]:
        regex = re.compile(pattern, re.I)
        with self._lock:
            entries = list(self._buffer)
        matches: list[dict[str, Any]] = []
        for idx, entry in enumerate(entries):
            if regex.search(entry.clean):
                start = max(0, idx - context_lines)
                end = min(len(entries), idx + context_lines + 1)
                matches.append({
                    "seq": entry.seq,
                    "ts": entry.ts,
                    "line": entry.clean,
                    "context": [e.clean for e in entries[start:end]],
                })
                if len(matches) >= limit:
                    break
        return {"pattern": pattern, "match_count": len(matches), "matches": matches}

    def wait_for(
        self,
        pattern: str,
        timeout_sec: float = 30.0,
        since_seq: int | None = None,
    ) -> dict[str, Any]:
        regex = re.compile(pattern, re.I)
        cursor = since_seq if since_seq is not None else self.status()["next_seq"]
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            chunk = self.read(since_seq=cursor, tail_lines=500, strip_ansi=True)
            for item in chunk["lines"]:
                if regex.search(item["text"]):
                    return {
                        "matched": True,
                        "matched_line": item["text"],
                        "seq": item["seq"],
                        "ts": item["ts"],
                        "next_seq": chunk["next_seq"],
                    }
            cursor = chunk["next_seq"]
            time.sleep(0.05)
        tail = self.read(tail_lines=20, strip_ansi=True)
        return {
            "matched": False,
            "timeout_sec": timeout_sec,
            "pattern": pattern,
            "next_seq": tail["next_seq"],
            "tail": [x["text"] for x in tail["lines"]],
        }

    def analyze_boot(self) -> dict[str, Any]:
        with self._lock:
            report = self._analyzer.report.to_dict()
            report["next_seq"] = self._next_seq
            report["log_path"] = str(self._log_path) if self._log_path else None
            return report

    def send(self, data: str, append_newline: bool = True) -> dict[str, Any]:
        payload = (data + ("\n" if append_newline else "")).encode("utf-8")
        with self._lock:
            if self._ser is None or not self._ser.is_open:
                raise RuntimeError("Serial port is not open. Call serial_open first.")
            written = self._ser.write(payload)
            self._ser.flush()
            self._bytes_tx += written
        return {"sent_bytes": written, "data": data, "append_newline": append_newline}
