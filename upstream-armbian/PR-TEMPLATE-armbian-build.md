# Add Firefly ROC-RK3588-RT (CSC)

## Summary
Adds Community Supported Configuration (`CSC`) support for **Firefly ROC-RK3588-RT v1.0** (`BOARDFAMILY="rockchip-rk3588"`).

- Board config: `config/boards/firefly-roc-rk3588-rt.csc`
- Vendor 6.1 DTS patch: `patch/kernel/rk35xx-vendor-6.1/board-firefly-roc-rk3588-rt-add-dts.patch`
- Mainline 7.4 DTS patch (enables Rocket NPU + `vdd_npu_s0` RK8602@0x42 + 3× cores/MMU): `patch/kernel/archive/rockchip64-7.4/board-firefly-roc-rk3588-rt-enable-npu.patch`

## Hardware Verified
Tested on physical **Firefly ROC-RK3588-RT v1.0** (16 GB RAM, 128 GB eMMC):

| Subsystem | `vendor` (6.1.172) | `edge` (7.4.0) |
|---|---|---|
| Boot (microSD / UART2 1.5M) | Working (`ttyFIQ0`) | Working (`ttyS2`) |
| eMMC / microSD | Working | Working |
| Ethernet `enP4p65s0` (RTL8125B) | Working | Working (1000 Mb/s Full) |
| Ethernet `end0` / `end1` (RTL8211F) | Working | Driver probes; link test pending |
| USB Wi-Fi MT7601U (`148f:7601`) | Working | Working |
| GPU (Mali-G610 MC4) | Working (`/dev/mali0`) | Working (`panthor`, PanVk Vulkan 1.4.363, Rusticl OpenCL) |
| NPU (3 cores) | Working (RKNPU 0.9.8) | Working (`rocket` `/dev/accel/accel0`, Mesa Teflon 3.82× MobileNet v1) |
| VPU / RGA3 | Working (RKMPP/RGA) | Working (V4L2 `/dev/video0..5`) |
| Desktop | XFCE image builds | GNOME Wayland (`gdm3` active, Mesa 27.0) verified |
| DisplayPort (`fde50000`/`fde60000`) | — | Disabled in upstream DTS |

## Test Logs & Benchmarks
Full build notes, reproducible scripts, and serial verification logs:
- https://github.com/ga222nky/Armbian-Unofficial-Firefly-ROC-RK3588-RT

## Build Tested
- `./compile.sh build BOARD=firefly-roc-rk3588-rt BRANCH=edge RELEASE=resolute BUILD_MINIMAL=no BUILD_DESKTOP=no`
- `./compile.sh build BOARD=firefly-roc-rk3588-rt BRANCH=edge RELEASE=resolute BUILD_DESKTOP=yes DESKTOP_ENVIRONMENT=gnome DESKTOP_TIER=mid`
- `./compile.sh build BOARD=firefly-roc-rk3588-rt BRANCH=vendor RELEASE=noble BUILD_MINIMAL=no BUILD_DESKTOP=no`

## Checklist
- [x] Does not modify shared family configs or break existing boards
- [x] Patches include `Signed-off-by: ga222nky <gmnie@ya.ru>`
- [x] Boot, storage, networking, GPU, and NPU verified on hardware
