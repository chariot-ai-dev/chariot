#!/usr/bin/env python3
"""Chair geometry: generate the plant, camera and firmware inputs from the pinned chariot-device, and check consumers.

  geometry.py generate --device DIR [--out DIR] [--check]   write (or compare) config/geometry/
  geometry.py verify [--out DIR]                            offline: outputs match the manifest, manifest matches the lock
  geometry.py check CONSUMER --tree DIR [--rev SHA] [--generated DIR]
                                                            a consumer's own files against the generated values

`generate` reads geometry/chair-geometry.yaml from the commit locked in manifests/sources.lock.json, as a git object:
DIR's checked-out branch and uncommitted edits have no influence. CONSUMER is a key of CONSUMERS below.
Exit code: 0 good, 1 drift or stale, 2 unusable input. A value that cannot be found is drift, never a skip.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_ID = "chariot-device"
SOURCE_PATH = "geometry/chair-geometry.yaml"
OUT = os.path.join("config", "geometry")
HEADER = "firmware/SIM_ChairGeometry.h"
COPY = "libraries/SITL/SIM_ChairGeometry.h"   # where the ArduPilot fork keeps it
PLANT = "plant/chair_plant.geometry.json"
RIG = "cameras/rig_poses.json"
SITL = "cameras/rig_sitl.geometry.json"
CAMERAS = ("fl", "fr", "rl", "rr")
# the first word of a value's comment in the yaml says how it is known
STATUSES = ("maker", "measured", "decision", "estimate")
LENS = ("measured", "estimate", "unknown")   # cameras.status.lens_offset; unknown: it is null and counts as zero
OUTLINE = "the chair's outline, no safety margin: chariot-device geometry/CHAIR-GEOMETRY.md section 4"


class GeometryError(Exception):
    pass


def sha256(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


# ---- the source

def locked_commit(root=ROOT):
    with open(os.path.join(root, "manifests", "sources.lock.json")) as f:
        for s in json.load(f)["sources"]:
            if s["id"] == SOURCE_ID:
                return s["sha"]
    raise GeometryError("%s is not in the lock" % SOURCE_ID)


def git_show(repo, rev, path):
    r = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (rev, path)], capture_output=True)
    if r.returncode:
        raise GeometryError("%s has no %s:%s (%s)" % (repo, rev, path, r.stderr.decode(errors="replace").strip()))
    return r.stdout


def comment_status(text, section, key):
    """The status word in the comment on `key`'s own line. The yaml records it only there, so a missing one is an error:
    an unmarked value must not pass as a known one."""
    lines = text.splitlines()
    for k, v in yaml.compose(text).value:
        if k.value == section:
            for kk, _ in v.value:
                if kk.value == key:
                    m = re.search(r"#\s*(\w+)", lines[kk.start_mark.line])
                    if m and m.group(1) in STATUSES:
                        return m.group(1)
                    raise GeometryError("%s.%s: its comment does not start with one of %s"
                                        % (section, key, ", ".join(STATUSES)))
    raise GeometryError("%s.%s is missing" % (section, key))


def load(raw):
    """yaml bytes -> (geometry, status per emitted quantity). Refuses a source whose own copies of a value disagree:
    consumers read different copies."""
    text = raw.decode()
    g = yaml.safe_load(text)
    try:
        ch, dr, b, pt, cam = g["chair"], g["drive"], g["base_link"], g["points"], g["cameras"]
        r, h = dr["rear_wheel_radius_m"], b["height_above_ground_m"]
        same = [
            ("base_link.height_above_ground_m / drive.rear_wheel_radius_m", h, r, 1e-9),
            # the maker's length against a measured outline: equal only within the measurement's uncertainty
            ("base_link.front_extremity_x_m / length - axle_from_rear", b["front_extremity_x_m"],
             ch["length_m"] - b["axle_from_rear_extremity_m"], g["uncertainty_m"]["x"]),
            ("base_link.rear_extremity_x_m / -axle_from_rear", b["rear_extremity_x_m"],
             -b["axle_from_rear_extremity_m"], 1e-9),
            ("base_link.half_width_m / width / 2", b["half_width_m"], ch["width_m"] / 2, 1e-9),
            # two distances to the casters: the swivel axis is fixed to the frame, the wheel centre trails behind it
            ("drive.wheelbase_m / caster_swivel_x - caster_trail", dr["wheelbase_m"],
             dr["caster_swivel_x_m"] - dr["caster_trail_m"], 1e-9)]
        fits = [("track_m + rear_tyre_width_m is over width_m", dr["track_m"] + dr["rear_tyre_width_m"], ch["width_m"]),
                ("the rear end is ahead of the tyre's", r - 1e-3, b["axle_from_rear_extremity_m"])]
        for side, sign in (("left", 1), ("right", -1)):
            for name, want in (("rear_wheel_", (0.0, sign * dr["track_m"] / 2, 0.0)),
                               ("caster_", (dr["wheelbase_m"], sign * dr["caster_spacing_m"] / 2,
                                            dr["caster_radius_m"] - r))):
                for axis, got, w in zip("xyz", pt[name + side], want):
                    same.append(("points.%s%s %s / drive" % (name, side, axis), got, w, 1e-3))
        for n in CAMERAS:   # the yaml gives z to the millimetre
            same.append(("cameras.%s z + base height / height_above_ground_m" % n, cam[n]["mount_xyz"][2] + h,
                         cam[n]["height_above_ground_m"], 1e-3))
        status = {k: comment_status(text, *p) for k, p in {
            "track": ("drive", "track_m"), "wheel_radius": ("drive", "rear_wheel_radius_m"),
            "wheelbase": ("drive", "wheelbase_m"), "caster_radius": ("drive", "caster_radius_m"),
            "caster_spacing": ("drive", "caster_spacing_m"), "front_end": ("base_link", "front_extremity_x_m"),
            "axle_from_rear": ("base_link", "axle_from_rear_extremity_m"),
            "length": ("chair", "length_m"), "width": ("chair", "width_m"), "height": ("chair", "height_m")}.items()}
        for k, v in cam["status"].items():
            if v not in (LENS if k == "lens_offset" else STATUSES):
                raise GeometryError("cameras.status.%s: %r" % (k, v))
            status["camera_" + k] = v
        for k in ("camera_mount_xyz", "camera_lens_offset", "camera_yaw", "camera_pitch"):
            status[k]
        for n in CAMERAS:
            if (cam[n]["lens_offset_xyz"] is None) != (status["camera_lens_offset"] == "unknown"):
                raise GeometryError("cameras.%s.lens_offset_xyz contradicts cameras.status.lens_offset" % n)
    except KeyError as e:
        raise GeometryError("%s has no %s" % (SOURCE_PATH, e)) from e
    for name, a, want, tol in same:
        if abs(a - want) > tol:
            raise GeometryError("%s contradicts itself: %s: %r, %r" % (SOURCE_PATH, name, a, want))
    for name, a, limit in fits:
        if a > limit + 1e-9:
            raise GeometryError("%s contradicts itself: %s: %r, %r" % (SOURCE_PATH, name, a, limit))
    return g, status


# ---- the outputs

def lens(g, n):
    """camera n's lens centre as x, y in base_link and the height above the ground: the mount point plus the
    offset, which counts as zero while it is unknown"""
    c = g["cameras"][n]
    x, y, _ = c["mount_xyz"]
    dx, dy, dz = c["lens_offset_xyz"] or (0.0, 0.0, 0.0)
    return round(x + dx, 6), round(y + dy, 6), round(c["height_above_ground_m"] + dz, 6)


def render(raw):
    """yaml bytes -> {relative path: bytes}. The device commit is only in the manifest, so a new pin with the same
    geometry leaves these files, and every copy a consumer took, unchanged."""
    g, st = load(raw)
    ch, dr, b, pt, cam = g["chair"], g["drive"], g["base_link"], g["points"], g["cameras"]
    src = "chariot-device %s, %s" % (SOURCE_PATH, sha256(raw))
    note = "GENERATED by chariot scripts/geometry.py, do not edit. Source: " + src

    def estimates(**names):   # output key(s) -> the source quantities they rest on
        return [k for k, qs in names.items() if any(st[q] in ("estimate", "unknown") for q in qs)]

    def dump(doc):
        return (json.dumps(doc, indent=2) + "\n").encode()

    header = ["/*", " * " + note.replace(", sha256", ",\n *   sha256"),
              " * Frame base_link: the rear (drive) axle midpoint. Metres. Plain C: usable from C and C++.", " */",
              "#pragma once", ""]
    for macro, key, text in (("CHAIR_TRACK_M", "track", "rear wheel centre to centre"),
                             ("CHAIR_WHEEL_RADIUS_M", "wheel_radius", "rear wheel, nominal (not the loaded rolling radius)")):
        value = dr["track_m"] if key == "track" else dr["rear_wheel_radius_m"]
        mark = "ESTIMATE, not measured on the chair" if st[key] == "estimate" else st[key]
        header += ["/* %s; status: %s */" % (text, mark), "#define %s %r" % (macro, float(value)),
                   "#define %s_IS_ESTIMATE %d" % (macro[:-2], st[key] == "estimate"), ""]

    # chair_plant.json's readers take the FIRST occurrence of a key: values stay ahead of the "estimates" list
    plant = {"track_m": dr["track_m"], "wheel_radius_m": dr["rear_wheel_radius_m"],
             "footprint": {"front_m": b["front_extremity_x_m"], "rear_m": b["axle_from_rear_extremity_m"],
                           "half_width_m": b["half_width_m"], "height_m": ch["height_m"], "note": OUTLINE},
             "estimates": estimates(track_m=["track"], wheel_radius_m=["wheel_radius"],
                                    **{"footprint.front_m": ["front_end"],
                                       "footprint.rear_m": ["axle_from_rear"], "footprint.half_width_m": ["width"],
                                       "footprint.height_m": ["height"]}),
             "generated": note}
    position = ("the mount points on the tubes' centrelines, NOT the lens centres: the lens offset is unknown and "
                "counts as zero" if st["camera_lens_offset"] == "unknown" else "the lens centres")
    cam_xyz = ["camera_mount_xyz", "camera_lens_offset"]
    cam_est = estimates(xyz=cam_xyz, yaw_deg=["camera_yaw"], pitch_deg=["camera_pitch"])
    rig = {"frame": "base_footprint: x, y, angles as base_link, z above the ground",
           "position": position,
           "cameras": [{"name": n, "pose": {**dict(zip("xyz", lens(g, n))), "yaw_deg": cam[n]["yaw_deg"],
                                            "pitch_deg": cam["pitch_deg"], "roll_deg": cam["roll_deg"]}}
                       for n in CAMERAS],
           "estimates": cam_est, "generated": note}
    # the reader takes the front end as length - axle_from_rear: the outline's length, not the maker's
    sitl = {"envelope_m": {"length": round(b["front_extremity_x_m"] - b["rear_extremity_x_m"], 6),
                           "width": ch["width_m"], "height": ch["height_m"], "note": OUTLINE},
            "base_link": {"height_above_ground_m": b["height_above_ground_m"],
                          "axle_from_rear_m": b["axle_from_rear_extremity_m"]},
            "half_width_m": b["half_width_m"],
            "chassis": {"rear_wheels": {"centres": [pt["rear_wheel_left"], pt["rear_wheel_right"]],
                                        "radius_m": dr["rear_wheel_radius_m"], "track_m": dr["track_m"]},
                        "front_casters": {"centres": [pt["caster_left"], pt["caster_right"]],
                                          "radius_m": dr["caster_radius_m"], "wheelbase_m": dr["wheelbase_m"]}},
            "pitch_deg": cam["pitch_deg"],
            "position": position,
            "cameras": [{"name": n, **dict(zip(("x", "y", "above_ground_m"), lens(g, n))), "yaw_deg": cam[n]["yaw_deg"]}
                        for n in CAMERAS],
            "estimates": estimates(**{
                "envelope_m.length": ["front_end", "axle_from_rear"],
                "base_link.height_above_ground_m": ["wheel_radius"], "base_link.axle_from_rear_m": ["axle_from_rear"],
                "chassis.rear_wheels.centres": ["track"], "chassis.rear_wheels.track_m": ["track"],
                "chassis.front_casters.centres": ["wheelbase", "caster_spacing"],
                "chassis.front_casters.wheelbase_m": ["wheelbase"], "cameras.x": cam_xyz,
                "cameras.y": cam_xyz, "cameras.above_ground_m": cam_xyz}),
            "generated": note}
    return {HEADER: "\n".join(header).rstrip("\n").encode() + b"\n", PLANT: dump(plant), RIG: dump(rig),
            SITL: dump(sitl)}


def content_hash(files):
    """over the sorted (path, sha256) pairs of the outputs"""
    return sha256("".join("%s  %s\n" % (sha256(files[p]), p) for p in sorted(files)).encode())


def build(raw, commit):
    files, (g, status) = render(raw), load(raw)
    manifest = {"schema_version": 1, "generator": "scripts/geometry.py",
                "source": {"id": SOURCE_ID, "commit": commit, "path": SOURCE_PATH, "sha256": sha256(raw)},
                "status": status, "uncertainty_m": g["uncertainty_m"],
                "outputs": {p: sha256(files[p]) for p in sorted(files)},
                "content_hash": content_hash(files)}
    return {**files, "manifest.json": (json.dumps(manifest, indent=2) + "\n").encode()}


def tree_files(out):
    files = {}
    for d, _, names in os.walk(out):
        for name in names:
            path = os.path.join(d, name)
            with open(path, "rb") as f:
                files[os.path.relpath(path, out).replace(os.sep, "/")] = f.read()
    return files


def verify(out, commit):
    """offline problems of a generated directory; [] = good"""
    files = tree_files(out)
    try:
        m = json.loads(files.pop("manifest.json"))
        src, outputs, total = m["source"]["commit"], m["outputs"], m["content_hash"]
    except (KeyError, ValueError) as e:
        return ["manifest.json is missing or malformed (%s)" % e]
    bad = []
    if src != commit:
        bad.append("manifest.json is from %s %s, the lock pins %s: run generate" % (SOURCE_ID, src, commit))
    for p in sorted(set(files) | set(outputs)):
        if p not in files:
            bad.append("%s is missing" % p)
        elif outputs.get(p) != sha256(files[p]):
            bad.append("%s is not the generated file" % p)
    if not bad and total != content_hash(files):
        bad.append("content_hash does not match the outputs")
    return bad


# ---- the consumers

class Tree:
    """a consumer's files: a directory, or a commit in a git repository (nothing is checked out)"""

    def __init__(self, path, rev=None):
        self.path, self.rev = path, rev

    def read(self, rel):
        if self.rev:
            return git_show(self.path, self.rev, rel).decode()
        try:
            with open(os.path.join(self.path, rel)) as f:
                return f.read()
        except OSError as e:
            raise GeometryError("cannot read %s (%s)" % (rel, e.strerror)) from e


