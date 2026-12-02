"""Repair the code signatures in an installed RV.app.

OpenRV's install step edits load paths inside binaries that are already signed.
That breaks the signature, and an Apple silicon Mac kills a process that loads
such a binary. This gives every binary with a broken or missing signature a new
ad-hoc one. It does not notarize anything.

Usage: resign_macos.py <RV.app>
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

THIN = {b"\xcf\xfa\xed\xfe": "<", b"\xce\xfa\xed\xfe": "<", b"\xfe\xed\xfa\xcf": ">", b"\xfe\xed\xfa\xce": ">"}
FAT = {b"\xca\xfe\xba\xbe": ">IIIII", b"\xca\xfe\xba\xbf": ">IIQQII"}
EXECUTABLE, DYLIB, DYLINKER, BUNDLE = 2, 6, 7, 8


def is_loadable(path):
    """True for Mach-O programs and libraries, false for objects and the rest."""
    with open(path, "rb") as f:
        start = 0
        magic = f.read(4)
        if magic in FAT:
            count = f.read(4)
            # Java class files share this magic number. There the next four
            # bytes are a version of 45 or more.
            if len(count) < 4 or not 0 < struct.unpack(">I", count)[0] < 45:
                return False
            layout = FAT[magic]
            entry = f.read(struct.calcsize(layout))
            if len(entry) < struct.calcsize(layout):
                return False
            start = struct.unpack(layout, entry)[2]
            f.seek(start)
            magic = f.read(4)
        if magic not in THIN:
            return False
        f.seek(start + 12)
        kind = f.read(4)
        return len(kind) == 4 and struct.unpack(THIN[magic] + "I", kind)[0] in (EXECUTABLE, DYLIB, DYLINKER, BUNDLE)


def signature_is_valid(path):
    command = ["codesign", "--verify", "--ignore-resources", "--all-architectures", path]
    return subprocess.run(command, capture_output=True).returncode == 0


def repair(path, workdir):
    # codesign treats a program inside an .app as the whole bundle and then
    # refuses the bundle's contents, so sign a copy that is outside it. Moving
    # the copy back gives the file a new inode, so macOS does not use a cached
    # result for the old signature.
    copy = os.path.join(workdir, os.path.basename(path))
    shutil.copy2(path, copy)
    os.chmod(copy, os.stat(path).st_mode | 0o200)
    sign = ["codesign", "--force", "--sign", "-", "--timestamp=none"]
    kept = subprocess.run([*sign, "--preserve-metadata=entitlements", copy], capture_output=True)
    if kept.returncode != 0:
        subprocess.run([*sign, copy], check=True)
    subprocess.run(["codesign", "--verify", "--all-architectures", copy], check=True)
    os.replace(copy, path)


def main(app):
    checked = repaired = 0
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(app))) as workdir:
        for folder, _, names in os.walk(app):
            for name in names:
                path = os.path.join(folder, name)
                if os.path.islink(path) or not is_loadable(path):
                    continue
                checked += 1
                if not signature_is_valid(path):
                    repair(path, workdir)
                    repaired += 1
    print(f"Checked {checked} binaries in {app}, signed {repaired} again.")
    if not checked:
        sys.exit("No binaries found.")


if __name__ == "__main__":
    main(sys.argv[1])
