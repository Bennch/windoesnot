#!/usr/bin/env bash
# Boots rEFInd with the theme from iso/bootloader-themes/refind in QEMU/OVMF and writes build/refind-preview/shot.png (W/H/WAIT/KEYS env).
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)/build/refind-preview; repo=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$here"
esp=$here/esp; rm -rf "$esp"; mkdir -p "$esp/EFI/BOOT" "$esp/EFI/refind/themes" "$esp/boot"
cp /usr/share/refind/refind_x64.efi "$esp/EFI/BOOT/BOOTX64.EFI"
cp -r /usr/share/refind/icons "$esp/EFI/BOOT/icons"
cp -r /usr/share/refind/fonts "$esp/EFI/BOOT/fonts"
cp -r "$repo/iso/bootloader-themes/refind" "$esp/EFI/BOOT/themes_src"; mkdir -p "$esp/EFI/BOOT/themes"; mv "$esp/EFI/BOOT/themes_src" "$esp/EFI/BOOT/themes/windoesnot"
for k in vmlinuz-linux-cachyos vmlinuz-linux-cachyos-lts initramfs-linux-cachyos.img; do echo x > "$esp/$k"; done
cat > "$esp/EFI/BOOT/refind.conf" <<'CONF'
timeout 30
scanfor manual

menuentry "WinDoesNot (linux-cachyos)" {
    icon /EFI/BOOT/themes/windoesnot/icons/os_linux.png
    loader /vmlinuz-linux-cachyos
    initrd /initramfs-linux-cachyos.img
    options "root=/dev/sda2 rw"
}
menuentry "WinDoesNot (linux-cachyos-lts)" {
    icon /EFI/BOOT/themes/windoesnot/icons/os_linux.png
    loader /vmlinuz-linux-cachyos-lts
    options "root=/dev/sda2 rw"
}
menuentry "WinDoesNot Recovery" {
    icon /EFI/BOOT/themes/windoesnot/icons/os_linux.png
    loader /vmlinuz-linux-cachyos
    options "root=/dev/sda2 rw recovery"
}
include themes/windoesnot/theme.conf
CONF
cp /usr/share/edk2/x64/OVMF_VARS.4m.fd "$here/vars.fd"
rm -f "$here/mon.sock" "$here/shot.ppm"
qemu-system-x86_64 -machine q35 -m 512 -display none -vga std -monitor unix:"$here/mon.sock",server,nowait \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/edk2/x64/OVMF_CODE.4m.fd -drive if=pflash,format=raw,file="$here/vars.fd" \
  -drive format=raw,file=fat:rw:"$esp" -device VGA,xres=${W:-1280},yres=${H:-800} > "$here/qemu.log" 2>&1 &
pid=$!
sleep "${WAIT:-14}"
for k in ${KEYS:-}; do echo "sendkey $k" | socat - UNIX-CONNECT:"$here/mon.sock" >/dev/null; sleep 1; done
echo "screendump $here/shot.ppm" | socat - UNIX-CONNECT:"$here/mon.sock" >/dev/null; sleep 1
echo quit | socat - UNIX-CONNECT:"$here/mon.sock" >/dev/null || true
wait $pid 2>/dev/null || true
python3 -c "from PIL import Image; Image.open('$here/shot.ppm').save('$here/shot.png')"
echo ok
