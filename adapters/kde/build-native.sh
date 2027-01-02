#!/bin/bash
# Minimal guest proof build, with the exact installed native package inventory.
# No download, no sudo, no package manager mutation. Not the package-build path.
set -euo pipefail
# Do not stamp a native package inventory onto a build from a different SDK.
for variable in CPATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH LD_PRELOAD PKG_CONFIG_SYSROOT_DIR; do
    [[ -z ${!variable:-} ]] || { printf 'Unsupported native SDK override: %s\n' "$variable" >&2; exit 2; }
done
unset PKG_CONFIG_PATH
export PKG_CONFIG_LIBDIR=/usr/lib/pkgconfig:/usr/share/pkgconfig
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
: "${1:?Usage: build-native.sh DIRECTORY}"
mkdir -p -- "$1"
build_dir=$(cd -- "$1" && pwd)
/usr/bin/pacman -Q qt6-base qt6-wayland layer-shell-qt pyside6 shiboken6 > "$build_dir/abi-stamp.txt"
abi=$(sha256sum "$build_dir/abi-stamp.txt" | cut -d' ' -f1)
qt=$(pkg-config --modversion Qt6Core)
[[ $(pkg-config --modversion Qt6Gui) == "$qt" && $(pkg-config --modversion Qt6WaylandClient) == "$qt" ]]
includes=()
qt_includedir=$(pkg-config --variable=includedir Qt6Core)
[[ "$qt_includedir" == /usr/include/qt6 && -d "$qt_includedir/QtCore/$qt" ]]
for dir in "$qt_includedir"/*/"$qt"; do
    [[ -d $dir ]] || continue
    module=$(basename -- "$(dirname -- "$dir")")
    includes+=("-I$dir" "-I$dir/$module")
done
# pkg-config output is compiler flags, split deliberately into arguments.
read -r -a qt_cflags <<< "$(pkg-config --cflags Qt6WaylandClient Qt6Gui Qt6Core)"
read -r -a qt_libs <<< "$(pkg-config --libs Qt6WaylandClient Qt6Gui Qt6Core)"
read -r -a wl_flags <<< "$(pkg-config --cflags --libs wayland-client)"
g++ -std=c++17 -fPIC -shared -Wl,--no-undefined -Wall -Wextra \
    "-DPENTAD_KDE_ABI_STAMP_SHA256=\"$abi\"" \
    "${qt_cflags[@]}" "${includes[@]}" "$source_dir/bridge.cpp" -lLayerShellQtInterface "${qt_libs[@]}" \
    -o "$build_dir/libpentad-kde-layer.so"
g++ -std=c++17 -Wall -Wextra "$source_dir/probe.cpp" "${wl_flags[@]}" -o "$build_dir/pentad-kde-probe"
printf 'Native package ABI stamp %s\n' "$abi"
