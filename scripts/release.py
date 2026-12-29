#!/usr/bin/env python3
"""Pins and the manifest of a release.

  release.py pin SOURCE=COMMIT...     set commits in the lock, and all that follows from them: the module name, MODULE.bazel,
                                      the edge_roots of v1-control, lock.MODULE.bazel, MODULE.bazel.lock (runs bazel), the
                                      commit column of releases/*.md. Then validates. Changes files only, commits nothing
  release.py manifest [--result F]... print the manifest of this commit as JSON (F: a result of run_sim.py)
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lock  # noqa: E402

ROOT = lock.ROOT
PRODUCT, SIMULATION = "v1-control", "v1-control-sim"


def path(*p):
    return os.path.join(ROOT, *p)


def edit(name, change):
    text = open(name).read()
    new = change(text)
    if new != text:
        with open(name, "w") as f:
            f.write(new)


def bazel_module(remote, sha):
    """The module a commit declares in its root MODULE.bazel, with its version, or None."""
    with tempfile.TemporaryDirectory() as d:
        git = lambda *a: subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)
        git("init", "-q", "--bare")
        r = git("fetch", "-q", "--depth=1", remote, sha)
        if r.returncode:
            raise lock.LockError("cannot fetch %s from %s: %s" % (sha, remote, r.stderr.strip()[:200]))
        text = git("show", "FETCH_HEAD:MODULE.bazel").stdout
    m = re.search(r'^module\(\s*name\s*=\s*"([^"]+)"(?:,\s*version\s*=\s*"([^"]+)")?', text, re.M)
    return m and (m.group(1), m.group(2) or "")


def pin(pairs, run_bazel=True):
    mf = lock.Manifests(ROOT)
    for pair in pairs:
        sid, _, sha = pair.partition("=")
        if sid not in mf.sources or not re.fullmatch("[0-9a-f]{40}", sha):
            raise lock.LockError("%s: give SOURCE=COMMIT, a source of the lock and all 40 digits" % pair)
        s = mf.sources[sid]
        if s["role"] not in ("external", "platform"):
            mod = bazel_module(s["remote"], sha)
            if mod:
                s["modules"] = {mod[0]: "."}
                dep = 'bazel_dep(name = "%s", version = "%s")\n' % mod
                edit(path("MODULE.bazel"), lambda t: t if 'name = "%s"' % mod[0] in t else
                     t.replace('\ninclude("//:lock.MODULE.bazel")', dep + '\ninclude("//:lock.MODULE.bazel")'))
                if s["role"] == "component":
                    root = '"@%s//..."' % mod[0]
                    edit(path("manifests", "profiles", PRODUCT + ".yaml"), lambda t: t if root in t else
                         re.sub(r"(?m)^(edge_roots: \[.*)\]$", lambda m: "%s, %s]" % (m.group(1), root), t))
        if s["sha"] != sha:
            s["sha"] = sha
            s["notes"] = "main %s, set for a release" % sha[:7] if s["role"] != "external" else s.get("notes", "")
        for note in glob.glob(path("releases", "v*.md")):
            edit(note, lambda t: re.sub(r"(?m)^(\| %s \| `)[0-9a-f]{7}(`)" % re.escape(sid), r"\g<1>%s\2" % sha[:7], t))
    with open(path("manifests", "sources.lock.json"), "w") as f:
        f.write(json.dumps(mf.lock, indent=2) + "\n")
    mf = lock.Manifests(ROOT)
    errs = lock.validate(mf)
    if not errs:
        with open(path("lock.MODULE.bazel"), "w") as f:
            f.write(lock.generate(mf))
        if run_bazel and subprocess.run(["bazel", "mod", "deps", "--lockfile_mode=update"], cwd=ROOT, stdout=subprocess.DEVNULL).returncode:
            errs.append("bazel cannot resolve the modules, see above; MODULE.bazel.lock may be stale")
    return errs


def manifest(results):
    git = lambda *a: subprocess.check_output(["git", "-C", ROOT] + list(a), text=True).strip()
    if git("status", "--porcelain"):
        raise lock.LockError("uncommitted changes: a manifest describes a commit")
    mf = lock.Manifests(ROOT)
    sel = lock.Selection(mf, SIMULATION)
    product = set(mf.profiles[PRODUCT]["sources"])
    tests = []
    for f in results:
        r = lock.load_json(f)
        for s, sha in r["tested"].items():
            if mf.sources[s]["sha"] != sha:
                raise lock.LockError("%s tested %s at %s, the lock has %s" % (f, s, sha, mf.sources[s]["sha"]))
        tests.append(r)
    geometry = lock.load_json(path("config", "geometry", "manifest.json"))
    return {
        "schema_version": 1, "kind": "pre-release", "approved": False,
        "master": git("rev-parse", "HEAD"),
        "lock_sha256": "sha256:" + lock._sha256_file(path("manifests", "sources.lock.json")),
        "lock_status": mf.lock["status"], "profiles": [PRODUCT, SIMULATION],
        "sources": {i: {"commit": mf.sources[i]["sha"], "role": mf.sources[i]["role"], "ships": i in product,
                        "license_review": mf.sources[i]["license_review"]} for i in sel.sources},
        "geometry": {"device": geometry["source"]["commit"], "manifest_sha256": "sha256:" + lock._sha256_file(path("config", "geometry", "manifest.json")),
                     "limits_sha256": "sha256:" + lock._sha256_file(path("config", "geometry", "limits", "safety_limits.json"))},
        "visual_model": None, "firmware_image": None, "tests": tests,
        "not_a_baseline_because": ["licence review pending: %s" % ", ".join(i for i in sel.sources if mf.sources[i]["license_review"] != "approved")]
        + [e.replace("BLOCKED baseline: ", "") for e in lock.baseline_blockers(mf) if "profile v1-" in e or "profile" not in e],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("pin")
    p.add_argument("pairs", nargs="+", metavar="SOURCE=COMMIT")
    p.add_argument("--no-bazel", action="store_true", help="leave MODULE.bazel.lock alone")
    m = sp.add_parser("manifest")
    m.add_argument("--result", action="append", default=[])
    a = ap.parse_args()
    try:
        if a.cmd == "pin":
            return lock.report(pin(a.pairs, not a.no_bazel), "pin")
        print(json.dumps(manifest(a.result), indent=2))
        return 0
    except lock.LockError as e:
        print("BLOCKED %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
