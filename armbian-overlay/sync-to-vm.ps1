# Sync local armbian-overlay/ into /opt/armbian-build/userpatches/ on buildstation
param(
    [string]$SshHost = "rk3588-build-vm",
    [string]$RemoteUserpatches = "/opt/armbian-build/userpatches"
)

$ErrorActionPreference = "Stop"
$OverlayRoot = $PSScriptRoot

$pyScript = @"
import io, os, subprocess, sys, tarfile
from pathlib import Path

root = Path(sys.argv[1])
host = sys.argv[2]
remote = sys.argv[3]

buf = io.BytesIO()
count = 0
with tarfile.open(fileobj=buf, mode="w") as tf:
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for fn in sorted(files):
            if fn == "sync-to-vm.ps1":
                continue
            full = Path(dirpath) / fn
            rel = full.relative_to(root).as_posix()
            raw = full.read_bytes()
            if b"\r\n" in raw:
                raise SystemExit(f"ERROR: CRLF detected in {rel}; convert to LF first")
            ti = tarfile.TarInfo(name=rel)
            ti.size = len(raw)
            ti.mode = 0o755 if fn.endswith(".sh") else 0o644
            tf.addfile(ti, io.BytesIO(raw))
            count += 1

cmd = ["ssh", "-o", "BatchMode=yes", host, f"mkdir -p {remote} && tar -xf - -C {remote} && chown -R ganky:ganky {remote} 2>/dev/null || true"]
res = subprocess.run(cmd, input=buf.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
if res.returncode != 0:
    sys.stderr.write(res.stderr.decode("utf-8", errors="replace"))
    sys.exit(res.returncode)
print(f"OK: synced {count} files to {host}:{remote}")
"@

$py = Join-Path (Split-Path $OverlayRoot -Parent) "tools\forge-cli\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
$pyScript | & $py - $OverlayRoot $SshHost $RemoteUserpatches
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
