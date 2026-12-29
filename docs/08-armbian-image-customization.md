# 08. Кастомизация образа Armbian (пакеты, Desktop, файлы, ядро)

Вся интеграция платы **Firefly ROC-RK3588-RT v1.0** хранится в папке [armbian-overlay/](../armbian-overlay/) и зеркалируется на `buildstation` (`192.168.2.192`) в `/opt/armbian-build/userpatches/`. Редактировать `/opt/armbian-build` напрямую не нужно.

---

## 1. Базовый рабочий цикл

1. Отредактируйте нужные файлы в `c:\ai_projects\linux_works\armbian-overlay\`.
2. Синхронизируйте их на `buildstation`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File c:\ai_projects\linux_works\armbian-overlay\sync-to-vm.ps1
   ```
3. Запустите сборку на `buildstation` **под пользователем `ganky`** (не `root`):
   ```powershell
   ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192 "cd /opt/armbian-build && ./compile.sh roc-rk3588-rt-vendor-cli"
   ```
   *(Если вы меняете только пакеты, графическое окружение или файлы в `overlay/`, уже собранные `.deb`-пакеты ядра и U-Boot из `/opt/armbian-build/output/debs/` переиспользуются — ядро не перекомпилируется.)*

---

## 2. Как добавить свои пакеты в образ

### Способ A — через пресет `config-*.conf` (самый простой)
Откройте нужный пресет, например [config-roc-rk3588-rt-vendor-cli.conf](../armbian-overlay/config-roc-rk3588-rt-vendor-cli.conf), и добавьте переменную `PACKAGE_LIST_ADDITIONAL`:

```bash
PACKAGE_LIST_ADDITIONAL="vim htop tmux git curl jq python3-pip python3-venv iperf3 ethtool v4l-utils"
```

### Способ B — через `customize-image.sh` (репозитории, `pip`, `.deb`, настройка сервисов)
Создайте файл `armbian-overlay/customize-image.sh` (обязательно UTF-8 без BOM, окончания строк **LF**) — Armbian выполнит его внутри `chroot` перед упаковкой образа:

```bash
#!/bin/bash
set -e

RELEASE=$1
LINUXFAMILY=$2
BOARD=$3
BUILD_DESKTOP=$4

# Пример: установка дополнительных пакетов из apt
apt-get update
apt-get install -y --no-install-recommends \
    htop tmux git curl python3-venv docker.io

# Пример: включить SSH-сервер по умолчанию
systemctl enable ssh

# Пример: добавить пользователя в группу docker / video / render
# (для будущего пользователя можно также использовать armbian_first_run.txt)
```

После создания не забудьте синхронизировать через `sync-to-vm.ps1` и дать права на выполнение на VM (`chmod +x /opt/armbian-build/userpatches/customize-image.sh`).

---

## 3. Как собрать образ с графическим окружением (Desktop)

В проекте уже есть готовый пресет [config-roc-rk3588-rt-vendor-desktop.conf](../armbian-overlay/config-roc-rk3588-rt-vendor-desktop.conf) (Ubuntu 24.04 Noble + **XFCE** + BSP 6.1):

```powershell
ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192 "cd /opt/armbian-build && ./compile.sh roc-rk3588-rt-vendor-desktop"
```

### Выбор другого графического окружения
В пресете `config-*-desktop.conf` можно поменять `DESKTOP_ENVIRONMENT` и уровень комплектации:

```bash
BUILD_MINIMAL="no"
BUILD_DESKTOP="yes"
DESKTOP_ENVIRONMENT="xfce"                    # xfce | gnome | kde-plasma | cinnamon | mate | i3-wm | sway
DESKTOP_ENVIRONMENT_CONFIG_NAME="config_base" # config_base (лёгкий) | config_full (с офисом/браузером)
# Опционально: дополнительные группы приложений Armbian
# DESKTOP_APPGROUPS_SELECTED="browsers editors multimedia programming"
```

> [!TIP]
> **Аппаратное ускорение на Desktop:**
> - На ветке **`vendor` (BSP 6.1)** работают **Mali-G610** (`/dev/mali0`), **NPU** (`rknpu 0.9.8`, `/dev/dri/renderD129`), **VPU / MPP** (`/dev/mpp_service`) и **RGA** (`/dev/rga`). Для проприетарного OpenGL ES / Vulkan / HW-видео используются пакеты libmali / `ffmpeg-rockchip` / `gstreamer-rockchip`.
> - Для лёгкого и быстрого рабочего стола на RK3588 рекомендуется начинать с `xfce` + `config_base`.

---

## 4. Как добавить свои файлы в rootfs (`overlay/`)

Любые файлы, положенные в `armbian-overlay/overlay/`, можно скопировать в систему через `customize-image.sh` (Armbian монтирует `userpatches/overlay` внутрь chroot как `/tmp/overlay`):

```bash
# Внутри customize-image.sh:
if [ -d /tmp/overlay ]; then
    cp -a /tmp/overlay/. /
fi
```

Примеры того, что удобно класть в `armbian-overlay/overlay/`:
- `/etc/systemd/system/my-app.service` (автозапуск вашего сервиса);
- `/etc/NetworkManager/system-connections/` (профиль сети, права `600`);
- `/etc/udev/rules.d/99-rknpu.rules` (права доступа к `/dev/dri/renderD129`, `/dev/mali0`, `/dev/mpp_service`);
- `/etc/sysctl.d/99-custom.conf`.

---

## 5. Как добавить драйвер или изменить конфиг ядра

- **Включить модуль ядра через меню:** временно задайте `KERNEL_CONFIGURE="yes"` в пресете — откроется `menuconfig`.
- **Добавить DTS-правку или патч драйвера:** положите `.patch`-файл в `armbian-overlay/kernel/rk35xx-vendor-6.1/` (файлы применяются в алфавитном порядке, например `0002-my-feature.patch`).
- **Важно для `rk3588-roc-rt.dts`:** не удаляйте строку `/delete-node/ chosen;` из `0001-arm64-dts-rockchip-add-firefly-roc-rk3588-rt.patch`, иначе Rockchip U-Boot подменит `root=UUID=...` на `root=PARTUUID=614e0000-0000`.
- После сборки проверьте, что в `output/images/` вы распаковываете именно **свежий** `.img.xz` (`unxz -f ...img.xz`), чтобы случайно не записать старый `.img`.

---

## 6. Как подключить `rk3588-hil-mcp` в Antigravity

Локальный MCP-сервер находится в [tools/hil-mcp/server.py](../tools/hil-mcp/server.py) (его виртуальное окружение — `tools/hil-mcp/.venv`). Пример конфигурации MCP-клиента:

```json
{
  "mcpServers": {
    "rk3588-hil-mcp": {
      "command": "c:\\ai_projects\\linux_works\\tools\\hil-mcp\\.venv\\Scripts\\python.exe",
      "args": [
        "c:\\ai_projects\\linux_works\\tools\\hil-mcp\\server.py"
      ],
      "env": {
        "RK3588_BENCH_CONFIG": "c:\\ai_projects\\linux_works\\configs\\bench.yaml"
      }
    }
  }
}
```