def strip_comments(s):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", s, flags=re.S)


def number(text, pattern):
    """the one number the pattern's group holds, else None"""
    m = re.findall(pattern, text)
    try:
        return float(m[0]) if len(m) == 1 else None
    except ValueError:
        return None


def macros(header):
    return {k: float(v) for k, v in re.findall(r"^#define\s+(\w+)\s+(-?[\d.]+(?:e-?\d+)?)\s*$",
                                               strip_comments(header), re.M)}


def plant_header(tree, gen):
    path = "libraries/SITL/SIM_ChairPlant.h"
    text = strip_comments(tree.read(path))
    for field, macro in (("track_m", "CHAIR_TRACK_M"), ("wheel_radius_m", "CHAIR_WHEEL_RADIUS_M")):
        want = macros(gen[HEADER])[macro]
        init = re.findall(r"\bdouble\s+%s\s*=\s*([^;]+);" % field, text)
        got = init[0].strip() if len(init) == 1 else None
        if got == macro:   # the value is in the fork's copy of the generated header: the whole file, marks included
            copy = tree.read(COPY)
            if copy != gen[HEADER]:
                raise GeometryError("%s is not the generated %s" % (COPY, HEADER))
            got = macros(copy).get(macro)
        yield path, field, want, number(str(got), r"^(-?[\d.]+)$")


