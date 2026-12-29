#!/usr/bin/env python3
"""RK3588 Linux Forge CLI & SSH remote-build bridge."""

from __future__ import annotations

import argparse
import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_LIVE = REPO_ROOT / "configs" / "bench.yaml"
CONFIG_EXAMPLE = REPO_ROOT / "configs" / "bench.yaml.example"

SYNC_EXCLUDE_DIRS = {
    ".git",
    "artifacts",
    "backups",
    "logs",
    ".venv",
    "__pycache__",
}
SYNC_EXCLUDE_FILES = {
    "configs/bench.yaml",
    ".DS_Store",
    "Thumbs.db",
}
SYNC_EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".img", ".img.zst", ".tar.zst")


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def load_bench_config() -> tuple[dict[str, Any], Path, bool]:
    if CONFIG_LIVE.exists():
        return load_yaml(CONFIG_LIVE), CONFIG_LIVE, False
    if CONFIG_EXAMPLE.exists():
        return load_yaml(CONFIG_EXAMPLE), CONFIG_EXAMPLE, True
    raise FileNotFoundError(
        f"Missing bench config: {CONFIG_LIVE} (and {CONFIG_EXAMPLE})"
    )


def build_ssh_base(ssh_host: str) -> list[str]:
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        ssh_host,
    ]


