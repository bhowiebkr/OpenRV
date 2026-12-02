#!/bin/bash
# Unpack a finished package in an empty folder and run one of its programs.
#
# The build folder and Qt are deleted or off the PATH by now, so this fails if
# the package still depends on them.
#
# Usage: smoke-test.sh <package> <version> <program>
set -euo pipefail

package=$1
version=$2
program=$3

folder=$(mktemp -d "${RUNNER_TEMP:-/tmp}/smoke.XXXXXX")
trap 'rm -rf "$folder"' EXIT

case "$package" in
    *-linux-*)
        tar -xzf "$package" -C "$folder"
        bin="$folder/OpenRV-$version/bin"
        path=/usr/bin:/bin
        ;;
    *-macos-*)
        ditto -x -k "$package" "$folder"
        bin="$folder/OpenRV-$version/RV.app/Contents/MacOS"
        path=/usr/bin:/bin:/usr/sbin:/sbin
        ;;
    *-windows-*)
        7z x -bso0 -bsp0 "-o$(cygpath -w "$folder")" "$(cygpath -w "$package")"
        bin="$folder/OpenRV-$version/bin"
        path=/c/Windows/System32:/c/Windows:/usr/bin
        program=$program.exe
        ;;
    *)
        echo "Unknown kind of package: $package" >&2
        exit 2
        ;;
esac

# Without the variables that the build set, such as the Qt and Python locations.
status=0
output=$(env -u LD_LIBRARY_PATH -u DYLD_LIBRARY_PATH -u DYLD_FRAMEWORK_PATH \
    -u QT_PLUGIN_PATH -u QT_ROOT_DIR -u QML2_IMPORT_PATH -u PYTHONHOME -u PYTHONPATH -u RV_HOME \
    PATH="$path" "$bin/$program" -version 2>&1) || status=$?

echo "$output"
if [ "$status" -ne 0 ]; then
    echo "$program -version failed with exit code $status." >&2
    exit 1
fi
if ! grep -qF "$version" <<<"$output"; then
    echo "$program did not report version $version." >&2
    exit 1
fi
