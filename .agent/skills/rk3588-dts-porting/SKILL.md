---
name: rk3588-dts-porting
description: Port, patch, and verify Device Tree files for Firefly ROC-RK3588-RT (vendor BSP 6.1 and mainline edge).
---

# RK3588 DTS Porting Workflow

## 1. Текущая структура DTS
- Основной файл платы: `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts` (выходной DTB: `rockchip/rk3588-roc-rt.dtb`).
- Патч для `vendor` (BSP 6.1): `armbian-overlay/kernel/rk35xx-vendor-6.1/0001-arm64-dts-rockchip-add-firefly-roc-rk3588-rt.patch`.
- Обязательно сохраняй `/delete-node/ chosen;` в `rk3588-roc-rt.dts` (для `vendor`), иначе `rk3588-linux.dtsi` подставит `root=PARTUUID=614e0000-0000` и перезапишет `root=UUID=...` из `/boot/armbianEnv.txt`.
- Патч для `edge` (mainline Linux 7.4): `armbian-overlay/kernel/archive/rockchip64-7.4/0001-arm64-dts-rockchip-roc-rk3588-rt-enable-npu.patch`.
  - В upstream `rk3588-roc-rt.dts` узел `chosen` уже корректен (`stdout-path = "serial2:1500000n8"`, без `bootargs`/`614e0000`).
  - Патч включает `&i2c1` (`vdd_npu_s0` `rk8602@42`), `&pd_npu`, `&rknn_core_0..2` и `&rknn_mmu_0..2`, открывая `/dev/accel/accel0` (`rocket`).
  - `dp@fde50000`/`fde60000` в upstream DTS пока `disabled`.

## 2. Подтверждённая периферия Stage 0 (v1.0)
- 16 GB RAM, 128 GB eMMC (`mmcblk0`), microSD (`mmcblk1`).
- 3× Ethernet: `end0` (`fe1b0000.ethernet`, `st_gmac`, RTL8211F), `end1` (`fe1c0000.ethernet`, `st_gmac`, RTL8211F), `enP4p65s0` (`0004:41:00.0`, `10ec:8125` RTL8125B, `r8169`).
- PMIC: `rk806-single` (`spi2.0`).
- Ускорители: Mali-G610 (`/dev/mali0`), RKNPU 0.9.8 (`fdab0000.npu`, `/dev/dri/renderD129`), RKMPP (`/dev/mpp_service`), RGA (`/dev/rga`), 2× HDMI + DP.

## 3. Проверка после правки патча
1. Убедись в отсутствии BOM и CRLF (`\r`).
2. Синхронизируй через `sync-to-vm.ps1` и пересобери образ.
3. Декомпилируй собранный `rk3588-roc-rt.dtb` из `linux-dtb-vendor-rk35xx_*.deb` через `dtc -I dtb -O dts` и проверь отсутствие `chosen` / `614e0000` и наличие ожидаемых узлов.