def json_leaves(path, pick=lambda d: d):
    """every number in a generated fragment, at the same place in the consumer's file"""
    def walk(want, got, at):
        if isinstance(want, dict):
            for k, v in want.items():
                yield from walk(v, got.get(k) if isinstance(got, dict) else None, "%s.%s" % (at, k) if at else k)
        elif isinstance(want, list):
            named = want and isinstance(want[0], dict)
            for i, v in enumerate(want):
                if named:   # cameras: by name, not by position
                    hit = [x for x in got or [] if isinstance(x, dict) and x.get("name") == v["name"]]
                    yield from walk(v, hit[0] if len(hit) == 1 else None, "%s[%s]" % (at, v["name"]))
                else:
                    yield from walk(v, got[i] if isinstance(got, list) and len(got) == len(want) else None,
                                    "%s[%d]" % (at, i))
        elif not isinstance(want, str):
            yield at, want, got if isinstance(got, (int, float)) else None

    def run(fragment):
        def extract(tree, gen):
            want = {k: v for k, v in json.loads(gen[fragment]).items() if k not in ("estimates", "generated", "frame")}
            for at, w, got in walk(want, pick(json.loads(tree.read(path))), ""):
                yield path, at, w, got
        return extract
    return run


def wc_footprint(path, patterns):
    def extract(tree, gen):
        text, fp = strip_comments(tree.read(path)), json.loads(gen[PLANT])["footprint"]
        for field, key in (("ego_front", "front_m"), ("ego_half_width", "half_width_m")):
            yield path, field, fp[key], number(text, patterns % field)
    return extract


