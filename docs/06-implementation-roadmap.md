# 06. Поэтапная дорожная карта реализации и реестр рисков

## 1. Зависимости фаз

```mermaid
flowchart TD
    P0A["Phase 0A: Развёртывание Linux Build VM (Bridged + Docker + TFTP/NFS)"]
    P0B["Phase 0B (Stage 0): Получение платы, UART лог, DTB дамп и Maskrom бэкап"]
    P1["Phase 1: Каркас репозитория, контейнеры и forge CLI (SSH-мост)"]
    P2["Phase 2: rk3588-hil-mcp + правила и скиллы Antigravity"]
    P3["Phase 3: L0 U-Boot + rkbin и проверка TFTP/NFS netboot"]
    P4["Phase 4: L1 Двухтрековое ядро (bsp-6.1 + mainline-6.18+) и DTS платы"]
    P5["Phase 5: L2 Плагины Ubuntu/Fedora + образы Server + NVMe rootfs"]
    P6["Phase 6: Стек ускорения (LLM/RKNN/VPU/GPU) + smoke-тесты + SELinux"]
    P7["Phase 7: Профиль Desktop (Wayland) и проверка шаблона второй платы"]

    P0A --> P1
    P1 --> P2
    P1 --> P3
    P0B --> P3
    P0B --> P4
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P6
    P6 --> P7
```

> [!NOTE]
> Программную часть (**Phase 1** и **Phase 2**) можно начать сразу после создания **Build VM (Phase 0A)**, даже пока платы физически нет на руках. Однако любые операции записи на eMMC и финальная калибровка DTS (**Phase 3–4**) строго зависят от **Phase 0B (Stage 0)**.

---

## 2. Подробный план по фазам

### Phase 0 — Подготовка стенда и Stage 0 Hardware Discovery
- **Цель:** готовая Build VM и полностью задокументированная/забэкапленная физическая плата.
- **Подзадача 0A (Build VM):** настроить VM (8–12 vCPU, 16–32 ГБ RAM, 150–250 ГБ SSD, Bridged LAN), Docker/Podman + `binfmt_misc arm64`, `tftpd-hpa`, `nfs-kernel-server`, SSH-ключи с Windows.
- **Подзадача 0B (Stage 0 на плате):** снять заводской лог UART2 (`1500000 8N1`), собрать `/proc/device-tree`, `lspci`, `ip link`, `ethtool -i`, выполнить Maskrom-бэкап eMMC с SHA256 и `BACKUP_VERIFIED.json`, сверить число Ethernet-портов (2 vs 3) и ревизию SoC (`RK3588` vs `RK3588J`).
- **Критерий готовности (DoD):** `docker run --platform linux/arm64 alpine uname -m` возвращает `aarch64`; TFTP/NFS доступны в LAN; `backups/factory/<date>/BACKUP_VERIFIED.json` создан и проверен.

### Phase 1 — Каркас репозитория, контейнеры и `forge` CLI
- **Цель:** воспроизводимая инфраструктура кросс-сборки, управляемая с Windows-хоста.
- **Результаты:** структура каталогов из `docs/01-architecture.md`, `docker/Containerfile.cross-build`, базовые `board.yaml`/`kernel.yaml`/`distro.yaml`, утилита `forge` (`doctor`, `sync`, `build`, `publish netboot`).
- **Зависимости:** Phase 0A.
- **DoD:** `forge doctor` с Windows-хоста подтверждает SSH, Docker, `binfmt_misc`, свободное место и TFTP/NFS с нулём ошибок.

### Phase 2 — `rk3588-hil-mcp` и правила/скиллы Antigravity
- **Цель:** безопасное подключение Antigravity к COM-порту на 1.5 Мбод.
- **Результаты:** Python MCP-сервер (`tools/hil-mcp/`) с ring buffer, `BootAnalyzer`, `PowerController` (`manual` + заглушки `usb_relay`/`http_smartplug`), `MaskromAdapter`, гейтами Tier 0/1/2 (`confirm_actions`), а также `.agent/rules/` и `.agent/skills/`.
- **Зависимости:** Phase 1 (параллельно с Phase 0B).
- **DoD:** unit-тесты анализатора логов и политики безопасности проходят; Antigravity видит инструменты MCP и корректно блокирует Tier 1/2 без `user_confirmed=true` (включая проверку `BACKUP_VERIFIED.json` для Tier 2).

### Phase 3 — L0 Загрузчик (U-Boot + `rkbin`) и TFTP/NFS Netboot
- **Цель:** чистый загрузчик и быстрый цикл доставки ядра/DTB без перетыкания microSD.
- **Результаты:** сборка `idbloader.img` + `u-boot.itb`, настройка `extlinux.conf` (`default`/`test`/`recovery`), рабочий макрос `run netboot` (TFTP + NFS), запись первого тестового носителя **только на microSD**.
- **Зависимости:** Phase 0B, Phase 1, Phase 2.
- **DoD:** плата стартует с microSD, `rk3588-hil-mcp` ловит prompt U-Boot и (после подтверждения пользователя) успешно запускает загрузку тестового файла по TFTP с Build VM.

