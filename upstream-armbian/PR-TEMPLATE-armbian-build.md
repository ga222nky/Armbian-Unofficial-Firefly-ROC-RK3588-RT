# Description

Adds Community Supported Configuration (`CSC`) support for **Firefly ROC-RK3588-RT** (`BOARDFAMILY="rockchip-rk3588"`) targeting **`edge` (mainline Linux 7.4)**.

- Adds `config/boards/firefly-roc-rk3588-rt.csc` (`KERNEL_TARGET="edge"`, `BOARD_MAINTAINER="ga222nky"`, `BOOT_FDT_FILE="rockchip/rk3588-roc-rt.dtb"`, `SERIALCON="ttyS2"`).
- Adds `patch/kernel/archive/rockchip64-7.4/board-firefly-roc-rk3588-rt-enable-npu.patch`, enabling `i2c1` (`rk8602@42` `vdd_npu_s0`), `pd_npu`, `rknn_core_0..2`, and `rknn_mmu_0..2` in upstream `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts` for Rocket NPU support (`/dev/accel/accel0`).

# How Has This Been Tested?

Tested on physical **Firefly ROC-RK3588-RT v1.0** (16 GB RAM, 128 GB eMMC):

- [x] Boot from microSD (`ttyS2` @ 1500000 8N1) on `7.4.0-edge-rockchip64`
- [x] Storage: eMMC (`mmcblk0`), microSD (`mmcblk1`)
- [x] Networking: RTL8125B 2.5G (`enP4p65s0`, 1000 Mb/s Full), USB Wi-Fi MT7601U (`148f:7601`) *(GMAC `end0`/`end1` probe cleanly; link test pending)*
- [x] GPU: Mali-G610 MC4 (`panthor`, PanVk Vulkan `1.4.363`, Rusticl OpenCL)
- [x] NPU: 3-core Rocket (`/dev/accel/accel0`) + Mesa Teflon (`MobileNet v1 quant`: 4.68 ms / 213.7 FPS, 3.82× vs CPU 4T, 28/31 ops offloaded)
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
