# Rockchip RK3588 octa core 4GB-32GB LPDDR4/4x eMMC M.2-NVMe/SATA 3xETH HDMI2.1/2.0 USB-C
BOARD_NAME="Firefly ROC-RK3588-RT v1.0"
BOARD_VENDOR="firefly"
BOARDFAMILY="rockchip-rk3588"
BOARD_MAINTAINER="local"
INTRODUCED="2024"
BOOTCONFIG="rock-5b-rk3588_defconfig"
KERNEL_TARGET="vendor,edge"
KERNEL_TEST_TARGET="vendor"
DEFAULT_CONSOLE="serial"
BOOT_FDT_FILE="rockchip/rk3588-roc-rt.dtb"
OVERLAY_PREFIX_BOARD="rk3588-roc-rt"
FULL_DESKTOP="yes"
BOOT_LOGO="desktop"
BOOT_SCENARIO="spl-blobs"
IMAGE_PARTITION_TABLE="gpt"

# Match Armbian branch conventions for UART2 debug console at 1.5 Mbaud:
# - vendor (BSP 6.1): ttyFIQ0 (Rockchip FIQ debugger on UART2)
# - edge (mainline):  ttyS2
function post_family_config__firefly_roc_rk3588_rt_serial() {
	case "${BRANCH}" in
		vendor*)
			SERIALCON="ttyFIQ0"
			;;
		*)
			SERIALCON="ttyS2"
			;;
	esac
	return 0
}
