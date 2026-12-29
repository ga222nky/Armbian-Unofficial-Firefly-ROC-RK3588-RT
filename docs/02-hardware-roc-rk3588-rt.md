# 02. Аппаратный профиль Firefly ROC-RK3588-RT и Stage 0

> [!WARNING]
> **Критическая сверка железа (обязательно до записи в eMMC):** плата сейчас **не находится на руках**. По памяти пользователя на ней **2 порта Ethernet**, тогда как официальная спецификация **Firefly ROC-RK3588-RT** указывает **3 порта RJ45** (`2× 1GbE` + `1× 2.5GbE`), а ряд соседних плат Firefly на RK3588 действительно имеет `2× Ethernet`. До подтверждения точной ревизии, SoC (`RK3588` vs `RK3588J`) и карты портов выполнять **любые** операции записи в eMMC **запрещено**.

---

## 1. Справочный профиль платы

| Подсистема | `ROC-RK3588-RT` (коммерческая) | `ROC-RK3588J-RT` (промышленная) | Примечания для портирования |
|---|---|---|---|
| **SoC** | Rockchip RK3588 (4×A76 до 2.4 ГГц + 4×A55) | Rockchip RK3588J (4×A76 до 1.6 ГГц + 4×A55) | Разные OPP-таблицы частот и напряжений в DTS |
| **GPU** | Mali-G610 MP4 | Mali-G610 MP4 | OpenGL ES 3.2, Vulkan 1.1–1.4, OpenCL |
| **NPU** | 6 TOPS (INT4/INT8/INT16, 3 ядра) | 6 TOPS | `rknpu` (BSP 6.1) / `rocket` (`mainline-6.18+`) |
| **VPU / RGA** | Декод: 8K60 H.265/VP9/AVS2, 8K30 H.264, 4K60 AV1; Энкод: 8K30 H.265/H.264; RGA3 | То же | Основной движок для FFmpeg/GStreamer |
| **RAM** | 4 / 8 / 16 / 32 ГБ LPDDR4/LPDDR4x | То же | Инициализируется DDR-бинарником из `rkbin` |
| **Хранилище** | eMMC (32/64/128 ГБ), слот microSD (TF), M.2 2242 (NVMe/SATA) | То же | Rootfs на NVMe поддерживается через U-Boot |
| **Сеть (офиц. спека)** | **3× RJ45**: `2× 1GbE` (SoC `GMAC0`/`GMAC1`, RGMII) + `1× 2.5GbE` (PCIe NIC) | То же | **Сверить на Stage 0!** Проверить PHY ID, RGMII-задержки и PCIe-чип (`r8169`/`r8125`) |
| **Беспроводная связь** | M.2 E-Key (2230) для Wi-Fi 6 / BT 5.0 | То же | Зависит от фактически установленной карты |
| **Видеовыходы** | HDMI 2.1 (8K60), HDMI 2.0 (4K60), DP 1.4 через USB-C | То же | Нужны узлы VOP2 / HDPTX / Type-C Alt Mode |
| **USB и расширение** | USB 3.0, USB 2.0, USB Type-C (OTG + DP), BTB 2×30 pin (PCIe, UART, USB, CAN) | То же | USB-C используется для **Maskrom** |
| **Аудио** | 3.5 мм джек (CTIA) | То же | Кодек уточняется из заводского DTB |
| **Питание** | DC 12V (5.5×2.1 мм, широкий вход 9–36V) | То же | Реле питания должно быть рассчитано минимум на 5А |

### Порядок загрузки BootROM (RK3588)

```text
SPI NOR (если распаяна) → eMMC → microSD (TF) → USB-C OTG (Maskrom fallback)
```

> [!NOTE]
> **Про NVMe:** встроенный BootROM RK3588 **не умеет** загружаться напрямую с M.2 NVMe. Для работы системы с NVMe SSD загрузчик (`idbloader.img` + `u-boot.itb`) размещается на **eMMC** или **microSD**, а U-Boot передаёт ядру корневую ФС на NVMe через `root=PARTUUID=<nvme-root-partuuid>`.

### Параметры отладочной консоли (UART2)

