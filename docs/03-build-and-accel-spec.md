# 03. Спецификация сборки, ядер, дистрибутивов и ускорения

## 1. Командный интерфейс сборки (`forge` CLI)

Все команды запускаются с Windows-хоста (через SSH-мост на Linux Build VM) либо локально внутри Build VM:

| Команда | Назначение | Ожидаемое время (с кешем) |
|---|---|---|
| `forge doctor` | Проверить SSH к Build VM, Docker/Podman, `binfmt_misc`, свободное место, TFTP/NFS | ~3 сек |
| `forge sync` | Синхронизировать локальные конфиги/патчи/DTS на Build VM (`rsync`) | ~2 сек |
| `forge build uboot --board <id>` | Собрать L0 (`idbloader.img`, `u-boot.itb`) в контейнере `cross-build` | ~1–2 мин |
| `forge build dtb --board <id> --kernel <track>` | Пересобрать только DTB и оверлеи | **~5 сек** |
| `forge build kernel --board <id> --kernel <track>` | Инкрементально собрать `Image`, модули, заголовки (`ccache`) | **~20–60 сек** |
| `forge build rootfs --distro <d> --release <r> --kernel <track> --profile <p>` | Собрать L2 rootfs в контейнере дистрибутива | ~3–8 мин |
| `forge build image --board <id> --distro <d> --release <r> --kernel <track> --profile <p>` | Собрать финальный загрузочный GPT-образ `.img.zst` | ~30–60 сек |
| `forge publish netboot --board <id> --kernel <track> [--nfs-rootfs <tar>]` | Выложить `Image`, `.dtb`, `initrd` в `/srv/tftp/rk3588/` и (опц.) rootfs в `/srv/nfs/rk3588/` | ~5–15 сек |

### Стандарт именования артефактов

```text
<board>-<distro><release>-<profile>-<kernel_track>-<YYYYMMDD>-<short_sha>.img.zst
Пример:
firefly-roc-rk3588-rt-ubuntu24.04-server-bsp-6.1-20270115-a1b2c3d.img.zst
firefly-roc-rk3588-rt-fedora43-desktop-mainline-6.18-20270115-a1b2c3d.img.zst
```

---

## 2. Слой L0: Загрузчик U-Boot и разметка диска

### 2.1. Конфигурация U-Boot

- **Основной путь:** upstream **U-Boot** + пинованный **`rockchip-linux/rkbin`** (`DDR init` TPL + `BL31` ATF). Это даёт единый, чистый загрузчик со стандартным механизмом `extlinux.conf` и поддержкой TFTP/NFS для обоих треков ядра.
- **Резервный путь (fallback):** vendor U-Boot (из дерева Firefly/Rockchip), если на этапе отладки обнаружится специфика инициализации конкретного контроллера или `resource.img`.
- **Команды окружения для быстрого netboot:**
  - `run netboot` — загрузка `Image` и `rk3588-roc-rt.dtb` по TFTP с `tftp_server_ip` и монтирование rootfs по NFS (`/srv/nfs/rk3588/current`) либо с локального раздела (`PARTUUID=`).
  - `extlinux.conf` (на разделе `/boot`) содержит 3 записи:
    1. `default` — стабильное проверенное ядро;
    2. `test` — последнее тестируемое ядро (`Image.test` + `rk3588-roc-rt.test.dtb`);
    3. `recovery` — минимальная конфигурация с `earlycon` и отключёнными экспериментальными модулями.

### 2.2. Разметка GPT-образа (microSD / eMMC)

| Область | Смещение / размер | Назначение | ФС / содержимое |
|---|---|---|---|
| GPT header | секторы `0..33` | Таблица разделов | Primary GPT |
| `idbloader` | сектор **`64`** (`32 KiB`) | DDR init + U-Boot SPL | raw `idbloader.img` |
| `u-boot` | сектор **`16384`** (`8 MiB`) | U-Boot + BL31 ATF | raw `u-boot.itb` |
| Раздел 1 (`boot`) | старт `16 MiB`, размер `512 MiB` | Ядро, initrd, DTB, `extlinux.conf` | `ext4` или `vfat` (label: `BOOT`) |
| Раздел 2 (`rootfs`) | старт `528 MiB`, до конца образа | Корневая ФС дистрибутива | `ext4` (label: `ROOTFS`, авторасширение `growpart`/`resize2fs` при 1-м запуске) |

