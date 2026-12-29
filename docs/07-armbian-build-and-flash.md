# 07. Сборка Armbian и прошивка microSD для Firefly ROC-RK3588-RT v1.0

Эта инструкция описывает запуск готовой сборки **Armbian** для платы **Firefly ROC-RK3588-RT v1.0** на настроенной VM **`buildstation` (`192.168.2.192`)**, безопасную запись образа на **microSD** и снятие первого лога загрузки по **TTL UART2**.

---

## 1. Что уже подготовлено

- На `buildstation` (`192.168.2.192`, Ubuntu 26.04.1 LTS) склонирован чистый репозиторий **`/opt/armbian-build`**.
- Вся интеграция платы вынесена в **`/opt/armbian-build/userpatches/`** (зеркальная копия в репозитории: [armbian-overlay/](../armbian-overlay/)):
  - профиль платы: `config/boards/firefly-roc-rk3588-rt.csc` (`BOARDFAMILY="rockchip-rk3588"`, `KERNEL_TARGET="vendor,edge"`, `BOOT_FDT_FILE="rockchip/rk3588-roc-rt.dtb"`);
  - DTS-патч для **`vendor` (BSP 6.1)**: `kernel/rk35xx-vendor-6.1/0001-arm64-dts-rockchip-add-firefly-roc-rk3588-rt.patch` (портирован из официального Firefly `roc-rk3588-rt.dts` / `.dtsi`);
  - пресеты сборки:
    - `config-roc-rk3588-rt-vendor-cli.conf` — **Ubuntu 24.04 Noble CLI**, ядро **`vendor` (6.1)** *(рекомендуется для первого запуска и тестов NPU/VPU)*;
    - `config-roc-rk3588-rt-vendor-desktop.conf` — **Ubuntu 24.04 Noble XFCE Desktop**, ядро **`vendor` (6.1)**;
    - `config-roc-rk3588-rt-edge-cli.conf` — **Ubuntu 24.04 Noble CLI**, ядро **`edge` (mainline)**.
- Скомпилированные пакеты **U-Boot** и **Kernel (`vendor` 6.1.172)** уже лежат в кеше **`/opt/armbian-build/output/debs/`** (528 МБ, включая `rockchip/rk3588-roc-rt.dtb` — 299 464 байт), поэтому повторная сборка образа `.img.xz` выполняется значительно быстрее.
- В ветке **`edge` (mainline 7.4)** файл `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts` присутствует в upstream-ядре нативно — дополнительный патч не требуется.
- В пресетах задано `CPUS="8"`, чтобы избежать гонки параллельного `dtbs_install` на Ubuntu 26.04.

> [!NOTE]
> Если вы редактируете файлы в `c:\ai_projects\linux_works\armbian-overlay\` на Windows, синхронизируйте их на `buildstation` командой:
> ```powershell
> powershell -ExecutionPolicy Bypass -File c:\ai_projects\linux_works\armbian-overlay\sync-to-vm.ps1
> ```

---

## 2. Запуск сборки образа на `buildstation`

Подключитесь по SSH под пользователем **`ganky`** (не `root` — Armbian требует запуска от обычного пользователя с доступом к Docker):

```powershell
ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192
```

*(Если вы уже находитесь в открытой сессии `ganky`, выполните `newgrp docker` или переподключитесь по SSH, чтобы подхватилась группа `docker`.)*

Перейдите в `/opt/armbian-build` и выберите один из вариантов:

### Вариант A — Ubuntu 24.04 Noble CLI, ядро `vendor` (BSP 6.1, рекомендуется)

```bash
cd /opt/armbian-build
./compile.sh roc-rk3588-rt-vendor-cli
```

### Вариант B — Ubuntu 24.04 Noble XFCE Desktop, ядро `vendor` (BSP 6.1)

```bash
cd /opt/armbian-build
./compile.sh roc-rk3588-rt-vendor-desktop
```

### Вариант C — Ubuntu 24.04 Noble CLI, ядро `edge` (Mainline)

```bash
cd /opt/armbian-build
./compile.sh roc-rk3588-rt-edge-cli
```

### Вариант D — Интерактивное меню (TUI)

```bash
cd /opt/armbian-build
./compile.sh EXPERT=yes PREFER_DOCKER=yes
```
*(В меню выберите плату **`firefly-roc-rk3588-rt`**, нужную ветку `vendor` / `edge`, релиз и редакцию.)*

Готовые образы сохраняются в:

```bash
ls -lh /opt/armbian-build/output/images/
```

---

## 3. Скачивание образа на Windows

В PowerShell на Windows выполните (подставив фактическое имя файла из `output/images/`):

```powershell
New-Item -ItemType Directory -Force c:\ai_projects\linux_works\artifacts\images | Out-Null
scp rk3588-build-vm:/opt/armbian-build/output/images/Armbian_*firefly-roc-rk3588-rt*.img.xz c:\ai_projects\linux_works\artifacts\images\
```

---

## 4. Запись образа на microSD (eMMC не затрагивается)

> [!WARNING]
> Для первого запуска и снятия логов используйте **только microSD** (32–64 ГБ, A2/U3). Заводская eMMC остаётся нетронутой и служит резервной точкой отката.

### На Windows (Rufus / BalenaEtcher)
1. Выберите скачанный файл `.img.xz` (BalenaEtcher распаковывает `.xz` автоматически; для Rufus при необходимости распакуйте через 7-Zip).
2. Внимательно проверьте целевой диск — должна быть **только ваша microSD-карта**.
3. Запустите запись и дождитесь окончания верификации.

### На Linux (`dd`)
```bash
# Подставьте правильный блочный диск microSD (например, /dev/sdX)
lsblk
xzcat Armbian_*firefly-roc-rk3588-rt*.img.xz | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

---

## 5. Подключение TTL UART2 и снятие первого лога загрузки

> [!CAUTION]
> - Используйте USB-UART адаптер **строго `3.3V TTL`** на чипе **CH343**, **FT232RL** или **CP2102N** (поддерживают стабильную скорость **1 500 000 бод**).
> - Подключайте только **3 провода**: `GND↔GND`, `TX↔RX`, `RX↔TX`. **Вывод `VCC` (`3.3V`/`5V`) НЕ подключайте!**

### Параметры последовательного порта
- Скорость: **`1500000`** бод
- Формат: **`8N1`**
- Управление потоком: **`None`** (`RTS/CTS = off`, `XON/XOFF = off`)
- Ожидаемое имя консоли:
  - на `vendor` (BSP 6.1): **`ttyFIQ0`** (на пинах UART2)
  - на `edge` (mainline): **`ttyS2`**

### Как сохранить полный лог загрузки
1. Вставьте записанную microSD в **Firefly ROC-RK3588-RT v1.0**.
2. Откройте COM-порт **до** подачи питания (PuTTY с включённым *Session → Logging → All session output*, TeraTerm или Python `pyserial`).
3. Подайте питание `12V DC` и дождитесь остановки на `login:` (или первой ошибке / Kernel Panic).
4. Сохраните лог в файл и передайте его сюда — по нему мы проверим фактическую ревизию платы, порты Ethernet, NVMe, USB, HDMI и донастроим DTS.
