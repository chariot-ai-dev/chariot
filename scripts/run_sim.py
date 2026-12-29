#!/usr/bin/env python3
"""Fetch, build and run one simulator check: the MAVLink connector drives ArduRover's simulator (SITL). From a clean clone:

  scripts/run_sim.py WORKDIR [--step NAME]... [--results DIR]

WORKDIR (outside this checkout) receives the sources, the builds, the logs and results/<id>.json. A second run reuses
what is there. --step runs only that step (repeatable); --list names them. --results DIR also writes the results there.
What runs is the last commit of this checkout: uncommitted changes are refused.

Host: x86_64 Linux with docker, git, about 20 GB and Python 3.10 or newer with pyyaml. The rest is in the container of
deploy/host-x86_64.
Environment: CPUSET=0-4 keeps it on those cores, JOBS=5 limits parallel compilation, SIM_BUILD_NETWORK=host when docker
builds have no name service.

Exit status 0: every step passed and no test was skipped. 1: something failed. 2: the host lacks something.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import lock  # noqa: E402

PROFILE = "v1-control-sim"
SOURCES = ["chariot-vehicle", "ardupilot"]      # Bazel fetches the others itself, at the commits of the lock
VERDICT = re.compile(r"^(?:\[[^\]]*\] )?(PASS|FAIL|SKIP)\b", re.M)


class Failed(Exception):
    pass


def count_verdicts(text):
    """chariot-vehicle's suites: one line per step, PASS, FAIL or SKIP first."""
    n = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for v in VERDICT.findall(text):
        n[v] += 1
    return n["PASS"], n["FAIL"], n["SKIP"]


# id -> (sources whose commits the result is about, counter). The commands are the methods `test_<id>` below.
TESTS = {
    "vehicle-sitl": (["theia", "chariot-contracts", "chariot-vehicle", "ardupilot"], count_verdicts),
}
BUILDS = ["fetch", "container", "simulator", "programs"]


class Run:
    def __init__(self, work, results=None):
        self.work, self.src, self.logs = work, os.path.join(work, "src"), os.path.join(work, "logs")
        self.master = os.path.join(self.src, "chariot")
        self.out = [os.path.join(work, "results")] + ([results] if results else [])
        self.jobs = os.environ.get("JOBS") or str(os.cpu_count())
        self.env = dict(os.environ, SIM_WORK=work, GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1")
        self.mf = lock.Manifests(ROOT)
        self.commit = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
        self.ardupilot = os.path.join(self.src, "ardupilot")
        self.vehicle = os.path.join(self.src, "chariot-vehicle")
        for d in [self.src, self.logs] + self.out:
            os.makedirs(d, exist_ok=True)

    # ---- helpers

    def sh(self, name, script, inside=False, env=None, timeout=5400):
        """Run a bash script, on the host or in the container, into logs/<name>.log; returns (status, text)."""
        path = os.path.join(self.logs, name + ".log")
        extra = "".join("export %s='%s'; " % kv for kv in (env or {}).items())
        script = "set -euo pipefail; " + extra + script
        cmd = ["bash", "-c", script]
        if inside:
            cmd = [os.path.join(ROOT, "scripts", "sim-container.sh"), "exec"] + cmd
        elif os.environ.get("CPUSET"):
            cmd = ["taskset", "-c", os.environ["CPUSET"]] + cmd
        with open(path, "w") as f:
            try:
                rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=self.env, timeout=timeout).returncode
            except subprocess.TimeoutExpired:
                rc = 124
        return rc, open(path, errors="replace").read()

    def need(self, name, script, **kw):
        rc, text = self.sh(name, script, **kw)
        if rc:
            raise Failed("%s: exit status %d, see %s\n%s" % (
                name, rc, os.path.join(self.logs, name + ".log"), "\n".join(text.splitlines()[-15:])))
        return text

    # ---- builds

    def fetch(self):
        """The locked sources and this commit of the master, cloned and checked against the lock."""
        if os.path.isdir(self.master):
            self.need("fetch-master", "git -C '%s' fetch -q '%s' HEAD && git -C '%s' checkout -q --detach %s" % (
                self.master, ROOT, self.master, self.commit))
        else:
            self.need("fetch-master", "git clone -q --no-hardlinks '%s' '%s' && git -C '%s' checkout -q --detach %s" % (
                ROOT, self.master, self.master, self.commit))
        for sid in SOURCES:
            d, sha = os.path.join(self.src, sid), self.mf.sources[sid]["sha"]
            have = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() \
                if os.path.isdir(os.path.join(d, ".git")) else None
            if have != sha:
                shutil.rmtree(d, ignore_errors=True)
                self.need("fetch-" + sid, "'%s/scripts/clone-lock.sh' '%s' %s %s" % (ROOT, self.src, PROFILE, sid))
        self.need("check-checkout", "python3 '%s/scripts/lock.py' check-checkout --workspace '%s' --profile %s %s" % (
            ROOT, self.src, PROFILE, " ".join("--source " + s for s in SOURCES)))

    def container(self):
        self.need("container", "'%s/scripts/sim-container.sh' up" % ROOT)

    def simulator(self):
        """ArduRover for a PC (SITL) at the locked commit."""
        self.need("simulator", """
            cd '%s'; export PATH=/opt/sitl/bin:$PATH
            ./waf configure --board sitl --no-submodule-update; ./waf -j%s rover
            sha256sum build/sitl/bin/ardurover""" % (self.ardupilot, self.jobs), inside=True, timeout=4 * 3600)

    def programs(self):
        """The connector's test program, built through the lock."""
        text = self.need("programs", """
            cd '%s'; T=@chariot_vehicle//test/sitl:sitl_test
            bazel build --jobs=%s $T; mkdir -p '%s/bin'
            for t in $T; do cp -fL "$(bazel info execution_root)/$(bazel cquery --output=files "$t")" '%s/bin/'; done
            """ % (self.master, self.jobs, self.work, self.work), inside=True, timeout=4 * 3600)
        return text

    # ---- tests

    def sitl(self, name, program, args=""):
        run = os.path.join(self.work, "run", name)
        shutil.rmtree(run, ignore_errors=True)
        return self.sh(name, "cd '%s'; test/sitl/run_sitl.sh %s --keep" % (self.vehicle, args), inside=True, env={
            "ARDUPILOT": self.ardupilot, "RUN": run, "INSTANCE": "3", "SITL_TEST": program}, timeout=1800)

    def test_vehicle_sitl(self, name):
        return self.sitl(name, self.work + "/bin/sitl_test")

    # ---- one result

    def test(self, name):
        sources, counter = TESTS[name]
        start = datetime.datetime.now(datetime.timezone.utc)
        rc, text = getattr(self, "test_" + name.replace("-", "_"))(name)
        passed, failed, skipped = counter(text)
        log = os.path.join(self.logs, name + ".log")
        sim = os.path.join(self.ardupilot, "build/sitl/bin/ardurover")
        doc = {
            "schema_version": 1, "id": name, "where": "local", "time": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "master": self.commit, "tested": {s: self.mf.sources[s]["sha"] for s in sources},
            "passed": passed, "failed": failed, "skipped": skipped, "exit_status": rc,
            "log_sha256": "sha256:" + lock._sha256_file(log),
        }
        if counter is count_verdicts and os.path.exists(sim):
            doc["simulator_sha256"] = "sha256:" + lock._sha256_file(sim)
        for d in self.out:
            with open(os.path.join(d, name + ".json"), "w") as f:
                json.dump(doc, f, indent=2)
                f.write("\n")
        return doc


