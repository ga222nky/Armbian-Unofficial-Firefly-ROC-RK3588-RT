# @description Installs the RK3588 mainline open-source acceleration stack (Mesa Vulkan PanVk, OpenCL Rusticl, Teflon NPU delegate, V4L2/ffmpeg).

function extension_prepare_config__add_rk3588_edge_accel() {
	display_alert "Extension: ${EXTENSION}: Adding RK3588 mainline accel stack" "mesa-vulkan/opencl/teflon + v4l2/ffmpeg" "info"
	add_packages_to_image \
		mesa-vulkan-drivers \
		vulkan-tools \
		mesa-opencl-icd \
		clinfo \
		mesa-utils \
		mesa-teflon-delegate \
		v4l-utils \
		ffmpeg \
		ethtool \
		python3-venv \
		python3-pip
}
