#!/usr/bin/env bash
# Build the image on Linux: ./build.sh [work directory]. Needs about 15 GB and OpenWrt's build tools.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$HERE/work}
TAG=v25.12.6
COMMIT=64900e756efa667774214f9c6b17c113222e01f7

if [ ! -d "$WORK/.git" ]; then
	git clone --depth 1 --branch $TAG https://github.com/openwrt/openwrt.git "$WORK"
	[ "$(git -C "$WORK" rev-parse HEAD)" = $COMMIT ] || { echo "Unexpected OpenWrt commit"; exit 1; }
	git -C "$WORK" apply "$HERE/device.patch"
fi
cp -r "$HERE/overlay/." "$WORK/"
cp "$HERE/../device/mfi/www/index.html" "$WORK/package/mfi/mfi-local/files/"
cp "$HERE/seed.config" "$WORK/.config"
cd "$WORK"
make defconfig
for want in TARGET_ath79_tiny_DEVICE_ubnt_mpower PACKAGE_mfi-local PACKAGE_kmod-mfi-power PACKAGE_kmod-ath9k PACKAGE_wpad-basic-mbedtls PACKAGE_dropbear; do
	grep -q "^CONFIG_$want=y" .config || { echo "$want is not selected"; exit 1; }
done
make -j"$(nproc)" download
make -j"$(nproc)" || make -j1 V=s
python3 "$HERE/verify-firmware.py" bin/targets/ath79/tiny