def hil_mounts(tree, gen):
    path = "libraries/AP_HAL_Zephyr/boards/beagle/beaglebone_ai64/sim_state.c"
    text = strip_comments(tree.read(path))
    num = r"\s*(-?[\d.]+)\s*"
    yaw = re.search(r"cam_yaw_deg\[2\]\s*=\s*\{%s,%s\}" % (num, num), text)
    pitch = re.search(r"cam_pitch_deg\[2\]\s*=\s*\{%s,%s\}" % (num, num), text)
    poses = {c["name"]: c["pose"] for c in json.loads(gen[RIG])["cameras"]}
    for i, n in enumerate(("fl", "fr")):
        r = re.search(r"\.id\s*=\s*%d\s*,\s*\.r\s*=\s*\{%s,%s,%s\}" % (i, num, num, num), text)
        for j, k in enumerate("xyz"):
            yield path, "%s.%s" % (n, k), poses[n][k], float(r.group(j + 1)) if r else None
        yield path, "%s.yaw_deg" % n, poses[n]["yaw_deg"], float(yaw.group(i + 1)) if yaw else None
        yield path, "%s.pitch_deg" % n, poses[n]["pitch_deg"], float(pitch.group(i + 1)) if pitch else None


CONSUMERS = {
    "ardupilot": [plant_header, hil_mounts],
    "chariot_ws": [
        json_leaves("config/chair_plant.json", lambda d: d.get("geometry"))(PLANT),
        json_leaves("config/rig_sitl.json")(SITL),
        json_leaves("packages/camingest/config/rig.json")(RIG),
        json_leaves("packages/camingest/config/rig_carla.json")(RIG),
        wc_footprint("packages/wc/core/wc_grid.hh", r"\bdouble\s+%s\s*=\s*([\d.]+)\s*;"),
        wc_footprint("packages/wc/system/wc/package.art", r"\b%s\s*:\s*float\s*=\s*([\d.]+)"),
    ],
}

