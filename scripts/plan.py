"""Decide which official OpenRV release to build, and how.

The build settings (runner, Qt, Python, compiler, ...) are not listed here. They
are read from the release's own CI files, so each release is built the way its
authors build it, and a new release needs no change in this repository.

Writes the results to $GITHUB_OUTPUT, and the whole plan to plan.json.
"""

import itertools
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

UPSTREAM = "AcademySoftwareFoundation/OpenRV"

# The schedule only builds releases published from this day on (v4.1.0 is the
# first). Older releases can still be built by hand.
FIRST_AUTOMATIC = "2026-11-20"

# The schedule stops retrying a release after this many runs.
MAX_ATTEMPTS = 3

TAG_PATTERN = re.compile(r"v\d+\.\d+\.\d+")
EXPRESSION = re.compile(r"\$\{\{\s*(matrix|env|inputs)\.([\w-]+)\s*\}\}")


# --- GitHub ------------------------------------------------------------------


def gh_api(path, *args, missing_ok=False):
    result = subprocess.run(["gh", "api", path, *args], capture_output=True, encoding="utf-8")
    if result.returncode != 0:
        if missing_ok and "HTTP 404" in result.stderr:
            return None
        sys.exit(f"gh api {path} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def official_releases():
    """Published, non-prerelease upstream releases, newest first."""
    pages = gh_api(f"repos/{UPSTREAM}/releases?per_page=100", "--paginate", "--slurp")
    releases = [
        r
        for page in pages
        for r in page
        if not r["draft"] and not r["prerelease"] and TAG_PATTERN.fullmatch(r["tag_name"])
    ]
    return sorted(releases, key=lambda r: r["published_at"], reverse=True)


def published_assets(repo, tag):
    release = gh_api(f"repos/{repo}/releases/tags/build-{tag}", missing_ok=True)
    return {a["name"] for a in release["assets"] if a["state"] == "uploaded"} if release else set()


def previous_attempts(repo, tag):
    """Every run that starts a build leaves one artifact named plan-<tag>."""
    return gh_api(f"repos/{repo}/actions/artifacts?name=plan-{tag}")["total_count"]


def upstream_workflow(commit, system):
    import yaml  # Not at the top, so that publish.py runs without PyYAML.

    url = f"https://raw.githubusercontent.com/{UPSTREAM}/{commit}/.github/workflows/ci-{system}.yml"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            return yaml.safe_load(response.read())
    except urllib.error.HTTPError as error:
        sys.exit(f"Cannot read the build settings of this release: {url} gives {error}.")


# --- Reading the release's CI files ------------------------------------------


def as_text(value):
    if isinstance(value, bool):
        return str(value).lower()
    return "" if value is None else str(value)


def expand_matrix(matrix):
    axes = {k: v for k, v in matrix.items() if k not in ("include", "exclude")}
    if axes and (matrix.get("include") or matrix.get("exclude")):
        sys.exit("The CI matrix mixes axes with include/exclude, which this script does not handle.")
    if axes:
        return [dict(zip(axes, values)) for values in itertools.product(*axes.values())]
    return matrix.get("include", [])


def release_builds(workflow, system):
    """The Release builds of the jobs that upstream runs unconditionally.

    Those are the release's main platform. The conditional jobs are the Debug
    builds and the other VFX platform years.
    """
    # YAML 1.1 reads the key `on` as the boolean true.
    trigger = (workflow.get("on") or workflow.get(True) or {}).get("workflow_call") or {}
    inputs = {name: spec.get("default") for name, spec in (trigger.get("inputs") or {}).items()}

    builds = []
    for job in workflow["jobs"].values():
        if "if" in job:
            continue
        steps = [s for s in job.get("steps", []) if s.get("uses", "").startswith("./.github/actions/build-")]
        if not steps:
            continue
        env = {**(workflow.get("env") or {}), **(job.get("env") or {})}

        for row in expand_matrix(job["strategy"]["matrix"]):
            if row.get("build-type") != "Release":
                continue
            scopes = {"matrix": row, "env": env, "inputs": inputs}

            def resolve(value):
                text = EXPRESSION.sub(lambda m: as_text(scopes[m[1]].get(m[2])), as_text(value))
                if "${{" in text:
                    sys.exit(f"Cannot resolve {text!r} from ci-{system}.yml.")
                return text

            settings = {k: resolve(v) for k, v in steps[0].get("with", {}).items()}
            if "skip_deps_cache" in settings:
                # A release is always built from scratch.
                settings["skip_deps_cache"] = "true"

            arch = row.get("arch-type", "x86_64")
            label = f"linux-rocky{row['rocky-version']}-{arch}" if system == "linux" else f"{system}-{arch}"
            builds.append(
                {
                    "system": system,
                    "label": label,
                    "os": row["os"],
                    "image": row.get("image", ""),
                    "vfx": row["vfx-platform"],
                    "uses": steps[0]["uses"],
                    "with": settings,
                }
            )
    if not builds:
        sys.exit(f"No unconditional Release build found in ci-{system}.yml.")
    return builds


def wrapper_action(build):
    """A composite action that calls the release's build action.

    The inputs differ between releases, and a workflow cannot pass a variable
    set of inputs. The build job writes this to disk and runs it. JSON is YAML.
    """
    return json.dumps(
        {
            "name": "Build release",
            "description": "Calls the build action of the release",
            "runs": {"using": "composite", "steps": [{"uses": build["uses"], "with": build["with"]}]},
        }
    )


def plan_release(release, commit, load_workflow=upstream_workflow):
    version = release["tag_name"][1:]
    builds = [b for s in ("windows", "linux", "macos") for b in release_builds(load_workflow(commit, s), s)]
    several_years = len({b["vfx"] for b in builds}) > 1
    for build in builds:
        suffix = f"-{build['vfx'].lower()}" if several_years else ""
        extension = "tar.gz" if build["system"] == "linux" else "zip"
        build["asset"] = f"OpenRV-{version}-{build['label']}{suffix}.{extension}"
        build["wrapper"] = wrapper_action(build)
    names = [b["asset"] for b in builds]
    if len(set(names)) != len(names):
        sys.exit(f"Two builds have the same package name: {names}")
    return {
        "tag": release["tag_name"],
        "version": version,
        "commit": commit,
        "url": release["html_url"],
        "vfx": sorted({b["vfx"] for b in builds}),
        "assets": names,
        "builds": builds,
    }


# --- Choosing ----------------------------------------------------------------


def make_plan(release):
    commit = gh_api(f"repos/{UPSTREAM}/commits/{release['tag_name']}")["sha"]
    return plan_release(release, commit)


def choose(releases, repo, tag="", force=False, automatic=True):
    """The plan to run now, with only the packages still missing, or None."""
    if not automatic:
        tag = tag.strip() or gh_api(f"repos/{UPSTREAM}/releases/latest")["tag_name"]
        candidates = [r for r in releases if r["tag_name"] == tag]
        if not candidates:
            sys.exit(f"{tag} is not an official OpenRV release.")
    else:
        candidates = [r for r in releases if r["published_at"] >= FIRST_AUTOMATIC]

    for release in candidates:
        tag = release["tag_name"]
        plan = make_plan(release)
        done = set() if force else published_assets(repo, tag)
        plan["builds"] = [b for b in plan["builds"] if b["asset"] not in done]
        if not plan["builds"]:
            print(f"{tag}: all packages are published.")
            continue
        if automatic and previous_attempts(repo, tag) >= MAX_ATTEMPTS:
            missing = ", ".join(b["asset"] for b in plan["builds"])
            print(
                f"::warning::{tag}: gave up after {MAX_ATTEMPTS} runs, still missing {missing}. "
                "Fix the cause, then start the workflow by hand."
            )
            continue
        print(f"{tag}: building {', '.join(b['asset'] for b in plan['builds'])}")
        return plan
    return None


def main():
    plan = choose(
        official_releases(),
        os.environ["GITHUB_REPOSITORY"],
        tag=os.environ.get("INPUT_TAG", ""),
        force=os.environ.get("INPUT_FORCE") == "true",
        automatic=os.environ["GITHUB_EVENT_NAME"] == "schedule",
    )
    outputs = {"tag": "", "linux": [], "desktop": []}
    if plan:
        outputs = {
            "tag": plan["tag"],
            "version": plan["version"],
            "commit": plan["commit"],
            "linux": [b for b in plan["builds"] if b["system"] == "linux"],
            "desktop": [b for b in plan["builds"] if b["system"] != "linux"],
        }
        with open("plan.json", "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=2)

    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        for key, value in outputs.items():
            f.write(f"{key}={value if isinstance(value, str) else json.dumps(value)}\n")


if __name__ == "__main__":
    main()
