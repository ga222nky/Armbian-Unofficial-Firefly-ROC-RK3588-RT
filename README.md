# RK3588 Linux Forge

> [!IMPORTANT]
> **Текущий статус проекта:**
> - **Выполнено:**
>   - документация (`docs/01`–`09`), интеграция платы **Firefly ROC-RK3588-RT v1.0** в Armbian на `buildstation` (`192.168.2.192`) и **`rk3588-hil-mcp`** (`tools/hil-mcp/`, включая фикс systemd OSC 3008);
>   - **Vendor BSP 6.1.172**: CLI-образ проверен на плате (`logs/serial/stage0-audit-20261229-145848.log`), XFCE Desktop `.img.xz` собран;
>   - **Mainline Linux 7.4.0 (`edge`) + Rocket NPU**: DTS-патч `archive/rockchip64-7.4/0001-arm64-dts-rockchip-roc-rk3588-rt-enable-npu.patch` включает `vdd_npu_s0` и все 3 ядра NPU (`/dev/accel/accel0`);
>   - **Ubuntu 26.04 Resolute + Mesa 26.2.4**: подтверждены **PanVk Vulkan 1.4**, **Rusticl OpenCL**, **V4L2/RGA3** и **Mesa Teflon NPU** (`MobileNet v1 quant`: **4.68 мс / 213.7 FPS**, ускорение **3.82×** относительно CPU 4T, `logs/serial/resolute-edge-7.4-npu-bench-20261229.log`);
>   - **Ubuntu 26.04 Resolute GNOME Wayland Desktop (`tier=mid`)**: собран образ `resolute_edge_7.4.0_gnome_desktop.img.xz` (`1.51 GiB`) с ядром `P4ff0` и предустановленным стеком через extension `rk3588-edge-accel`.
> - **Далее:**
>   1. Запись и проверка GNOME Wayland Desktop через HDMI и `COM3`;
>   2. Проверка линка `end0` / `end1` (RGMII) с кабелем;
>   3. Кастомный `forge`-пайплайн (независимые образы Ubuntu `mmdebstrap` / Fedora `dnf5` / TFTP+NFS).

**RK3588 Linux Forge** — модульная платформа для портирования современных дистрибутивов Linux (**Ubuntu 24.04/26.04**, **Fedora 43/44** и будущих плагинов), сборки кастомных прошивок и AI-ассистированной отладки плат на базе SoC **Rockchip RK3588** через COM-порт (UART) и автономный HIL-стенд.

Первая целевая плата — **Firefly ROC-RK3588-RT** (коммерческая версия на RK3588, оставленная производителем без активного сообщества).

---

## Общая схема системы

```mermaid
flowchart LR
    subgraph WIN["Windows-хост (разработка и стенд)"]
        AGY["Antigravity (AI-агент)"]
        MCP["rk3588-hil-mcp (Python MCP-сервер)"]
        CLI["forge CLI (SSH-мост)"]
        RKDEV["RKDevTool (USB-C Maskrom)"]
    end

    subgraph VM["Linux Build VM (Bridged LAN)"]
        DOCKER["Docker/Podman (кросс-компиляция и rootfs)"]
        CCACHE["ccache + кеш исходников"]
        TFTP["TFTP-сервер (/srv/tftp/rk3588)"]
        NFS["NFS-сервер (/srv/nfs/rk3588)"]
    end

    subgraph BENCH["Целевая плата и питание"]
        BOARD["Firefly ROC-RK3588-RT (RK3588)"]
        RELAY["Реле / умная розетка (опц.)"]
    end

    AGY --> CLI
    AGY --> MCP
    CLI -->|"SSH (Ed25519)"| DOCKER
    DOCKER <--> CCACHE
    DOCKER --> TFTP
    DOCKER --> NFS
    MCP -->|"UART2 1.5 Мбод (3.3V TTL)"| BOARD
    MCP -->|"API / USB / manual"| RELAY
    RELAY -->|"DC 12V / AC"| BOARD
    RKDEV -.->|"USB-C OTG (Maskrom, вручную/gated)"| BOARD
    TFTP -->|"Ethernet (netboot)"| BOARD
    NFS -->|"Ethernet (NFS root)"| BOARD
```

---

## Ключевые архитектурные решения

