#!/bin/bash
# Pack the installed OpenRV in _install. Run this in the OpenRV source folder.
#
# Usage: package.sh <package> <version>
set -euo pipefail

package=$1
version=$2
tools=$(dirname "$0")
top="OpenRV-$version"

case "$package" in
    *-linux-* | *-macos-*)
        # Makes room on the disk, and the smoke test then shows that the package
        # does not depend on the build folder or on the downloaded Qt.
        rm -rf _build deps
        ;;
esac

rm -rf _package
mkdir _package
mv _install "_package/$top"
# The install step leaves these out, and the licence requires them.
for file in LICENSE Notice.txt THIRD-PARTY.md; do
    if [ -f "$file" ]; then cp "$file" "_package/$top/"; fi
done

case "$package" in
    *-linux-*)
        tar -C _package -czf "$package" "$top"
        ;;
    *-macos-*)
        python3 "$tools/resign_macos.py" "_package/$top/RV.app"
        ditto -c -k --sequesterRsrc --keepParent "_package/$top" "$package"
        ;;
    *-windows-*)
        (cd _package && 7z a -tzip -mx=7 -bso0 -bsp0 "../$package" "$top")
        ;;
    *)
        echo "Unknown kind of package: $package" >&2
        exit 2
        ;;
esac
rm -rf _package

size=$(wc -c <"$package")
echo "$package: $((size / 1024 / 1024)) MiB"
if [ "$size" -ge $((2 * 1024 * 1024 * 1024)) ]; then
    echo "GitHub does not accept release files of 2 GiB or more." >&2
    exit 1
fi
