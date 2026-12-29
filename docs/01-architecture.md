# 01. Архитектура системы RK3588 Linux Forge

## 1. Цели и принципы проектирования

1. **Поддержка нескольких плат RK3588/RK3588S** — все аппаратные отличия (DTS, оверлеи, U-Boot config, профили тестов) вынесены в каталог `boards/<board-id>/`.
2. **Поддержка нескольких дистрибутивов** — **Ubuntu** и **Fedora** подключаются как независимые плагины rootfs с единым контрактом хуков, что позволяет позже добавить Debian, Arch Linux ARM или Alpine без переписывания ядра сборки.
3. **Двухтрековая поддержка ядра** — переключение между `bsp-6.1` (максимальное аппаратное ускорение Rockchip) и `mainline-6.18+` (чистый upstream и open-source стек) на уровне одной переменной профиля.
4. **Быстрый цикл разработки для AI-агента** — пересборка DTB за секунды, инкрементальная пересборка ядра с `ccache` без пересборки rootfs, доставка тестовых сборок по TFTP/NFS.
5. **Воспроизводимость и независимость от хостовой ОС VM** — вся компиляция и сборка rootfs выполняются внутри контейнеров Docker/Podman.
6. **Безопасность железа (human-in-the-loop)** — жёсткое разделение операций чтения/диагностики и операций воздействия на плату (питание, ввод в UART, прошивка).

---

## 2. Топология системы и границы компонентов

```mermaid
flowchart TD
    subgraph WIN["Windows-хост"]
        IDE["Antigravity (IDE + AI-агент)"]
        RULES[".agent/rules и .agent/skills"]
        FORGE["forge CLI (оркестратор + SSH-мост)"]
        HIL["rk3588-hil-mcp (Python MCP-сервер)"]
        RING["Ring buffer (50k строк) + logs/serial/"]
        PWR_DRV["PowerController (manual / usb_relay / http_smartplug)"]
        MSK["RKDevTool / upgrade_tool (Windows)"]
    end

    subgraph VM["Linux Build VM (Bridged LAN, static IP)"]
        REPO["/opt/rk3588-forge (зеркало репозитория)"]
        C_BUILD["Контейнер cross-build (gcc-aarch64, dtc, ccache)"]
        C_UBU["Контейнер rootfs-ubuntu (mmdebstrap)"]
        C_FED["Контейнер rootfs-fedora (dnf5 / mkosi)"]
        TFTP_SRV["tftpd-hpa (/srv/tftp/rk3588)"]
        NFS_SRV["nfs-kernel-server (/srv/nfs/rk3588)"]
        ART["artifacts/ (образы, DTB, Image, tarballs)"]
    end

    subgraph HW["Стенд (LAN + UART + питание)"]
        SBC["Firefly ROC-RK3588-RT"]
        PDU["USB-реле / умная розетка (опц.)"]
    end

    IDE --> RULES
    IDE --> FORGE
    IDE --> HIL
    HIL --> RING
    HIL --> PWR_DRV
    HIL -.->|"Tier 2 gated"| MSK
    FORGE -->|"rsync / SSH Ed25519"| REPO
    REPO --> C_BUILD
    REPO --> C_UBU
    REPO --> C_FED
    C_BUILD --> ART
    C_UBU --> ART
    C_FED --> ART
    ART --> TFTP_SRV
    ART --> NFS_SRV
    HIL -->|"COMx @ 1 500 000 8N1"| SBC
    PWR_DRV --> PDU
    PDU --> SBC
    MSK -.->|"USB-C OTG Maskrom"| SBC
    TFTP_SRV -->|"UDP 69"| SBC
    NFS_SRV -->|"TCP/UDP 2049"| SBC
```

### Распределение ролей

- **Windows-хост** — рабочее место разработчика и точка подключения USB-устройств (USB-UART адаптер, USB-C кабель для Maskrom, опциональное USB-реле). Отсутствие USB passthrough в VM исключает отвалы COM-порта на 1.5 Мбод.
- **Linux Build VM** — вычислительный узел на выделенном виртуальном диске `ext4`/`xfs` с контейнерами сборки и сетевыми службами `tftpd-hpa` + `nfs-kernel-server`, подключённый к локальной сети платы через **Bridged adapter**.
- **Целевая плата** — подключается к тому же L2-сегменту LAN (для TFTP/NFS и SSH), к Windows-хосту по 3-проводному UART2 (3.3V TTL) и опционально к управляемому питанию.

---

## 3. Четырёхслойная архитектура прошивок

