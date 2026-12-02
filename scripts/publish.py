"""Publish the packages in a folder as the GitHub release build-<tag>.

Usage: publish.py <plan.json> <folder>
"""

import json
import os
import subprocess
import sys

from plan import UPSTREAM, gh_api, published_assets

PLATFORMS = {
    "windows-x86_64": "Windows (x86_64)",
    "linux-rocky8-x86_64": "Linux, built on Rocky Linux 8 (x86_64)",
    "linux-rocky9-x86_64": "Linux, built on Rocky Linux 9 (x86_64)",
    "macos-arm64": "macOS, Apple silicon",
    "macos-x86_64": "macOS, Intel",
}


def platform_name(asset, version):
    key = asset.removeprefix(f"OpenRV-{version}-").removesuffix(".zip").removesuffix(".tar.gz")
    return PLATFORMS.get(key, key)


def notes(plan, available):
    version = plan["version"]
    commit = plan["commit"]
    lines = [
        f"Unofficial builds of [OpenRV {version}]({plan['url']}), which is published as source code only. "
        f"Built without changes from commit [`{commit[:8]}`](https://github.com/{UPSTREAM}/tree/{commit}) "
        f"for VFX Reference Platform {', '.join(plan['vfx'])}.",
        "",
        "| Platform | Package |",
        "| --- | --- |",
    ]
    for asset in plan["assets"]:
        lines.append(f"| {platform_name(asset, version)} | {asset if asset in available else 'not available yet'} |")
    lines += [
        "",
        "**Windows:** unpack and start `bin\\rv.exe`. If Windows reports a missing `MSVCP140.dll` or "
        "`VCRUNTIME140.dll`, install the "
        "[Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe).",
        "",
        "**Linux:** unpack and start `bin/rv`. The start script needs `tcsh`.",
        "",
        "**macOS:** the app is not notarized by Apple, so macOS blocks it after a download. "
        "Unpack it, then run `xattr -dr com.apple.quarantine RV.app` once in the unpacked folder.",
    ]
    return "\n".join(lines) + "\n"


def main(plan_file, folder):
    with open(plan_file, encoding="utf-8") as f:
        plan = json.load(f)
    files = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    if not files:
        print("::warning::No package was built, so there is nothing to publish.")
        return
    unexpected = set(files) - set(plan["assets"])
    if unexpected:
        sys.exit(f"Unexpected files: {sorted(unexpected)}")

    repo = os.environ["GITHUB_REPOSITORY"]
    tag = f"build-{plan['tag']}"
    exists = gh_api(f"repos/{repo}/releases/tags/{tag}", missing_ok=True) is not None
    available = set(files) | published_assets(repo, plan["tag"])
    latest = gh_api(f"repos/{UPSTREAM}/releases/latest")["tag_name"] == plan["tag"]

    with open("notes.md", "w", encoding="utf-8") as f:
        f.write(notes(plan, available))
    paths = [os.path.join(folder, name) for name in files]
    details = ["--title", f"OpenRV {plan['version']}", "--notes-file", "notes.md", "--repo", repo]

    if exists:
        subprocess.run(["gh", "release", "upload", tag, *paths, "--clobber", "--repo", repo], check=True)
        subprocess.run(["gh", "release", "edit", tag, *details, *(["--latest"] if latest else [])], check=True)
    else:
        target = ["--target", os.environ["GITHUB_SHA"], f"--latest={str(latest).lower()}"]
        subprocess.run(["gh", "release", "create", tag, *paths, *details, *target], check=True)
    print(f"Published {', '.join(files)} as {tag}.")


if __name__ == "__main__":
    main(*sys.argv[1:])