# Differences reported but not failed: the camera mount of the CARLA bicycle (HIL) exercise, older than geometry v4 and
# relative to the bicycle's actor origin, not to the rear axle. The HIL firmware simulates the IMUs of the cameras that
# rig_carla.json renders, so correcting one file alone would break the pair. Moving both to the chair's mount is an open
# decision. The recorded value is pinned: any other value is drift.
_EXERCISE = "CARLA bicycle mount, not the chair's; sim_state.c and rig_carla.json only change together"
_HIL = "libraries/AP_HAL_Zephyr/boards/beagle/beaglebone_ai64/sim_state.c"
_CARLA = "packages/camingest/config/rig_carla.json"
_MOUNT = {n: {"x": 0.6 if n in ("fl", "fr") else -0.9, "y": 0.28 if n in ("fl", "rl") else -0.28, "z": 0.75,
              "pitch_deg": -17.0} for n in CAMERAS}
KNOWN = {(_CARLA, "cameras[%s].pose.%s" % (n, k)): (v, _EXERCISE) for n in CAMERAS for k, v in _MOUNT[n].items()}
KNOWN.update({(_HIL, "%s.%s" % (n, k)): (v, _EXERCISE) for n in ("fl", "fr") for k, v in _MOUNT[n].items()})


def check(consumer, tree, gen):
    """-> (compared, drift lines, known-difference lines). Exact comparison: a consumer holds the generated number."""
    n, bad, known = 0, [], []
    for extract in CONSUMERS[consumer]:
        try:
            for path, field, want, got in extract(tree, gen):
                n += 1
                if got == want:
                    continue
                line = "%s %s: consumer %s, generated %r" % (path, field, "NOT FOUND" if got is None else repr(got), want)
                pinned = KNOWN.get((path, field))
                if pinned and got == pinned[0]:
                    known.append("%s (%s)" % (line, pinned[1]))
                else:
                    bad.append(line)
        except (GeometryError, ValueError) as e:
            bad.append(str(e))
    return n, bad, known


