#!/usr/bin/env bash
set -euo pipefail

# Install and verify the open-source hardware acceleration stack on
# Firefly ROC-RK3588-RT running Ubuntu 26.04 Resolute + mainline Linux 7.4 (edge).

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: run this script as root or with sudo." >&2
    exit 1
fi

echo "=== Hardware device check ==="
for dev in /dev/accel/accel0 /dev/dri/renderD128; do
    if [[ -e "${dev}" ]]; then
        ls -l "${dev}"
    else
        echo "Warning: ${dev} not found" >&2
    fi
done

echo "=== Installing Mesa 26.2.4 + Teflon + V4L2 stack ==="
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    mesa-vulkan-drivers \
    vulkan-tools \
    mesa-opencl-icd \
    clinfo \
    mesa-utils \
    mesa-teflon-delegate \
    v4l-utils \
    ffmpeg \
    ethtool \
    python3-venv \
    python3-pip \
    curl

if [[ -n "${SUDO_USER:-}" ]] && id "${SUDO_USER}" >/dev/null 2>&1; then
    usermod -aG render,video "${SUDO_USER}"
    echo "Added ${SUDO_USER} to render,video groups (re-login to apply)."
fi

echo "=== Self-check summary ==="
uname -a
ls -l /dev/accel/accel0 /dev/dri/renderD128 /usr/lib/teflon/libteflon.so 2>/dev/null || true

echo "--- Vulkan (PanVk) ---"
vulkaninfo --summary 2>/dev/null | grep -E "deviceName|driverName|driverInfo|apiVersion" || echo "vulkaninfo failed"

echo "--- OpenCL (Rusticl) ---"
RUSTICL_ENABLE=panfrost clinfo -l 2>/dev/null || echo "clinfo failed"

echo "--- V4L2 ---"
v4l2-ctl --list-devices 2>/dev/null || echo "v4l2-ctl failed"