Каждый слой имеет независимый вход, кешируемый результат и может пересобираться отдельно:

| Слой | Компоненты | Исходники / инструменты | Артефакт слоя |
|---|---|---|---|
| **L0: Bootloader** | `idbloader.img` (DDR + SPL), `u-boot.itb` (U-Boot + BL31 ATF + OP-TEE опц.) | `u-boot` (upstream) + `rockchip-linux/rkbin`; fallback на vendor U-Boot при необходимости | `artifacts/l0/<board>/` |
| **L1: Kernel & DTS** | `Image`, `modules.tar.zst`, `headers.tar.zst`, `rk3588-roc-rt.dtb`, `*.dtbo` | **Track A:** `armbian/linux-rockchip` (`rk-6.1-rkr*`) <br>**Track B:** `torvalds/linux` / `linux-stable` (`6.18+`) | `artifacts/l1/<board>/<kernel>/` |
| **L2: Distro Rootfs** | Чистая файловая система целевого дистрибутива + пакеты ядра и userspace-ускорения | **Ubuntu:** `mmdebstrap` (`24.04` / `26.04`) <br>**Fedora:** `dnf5 --installroot` / `mkosi` (`43` / `44`) | `artifacts/l2/<distro>-<release>-<kernel>.tar.zst` |
| **L3: Profiles & Packagers** | Наложение профиля (`server` / `desktop`), настройка сервисов, `extlinux.conf`, разметка GPT / упаковка для netboot | `sfdisk`, `mkfs.ext4`, `mkfs.vfat`, `dd` (или публикация в `/srv/tftp` + `/srv/nfs`) | `.img.zst`, netboot-бандл, update-тарбол |

---

## 4. Целевая структура репозитория

```text
linux_works/
├── README.md
├── docs/                                # Спецификации и дорожная карта (текущий этап)
│   ├── 01-architecture.md
│   ├── 02-hardware-roc-rk3588-rt.md
│   ├── 03-build-and-accel-spec.md
│   ├── 04-hil-mcp-and-agent-spec.md
│   ├── 05-vm-and-bench-setup.md
│   └── 06-implementation-roadmap.md
├── configs/
│   └── bench.yaml.example               # Шаблон конфигурации стенда (COM, VM, TFTP, реле, safety)
├── boards/
│   └── firefly-roc-rk3588-rt/
│       ├── board.yaml                   # Паспорт платы, смещения, консоли, цели сборки
│       ├── dts/
│       │   ├── bsp-6.1/                 # Патчи/оверлеи поверх BSP DTS
│       │   └── mainline-6.18/           # Правки/оверлеи поверх upstream rk3588-roc-rt.dts
│       ├── uboot/
│       │   ├── defconfig.fragment       # Фрагмент U-Boot для платы
│       │   └── extlinux.conf.j2         # Шаблон меню загрузки (default / test / recovery)
│       └── tests/
│           └── board-expect.yaml        # Ожидаемые устройства (ETH, NVMe, eMMC, PCIe) после Stage 0
├── bootloaders/
│   ├── uboot-mainline/                  # Версия, патчи, правила сборки U-Boot
│   └── rkbin/                           # Пинованный коммит DDR/BL31 бинарников Rockchip
├── kernels/
│   ├── bsp-6.1/
│   │   ├── kernel.yaml
│   │   ├── config.d/                    # Фрагменты ядра (base, net, npu, vpu, gpu-switch, debug)
│   │   └── patches/
│   └── mainline-6.18/
│       ├── kernel.yaml
│       ├── config.d/                    # Включает opensource-accel.fragment
│       └── patches/
├── distros/
│   ├── ubuntu/
│   │   ├── distro.yaml
│   │   ├── Containerfile
│   │   └── hooks/
│   │       ├── 01-bootstrap.sh
│   │       ├── 02-install-kernel.sh
│   │       ├── 03-install-accel.sh
│   │       └── 04-configure-system.sh
│   └── fedora/
│       ├── distro.yaml
│       ├── Containerfile
│       └── hooks/
│           ├── 01-bootstrap.sh
│           ├── 02-install-kernel.sh
│           ├── 03-install-accel.sh
│           └── 04-configure-system.sh
├── profiles/
│   ├── server/                          # Базовый headless-профиль (SSH, сеть, AI/media CLI, утилиты)
│   └── desktop/                         # Опциональный слой Wayland + GPU ускорение + PipeWire
├── docker/
│   ├── Containerfile.cross-build        # Единый контейнер для U-Boot, kernel, DTC, image packaging
│   └── docker-compose.bench.yml         # Опциональный запуск tftpd-hpa + NFS на Build VM
├── tools/
│   ├── forge-cli/                       # CLI управления сборкой и SSH-мост к Build VM
│   └── hil-mcp/                         # Python MCP-сервер (COM-порт, анализатор логов, Power, Maskrom)
├── tests/
│   └── board-smoke/                     # Набор smoke-тестов на самой плате (LLM, RKNN, VPU, GPU, сеть)
├── .agent/
│   ├── rules/
│   │   └── rk3588-safety-and-workflow.md
│   └── skills/
│       ├── rk3588-build/SKILL.md
│       ├── rk3588-serial-debug/SKILL.md
│       └── rk3588-dts-porting/SKILL.md
├── artifacts/                           # [gitignored] Собранные образы, ядра, DTB
├── backups/                             # [gitignored] Заводские дампы Stage 0 (строго защищены)
└── logs/                                # [gitignored] Логи COM-порта и сборок
```