def host_problems(work):
    errs = []
    if os.uname().machine != "x86_64" or sys.platform != "linux":
        errs.append("this needs x86_64 Linux")
    for tool in ("git", "docker", "bash"):
        if not shutil.which(tool):
            errs.append("%s is not installed" % tool)
    if shutil.which("docker") and subprocess.run(["docker", "info"], capture_output=True).returncode:
        errs.append("docker does not answer: is it running, and may this user use it?")
    if (work + "/").startswith(ROOT + "/"):
        errs.append("WORKDIR must be outside this checkout")
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", work):
        errs.append("WORKDIR may hold only letters, digits and _ . / -")
    if subprocess.run(["git", "-C", ROOT, "status", "--porcelain"], capture_output=True, text=True).stdout.strip():
        errs.append("this checkout has uncommitted changes; the simulation runs a commit")
    free = shutil.disk_usage(os.path.dirname(work) if not os.path.isdir(work) else work).free / 1e9
    if free < 20 and not os.path.isdir(os.path.join(work, "bazel")):
        errs.append("%.0f GB free at WORKDIR; the first run needs 20" % free)
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", nargs="?")
    ap.add_argument("--step", action="append", choices=BUILDS + list(TESTS), metavar="NAME")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--results")
    a = ap.parse_args(argv)
    if a.list:
        print("\n".join(BUILDS + list(TESTS)))
        return 0
    if not a.workdir:
        ap.error("WORKDIR is missing")
    work = os.path.abspath(a.workdir)
    os.makedirs(os.path.dirname(work), exist_ok=True)
    bad = host_problems(work)
    if bad:
        print("\n".join("BLOCKED " + b for b in bad))
        return 2
    run = Run(work, os.path.abspath(a.results) if a.results else None)
    steps = a.step or BUILDS + list(TESTS)
    print("chariot %s, sources of profile %s" % (run.commit, PROFILE), flush=True)
    docs = []
    for s in steps:
        start = datetime.datetime.now()
        if s in BUILDS:
            try:
                getattr(run, s)()
            except Failed as e:
                print("FAIL  %s" % e)
                return 1
            print("built %-24s %5.0f s" % (s, (datetime.datetime.now() - start).total_seconds()), flush=True)
            continue
        d = run.test(s)
        docs.append(d)
        ok = not d["exit_status"] and not d["failed"] and not d["skipped"] and d["passed"] > 0
        print("%s  %-24s %5.0f s  %d passed, %d failed, %d skipped%s" % (
            "PASS" if ok else "FAIL", s, (datetime.datetime.now() - start).total_seconds(), d["passed"], d["failed"],
            d["skipped"], "" if ok else ", exit status %d, see %s/%s.log" % (d["exit_status"], run.logs, s)), flush=True)
        d["ok"] = ok
    good = all(d["ok"] for d in docs)
    if docs:
        print("%s: %d of %d test steps passed. Simulation on a PC only: no board, no camera, no chair." % (
            "PASS" if good else "FAIL", sum(d["ok"] for d in docs), len(docs)))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
