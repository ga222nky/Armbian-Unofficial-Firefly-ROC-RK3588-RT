# 04. Спецификация `rk3588-hil-mcp` и работы AI-агента в Antigravity

## 1. Зачем нужен постоянный MCP-сервер (`rk3588-hil-mcp`)

Обычные одноразовые shell-команды плохо подходят для отладки встраиваемого Linux:
- теряют 2-секундное окно перехвата U-Boot (`Hit any key to stop autoboot`);
- не держат постоянное соединение с COM-портом на скорости **1 500 000 бод** между вызовами агента;
- не ведут сквозной кольцевой буфер логов и архивацию сессий;
- не обеспечивают программный контроль безопасности (подтверждение перед ребутом, вводом команд и прошивкой).

**`rk3588-hil-mcp`** — локальный Python MCP-сервер (Python 3.11+, `mcp` SDK, `pyserial`, `pydantic`, `pyyaml`), запускаемый на **Windows-хосте** (и совместимый с Linux `/dev/ttyUSB*`), который решает все эти задачи и предоставляет Antigravity структурированный интерфейс к стенду.

---

## 2. Внутренняя архитектура `rk3588-hil-mcp`

1. **Фоновый поток чтения UART (`SerialWorker`):**
   - постоянное открытие порта `COMx` на `1500000 8N1`, `rtscts=False`, `xonxoff=False`;
   - потокобезопасный кольцевой буфер на **50 000 строк** (поиск по курсору `since_seq` без потери строк между запросами агента);
   - автоматическая запись сырого (`*.raw.bin`) и очищенного от ANSI-последовательностей с таймстампами (`*.log`) файлов в `logs/serial/`.
2. **Детерминированный анализатор загрузки RK3588 (`BootAnalyzer`):**
   - конечный автомат стадий: `IDLE` → `DDR` → `SPL` → `BL31` → `UBOOT` → `KERNEL` → `SYSTEMD` → `LOGIN`;
   - выделение критических событий: `Kernel panic`, `Oops`, `Unable to handle kernel`, ошибки `probe of ... failed`, отсутствующие регуляторы, таймауты `pcie`/`gmac`/`mmc`/`nvme`, обнаруженные IP-адреса и интерфейсы `eth*`.
3. **Абстракция управления питанием (`PowerController` ABC):**
   - `manual` (по умолчанию до покупки реле) — возвращает инструкцию пользователю и ждёт старта загрузки на UART;
   - `usb_relay` — поддержка CH340/LCUS serial или USB HID реле с параметром `off_duration_sec` (по умолчанию 3 сек);
   - `http_smartplug` — HTTP API локальной умной розетки (Tasmota / Shelly) в той же LAN.
4. **Обёртка Rockchip Maskrom (`MaskromAdapter`):**
   - использует `RKDevTool` / `upgrade_tool` (Windows) или `rkdeveloptool` (Linux);
   - read-only обнаружение устройств (Tier 0) и строго защищённые операции бэкапа/прошивки (Tier 2).

---

## 3. Модель безопасности (3 уровня, полуручной режим)

Режим по умолчанию в `configs/bench.yaml`: **`safety.mode: "confirm_actions"`**.

Защита реализована **на двух независимых уровнях**:
1. **Программный гейт внутри MCP-сервера:** инструменты Tier 1 и Tier 2 поддерживают `dry_run=True` (показать точную команду и действие без выполнения). При `safety.mode: "confirm_actions"` сервер отклоняет вызов, если не передан явный флаг подтверждения пользователя (`user_confirmed=True`), а для Tier 2 дополнительно проверяет наличие файла `backups/factory/*/BACKUP_VERIFIED.json` (результат **Stage 0**).
2. **Правила и скиллы Antigravity:** обязывают агента сформулировать план действия, показать точную команду/параметры и дождаться ответа пользователя перед вызовом любого Tier 1 / Tier 2 инструмента.

> [!NOTE]
> Позже, когда TFTP-цикл будет полностью отлажен, можно осознанно переключить `safety.mode` на `"semi_auto_netboot"` в `bench.yaml`, разрешив агенту автономно перезагружать плату и выполнять **только** безопасный `run netboot`. Tier 2 (запись в eMMC/SD/Maskrom) остаётся строго защищённым всегда.

---

## 4. Каталог MCP-инструментов

### Tier 0 — Автономные (чтение, наблюдение, анализ)

| Инструмент | Основные параметры | Возвращаемые данные |
|---|---|---|
| `serial_list_ports` | — | Список COM-портов с VID/PID/описанием адаптера |
| `serial_open` | `port?`, `baud=1500000` | Статус открытия, путь к файлу лога сессии |
| `serial_close` | — | Подтверждение закрытия порта |
| `serial_status` | — | Состояние соединения, `seq`, текущая стадия загрузки, bytes RX/TX |
| `serial_read` | `since_seq?`, `tail_lines=200`, `strip_ansi=true` | Строки лога + новый `next_seq` |
| `serial_search_log` | `pattern` (regex), `context_lines=3`, `limit=50` | Совпадения с номерами строк и таймстампами |
| `serial_wait_for` | `pattern` (regex), `timeout_sec=30`, `since_seq?` | `matched: bool`, совпавшая строка, хвост лога |
| `serial_analyze_boot` | `session_id?` | JSON-отчёт: стадия, длительность, найденные panic/oops/probe-ошибки, IP, ETH |
| `power_status` | — | Активный бэкенд (`manual`/`usb_relay`/`http_smartplug`) и состояние |
| `maskrom_list_devices` | — | Найденные устройства `Maskrom` / `Loader` (read-only) |

### Tier 1 — Защищённые (требуют подтверждения пользователя)