### Phase 4 — L1 Двухтрековое ядро (`bsp-6.1` + `mainline-6.18+`) и DTS
- **Цель:** оба трека ядра загружаются на плате с рабочей базовой периферией.
- **Результаты:** `config.d/` фрагменты, выверенные оверлеи/патчи `dts/bsp-6.1/` и `dts/mainline-6.18/`, задел `60-opensource-accel.fragment`, обновлённый `board-expect.yaml`.
- **Зависимости:** Phase 0B, Phase 3.
- **DoD:** оба ядра доходят до `LOGIN` по TFTP/NFS без Kernel Panic; работают eMMC, microSD, NVMe, USB и все фактические Ethernet-порты (проверено `ethtool` + `iperf3`).

### Phase 5 — L2 Плагины Ubuntu и Fedora + образы `server` + NVMe rootfs
- **Цель:** воспроизводимые загрузочные GPT-образы для Ubuntu (`24.04`/`26.04`) и Fedora (`43`/`44`).
- **Результаты:** контейнеры и 4 хука для `ubuntu` (`mmdebstrap`) и `fedora` (`dnf5`/`dracut`), сборка `.img.zst` для профиля `server`, документированный сценарий переноса `rootfs` на NVMe SSD (`PARTUUID=`).
- **Зависимости:** Phase 4.
- **DoD:** образы Ubuntu и Fedora загружаются с microSD (и в тестовом режиме с rootfs на NVMe), работает SSH, `ttyS2@1500000`, авторасширение раздела и сеть.

### Phase 6 — Стек ускорения (AI / Video / GPU) и smoke-тесты
- **Цель:** подтверждённая работа LLM, CV, видеокодеков H.265/H.264 и GPU Compute.
- **Результаты:** интеграция `rknpu`/`rkllm-runtime`/`librknnrt`, `rkmpp` + `RGA` + `ffmpeg-rockchip` + `gstreamer-rockchip` на `bsp-6.1`; `panthor` Vulkan 1.4 / `rusticl`, `rocket` (`/dev/accel/accel0`) и задел под Teflon / V4L2-request на `mainline-6.18+`; набор `tests/board-smoke/`; кастомная SELinux-политика для Fedora.
- **Зависимости:** Phase 5.
- **DoD:** smoke-тесты выводят `PASS` для `rkllm-runtime`, `librknnrt`, `ffmpeg`/`gst-launch` (H.264 + H.265), `vulkaninfo` (`llama.cpp` Vulkan) на `bsp-6.1`, а также `panthor` + probe `/dev/accel/accel0` на `mainline-6.18+`.

### Phase 7 — Опциональный профиль `desktop` и проверка расширяемости
- **Цель:** рабочий Wayland-десктоп с GPU-ускорением и подтверждение модульности архитектуры.
- **Результаты:** профиль `profiles/desktop/` (Wayland, Mesa, PipeWire, HW-плеер) для Ubuntu и Fedora; сухой прогон шаблона добавления второй платы RK3588 (проверка контракта `boards/<id>/`).
- **Зависимости:** Phase 6.
- **DoD:** графическая сессия запускается по HDMI/DP с аппаратным рендерингом и декодированием видео; проверка конфигурации второй платы проходит без изменения ядра фреймворка.

---

## 3. Реестр рисков и меры снижения

| Риск | Вероятность | Влияние | Мера снижения |
|---|---|---|---|
| **Расхождение ревизии платы** (2 vs 3 ETH, `RK3588` vs `RK3588J`, другой PMIC/Wi-Fi) | Высокая | Высокое | Обязательный **Stage 0** (дамп `/proc/device-tree`, `lspci`, `ethtool -i`) до правок DTS и любой записи в eMMC |
| **Мусор или потеря байтов на UART 1.5 Мбод** | Средняя | Высокое | Использовать только CH343 / FT232RL / CP2102N (3.3V TTL) и нативный Windows `rk3588-hil-mcp` с кольцевым буфером без USB passthrough |
| **Конфликт `panthor` vs `mali_kbase` / `libMali` на `bsp-6.1`** | Средняя | Среднее | Явный переключатель `gpu_driver` в `kernel.yaml`, разделённая установка userspace-библиотек |
| **SELinux в Fedora блокирует `/dev/rknpu`, `/dev/mpp_service`, `/dev/rga`** | Высокая | Среднее | Режим `permissive` на bring-up + отдельный модуль политики в Phase 6 |
| **Повреждение eMMC / нерабочий загрузчик** | Средняя | Высокое | Работа с microSD в Phase 3–5, строгий гейт Tier 2 + `BACKUP_VERIFIED.json`, восстановление через USB-C Maskrom |
| **Build VM в режиме NAT ломает TFTP/NFS** | Средняя | Высокое | Обязательный **Bridged LAN** и проверка `tftp`/`mount -t nfs` в `forge doctor` на Phase 0A |
| **Незрелость открытого NPU/VPU-стека в mainline (`rocket`, `rkvenc`)** | Высокая | Низкое | Двухтрековая архитектура: рабочие AI/медиа-задачи закрывает `bsp-6.1`, а `mainline-6.18+` держит готовые хуки расширения |
