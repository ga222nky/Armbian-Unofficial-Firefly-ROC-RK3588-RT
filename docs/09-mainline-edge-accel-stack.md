# Mainline Linux 7.4 (`edge`) + Ubuntu 26.04 Resolute: открытый стек ускорения

Этот документ описывает воспроизводимую сборку, настройку и результаты проверки полностью открытого (open-source) стека аппаратного ускорения на плате **Firefly ROC-RK3588-RT v1.0** с **mainline-ядром Linux 7.4 (`edge`)** и **Ubuntu 26.04 LTS Resolute**.

---

## 1. Почему Ubuntu 26.04 Resolute + mainline 7.4

В репозиториях `ports.ubuntu.com` для **Ubuntu 26.04 Resolute (`arm64`)** из коробки доступна **Mesa `26.2.4`**, включающая:
- **PanVk (`vulkan`)** — Vulkan 1.4 для Mali-G610 MC4 (драйвер ядра `panthor`),
- **Rusticl (`opencl`)** — OpenCL на базе Panfrost/Panthor,
- **Mesa Teflon (`mesa-teflon-delegate`)** — TFLite/LiteRT-делегат `/usr/lib/teflon/libteflon.so` для открытого драйвера NPU **`rocket`** (`/dev/accel/accel0`),
- **V4L2 / RGA3** — аппаратные видеодекодеры/кодер и 2D-движок RGA3 прямо в mainline-ядре.

Сборка Mesa или драйвера NPU из исходников не требуется.

---

## 2. Патч Device Tree для Rocket NPU

В upstream `rk3588-roc-rt.dts` (Linux 7.4) уже включены `chosen` (`stdout-path = "serial2:1500000n8"` без конфликтующего `bootargs`), GPU `panthor`, `sata`, `gmac0`/`gmac1`, PCIe (`fe170000`/`fe190000`), HDMI и USB. Однако узлы NPU и его регулятор питания отключены.

Добавленный патч:
- `armbian-overlay/kernel/archive/rockchip64-7.4/0001-arm64-dts-rockchip-roc-rk3588-rt-enable-npu.patch`
  - включает `&i2c1` (`i2c1m2_xfer`) с `vdd_npu_s0: regulator@42` (`rockchip,rk8602`, 550–950 mV, `vin-supply = <&vcc5v0_sys>`, `regulator-boot-on`, `regulator-always-on`),
  - включает `&pd_npu`, `&rknn_core_0..2` (`npu-supply`/`sram-supply = <&vdd_npu_s0>`) и `&rknn_mmu_0..2`.

> [!IMPORTANT]
> В Armbian для ветки `edge` (Linux 7.4) `KERNELPATCHDIR` разрешается в `archive/rockchip64-7.4`. Пользовательские патчи необходимо класть именно в `armbian-overlay/kernel/archive/rockchip64-7.4/`, а не в `kernel/rockchip64-edge/`.

После сборки патченный DTB содержит `i2c@fea90000` (`rk8602@42`), `npu@fdab0000`/`fdac0000`/`fdad0000` и `iommu@fdab9000` в статусе `okay`, при этом `/dev/accel/accel0` (`261:0`) создаётся автоматически с драйвером `rocket`.

---

## 3. Сборка образа Armbian

