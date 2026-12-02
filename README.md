# OpenRV builds

Ready-to-run builds of the official [OpenRV](https://github.com/AcademySoftwareFoundation/OpenRV)
releases for Windows, Linux and macOS. The OpenRV project publishes its releases as source code
only. This repository builds them without changes and adds nothing of its own.

**Download:** see [Releases](../../releases). These builds are unofficial. Report problems with
OpenRV itself to the [OpenRV project](https://github.com/AcademySoftwareFoundation/OpenRV/issues).

## Branches

| Branch | Content |
| --- | --- |
| `release-builds` (default) | This README, the build workflow and its scripts |
| `main` | A copy of the official `main`. Do not commit here. Update it with **Sync fork**. |

The builds do not use `main`. They get the source directly from the official repository.

## How it works

[`build-release.yml`](.github/workflows/build-release.yml) runs once a day:

1. It looks for an official release, v4.1.0 or later, that has packages missing here. Drafts and
   prereleases do not count.
2. It reads the build settings from that release's own CI files and runs that release's own build
   actions, so a new release needs no change here.
3. It packages each build, unpacks the package in an empty folder and checks that it starts.
4. It publishes the packages as `build-<tag>`, for example `build-v4.1.0`.

If one platform fails, the others are still published. The next daily runs build only what is
missing, and stop after 3 tries. A full build takes a few hours.

## Start a build by hand

Go to **Actions → Build official release → Run workflow**, or:

```
gh workflow run build-release.yml -R bhowiebkr/OpenRV -f tag=v4.1.0
```

Leave `tag` empty for the latest release. `force` builds the packages again and replaces the
published ones. Releases older than v4.1.0 can be started this way, but they may need runners or
downloads that no longer exist.

## Setup

Do this once:

1. Make `release-builds` the default branch. GitHub only runs schedules from the default branch.
2. Open the **Actions** tab and enable workflows. GitHub disables them in a new fork.