---

## 5. Декларативные схемы конфигурации

### 5.1. `boards/firefly-roc-rk3588-rt/board.yaml`

```yaml
id: firefly-roc-rk3588-rt
name: Firefly ROC-RK3588-RT
soc: rk3588
soc_variant: commercial          # commercial (RK3588, 2.4 GHz) | industrial (RK3588J, 1.6 GHz)
arch: arm64

console:
  uart_device: ttyS2
  baud: 1500000
  earlycon: uart8250,mmio32,0xfeb50000

bootloader:
  provider: uboot-mainline
  defconfig: roc-rk3588-rt_defconfig   # уточняется на этапе Stage 0 / Phase 3
  idbloader_sector: 64                 # 32 KiB
  uboot_itb_sector: 16384              # 8 MiB
  rkbin_ddr_glob: "bin/rk35/rk3588_ddr_lp4_2112MHz_lp5_2400MHz_v*.bin"
  rkbin_bl31_glob: "bin/rk35/rk3588_bl31_v*.elf"

kernels:
  bsp-6.1:
    dtb: rockchip/rk3588-roc-rt.dtb
    dts_overlay_dir: dts/bsp-6.1
  mainline-6.18:
    dtb: rockchip/rk3588-roc-rt.dtb
    dts_overlay_dir: dts/mainline-6.18

storage:
  emmc: true
  sdcard: true
  nvme_rootfs: true
  maskrom_usb: true

expected_hardware:
  # Обновляется после обязательного Stage 0 (дамп /proc/device-tree, lspci, ip link)
  ethernet_ports: "TBD_STAGE_0"        # спека Firefly: 3x RJ45 (2x1G + 1x2.5G); по памяти: 2x ETH
  wifi_module: "TBD_STAGE_0"
  pmic: "TBD_STAGE_0"
```

### 5.2. `kernels/<track>/kernel.yaml`

```yaml
id: bsp-6.1                            # или mainline-6.18
repo: https://github.com/armbian/linux-rockchip.git
branch: rk-6.1-rkr5.1                  # пинуется на конкретный тег/SHA при реализации
arch: arm64
defconfig: rockchip_linux_defconfig
config_fragments:
  - config.d/00-base.fragment
  - config.d/10-network.fragment
  - config.d/20-storage-nvme.fragment
  - config.d/30-npu-rknpu.fragment
  - config.d/40-vpu-rkmpp.fragment
  - config.d/50-gpu-select.fragment    # переключатель panthor / mali_kbase
patch_dir: patches/
accel_stack: rockchip-bsp              # rockchip-bsp | mainline-opensource
gpu_driver: panthor                    # panthor | mali_kbase (для OpenCL blob)
```

### 5.3. `distros/<distro>/distro.yaml`

```yaml
id: fedora                             # ubuntu | fedora
releases:
  - "43"
  - "44"
builder: dnf5                          # mmdebstrap | dnf5 | mkosi
containerfile: Containerfile
selinux_bringup_mode: permissive       # только для Fedora
hooks:
  bootstrap: hooks/01-bootstrap.sh
  install_kernel: hooks/02-install-kernel.sh
  install_accel: hooks/03-install-accel.sh
  configure_system: hooks/04-configure-system.sh
supported_profiles:
  - server
  - desktop
```

### 5.4. `configs/bench.yaml.example`