def run_ssh(
    ssh_host: str,
    remote_cmd: str,
    *,
    capture: bool = False,
    stdin_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    cmd = [*build_ssh_base(ssh_host), remote_cmd]
    if capture:
        return subprocess.run(
            cmd,
            input=stdin_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    return subprocess.run(cmd, input=stdin_bytes, check=False)


def _should_exclude(rel_posix: str, is_dir: bool) -> bool:
    parts = rel_posix.split("/")
    if any(p in SYNC_EXCLUDE_DIRS for p in parts):
        return True
    if not is_dir:
        if rel_posix in SYNC_EXCLUDE_FILES:
            return True
        if rel_posix.endswith(SYNC_EXCLUDE_SUFFIXES):
            return True
    return False


def create_workspace_tar() -> tuple[bytes, int]:
    buf = io.BytesIO()
    count = 0
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for root, dirs, files in os.walk(REPO_ROOT):
            root_path = Path(root)
            rel_root = root_path.relative_to(REPO_ROOT)
            # Prune excluded directories in-place
            kept_dirs: list[str] = []
            for d in sorted(dirs):
                rel_d = (rel_root / d).as_posix() if str(rel_root) != "." else d
                if not _should_exclude(rel_d, True):
                    kept_dirs.append(d)
            dirs[:] = kept_dirs

            for fn in sorted(files):
                rel_f = (rel_root / fn).as_posix() if str(rel_root) != "." else fn
                if _should_exclude(rel_f, False):
                    continue
                full = root_path / fn
                raw = full.read_bytes()
                ti = tarfile.TarInfo(name=rel_f)
                ti.size = len(raw)
                ti.mode = 0o755 if rel_f.endswith(".sh") else 0o644
                ti.mtime = int(full.stat().st_mtime)
                tf.addfile(ti, io.BytesIO(raw))
                count += 1
    return buf.getvalue(), count


def cmd_sync(args: argparse.Namespace) -> int:
    cfg, cfg_path, is_example = load_bench_config()
    if is_example:
        print(f"[WARN] Using example config: {cfg_path}")
    vm = cfg["build_vm"]
    ssh_host = vm["ssh_host"]
    remote_ws = vm["remote_workspace"]

    payload, count = create_workspace_tar()
    size_kb = len(payload) / 1024
    print(f"Syncing {count} files ({size_kb:.1f} KiB) -> {ssh_host}:{remote_ws}")

    if args.dry_run:
        print("[DRY-RUN] Skipped SSH transfer.")
        return 0

    remote_cmd = (
        f"mkdir -p {shlex.quote(remote_ws)} && "
        f"tar -xf - -C {shlex.quote(remote_ws)}"
    )
    res = run_ssh(ssh_host, remote_cmd, capture=True, stdin_bytes=payload)
    if res.returncode != 0:
        sys.stderr.write(res.stderr.decode("utf-8", errors="replace"))
        return res.returncode
    print(f"[PASS] Synced {count} files to {ssh_host}:{remote_ws}")
    return 0


def cmd_docker_build(args: argparse.Namespace) -> int:
    cfg, _, is_example = load_bench_config()
    if is_example:
        print("[WARN] Using configs/bench.yaml.example")
    vm = cfg["build_vm"]
    ssh_host = vm["ssh_host"]
    remote_ws = vm["remote_workspace"]

    if args.target != "cross-build":
        print(f"[FAIL] Unsupported docker-build target: {args.target}", file=sys.stderr)
        return 2

    image_tag = vm.get("cross_build_image", "rk3588-forge/cross-build:latest")
    sync_rc = cmd_sync(argparse.Namespace(dry_run=args.dry_run))
    if sync_rc != 0:
        return sync_rc

    remote_cmd = (
        f"docker build "
        f"-f {shlex.quote(remote_ws + '/docker/Containerfile.cross-build')} "
        f"-t {shlex.quote(image_tag)} "
        f"{shlex.quote(remote_ws)}"
    )
    print(f"Building image {image_tag} on {ssh_host} ...")
    if args.dry_run:
        print(f"[DRY-RUN] ssh {ssh_host} {remote_cmd!r}")
        return 0

    res = run_ssh(ssh_host, remote_cmd, capture=False)
    if res.returncode != 0:
        print(f"[FAIL] docker build exited with {res.returncode}", file=sys.stderr)
        return res.returncode
    print(f"[PASS] Built {image_tag}")
    return 0


def cmd_doctor(_args: argparse.Namespace) -> int:
    cfg, cfg_path, is_example = load_bench_config()
    vm = cfg["build_vm"]
    ssh_host = vm["ssh_host"]
    image_tag = vm.get("cross_build_image", "rk3588-forge/cross-build:latest")
    tftp_root = vm["tftp_root"]
    nfs_root = vm["nfs_root"]
    remote_ws = vm["remote_workspace"]
    cache_ccache = vm.get("cache_ccache", "/var/cache/rk3588-ccache")
    cache_src = vm.get("cache_src", "/var/cache/rk3588-src")

    if is_example:
        print(f"[WARN] Using example config {cfg_path}; copy to configs/bench.yaml")
    else:
        print(f"[INFO] Config: {cfg_path} (host={ssh_host}, image={image_tag})")

    dirs = [remote_ws, tftp_root, nfs_root, cache_ccache, cache_src]
    dirs_quoted = " ".join(shlex.quote(d) for d in dirs)
    img_q = shlex.quote(image_tag)
    nfs_q = shlex.quote(nfs_root)

    probe = f"""
set +e
echo "HOST=$(hostname)"
echo "OS=$(. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME")"
echo "CPU=$(nproc)"
echo "RAM=$(free -h | awk '/^Mem:/{{print $2 " total, " $7 " avail"}}')"
echo "DISK=$(df -h / | awk 'NR==2{{print $4 " free / " $2 " total (" $5 " used)"}}')"

echo "SVC_DOCKER=$(systemctl is-active docker 2>/dev/null || echo inactive)"
echo "SVC_TFTP=$(systemctl is-active tftpd-hpa 2>/dev/null || echo inactive)"
echo "SVC_NFS=$(systemctl is-active nfs-kernel-server 2>/dev/null || echo inactive)"

ARM_TEST="$(docker run --rm --platform linux/arm64 alpine uname -m 2>/dev/null || echo FAIL)"
echo "BINFMT_ARM64=$ARM_TEST"

if docker image inspect {img_q} >/dev/null 2>&1; then
  TOOL_TEST="$(docker run --rm {img_q} sh -c 'aarch64-linux-gnu-gcc --version | head -n1; dtc --version' 2>/dev/null | tr '\\n' '|' || echo FAIL)"
  echo "CROSS_IMAGE=OK|$TOOL_TEST"
else
  echo "CROSS_IMAGE=MISSING"
fi

MISSING_DIRS=""
for d in {dirs_quoted}; do
  test -d "$d" || MISSING_DIRS="$MISSING_DIRS $d"
done
echo "DIRS_MISSING=${{MISSING_DIRS# }}"

if exportfs -v 2>/dev/null | grep -Fq {nfs_q}; then
  echo "NFS_EXPORT=OK"
else
  echo "NFS_EXPORT=MISSING"
fi
"""

    res = run_ssh(ssh_host, probe, capture=True)
    if res.returncode != 0:
        print(f"[FAIL] SSH connectivity to {ssh_host}: exit {res.returncode}")
        err = res.stderr.decode("utf-8", errors="replace").strip()
        if err:
            print(f"       {err}")
        return 1

    kv: dict[str, str] = {}
    for line in res.stdout.decode("utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()

    checks: list[tuple[bool, str, str]] = [
        (
            True,
            "SSH / Host",
            f"{kv.get('HOST', '?')} | {kv.get('OS', '?')} | {kv.get('CPU', '?')} vCPU | {kv.get('RAM', '?')} | {kv.get('DISK', '?')}",
        ),
        (kv.get("SVC_DOCKER") == "active", "Docker daemon", kv.get("SVC_DOCKER", "?")),
        (kv.get("BINFMT_ARM64") == "aarch64", "ARM64 binfmt_misc", kv.get("BINFMT_ARM64", "?")),
        (
            kv.get("CROSS_IMAGE", "").startswith("OK|"),
            "Cross-build image",
            kv.get("CROSS_IMAGE", "?").replace("|", " | "),
        ),
        (
            kv.get("DIRS_MISSING", "") == "",
            "VM directories",
            "all present" if kv.get("DIRS_MISSING", "") == "" else f"missing: {kv.get('DIRS_MISSING')}",
        ),
        (kv.get("SVC_TFTP") == "active", "TFTP (tftpd-hpa)", kv.get("SVC_TFTP", "?")),
        (
            kv.get("SVC_NFS") == "active" and kv.get("NFS_EXPORT") == "OK",
            "NFS server & export",
            f"svc={kv.get('SVC_NFS', '?')}, export={kv.get('NFS_EXPORT', '?')}",
        ),
    ]

    all_ok = True
    for ok, name, detail in checks:
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        print(f"[{status}] {name:20s} : {detail}")

    return 0 if all_ok else 1


def _validate_target(
    board: str,
    kernel: str | None = None,
    distro: str | None = None,
    release: str | None = None,
    profile: str | None = None,
) -> dict[str, Any]:
    board_yaml = REPO_ROOT / "boards" / board / "board.yaml"
    if not board_yaml.exists():
        raise FileNotFoundError(f"Unknown board '{board}': missing {board_yaml}")
    info: dict[str, Any] = {"board": load_yaml(board_yaml)}

    if kernel is not None:
        kernel_yaml = REPO_ROOT / "kernels" / kernel / "kernel.yaml"
        if not kernel_yaml.exists():
            raise FileNotFoundError(f"Unknown kernel track '{kernel}': missing {kernel_yaml}")
        info["kernel"] = load_yaml(kernel_yaml)
        if kernel not in info["board"].get("kernels", {}):
            raise ValueError(f"Board '{board}' does not declare kernel track '{kernel}'")
        info["board_kernel"] = info["board"]["kernels"][kernel]

    if distro is not None:
        distro_yaml = REPO_ROOT / "distros" / distro / "distro.yaml"
        if not distro_yaml.exists():
            raise FileNotFoundError(f"Unknown distro '{distro}': missing {distro_yaml}")
        d_cfg = load_yaml(distro_yaml)
        info["distro"] = d_cfg
        if release is not None and str(release) not in [str(r) for r in d_cfg.get("releases", [])]:
            raise ValueError(
                f"Distro '{distro}' does not list release '{release}' "
                f"(allowed: {d_cfg.get('releases', [])})"
            )

    if profile is not None:
        profile_yaml = REPO_ROOT / "profiles" / profile / "profile.yaml"
        if not profile_yaml.exists():
            raise FileNotFoundError(f"Unknown profile '{profile}': missing {profile_yaml}")
        info["profile"] = load_yaml(profile_yaml)

    return info


PHASE_MAP = {
    "uboot": ("Phase 3", "scripts/build-uboot.sh"),
    "dtb": ("Phase 4", "scripts/build-dtb.sh"),
    "kernel": ("Phase 4", "scripts/build-kernel.sh"),
    "rootfs": ("Phase 5", "scripts/build-rootfs.sh"),
    "image": ("Phase 5", "scripts/build-image.sh"),
}


def cmd_build(args: argparse.Namespace) -> int:
    cfg, _, _ = load_bench_config()
    vm = cfg["build_vm"]
    step = args.step
    phase_name, script_rel = PHASE_MAP[step]

    if step in ("dtb", "kernel", "rootfs", "image") and not args.kernel:
        print(f"[FAIL] --kernel is required for 'build {step}'", file=sys.stderr)
        return 2
    if step in ("rootfs", "image") and (not args.distro or not args.profile):
        print(f"[FAIL] --distro and --profile are required for 'build {step}'", file=sys.stderr)
        return 2

    info = _validate_target(
        board=args.board,
        kernel=args.kernel,
        distro=args.distro,
        release=args.release,
        profile=args.profile,
    )

    remote_ws = vm["remote_workspace"]
    image_tag = vm.get("cross_build_image", "rk3588-forge/cross-build:latest")
    remote_script = f"{remote_ws}/{script_rel}"

    print(f"Build plan: step={step} board={args.board}")
    if args.kernel:
        dtb = info["board_kernel"]["dtb"]
        print(f"  kernel track : {args.kernel} (accel={info['kernel'].get('accel_stack')}, gpu={info['kernel'].get('gpu_driver')})")
        print(f"  dtb          : {dtb}")
    if args.distro:
        print(f"  distro       : {args.distro} {args.release or '(default)'} (builder={info['distro'].get('builder')})")
    if args.profile:
        print(f"  profile      : {args.profile}")
    print(f"  build host   : {vm['ssh_host']} ({image_tag})")
    print(f"  remote script: {remote_script}")

    if args.dry_run:
        print("[DRY-RUN] Manifests validated successfully.")
        return 0

    local_script = REPO_ROOT / script_rel
    if not local_script.exists():
        print(
            f"[INFO] '{step}' build script ({script_rel}) is not implemented yet — "
            f"scheduled for {phase_name} (see docs/06-implementation-roadmap.md).",
            file=sys.stderr,
        )
        return 2

    sync_rc = cmd_sync(argparse.Namespace(dry_run=False))
    if sync_rc != 0:
        return sync_rc

    res = run_ssh(vm["ssh_host"], f"bash {shlex.quote(remote_script)}")
    return res.returncode


def cmd_publish_netboot(args: argparse.Namespace) -> int:
    cfg, _, _ = load_bench_config()
    vm = cfg["build_vm"]
    info = _validate_target(board=args.board, kernel=args.kernel)
    dtb = info["board_kernel"]["dtb"]
    dtb_name = Path(dtb).name
    tftp_root = vm["tftp_root"].rstrip("/")
    src_dir = f"{vm['remote_workspace'].rstrip('/')}/artifacts/l1/{args.board}/{args.kernel}"
    dst_dir = f"{tftp_root}/{args.board}/{args.kernel}"
    cur_link = f"{tftp_root}/current"

    print(f"Netboot publish plan: board={args.board} kernel={args.kernel}")
    print(f"  source dir   : {vm['ssh_host']}:{src_dir}")
    print(f"  tftp target  : {dst_dir}/Image, {dst_dir}/{dtb_name}")
    print(f"  current link : {cur_link} -> {args.board}/{args.kernel}")

    if args.dry_run:
        print("[DRY-RUN] Manifests validated successfully.")
        return 0

    remote_cmd = (
        f"set -euo pipefail; "
        f"test -f {shlex.quote(src_dir + '/Image')}; "
        f"test -f {shlex.quote(src_dir + '/' + dtb_name)}; "
        f"mkdir -p {shlex.quote(dst_dir)}; "
        f"cp -f {shlex.quote(src_dir + '/Image')} {shlex.quote(dst_dir + '/Image.new')}; "
        f"cp -f {shlex.quote(src_dir + '/' + dtb_name)} {shlex.quote(dst_dir + '/' + dtb_name + '.new')}; "
        f"mv -f {shlex.quote(dst_dir + '/Image.new')} {shlex.quote(dst_dir + '/Image')}; "
        f"mv -f {shlex.quote(dst_dir + '/' + dtb_name + '.new')} {shlex.quote(dst_dir + '/' + dtb_name)}; "
        f"ln -sfn {shlex.quote(args.board + '/' + args.kernel)} {shlex.quote(cur_link)}"
    )
    res = run_ssh(vm["ssh_host"], remote_cmd, capture=True)
    if res.returncode != 0:
        print(
            f"[FAIL] Artifacts not ready in {src_dir} on {vm['ssh_host']} "
            f"(built in Phase 4).",
            file=sys.stderr,
        )
        err = res.stderr.decode("utf-8", errors="replace").strip()
        if err:
            print(f"       {err}", file=sys.stderr)
        return res.returncode
    print(f"[PASS] Published netboot artifacts to {vm['tftp_server_ip']}:{dst_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="forge", description="RK3588 Linux Forge CLI")
    sub = p.add_subparsers(dest="command", required=True)

    sp_doc = sub.add_parser("doctor", help="Check Build VM, Docker, binfmt_misc, TFTP & NFS")
    sp_doc.set_defaults(func=cmd_doctor)

    sp_sync = sub.add_parser("sync", help="Sync workspace files to Build VM over SSH")
    sp_sync.add_argument("--dry-run", action="store_true")
    sp_sync.set_defaults(func=cmd_sync)

    sp_db = sub.add_parser("docker-build", help="Build container images on Build VM")
    sp_db.add_argument("--target", default="cross-build", choices=["cross-build"])
    sp_db.add_argument("--dry-run", action="store_true")
    sp_db.set_defaults(func=cmd_docker_build)

    sp_build = sub.add_parser("build", help="Validate/run a firmware layer build")
    sp_build.add_argument("step", choices=["uboot", "dtb", "kernel", "rootfs", "image"])
    sp_build.add_argument("--board", required=True)
    sp_build.add_argument("--kernel")
    sp_build.add_argument("--distro")
    sp_build.add_argument("--release")
    sp_build.add_argument("--profile")
    sp_build.add_argument("--dry-run", action="store_true")
    sp_build.set_defaults(func=cmd_build)

    sp_pub = sub.add_parser("publish", help="Publish build artifacts")
    pub_sub = sp_pub.add_subparsers(dest="publish_target", required=True)
    sp_nb = pub_sub.add_parser("netboot", help="Publish kernel & DTB to TFTP server")
    sp_nb.add_argument("--board", required=True)
    sp_nb.add_argument("--kernel", required=True)
    sp_nb.add_argument("--dry-run", action="store_true")
    sp_nb.set_defaults(func=cmd_publish_netboot)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