| Параметр | Значение |
|---|---|
| Порт | Debug **UART2** (`ttyS2`, `uart8250,mmio32,0xfeb50000`) |
| Скорость | **1 500 000 бод** (`1.5 Mbaud`) |
| Формат | `8N1` (8 бит данных, без чётности, 1 стоп-бит) |
| Управление потоком | Нет (`RTS/CTS = off`, `XON/XOFF = off`) |
| Логический уровень | **3.3V TTL** (5V-адаптеры повредят SoC!) |
| Проверенные чипы USB-UART | **CH343**, **FT232RL**, **CP2102N** (дёшевые PL2303/старые CH340 часто сыплют мусор на 1.5 Мбод) |

---

## 2. Обязательный Stage 0: Hardware Discovery & Factory Backup

Этот этап выполняется **один раз сразу после получения платы**, строго **до** любых экспериментов с eMMC или заменой загрузчика. Все артефакты сохраняются в `backups/factory/<YYYY-MM-DD>/` (каталог в `.gitignore`, запрещён к удалению агентом).

### Шаг 0.1. Первичный захват заводского лога по UART2

1. Подключить `GND↔GND`, `TX↔RX`, `RX↔TX` (линию **VCC не подключать!**).
2. Открыть COM-порт в `rk3588-hil-mcp` (или терминале) на скорости `1500000 8N1`.
3. Подать питание на плату и сохранить полный лог от `DDR`/`SPL` до `login:` в `backups/factory/<date>/stock-boot.log`.
4. Зафиксировать модель SoC (`RK3588` vs `RK3588J`), объём RAM, версию заводского U-Boot и ядра.

### Шаг 0.2. Сбор инвентаря оборудования из заводской ОС

Подключиться по UART2 или SSH к заводской системе и выполнить сбор диагностического пакета:

```bash
OUT=/tmp/stage0-discovery
mkdir -p "$OUT"
cp /proc/cmdline "$OUT/cmdline.txt"
cat /proc/device-tree/compatible | tr '\0' '\n' > "$OUT/compatible.txt"
dtc -I fs -O dts -o "$OUT/stock-live.dts" /proc/device-tree 2>"$OUT/dtc.err" || true
lspci -nnvv > "$OUT/lspci.txt" 2>&1 || true
lsusb -tv > "$OUT/lsusb.txt" 2>&1 || true
ip -br link > "$OUT/ip-link.txt" 2>&1 || true
for iface in $(ls /sys/class/net | grep -v lo); do
  echo "=== $iface ===" >> "$OUT/ethtool.txt"
  ethtool -i "$iface" >> "$OUT/ethtool.txt" 2>&1 || true
done
lsblk -f > "$OUT/lsblk.txt" 2>&1 || true
dmesg > "$OUT/dmesg.txt" 2>&1 || true
uname -a > "$OUT/uname.txt"
tar czf /tmp/stage0-discovery.tar.gz -C /tmp stage0-discovery
```

Перенести архив на Windows-хост и распаковать в `backups/factory/<date>/discovery/`.

### Шаг 0.3. Полный бэкап заводской eMMC через USB-C Maskrom

1. Перевести плату в режим **Maskrom** (кнопка Maskrom / Recovery при подаче питания по инструкции Firefly, USB-C подключён к Windows-хосту).
2. Проверить определение устройства в `RKDevTool` (Windows) или `rkdeveloptool ld` (Linux) — статус должен быть `Found One MASKROM Device`.
3. Сохранить:
   - таблицу разделов GPT (`partition.txt` / первые 32 МиБ);
   - загрузчик (`idbloader`, `uboot`, `trust`, `misc`, `boot`, `resource`/`dtb`);
   - по возможности полный образ заводской eMMC (для быстрого отката).
4. Записать контрольные суммы `SHA256SUMS.txt` и положить файл-маркер `backups/factory/<date>/BACKUP_VERIFIED.json` — без него Tier 2 операции в `rk3588-hil-mcp` будут заблокированы.

### Шаг 0.4. Сверка заводского DTS с upstream и Firefly BSP

