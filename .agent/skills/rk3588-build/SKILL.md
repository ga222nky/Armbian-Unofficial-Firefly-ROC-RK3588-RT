---
name: rk3588-build
description: Build and customize Armbian firmware images and DTB/kernel artifacts for Firefly ROC-RK3588-RT on buildstation (192.168.2.192).
---

# RK3588 Build Workflow

## 1. Подготовка и синхронизация
- Все правки платы, DTS-патчей и пресетов делай локально в `armbian-overlay/`.
- Синхронизируй на VM `buildstation`:
  ```powershell
  powershell -ExecutionPolicy Bypass -File c:\ai_projects\linux_works\armbian-overlay\sync-to-vm.ps1
  ```
- Проверь, что все `.patch`, `.conf`, `.csc`, `.sh` имеют UTF-8 без BOM и LF.

## 2. Сборка Armbian на `buildstation`
- Подключайся **только как `ganky`** (Armbian запрещает запуск от `root`):
  ```powershell
  ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192 "cd /opt/armbian-build && ./compile.sh roc-rk3588-rt-vendor-cli"
  ```
- Доступные пресеты:
  - `roc-rk3588-rt-vendor-cli` — Ubuntu 24.04 Noble CLI, BSP 6.1 (`vendor`)
  - `roc-rk3588-rt-vendor-desktop` — Ubuntu 24.04 Noble XFCE Desktop, BSP 6.1 (`vendor`)
  - `roc-rk3588-rt-edge-cli` — Ubuntu 24.04 Noble CLI, mainline 7.4 (`edge`)
  - `roc-rk3588-rt-edge-resolute-cli` — Ubuntu 26.04 Resolute CLI, mainline 7.4 (`edge` + Rocket NPU)
  - `roc-rk3588-rt-edge-resolute-gnome` — Ubuntu 26.04 Resolute GNOME Wayland Desktop (`tier=mid`, mainline 7.4 + Rocket NPU + extension `rk3588-edge-accel`)

## 3. Известные особенности среды
- Для ветки `edge` (Linux 7.4) `KERNELPATCHDIR` разрешается в `archive/rockchip64-7.4` — патчи клади в `armbian-overlay/kernel/archive/rockchip64-7.4/`.
- `CPUS="8"` задан во всех пресетах для обхода гонки `dtbs_install` на Ubuntu 26.04.
- Время VM синхронизируется через `/etc/chrony/conf.d/99-vm-makestep.conf` (`makestep 1.0 -1`).
- Свободные loop-устройства `/dev/loop16..31` создаются через `/etc/tmpfiles.d/99-armbian-loops.conf` (т.к. `snapd` занимает `loop0..15`).
- После пересборки удаляй старый распакованный `.img` в `/opt/armbian-build/output/images/` или используй `unxz -f`.
