# Description

Adds Community Supported Configuration (`CSC`) support for **Firefly ROC-RK3588-RT** (`BOARDFAMILY="rockchip-rk3588"`) targeting **`edge` (mainline Linux 7.4)**.

- Adds `config/boards/firefly-roc-rk3588-rt.csc` (`BOARD_NAME="ROC-RK3588-RT"`, `KERNEL_TARGET="edge"`, `KERNEL_TEST_TARGET="edge"`, `BOARD_MAINTAINER="ga222nky"`, `BOOT_FDT_FILE="rockchip/rk3588-roc-rt.dtb"`, using Armbian defaults without `OVERLAY_PREFIX_BOARD`, `FULL_DESKTOP`, `BOOT_LOGO`, or `SERIALCON`).
- Adds `patch/kernel/archive/rockchip64-7.4/board-firefly-roc-rk3588-rt-enable-npu.patch`, enabling `i2c1` (`rk8602@42` `vdd_npu_s0` with `regulator-boot-on;` and **without** `regulator-always-on;`), `pd_npu`, `rknn_core_0..2`, and `rknn_mmu_0..2` in upstream `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts` for Rocket NPU support (`/dev/accel/accel0`).

# How Has This Been Tested?

Tested on physical **Firefly ROC-RK3588-RT v1.0** (16 GB RAM, 128 GB eMMC):

- [x] Boot from microSD (`ttyS2` @ 1500000 8N1) on `7.4.0-edge-rockchip64`
- [x] Storage: eMMC (`mmcblk0`), microSD (`mmcblk1`)
- [x] Networking: RTL8125B 2.5G (`enP4p65s0`, 1000 Mb/s Full), USB Wi-Fi MT7601U (`148f:7601`) *(GMAC `end0`/`end1` probe cleanly; link test pending)*
- [x] GPU: Mali-G610 MC4 (`panthor`, PanVk Vulkan `1.4.363`, Rusticl OpenCL)
- [x] NPU: 3-core Rocket (`/dev/accel/accel0`) + Mesa Teflon (`MobileNet v1 quant`, 50 runs / 10 warmup / 4T): `4.46 ms / 224.1 FPS` (`4.00×` vs CPU `17.84 ms / 56.0 FPS`), `Top-1 736/736 match=True`, `Top-5 5/5`, `28/31` ops offloaded
- [x] NPU runtime PM (no `regulator-always-on;` on `vdd_npu_s0`): verified live on `7.4.0-edge-rockchip64` (`vdd_npu_s0 use=1` instead of `2`, all `npu*` power domains `off-0`/`suspended` at idle), repeated OFF->ON->OFF run #2 stable (`7.17 ms / 139.5 FPS`, `Top-1 match=True`), 0 Rocket/IOMMU/rk8602 faults — see `logs/serial/resolute-edge-7.4-npu-no-always-on-20261231.log`
- [x] VPU / RGA3: V4L2 `/dev/video0..5` (`rkvdec`, `rk3588-av1-vpu-dec`, `rk3588-vepu121-enc`, `rk3328-vpu-dec`, `rga3`)
- [x] Desktop: Ubuntu 26.04 Resolute GNOME Wayland (`gdm3` active, Mesa 27.0)
- [ ] Not yet enabled/tested: DisplayPort (`dp@fde50000`/`fde60000` disabled in upstream DTS)

Full build notes and serial verification logs:
https://github.com/ga222nky/Armbian-Unofficial-Firefly-ROC-RK3588-RT

# Checklist:

- [x] My code follows the style guidelines of this project
- [x] I have performed a self-review of my own code
- [x] My changes generate no new warnings and do not modify shared family configs
- [x] Patch includes `Signed-off-by: ga222nky <gmnie@ya.ru>`