Пресет: [config-roc-rk3588-rt-edge-resolute-cli.conf](file:///c:/ai_projects/linux_works/armbian-overlay/config-roc-rk3588-rt-edge-resolute-cli.conf) (`BRANCH="edge"`, `RELEASE="resolute"`, чистый CLI-образ без лишних предустановленных пакетов).

```powershell
# 1. Синхронизация оверлея на buildstation
powershell -ExecutionPolicy Bypass -File c:\ai_projects\linux_works\armbian-overlay\sync-to-vm.ps1

# 2. Сборка от пользователя ganky (не root!)
ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192 "cd /opt/armbian-build && ./compile.sh roc-rk3588-rt-edge-resolute-cli"
```

Собранный артефакт (повторно использует кешированные `.deb` ядра/DTB с хешем `P4ff0`):
- `Armbian-unofficial_27.02.0-trunk_Firefly-roc-rk3588-rt_resolute_edge_7.4.0.img.xz` (`638.49 MiB`, SHA256 `fe27f28dafd4ed7fcb01a051ba7ace5279f9f9375fa80376c0cc09e2c224bbf3`).

При распаковке на Linux всегда используйте `unxz -fk`, чтобы не оставлять устаревшие `.img`.

### 3.1. Desktop-сборка: GNOME (Wayland, `tier=mid`) + предустановленный accel-стек

Для готового рабочего стола на **Wayland + GDM3 + PipeWire** с предустановленными пакетами Mesa/Teflon/V4L2 добавлены:
- [rk3588-edge-accel.sh](file:///c:/ai_projects/linux_works/armbian-overlay/extensions/rk3588-edge-accel.sh) — Armbian extension (`add_packages_to_image` для `mesa-vulkan-drivers`, `vulkan-tools`, `mesa-opencl-icd`, `clinfo`, `mesa-utils`, `mesa-teflon-delegate`, `v4l-utils`, `ffmpeg`, `ethtool`, `python3-venv`, `python3-pip`),
- [config-roc-rk3588-rt-edge-resolute-gnome.conf](file:///c:/ai_projects/linux_works/armbian-overlay/config-roc-rk3588-rt-edge-resolute-gnome.conf) — пресет `roc-rk3588-rt-edge-resolute-gnome` (`DESKTOP_ENVIRONMENT="gnome"`, `DESKTOP_TIER="mid"`, `ENABLE_EXTENSIONS="rk3588-edge-accel"`).

```powershell
ssh -i C:\Users\ganky\.ssh\buildstation ganky@192.168.2.192 "cd /opt/armbian-build && ./compile.sh roc-rk3588-rt-edge-resolute-gnome"
```

Собранный артефакт (время сборки `26m 53s`, ядро/DTB `7.4.0` `P4ff0`):
- **Файл**: `Armbian-unofficial_27.02.0-trunk_Firefly-roc-rk3588-rt_resolute_edge_7.4.0_gnome_desktop.img.xz` (`1.51 GiB`, распакованный `7744 MiB`, rootfs `5719 MiB`)
- **SHA256**: `205dbca3aa65ef7e5c54497c2a939e33ee06451753c2d2a218189d7613affdf3` (`OK`)
- **Распаковка перед записью на microSD**:
  ```bash
  cd /opt/armbian-build/output/images
  unxz -fk Armbian-unofficial_27.02.0-trunk_Firefly-roc-rk3588-rt_resolute_edge_7.4.0_gnome_desktop.img.xz
  ```

---

## 4. Установка open-source accel-стека на плате

Запустите воспроизводимый скрипт [setup-edge-accel.sh](file:///c:/ai_projects/linux_works/scripts/board/setup-edge-accel.sh) на загруженной плате от `root` или через `sudo`:

```bash
sudo bash setup-edge-accel.sh
```

Скрипт устанавливает из `apt`:
- `mesa-vulkan-drivers` (`26.2.4-1ubuntu1~26.04.1`), `vulkan-tools`,
- `mesa-opencl-icd` (`26.2.4-1ubuntu1~26.04.1`), `clinfo`, `mesa-utils`,
- `mesa-teflon-delegate` (`26.2.4-1ubuntu1~26.04.1` → `/usr/lib/teflon/libteflon.so`),
- `v4l-utils`, `ffmpeg`, `ethtool`, `python3-venv`, `python3-pip`, `curl`,

а также добавляет `$SUDO_USER` в группы `render` и `video` и выполняет самопроверку.

### Подтверждённые устройства и версии (`logs/serial/resolute-edge-7.4-accel-20261229.log`)
- **Vulkan (`panvk`)**: `Mali-G610 MC4`, `apiVersion = 1.4.354`, `driverInfo = Mesa 26.2.4-1ubuntu1~26.04.1`, `conformanceVersion = 1.4.1.2`.
- **OpenCL (`rusticl`)**: `RUSTICL_ENABLE=panfrost clinfo -l` → `Platform #0: rusticl`, `Device #0: Mali-G610 MC4 (Panfrost)`.
- **NPU (`rocket` + Teflon)**: `/dev/accel/accel0` (`261:0`), 3 ядра (`fdab0000`, `fdac0000`, `fdad0000`), `/usr/lib/teflon/libteflon.so`.
- **V4L2 / RGA3**: `rkvdec` (`/dev/video2`), `rk3588-av1-vpu-dec` (`/dev/video5`), `rk3328-vpu-dec` (`/dev/video3`), `rk3588-vepu121-enc` (`/dev/video4`), `rga3` (`/dev/video0`, `/dev/video1`).

---

## 5. Бенчмарк Rocket NPU (Mesa Teflon) vs CPU

Скрипт: [bench-npu-teflon.py](file:///c:/ai_projects/linux_works/scripts/board/bench-npu-teflon.py).

На Ubuntu 26.04 Resolute (`Python 3.14.4`) доступны готовые `aarch64` wheel-пакеты `ai-edge-litert` (`2.5.0`) и `numpy` (`2.6.0`):

```bash
mkdir -p /opt/npu-bench
python3 -m venv /opt/npu-bench/.venv
/opt/npu-bench/.venv/bin/pip install --upgrade pip ai-edge-litert numpy
/opt/npu-bench/.venv/bin/python bench-npu-teflon.py --download --runs 50 --warmup 10 --threads 4
```

### Фактические результаты на Firefly ROC-RK3588-RT v1.0
Протокол: [resolute-edge-7.4-npu-bench-20261229.log](file:///c:/ai_projects/linux_works/logs/serial/resolute-edge-7.4-npu-bench-20261229.log) (`mobilenet_v1_1.0_224_quant.tflite`, `uint8`, `1×224×224×3`, 50 прогонов, 10 warmup).

| Backend | Mean (мс) | Median (мс) | P95 (мс) | Min (мс) | FPS |
|---|---:|---:|---:|---:|---:|
| **CPU (4T, XNNPACK)** | 17.88 | 17.87 | 17.99 | 17.83 | 55.9 |
| **NPU (Rocket + Teflon)** | **4.68** | **4.71** | **4.91** | **4.33** | **213.7** |

- **Ускорение (`CPU / NPU`)**: **3.82×**
- **Точность**: `Top-1 CPU=736 NPU=736 match=True`, `Top-5 overlap: 5/5`, `max_abs_diff = 11.0`, `mean_abs_diff = 0.0290`.
- **Покрытие графа (`TEFLON_DEBUG=verbose`)**: `28/31` операций вынесены на NPU (все 27 `CONV`/`DWCONV` + финальный `CONV`), на CPU остались только `AVGPOOL`, `SQUEEZE` и `SOFTMAX`. Ошибок `rocket`/IOMMU в `dmesg` нет.

---

## 6. Известные нюансы

- **Rusticl `libclc` warning**: `clinfo` выводит безобидное предупреждение о несовпадении upstream `libclc` и пропатченного `mesa-libclc` — OpenCL работает.
- **DisplayPort**: узлы `dp@fde50000` и `dp@fde60000` в upstream `rk3588-roc-rt.dts` пока в статусе `disabled`.
- **Ethernet `end0` / `end1`**: `enP4p65s0` (RTL8125B) проверен на 1000 Mb/s Full Duplex (`192.168.2.235/24`); GMAC `end0`/`end1` требуют отдельной проверки под нагрузкой (при нестабильности линка задать `tx_delay`/`rx_delay` в DTS-патче).
- **systemd OSC 3008 на Ubuntu 26.04**: shell integration отправляет `\x1b]3008;...\x1b\\` (терминатор ST). Исправлено в `tools/hil-mcp/serial_worker.py` и `server.py`.