### 2.3. Режим `rootfs` на NVMe SSD

При установке корневой ФС на NVMe (M.2 2242):
- `idbloader.img` и `u-boot.itb` остаются на **eMMC** или **microSD**;
- в `extlinux.conf` и `/etc/fstab` указывается `PARTUUID=` раздела на NVMe;
- драйверы PCIe/NVMe должны быть вкомпилированы в ядро (`=y`) или включены в `initramfs`.

---

## 3. Слой L1: Двухтрековая стратегия ядра

| Параметр | Track A: `bsp-6.1` | Track B: `mainline-6.18+` |
|---|---|---|
| **Источник** | `armbian/linux-rockchip` (`rk-6.1-rkr*`) | `torvalds/linux` / `linux-stable` (`6.18+`) |
| **DTS платы** | BSP DTS + локальные оверлеи `dts/bsp-6.1/` | Upstream `rk3588-roc-rt.dts` + патчи `dts/mainline-6.18/` |
| **NPU** | `rknpu` (≥ `0.9.8` для **RKLLM** + **RKNN**) | Открытый `rocket` (`drivers/accel/rocket`) |
| **VPU (видео)** | `rkmpp` (декод + энкод H.265/H.264/AV1) + `RGA3` | V4L2 Stateless (`hantro_vpu` / `rkvdec`, в основном декодирование) |
| **GPU (Mali-G610)** | **Переключатель `gpu_driver`**: `panthor` (backport, открытый Mesa/Vulkan) **или** `mali_kbase` (проприетарный `libMali` OpenCL/Vulkan) | Нативный `panthor` (Mesa Vulkan 1.4 / OpenGL / Rusticl OpenCL) |
| **Основной сценарий** | Продакшн-ускорение AI (LLM/CV) и медиа-пайплайны (FFmpeg/GStreamer) | Чистый upstream, современные ядра, разработка open-source стека |

> [!TIP]
> **Про выбор GPU на `bsp-6.1`:** одновременная установка `panthor` и `mali_kbase`/`libMali` вызывает конфликты. В `kernel.yaml` и `03-install-accel.sh` заложен явный переключатель `gpu_driver: panthor | mali_kbase`, который согласованно меняет и модуль ядра, и userspace-библиотеки.

### 3.1. Задел для open-source стека (Extension Hooks)

Чтобы легко развивать полностью открытый стек на `mainline-6.18+`, в проект закладываются готовые точки расширения:

1. **`kernels/mainline-6.18/config.d/60-opensource-accel.fragment`** — единый фрагмент опций для `DRM_PANTHOR`, `DRM_ACCEL_ROCKET`, `VIDEO_ROCKCHIP_VDEC`/`VIDEO_HANTRO`, `DMA_BUF_HEAPS`, `IOMMU_SUPPORT`.
2. **`kernels/mainline-6.18/patches/opensource-stack/`** — пустой каталог с `README.md` для подкладывания out-of-tree патчей (например, новых кодеков `rkvdec`/`rkvenc` или улучшений `rocket`).
3. **`distros/<distro>/hooks/03-install-accel.sh`** (ветка `ACCEL_STACK=mainline-opensource`):
   - **GPU Compute:** сборка/установка свежей Mesa (`panfrost`/`panthor`, Vulkan ICD, `rusticl` OpenCL) и подготовка рецепта для `llama.cpp` с бэкендом `-DGGML_VULKAN=ON`.
   - **NPU Open-Source:** документированный хук для сборки **Mesa Teflon** (TFLite delegate) поверх `/dev/accel/accel0` (`rocket`).
   - **VPU Open-Source:** документированный хук для сборки `ffmpeg` с патчами `v4l2-request` и проверки через `v4l2-ctl`.

---

## 4. Слой L2/L3: Плагины дистрибутивов и профили редакций

### 4.1. Ubuntu (`24.04 LTS`, `26.04`)

- **Сборщик:** `mmdebstrap` (в контейнере `distros/ubuntu/Containerfile` с `qemu-user-static`).
- **Установка ядра:** пакет или прямая установка `Image` + `/lib/modules/<kver>` + DTB + `initramfs-tools` (`dracut` опционально).
- **Ускорение (`bsp-6.1`):** установка/сборка `mpp` (`rkmpp`), `librga`, `ffmpeg-rockchip`, `gstreamer-rockchip` (`gst-rockchip`), `librknnrt`, `rkllm-runtime`, Mesa/`panthor` (или `libMali`).
- **Ускорение (`mainline-6.18+`):** свежий Mesa из PPA/бэкпорта или локального пакета, подготовка `teflon` и `llama.cpp` (Vulkan).