| Область | Принятое решение |
|---|---|
| **Стратегия ядра** | Двухтрековая: **Track A (`bsp-6.1`)** для полного ускорения NPU (`rknpu`/RKNN/RKLLM) и VPU (`rkmpp`/RGA) + **Track B (`mainline-6.18+`)** для upstream DTS (`rk3588-roc-rt.dts`), `panthor` GPU и открытого NPU `rocket` (с точками расширения для open-source стека) |
| **Система сборки** | Собственный модульный 4-слойный фреймворк (`L0 Bootloader` → `L1 Kernel/DTS` → `L2 Distro Rootfs` → `L3 Profiles/Packagers`), переиспользующий проверенные git-репозитории (`armbian/linux-rockchip`, `torvalds/linux`, `rkbin`) вместо привязки к монолиту Armbian |
| **Дистрибутивы** | **Ubuntu (24.04 LTS / 26.04)** через `mmdebstrap` и **Fedora (43 / 44)** через `dnf5` (или `mkosi`); базовый слой **Server (headless)** + опциональный профиль **Desktop (Wayland + GPU)** |
| **AI / медиа / GPU** | Локальные **LLM** (`rkllm-runtime` на NPU и `llama.cpp` Vulkan на GPU), CV (`librknnrt`), аппаратное декодирование/кодирование **H.265 / H.264 / AV1** (`ffmpeg-rockchip`, `gstreamer-rockchip`), плюс задел под `rocket` + Mesa Teflon и V4L2-request |
| **Топология сборки и отладки** | Antigravity + нативный Python `rk3588-hil-mcp` + `RKDevTool` на **Windows-хосте**; контейнеризированная сборка (Docker/Podman) + TFTP/NFS на выделенной **Linux Build VM** с сетевым мостом (Bridged LAN) |
| **Цикл отладки (HIL)** | Двухуровневый: безопасные GPT-образы для microSD/eMMC (`extlinux.conf` с `default`/`test`/`recovery` + поддержка rootfs на NVMe) + быстрый **TFTP/NFS netboot** из U-Boot + подключаемый контроллер питания (`manual` / `usb_relay` / `http_smartplug`) |
| **Безопасность и автономность AI** | **Полуручной режим (human-in-the-loop)**: автономная сборка, публикация TFTP/NFS, пассивное чтение/анализ COM-лога и подготовка патчей; **строгое подтверждение пользователя** перед сбросом питания, вводом команд в U-Boot/UART и любой записью на SD/eMMC/Maskrom |
| **Защита железа до старта** | Обязательный **Stage 0 (Hardware Discovery & Factory Backup)** перед любыми операциями записи в eMMC (плата сейчас не на руках, требуется сверка ревизии и числа Ethernet-портов) |

---

## Содержание документации

| Документ | Назначение |
|---|---|
| [docs/01-architecture.md](docs/01-architecture.md) | Топология системы, 4-слойная архитектура прошивок, структура будущего репозитория, YAML-схемы конфигов, контракты расширения и ADR |
| [docs/02-hardware-roc-rk3588-rt.md](docs/02-hardware-roc-rk3588-rt.md) | Аппаратный профиль Firefly ROC-RK3588-RT / J-RT, расхождение по портам Ethernet, обязательный **Stage 0 (бэкап и дамп DTB)**, стратегия DTS и матрица подсистем |
| [docs/03-build-and-accel-spec.md](docs/03-build-and-accel-spec.md) | Спецификация CLI сборки, L0 U-Boot и GPT-разметки, L1 двухтрекового ядра, плагинов Ubuntu/Fedora, AI/видео/GPU-стека, open-source хуков и smoke-тестов |
| [docs/04-hil-mcp-and-agent-spec.md](docs/04-hil-mcp-and-agent-spec.md) | Архитектура `rk3588-hil-mcp`, 3-уровневая модель безопасности, полный каталог MCP-инструментов, SSH-мост к Build VM, правила/скиллы Antigravity и sequence-диаграмма отладки |
| [docs/05-vm-and-bench-setup.md](docs/05-vm-and-bench-setup.md) | Требования и пошаговая настройка Linux Build VM (Docker/Podman, `binfmt_misc`, TFTP, NFS), настройка Windows-хоста и BOM физического стенда |
| [docs/06-implementation-roadmap.md](docs/06-implementation-roadmap.md) | Поэтапная дорожная карта (Phase 0–7) с критериями готовности (DoD) и реестром рисков |
| [docs/07-armbian-build-and-flash.md](docs/07-armbian-build-and-flash.md) | Сборка Armbian на `buildstation`, запись на microSD и первый запуск по TTL UART2 |
| [docs/08-armbian-image-customization.md](docs/08-armbian-image-customization.md) | Кастомизация образа Armbian: добавление пакетов, Desktop (XFCE/GNOME/KDE), `overlay/`, ядро и подключение `rk3588-hil-mcp` |
| [docs/09-mainline-edge-accel-stack.md](docs/09-mainline-edge-accel-stack.md) | Mainline Linux 7.4 (`edge`) + Ubuntu 26.04 Resolute: патч Rocket NPU, Mesa 26.2.4 (PanVk / Rusticl / Teflon), V4L2/RGA3 и бенчмарк NPU vs CPU |
| [docs/10-armbian-upstream-pr.md](docs/10-armbian-upstream-pr.md) | Внесение Firefly ROC-RK3588-RT в официальный Armbian (`armbian/build` + `armbian/armbian.github.io`) и автосборка |

---

## Быстрый старт (следующие шаги)

1. Развернуть выделенную **Linux Build VM** (Ubuntu 24.04 LTS Server или Fedora Server 43/44, 8–12 vCPU, 16–32 ГБ RAM, 150–250 ГБ SSD, **Bridged LAN**) по инструкции [docs/05-vm-and-bench-setup.md](docs/05-vm-and-bench-setup.md).
2. Когда плата **Firefly ROC-RK3588-RT** окажется на руках — выполнить обязательный **Stage 0** (снятие лога UART2 на 1.5 Мбод, дамп `/proc/device-tree`, полный бэкап заводской eMMC через Maskrom) по [docs/02-hardware-roc-rk3588-rt.md](docs/02-hardware-roc-rk3588-rt.md).
3. Перейти к реализации каркаса репозитория и `rk3588-hil-mcp` согласно **Phase 1–2** в [docs/06-implementation-roadmap.md](docs/06-implementation-roadmap.md).
