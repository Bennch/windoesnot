#!/usr/bin/env bash
# Build windoesnot-quickshell inside the image from the exact tarball in packaging/quickshell, against the image's own Qt.
# It replaces the distribution's quickshell (provides/conflicts). Reason: see packaging/quickshell/PKGBUILD.
set -euo pipefail
[[ -f /etc/windoesnot-image-build && $EUID == 0 ]] || { echo 'Image build only.' >&2; exit 1; }
project=/usr/share/windoesnot
[[ -f $project/packaging/quickshell/PKGBUILD ]] || { echo 'Quickshell packaging missing.' >&2; exit 1; }
work=$(mktemp -d /tmp/windoesnot-quickshell.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/src" "$work/src/home"
cp -a "$project/packaging/quickshell/." "$work/src/"
# Image packages must run on every x86-64 CPU (the CachyOS makepkg.conf uses -march=native).
sed -e 's/-march=native/-march=x86-64 -mtune=generic/g' -e 's/-O3/-O2/g' /etc/makepkg.conf > "$work/makepkg-generic.conf"
chmod 755 "$work"; chmod 644 "$work/makepkg-generic.conf"
chown -R nobody:nobody "$work/src"
runuser -u nobody -- env WDN_MAKEPKG_CONF="$work/makepkg-generic.conf" HOME="$work/src/home" \
    bash -c 'cd -- "$1"; makepkg --config "$WDN_MAKEPKG_CONF" --cleanbuild --noconfirm --nocolor' bash "$work/src" 2>&1 | tee "$project/QUICKSHELL-BUILD.log"
mkdir -p /var/cache/pacman/pkg
cp "$work/src/"*.pkg.tar.zst /var/cache/pacman/pkg/
printf '[options]\nArchitecture = auto\nSigLevel = Required DatabaseOptional\nLocalFileSigLevel = Optional\n' > "$work/local-install.conf"
# --ask=4 answers the "remove quickshell?" conflict question with yes (the new package provides quickshell).
pacman --config "$work/local-install.conf" -U --noconfirm --ask=4 "$work/src/"*.pkg.tar.zst
pacman -Qq windoesnot-quickshell >/dev/null
! pacman -Qq quickshell 2>/dev/null | grep -qx quickshell || { echo 'The distribution quickshell package is still installed.' >&2; exit 1; }
# The point of the exercise: no "built against another Qt" warning any more.
version=$(runuser -u nobody -- env QT_QPA_PLATFORM=offscreen quickshell --version 2>&1 || true)
echo "$version"
grep -q 'WinDoesNot' <<<"$version" || { echo 'Quickshell does not report the WinDoesNot build.' >&2; exit 1; }
! grep -qi 'built against' <<<"$version" || { echo 'Quickshell still warns about a Qt version mismatch.' >&2; exit 1; }