```yaml
build_vm:
  ssh_host: rk3588-build-vm
  remote_workspace: /opt/rk3588-forge
  tftp_root: /srv/tftp/rk3588
  nfs_root: /srv/nfs/rk3588
  tftp_server_ip: 192.168.1.50         # статический IP Bridged VM
  nfs_export_path: /srv/nfs/rk3588

serial:
  port: COM3                           # Windows COMx или Linux /dev/ttyUSBx
  baud: 1500000
  data_bits: 8
  parity: N
  stop_bits: 1
  rtscts: false
  ring_buffer_lines: 50000
  log_dir: logs/serial

power:
  backend: manual                      # manual | usb_relay | http_smartplug
  off_duration_sec: 3
  usb_relay:
    port: ""
    protocol: lcus                     # lcus | hid
  http_smartplug:
    url_on: ""
    url_off: ""
    url_status: ""

safety:
  mode: confirm_actions                # confirm_actions (по умолчанию) | semi_auto_netboot
  require_stage0_backup_for_tier2: true
  backups_dir: backups/factory
  allow_autonomous_tiers: [0]          # Tier 1 и Tier 2 требуют явного подтверждения
```

---

## 6. Контракты расширяемости

### 6.1. Добавление новой платы RK3588 / RK3588S

1. Создать каталог `boards/<vendor-board-name>/`.
2. Заполнить `board.yaml` (SoC, консоль, `rkbin` DDR/BL31, имена `.dtb`).
3. Положить DTS/оверлеи в `dts/bsp-6.1/` и/или `dts/mainline-6.18/`.
4. При необходимости добавить фрагмент U-Boot и `extlinux.conf.j2`.
5. Заполнить `tests/board-expect.yaml` после выполнения Stage 0.
6. Никаких правок в `distros/`, `profiles/` или `tools/` не требуется.

### 6.2. Добавление нового дистрибутива (плагин L2)

Любой новый дистрибутив (например, Debian 13 или Arch Linux ARM) обязан реализовать `distro.yaml`, `Containerfile` и **4 идемпотентных хука**:

| Хук | Входные переменные среды | Ответственность |
|---|---|---|
| `01-bootstrap.sh` | `ROOTFS_DIR`, `DISTRO_RELEASE`, `ARCH=arm64` | Развернуть минимальный userspace в `$ROOTFS_DIR` |
| `02-install-kernel.sh` | `ROOTFS_DIR`, `KERNEL_ARTIFACTS_DIR`, `KERNEL_TRACK` | Установить `Image`, модули, заголовки, DTB, обновить initramfs (при необходимости) |
| `03-install-accel.sh` | `ROOTFS_DIR`, `ACCEL_STACK`, `GPU_DRIVER`, `PROFILE` | Установить userspace-библиотеки (`rkmpp`/`rga`/`rknn`/`rkllm` или Mesa/`panthor`/`teflon`) |
| `04-configure-system.sh` | `ROOTFS_DIR`, `BOARD_YAML`, `PROFILE`, `NETBOOT_MODE` | Настроить `fstab` (`PARTUUID=` или NFS), сеть, SSH, консоль `ttyS2`, пакеты профиля и systemd-юниты |

---

## 7. Журнал архитектурных решений (ADR)

| ID | Решение | Альтернатива | Почему выбрано |
|---|---|---|---|
| **ADR-01** | Модульный 4-слойный фреймворк с переиспользованием git-репозиториев ядер | Монолитный Armbian Build Framework | Armbian не даёт нативного Fedora (`dnf5`), а точечная пересборка DTS/ядра AI-агентом в модульной схеме в разы быстрее и прозрачнее |
| **ADR-02** | Двухтрековое ядро (`bsp-6.1` + `mainline-6.18+`) | Только BSP или только Mainline | `bsp-6.1` закрывает **RKLLM/RKNN** и кодирование **H.265/H.264**, а `mainline-6.18+` даёт чистый upstream DTS, `panthor` Vulkan 1.4 и точку роста под `rocket` |
| **ADR-03** | Контейнеры сборки (Docker/Podman) в отдельной Linux VM | Нативная установка в WSL2 или VM | Текущий WSL2 имеет лишь 3.8 ГБ RAM; контейнеры дают одинаковую среду для Ubuntu и Fedora вне зависимости от ОС Build VM |
| **ADR-04** | Нативный Python MCP-сервер на Windows-хосте | Проброс USB-UART в Build VM | Исключает проблемы с USB passthrough и потерей байтов на 1.5 Мбод; даёт Antigravity постоянный буфер логов |
| **ADR-05** | Полуручной режим (3 уровня безопасности в MCP + правила Antigravity) | Полностью автономная прошивка/ребут | Защищает плату от кирпича и случайного затирания заводской eMMC до и после Stage 0; оставляет возможность выборочно ослабить Tier 1 для TFTP позже |