Сравнить `stock-live.dts` с:
- mainline: `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts` (Linux `6.18+`);
- vendor BSP: `roc-rk3588-rt.dts` (из дерева Firefly / `armbian/linux-rockchip`).

Обязательный чек-лист сверки:
1. **Число и тип Ethernet-портов:** `gmac0`, `gmac1`, PCIe-контроллер 2.5GbE (чип, lane PCIe, reset/power GPIO, `tx_delay`/`rx_delay`).
2. **Точный `compatible` и PMIC:** `rk806-single` / `rk806-dual`, регуляторы питания CPU/GPU/NPU/PCIe/USB.
3. **Хранилище:** пины и режимы `sdhci` (eMMC HS400/HS200), `sdmmc` (TF), `pcie30` или `pcie2x1l*` (NVMe M.2).
4. **Дисплей и USB-C:** `hdmi0`, `hdmi1`, `usbdp_phy0`, `fusb302`/Type-C контроллер.
5. **Аудио, Wi-Fi/BT, LED, watchdog, кнопки, термодатчики.**
6. Обновить `boards/firefly-roc-rk3588-rt/board.yaml` и `tests/board-expect.yaml` реальными данными.

---

## 3. Стратегия ведения Device Tree (DTS)

Для обоих треков ядра DTS ведётся раздельно, без смешивания биндингов:

- **`boards/firefly-roc-rk3588-rt/dts/mainline-6.18/`** — базой служит upstream `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts`; локальные правки оформляются как минимальные `.patch` или `.dtso` оверлеи (проще поддерживать при обновлении ядра и при желании отправлять в upstream).
- **`boards/firefly-roc-rk3588-rt/dts/bsp-6.1/`** — оверлеи и правки поверх BSP DTS `armbian/linux-rockchip`, чтобы включать специфичные узлы `rknpu`, `mpp_srv`, `rga3`, `vop2` и сверенную периферию.

Каждая правка DTS фиксируется с комментарием источника (строка из `stock-live.dts` или замера на стенде) и проверяется компилятором `dtc` с нулём новых ошибок и проверкой `dmesg` после TFTP-загрузки.

---

## 4. Матрица верификации подсистем (Bring-Up)

| Подсистема | Проверка на `bsp-6.1` | Проверка на `mainline-6.18+` | Команда проверки |
|---|---|---|---|
| **UART2 (1.5 Мбод)** | Обязательно | Обязательно | Чтение полного лога в `rk3588-hil-mcp` |
| **eMMC** | Обязательно | Обязательно | `lsblk`, `mmc extcsd read`, read-test |
| **microSD** | Обязательно | Обязательно | Загрузка тестового образа, `lsblk` |
| **NVMe SSD (M.2)** | Обязательно | Обязательно | `nvme list`, `lspci -nn`, скорость чтения |
| **Ethernet (все порты)** | Обязательно | Обязательно | `ip -br link`, `ethtool <if>`, `iperf3` |
| **USB 3.0 / 2.0 / OTG** | Обязательно | Обязательно | `lsusb -t`, проверка накопителя |
| **Wi-Fi / BT (M.2 E-Key)** | По факту наличия модуля | По факту наличия | `rfkill list`, `iw dev`, `bluetoothctl` |
| **HDMI 2.1 / 2.0 / DP** | Обязательно (для Desktop) | Обязательно (для Desktop) | `modetest`, `/sys/class/drm/*/status` |
| **Audio 3.5mm** | Опционально | Опционально | `aplay -l`, `arecord -l` |
| **GPU (Mali-G610)** | `panthor` или `mali_kbase` | `panthor` (Vulkan 1.4) | `vulkaninfo --summary`, `glxinfo -B` |
| **VPU (H.265/H.264/AV1)** | `rkmpp` (encode + decode) | `hantro_vpu` / `rkvdec` (decode) | `ffmpeg` / `gst-launch-1.0` smoke-тест |
| **NPU (6 TOPS)** | `rknpu` (RKNN + RKLLM) | `rocket` (`/dev/accel/accel0`) | `/dev/rknpu` или `/dev/accel/accel0`, smoke-тест |
| **Thermal / DVFS** | Обязательно | Обязательно | `sensors`, `/sys/class/thermal`, cpufreq |