| Инструмент | Основные параметры | Поведение |
|---|---|---|
| `serial_send` | `data`, `append_newline=true`, `dry_run=false`, `user_confirmed=false` | Отправить строку/символ (например, `Ctrl-C` или команду) в UART2 |
| `uboot_interrupt_and_run` | `commands: list[str]`, `timeout_sec=15`, `dry_run=false`, `user_confirmed=false` | Перехватить prompt `=>` U-Boot и выполнить список команд (например, `run netboot`) |
| `linux_serial_exec` | `command`, `timeout_sec=30`, `dry_run=false`, `user_confirmed=false` | Выполнить команду в Linux shell по UART2 и вернуть вывод + exit code |
| `power_cycle` | `off_duration_sec=3`, `dry_run=false`, `user_confirmed=false` | Выключить и включить питание платы (в режиме `manual` возвращает запрос пользователю) |
| `power_set` | `state: "on" \| "off"`, `dry_run=false`, `user_confirmed=false` | Включить или выключить питание платы |

### Tier 2 — Критические (подтверждение + проверка бэкапа Stage 0)

| Инструмент | Основные параметры | Поведение |
|---|---|---|
| `maskrom_backup_emmc` | `target_dir`, `mode: "bootloader" \| "full"`, `dry_run=false`, `user_confirmed=false` | Дамп разделов eMMC через USB-C Maskrom + SHA256 + `BACKUP_VERIFIED.json` |
| `flash_sd_image` | `image_path`, `disk_id`, `dry_run=false`, `user_confirmed=false` | Запись GPT-образа на microSD с проверкой, что цель — съёмный носитель |
| `maskrom_flash_emmc` | `image_path`, `dry_run=false`, `user_confirmed=false` | Запись в eMMC через Maskrom (**строго** после `BACKUP_VERIFIED.json`) |

---

## 5. SSH-мост к Linux Build VM (`forge` CLI)

Интеграция Antigravity (Windows) ↔ Linux Build VM строится поверх стандартного SSH (`Ed25519`, без пароля, host alias `rk3588-build-vm` в `~/.ssh/config`):

- `forge` CLI вызывает `rsync` (либо `tar | ssh`) для быстрой отправки изменённых DTS/патчей/конфигов в `/opt/rk3588-forge/` на VM;
- запускает сборку внутри нужного контейнера Docker/Podman;
- транслирует stdout/stderr компилятора (ошибки `dtc`, `gcc`, `dnf5`, `mmdebstrap`) прямо в вывод Antigravity;
- по запросу вызывает `forge publish netboot`, атомарно обновляя симлинки/файлы в `/srv/tftp/rk3588/`.

---

## 6. Правила и скиллы Antigravity (будущее наполнение `.agent/`)

| Файл | Назначение |
|---|---|
| `.agent/rules/rk3588-safety-and-workflow.md` | Глобальное правило проекта: всегда запрашивать подтверждение перед Tier 1/2, никогда не писать в eMMC без `BACKUP_VERIFIED.json`, сохранять UTF-8/LF, вести лог изменений DTS |
| `.agent/skills/rk3588-build/SKILL.md` | Пошаговая процедура выбора слоя (`dtb` / `kernel` / `uboot` / `rootfs` / `image`), вызова `forge` и разбора ошибок сборки |
| `.agent/skills/rk3588-serial-debug/SKILL.md` | Алгоритм работы с `rk3588-hil-mcp`: чтение лога по `since_seq`, запуск `serial_analyze_boot`, формулировка запроса пользователю перед `power_cycle` / `uboot_interrupt_and_run` |
| `.agent/skills/rk3588-dts-porting/SKILL.md` | Методика сравнения `stock-live.dts` с `bsp-6.1` и `mainline-6.18+`, генерация минимальных патчей/оверлеев и проверка периферии (ETH, PCIe, регуляторы) |

---

## 7. Сценарий одной итерации отладки (Human-in-the-Loop)

```mermaid
sequenceDiagram
    actor User as Пользователь
    participant AGY as Antigravity (Windows)
    participant VM as Linux Build VM (TFTP/NFS)
    participant MCP as rk3588-hil-mcp (COMx)
    participant Board as ROC-RK3588-RT

    User->>AGY: "Почини инициализацию 2.5G Ethernet в mainline DTS"
    AGY->>AGY: Правка patch/DTS (dts/mainline-6.18/)
    AGY->>VM: forge sync && forge build dtb && forge build kernel
    VM-->>AGY: OK (Image + rk3588-roc-rt.dtb собраны за 28s)
    AGY->>VM: forge publish netboot
    VM-->>AGY: Выложено в /srv/tftp/rk3588/
    AGY->>MCP: serial_open(baud=1500000) [Tier 0]
    AGY->>User: Запрос подтверждения: power_cycle + U-Boot "run netboot"
    User-->>AGY: Подтверждено
    AGY->>MCP: power_cycle(user_confirmed=true) [Tier 1]
    MCP->>Board: Сброс питания (реле или инструкция manual)
    Board-->>MCP: DDR -> SPL -> BL31 -> U-Boot prompt
    AGY->>MCP: uboot_interrupt_and_run(["run netboot"], user_confirmed=true) [Tier 1]
    MCP->>Board: Команда "run netboot" по UART2
    Board->>VM: Загрузка Image + DTB (TFTP) и rootfs (NFS)
    Board-->>MCP: Полный лог загрузки ядра Linux
    AGY->>MCP: serial_analyze_boot() [Tier 0]
    MCP-->>AGY: Стадия LOGIN, статус PCIe/ETH/dmesg ошибок
    AGY->>User: Отчёт о диагностике и предложение следующего шага
```