# ---- the command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("generate")
    p.add_argument("--device", required=True)
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", default=os.path.join(ROOT, OUT))
    p = sub.add_parser("verify")
    p.add_argument("--out", default=os.path.join(ROOT, OUT))
    p = sub.add_parser("check")
    p.add_argument("consumer", choices=sorted(CONSUMERS))
    p.add_argument("--tree", required=True)
    p.add_argument("--rev")
    p.add_argument("--generated", default=os.path.join(ROOT, OUT))
    a = ap.parse_args(argv)
    try:
        commit = locked_commit()
        if a.cmd == "generate":
            files = build(git_show(a.device, commit, SOURCE_PATH), commit)
            old = tree_files(a.out)
            stale = sorted(p for p in set(old) | set(files) if old.get(p) != files.get(p))
            if a.check:
                for p in stale:
                    print("STALE %s" % p)
                print("geometry: %s (%s %s)" % ("STALE" if stale else "up to date", SOURCE_ID, commit))
                return 1 if stale else 0
            extra = sorted(set(old) - set(files))
            if extra:
                raise GeometryError("%s holds files this tool does not write: %s" % (a.out, ", ".join(extra)))
            for p, data in files.items():
                os.makedirs(os.path.dirname(os.path.join(a.out, p)), exist_ok=True)
                with open(os.path.join(a.out, p), "wb") as f:
                    f.write(data)
            print("geometry: %d files from %s %s" % (len(files), SOURCE_ID, commit))
            return 0
        bad = verify(a.out if a.cmd == "verify" else a.generated, commit)
        if a.cmd == "verify" or bad:
            for b in bad:
                print("FAIL %s" % b)
            print("geometry: verify %s" % ("FAIL" if bad else "ok"))
            return 1 if bad else 0
        gen = {p: d.decode() for p, d in tree_files(a.generated).items()}
        n, bad, known = check(a.consumer, Tree(a.tree, a.rev), gen)
        for k in known:
            print("KNOWN %s" % k)
        for b in bad:
            print("FAIL %s" % b)
        print("geometry: %s %s: %d values compared, %d drift, %d known differences"
              % (a.consumer, "FAIL" if bad else "ok", n, len(bad), len(known)))
        return 1 if bad else 0
    except GeometryError as e:
        print("geometry: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