### 4.2. Fedora (`43`, `44`)

- **Сборщик:** `dnf5 --installroot="$ROOTFS_DIR" --forcearch=aarch64` (альтернативно `mkosi`) в контейнере `distros/fedora/Containerfile`.
- **Установка ядра:** установка в `/boot` + генерация initramfs через `dracut` с явным включением модулей NVMe/MMC/PCIe/ext4.
- **Особенности SELinux:**
  - на этапе bring-up устанавливается режим `permissive` (фиксируется в `/etc/selinux/config`), чтобы SELinux не мешал первичной диагностике драйверов;
  - в Phase 6 добавляется кастомный модуль политики (`semodule`) для доступа к узлам `/dev/rknpu`, `/dev/mpp_service`, `/dev/rga`, `/dev/dri/renderD*`, `/dev/accel/accel*`, после чего можно переключить в `enforcing`.
- **Userspace-ускорение:** локальная сборка RPM (или `/opt/rockchip-accel` с файлами `ld.so.conf.d`) для `rkmpp`, `librga`, `ffmpeg-rockchip`, `gstreamer-rockchip`, `librknnrt`, `rkllm-runtime`.

### 4.3. Профили редакций (L3)

| Профиль | Назначение | Ключевой состав пакетов |
|---|---|---|
| **`server`** (базовый) | Headless-система под AI, сеть, разработку и CI-тесты | `openssh-server`, `systemd-networkd` / `NetworkManager`, serial getty на `ttyS2@1500000`, `ethtool`, `nvme-cli`, `pciutils`, `usbutils`, `i2c-tools`, `dtc`, `lm-sensors`, `iperf3`, `podman`/`docker`, AI/media CLI (`ffmpeg`, `gstreamer`, runtimes), `tests/board-smoke/` |
| **`desktop`** (надстройка) | Графическая среда с аппаратным ускорением | Всё из `server` + Wayland-окружение (GNOME / KDE / Sway на выбор), Mesa Vulkan/EGL/GBM, `pipewire`, `mesa-utils`/`vulkan-tools`, видеоплеер с HW-декодированием (`mpv` / `gst-play-1.0`) |

---

## 5. Стек ускорения и набор smoke-тестов (`tests/board-smoke/`)

Скрипты запускаются на загруженной плате (по SSH или через UART2) и выводят структурированный отчёт `PASS` / `FAIL` / `SKIP` в формате JSON + текст:

| Категория | Что проверяется | `bsp-6.1` | `mainline-6.18+` |
|---|---|---|---|
| **System Health** | Критические ошибки в `dmesg --level=err,crit,alert,emerg`, линки Ethernet (`ethtool`), температура, CPUfreq, чтение/запись storage | Обязательно | Обязательно |
| **NPU — LLM** | Наличие устройства NPU, загрузка тестовой квантованной модели (например, Qwen/TinyLlama) через `rkllm-runtime`, замер tok/s и частоты NPU через sysfs | `rkllm-runtime` (`/dev/rknpu`) | `SKIP` (пока нет RKLLM upstream; документированный статус) |
| **NPU — CV** | Инференс тестовой модели | `librknnrt` (RKNN) | Проверка `/dev/accel/accel0` (`rocket`) + опц. прогон TFLite/Teflon |
| **GPU Compute** | Проверка Vulkan ICD (`vulkaninfo --summary`), OpenCL (`clinfo`), опциональный прогон маленькой GGUF-модели в `llama.cpp` (`Vulkan`) | `panthor` или `mali_kbase` | `panthor` (Vulkan 1.4 + `rusticl`) |
| **Video — FFmpeg** | Декод **H.264 / H.265** (и AV1) + энкод H.264/H.265 тестового ролика с проверкой нагрузки CPU и целостности кадра | `h264_rkmpp`, `hevc_rkmpp`, `av1_rkmpp` | `v4l2` / `v4l2-request` (статус декодирования) |
| **Video — GStreamer** | Короткий пайплайн `gst-launch-1.0` до `fakesink` | `mppvideodec`, `mpph264enc`, `mpph265enc` | `v4l2codecs` (при наличии) |
