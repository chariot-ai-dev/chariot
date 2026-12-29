"""Tests for scripts/geometry.py. Run: python3 -m unittest discover -s tests -v
CHARIOT_DEVICE_DIR (a chariot-device checkout) adds the regeneration of config/geometry; CHARIOT_ARDUPILOT_DIR (a git
repository holding the fork's commit) adds the check of the real SIM_ChairPlant.h. Without them those cases are skipped."""
import contextlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import geometry as G  # noqa: E402

FORK = "10729151834d01cbd1811f60bae24b596ec47ff6"
YAML = """\
uncertainty_m: {x: 0.02, y: 0.01, z: 0.01}
chair:
  length_m: 1.000          # maker
  width_m: 0.640           # maker
  height_m: 0.960          # maker
drive:
  rear_wheel_radius_m: 0.15875     # maker: nominal
  rear_tyre_width_m: 0.060         # measured
  caster_radius_m: 0.1016          # maker: nominal
  track_m: 0.565                   # measured: rear wheel centre to centre
  caster_swivel_x_m: 0.630         # measured
  caster_trail_m: 0.060            # measured
  wheelbase_m: 0.570               # measured
  caster_spacing_m: 0.560          # measured
base_link:
  height_above_ground_m: 0.15875   # = rear wheel radius
  axle_from_rear_extremity_m: 0.159    # measured
  front_extremity_x_m: 0.848           # measured
  rear_extremity_x_m: -0.159
  half_width_m: 0.320
points:
  rear_wheel_left: [0.000, 0.2825, 0.000]
  rear_wheel_right: [0.000, -0.2825, 0.000]
  caster_left: [0.570, 0.280, -0.057]
  caster_right: [0.570, -0.280, -0.057]
cameras:
  pitch_deg: -15.0
  roll_deg: 0.0
  fl: {mount_xyz: [0.425, 0.290, 0.500], lens_offset_xyz: null, yaw_deg: 25.0, height_above_ground_m: 0.659}
  fr: {mount_xyz: [0.425, -0.290, 0.500], lens_offset_xyz: null, yaw_deg: -25.0, height_above_ground_m: 0.659}
  rl: {mount_xyz: [-0.005, 0.210, 0.700], lens_offset_xyz: null, yaw_deg: 140.0, height_above_ground_m: 0.859}
  rr: {mount_xyz: [-0.005, -0.210, 0.700], lens_offset_xyz: null, yaw_deg: -140.0, height_above_ground_m: 0.859}
  status: {yaw: decision, pitch: decision, mount_xyz: measured, lens_offset: unknown}
"""
LIMITS = """\
decided: {by: owner, date: "2026-12-29"}
driving:
  front_m: 0.95             # decision
  rear_m: 0.25              # decision
  side_m: 0.45              # decision
turn_on_the_spot:
  clear_radius_m: 1.06      # derived
opening:
  min_width_m: 0.90         # derived
not_included:
  - bags
  - the stopping distance
"""
PLANT_H = """\
// double track_m = 0.99;
struct ChairPlantParams {
    double track_m = %s;
    double wheel_radius_m = %s;
};
"""
SIM_STATE = """\
static struct hil_cam cams[2] = {
	{.id = 0, .r = {%s, 0.28, 0.75}},
	{.id = 1, .r = {0.6, -0.28, 0.75}},
};
static const double cam_yaw_deg[2] = {25.0, -25.0};
static const double cam_pitch_deg[2] = {-17.0, -17.0};
"""


# the CARLA bicycle exercise's camera mount, in rig_carla.json and in the HIL firmware's sim_state.c
MOUNT = {n: {"x": x, "y": y, "z": 0.75, "yaw_deg": yaw, "pitch_deg": -17, "roll_deg": 0}
         for n, x, y, yaw in (("fl", 0.6, 0.28, 25), ("fr", 0.6, -0.28, -25), ("rl", -0.9, 0.28, 140), ("rr", -0.9, -0.28, -140))}


def write(root, files):
    for p, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, p)), exist_ok=True)
        with open(os.path.join(root, p), "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = G.main(list(argv))
    return rc, out.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="chariot-geometry-")
        self.addCleanup(shutil.rmtree, self.dir)
        self.gen = {p: d.decode() for p, d in G.render(YAML.encode()).items()}

    def fork(self, track="0.565", radius="0.15875", cam_x="0.6", **more):
        write(self.dir, {"libraries/SITL/SIM_ChairPlant.h": PLANT_H % (track, radius),
                         G._HIL: SIM_STATE % cam_x, **more})
        return G.check("ardupilot", G.Tree(self.dir), self.gen)

    def workspace(self, edit=lambda files: None):
        fp = "double ego_front = 0.848;\ndouble ego_half_width = 0.32;\n"
        rig = json.loads(self.gen[G.RIG])
        exercise = json.loads(self.gen[G.RIG])
        for c in exercise["cameras"]:
            c["pose"] = dict(MOUNT[c["name"]])
        files = {"config/chair_plant.json": {"geometry": json.loads(self.gen[G.PLANT]), "drive": {"pwm_min": 1000}},
                 "config/rig_sitl.json": json.loads(self.gen[G.SITL]),
                 "packages/camingest/config/rig.json": rig, G._CARLA: exercise}
        edit(files)
        write(self.dir, {**{p: json.dumps(d) for p, d in files.items()}, "packages/wc/core/wc_grid.hh": fp,
                         "packages/wc/system/wc/package.art": "ego_front : float = 0.848\nego_half_width : float = 0.32\n"})
        return G.check("chariot_ws", G.Tree(self.dir), self.gen)


class Generate(Case):
    def test_deterministic_and_independent_of_the_pin(self):
        a, b, c = (G.build(YAML.encode(), LIMITS.encode(), x) for x in ("a" * 40, "a" * 40, "b" * 40))
        self.assertEqual(a, b)
        self.assertEqual([p for p in a if a[p] != c[p]], ["manifest.json"])
        self.assertEqual(*(json.loads(x["manifest.json"])["content_hash"] for x in (a, c)))

    def test_an_estimated_track_is_marked_everywhere(self):
        raw = YAML.replace("# measured: rear wheel", "# estimate: rear wheel").encode()
        gen = G.render(raw)
        self.assertIn(b"ESTIMATE, not measured on the chair */\n#define CHAIR_TRACK_M 0.565\n"
                      b"#define CHAIR_TRACK_IS_ESTIMATE 1\n", gen[G.HEADER])
        self.assertIn("track_m", json.loads(gen[G.PLANT])["estimates"])
        self.assertIn("chassis.rear_wheels.track_m", json.loads(gen[G.SITL])["estimates"])
        self.assertEqual(json.loads(G.build(raw, LIMITS.encode(), "a")["manifest.json"])["status"]["track"], "estimate")

    def test_a_measured_track_has_no_mark(self):
        self.assertIn("status: measured */\n#define CHAIR_TRACK_M 0.565\n#define CHAIR_TRACK_IS_ESTIMATE 0\n",
                      self.gen[G.HEADER])
        self.assertEqual(json.loads(self.gen[G.PLANT])["estimates"], [])

    def test_an_unknown_lens_offset_counts_as_zero_and_is_marked(self):
        for f, key in ((G.RIG, "xyz"), (G.SITL, "cameras.x")):
            doc = json.loads(self.gen[f])
            self.assertIn(key, doc["estimates"])
            self.assertIn("NOT the lens centres", doc["position"])
        fl = json.loads(self.gen[G.RIG])["cameras"][0]["pose"]
        self.assertEqual((fl["x"], fl["y"], fl["z"]), (0.425, 0.29, 0.659))

    def test_a_known_lens_offset_moves_the_camera(self):
        text = YAML.replace("lens_offset_xyz: null", "lens_offset_xyz: [0.03, 0.0, -0.01]")
        with self.assertRaisesRegex(G.GeometryError, "contradicts cameras.status.lens_offset"):
            G.render(text.encode())
        rig = json.loads(G.render(text.replace("lens_offset: unknown", "lens_offset: measured").encode())[G.RIG])
        fl = rig["cameras"][0]["pose"]
        self.assertEqual((fl["x"], fl["y"], fl["z"]), (0.455, 0.29, 0.649))
        self.assertEqual((rig["position"], rig["estimates"]), ("the lens centres", []))

    def test_casters_touch_the_ground_at_the_wheel_centre_not_the_swivel(self):
        casters = json.loads(self.gen[G.SITL])["chassis"]["front_casters"]
        self.assertEqual((casters["wheelbase_m"], casters["centres"][0][0]), (0.57, 0.57))
        with self.assertRaisesRegex(G.GeometryError, "wheelbase_m / caster_swivel_x"):
            G.render(YAML.replace("wheelbase_m: 0.570", "wheelbase_m: 0.630").encode())

    def test_the_front_end_derived_by_the_rig_reader_is_the_measured_one(self):
        rig, fp = json.loads(self.gen[G.SITL]), json.loads(self.gen[G.PLANT])["footprint"]
        self.assertAlmostEqual(rig["envelope_m"]["length"] - rig["base_link"]["axle_from_rear_m"], fp["front_m"], 9)
        self.assertEqual((fp["front_m"], fp["rear_m"]), (0.848, 0.159))

    def test_a_value_without_a_status_is_refused(self):
        with self.assertRaisesRegex(G.GeometryError, "drive.track_m"):
            G.render(YAML.replace("# measured: rear wheel centre to centre", "").encode())

    def test_a_source_that_contradicts_itself_is_refused(self):
        with self.assertRaisesRegex(G.GeometryError, "rear_wheel_left y"):
            G.render(YAML.replace("track_m: 0.565 ", "track_m: 0.540 ").encode())
        with self.assertRaisesRegex(G.GeometryError, "height_above_ground_m / drive"):
            G.render(YAML.replace("rear_wheel_radius_m: 0.15875", "rear_wheel_radius_m: 0.1775").encode())
        for old, new, why in (("front_extremity_x_m: 0.848", "front_extremity_x_m: 0.900", "front_extremity"),
                              ("height_above_ground_m: 0.859", "height_above_ground_m: 0.950", "cameras.rl z")):
            with self.assertRaisesRegex(G.GeometryError, why):
                G.render(YAML.replace(old, new).encode())
        narrow = YAML.replace("width_m: 0.640", "width_m: 0.620").replace("half_width_m: 0.320", "half_width_m: 0.310")
        with self.assertRaisesRegex(G.GeometryError, "over width_m"):
            G.render(narrow.encode())
        short = YAML.replace("from_rear_extremity_m: 0.159", "from_rear_extremity_m: 0.150").replace("-0.159", "-0.150")
        with self.assertRaisesRegex(G.GeometryError, "rear end is ahead"):
            G.render(short.encode())

    def refused(self, old, new, why):
        self.assertIn(old, YAML)
        with self.assertRaisesRegex(G.GeometryError, why):
            G.render(YAML.replace(old, new, 1).encode())

    def test_a_number_that_is_not_finite_is_refused(self):
        # every comparison with NaN is false: it would pass each consistency check
        for v in (".nan", ".inf", "-.inf"):
            self.refused("track_m: 0.565 ", "track_m: %s " % v, "drive.track_m")
        self.refused("yaw_deg: 25.0", "yaw_deg: .nan", "cameras.fl.yaw_deg")
        self.refused("[0.425, 0.290, 0.500]", "[0.425, .nan, 0.500]", "cameras.fl.mount_xyz")
        self.refused("uncertainty_m: {x: 0.02", "uncertainty_m: {x: .inf", "uncertainty_m.x")

    def test_a_value_that_is_no_number_is_refused(self):
        self.refused("track_m: 0.565 ", 'track_m: "0.565" ', "drive.track_m")
        self.refused("roll_deg: 0.0", "roll_deg: false", "cameras.roll_deg")

    def test_a_length_that_is_not_positive_is_refused(self):
        self.refused("caster_trail_m: 0.060", "caster_trail_m: -0.060", "drive.caster_trail_m")
        self.refused("height_m: 0.960", "height_m: 0", "chair.height_m")

    def test_coordinates_need_exactly_three_numbers(self):
        self.refused("caster_left: [0.570, 0.280, -0.057]", "caster_left: [0.570, 0.280]", "points.caster_left")
        self.refused("caster_left: [0.570, 0.280, -0.057]", "caster_left: [0.570, 0.280, -0.057, 1]", "points.caster_left")
        self.refused("[0.425, 0.290, 0.500]", "[0.425, 0.290, 0.500, 0.0]", "cameras.fl.mount_xyz")
        text = YAML.replace("lens_offset: unknown", "lens_offset: measured").replace("null", "[0.03, 0.0, 0.0]")
        with self.assertRaisesRegex(G.GeometryError, "cameras.fl.lens_offset_xyz"):
            G.render(text.replace("[0.03, 0.0, 0.0]", "[0.03, 0.0]", 1).encode())

    def test_a_key_given_twice_is_refused(self):
        self.refused("drive:\n", "drive:\n  track_m: 0.540   # estimate\n", "track_m.*twice")

    def status(self, *edits):
        text = YAML
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new)
        files = G.build(text.encode(), LIMITS.encode(), "a" * 40)
        return json.loads(files["manifest.json"]), json.loads(files[G.SITL])["estimates"]

    def test_a_derived_value_is_no_surer_than_what_it_rests_on(self):
        m, est = self.status(("caster_swivel_x_m: 0.630         # measured", "caster_swivel_x_m: 0.630   # estimate"))
        self.assertEqual(m["status"]["wheelbase"], "estimate")
        self.assertIn("chassis.front_casters.wheelbase_m", est)
        self.assertIn("chassis.front_casters.centres", est)
        m, est = self.status(("caster_radius_m: 0.1016          # maker", "caster_radius_m: 0.1016   # estimate"))
        self.assertEqual((m["status"]["caster_z"], m["status"]["wheelbase"]), ("estimate", "measured"))
        self.assertIn("chassis.front_casters.centres", est)
        self.assertIn("chassis.front_casters.radius_m", est)
        m, est = self.status(("rear_wheel_radius_m: 0.15875     # maker", "rear_wheel_radius_m: 0.15875   # estimate"))
        self.assertEqual(m["status"]["caster_z"], "estimate")
        self.assertIn("chassis.rear_wheels.radius_m", est)

    def test_a_derived_value_keeps_its_own_doubt(self):
        m, _ = self.status(("wheelbase_m: 0.570               # measured", "wheelbase_m: 0.570   # estimate"))
        self.assertEqual(m["status"]["wheelbase"], "estimate")

    def test_the_manifest_tells_derived_from_measured(self):
        m, est = self.status()
        self.assertEqual(est, ["cameras.x", "cameras.y", "cameras.above_ground_m"])
        self.assertEqual(m["derived"]["wheelbase"], ["caster_swivel_x", "caster_trail"])
        self.assertEqual(m["derived"]["caster_z"], ["caster_radius", "wheel_radius"])
        self.assertEqual((m["status"]["length"], m["status"]["outline_length"]), ("maker", "measured"))
        self.assertEqual(m["status"]["caster_z"], "maker")   # two nominal radii: not measured

    def test_the_manifest_names_the_assumption_under_the_track(self):
        self.assertEqual(self.status()[0]["assumptions"], {})
        m, _ = self.status(("# measured: rear wheel centre to centre",
                            "# measured: rear wheel centre to centre (one assumption: section 5)"))
        self.assertEqual(list(m["assumptions"]), ["track"])
        self.assertIn("one assumption: section 5", m["assumptions"]["track"])
        self.assertIn("track", m["derived"]["rear_wheel_centres"])

    def test_plant_values_come_before_other_mentions_of_their_key(self):
        # the simulator and the firmware's host test take the first occurrence of a key
        text = self.gen[G.PLANT]
        for k in ("track_m", "wheel_radius_m"):
            self.assertEqual(text.index('"%s"' % k), text.index('"%s": 0.' % k))

    def test_reads_the_pinned_commit_not_the_working_tree(self):
        dev, out = os.path.join(self.dir, "dev"), os.path.join(self.dir, "out")
        write(dev, {G.SOURCE_PATH: YAML, G.LIMITS_PATH: LIMITS})
        git = ["git", "-C", dev, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        for c in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run(git + c, check=True)
        sha = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        write(dev, {G.SOURCE_PATH: YAML.replace("0.640", "0.700"), G.LIMITS_PATH: LIMITS.replace("0.95", "0.99")})
        locked, G.locked_commit = G.locked_commit, lambda: sha
        self.addCleanup(setattr, G, "locked_commit", locked)
        self.assertEqual(run("generate", "--device", dev, "--out", out)[0], 0)
        self.assertEqual(G.tree_files(out), G.build(YAML.encode(), LIMITS.encode(), sha))
        self.assertEqual(run("generate", "--device", dev, "--out", out, "--check")[0], 0)
        with open(os.path.join(out, G.HEADER), "a") as f:
            f.write("\n")
        rc, text = run("generate", "--device", dev, "--out", out, "--check")
        self.assertEqual((rc, "STALE " + G.HEADER in text), (1, True))
        G.locked_commit = lambda: "f" * 40
        self.assertEqual(run("generate", "--device", dev, "--out", out)[0], 2)


class Limits(Case):
    def limits(self, *edits, chair=YAML):
        text = LIMITS
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        return json.loads(G.render_limits(text.encode(), chair.encode())[G.LIMITS])

    def refused(self, why, *edits, **kw):
        with self.assertRaisesRegex(G.GeometryError, why):
            self.limits(*edits, **kw)

    def test_values_status_and_margins(self):
        d = self.limits()
        self.assertEqual(d["driving"], {"front_m": 0.95, "rear_m": 0.25, "side_m": 0.45})
        self.assertEqual((d["turn_on_the_spot"], d["opening"]), ({"clear_radius_m": 1.06}, {"min_width_m": 0.9}))
        self.assertEqual(d["status"], "decision: owner, 2026-12-29 (driving); clear_radius_m and min_width_m follow from it; not measured")
        self.assertEqual(d["margin_m"]["over_outline"], {"front": 0.102, "rear": 0.091, "side": 0.13, "turn": 0.154})
        self.assertEqual(d["margin_m"]["over_outline_and_uncertainty"],
                         {"front": 0.082, "rear": 0.071, "side": 0.12, "turn": 0.131})
        self.assertEqual(d["not_included"], ["bags", "the stopping distance"])
        self.assertIn("sweep", d["use"])

    def test_the_other_files_do_not_depend_on_them(self):
        a = G.build(YAML.encode(), LIMITS.encode(), "a")
        b = G.build(YAML.encode(), LIMITS.replace("rear_m: 0.25", "rear_m: 0.26").encode(), "a")
        self.assertEqual({p for p in a if a[p] != b[p]}, {G.LIMITS, "manifest.json"})
        for p, data in self.gen.items():
            self.assertEqual(a[p].decode(), data)

    def test_a_limit_inside_the_outline_or_its_uncertainty_is_refused(self):
        # 0.86 is outside the outline (0.848) and inside its uncertainty (0.868); on the edge is not outside
        for new in ("0.84", "0.86", "0.868"):
            self.refused("driving.front_m", ("front_m: 0.95", "front_m: " + new))
        self.refused("driving.rear_m", ("rear_m: 0.25", "rear_m: 0.17"))
        self.refused("driving.side_m", ("side_m: 0.45", "side_m: 0.325"))
        self.refused("turn_on_the_spot.clear_radius_m", ("clear_radius_m: 1.06", "clear_radius_m: 0.92"))

    def test_a_chair_that_outgrows_a_limit_is_refused(self):
        wide = YAML.replace("width_m: 0.640", "width_m: 0.900").replace("half_width_m: 0.320", "half_width_m: 0.450")
        self.refused("driving.side_m", chair=wide)
        vague = YAML.replace("{x: 0.02,", "{x: 0.10,")
        self.refused("driving.rear_m", chair=vague)

    def test_the_circle_is_the_boxs_corner_rounded_up(self):
        # the corner is at 1.0512: a smaller circle would cut it off, 1.05 too
        for new in ("1.03", "1.05", "1.07"):
            self.refused("clear_radius_m.*corner", ("clear_radius_m: 1.06", "clear_radius_m: " + new))
        self.refused("clear_radius_m.*corner", ("side_m: 0.45", "side_m: 0.48"), ("0.90", "0.96"))

    def test_an_opening_is_as_wide_as_the_box(self):
        for new in ("0.80", "0.89", "0.92"):
            self.refused("min_width_m", ("min_width_m: 0.90", "min_width_m: " + new))

    def test_no_caster_leaves_the_box_or_the_circle(self):
        # across, a wheel reaches 0.280 + 0.060 + 0.1016 = 0.4416 to the side
        self.refused("driving.side_m.*caster", ("side_m: 0.45", "side_m: 0.44"), ("1.06", "1.05"), ("0.90", "0.88"))
        self.refused("driving.side_m.*caster", ("side_m: 0.45", "side_m: 0.40"), ("1.06", "1.04"), ("0.90", "0.80"))
        m = self.limits()["margin_m"]
        self.assertEqual(m["over_casters"], {"front": 0.158, "rear": 0.718, "side": 0.008, "turn": 0.209})
        # the nominal reach fits; the stated uncertainty is larger than what is left, and the file says so
        self.assertEqual(m["over_casters_and_uncertainty"], {"front": 0.138, "rear": 0.698, "side": -0.002, "turn": 0.187})

    def test_the_casters_reach_is_right_at_every_swivel_angle(self):
        g = G.load(YAML.encode())[0]
        reach = G.caster_reach(g)
        d, most = g["drive"], [-9.0] * 4
        for i in range(3600):
            t = math.radians(i / 10)
            for a in (d["caster_trail_m"] + d["caster_radius_m"], d["caster_trail_m"] - d["caster_radius_m"]):
                x, y = d["caster_swivel_x_m"] - a * math.cos(t), d["caster_spacing_m"] / 2 - a * math.sin(t)
                most = [max(p) for p in zip(most, (x, -x, abs(y), math.hypot(x, y)))]
        for k, v in zip(("front", "rear", "side", "turn"), most):
            self.assertAlmostEqual(reach[k], v, 5)

    def test_only_a_marked_decision_counts(self):
        self.refused("driving.front_m", ("0.95             # decision", "0.95             # estimate"))
        self.refused("driving.front_m", ("0.95             # decision", "0.95"))
        self.refused("clear_radius_m", ("1.06      # derived", "1.06      # decision"))
        self.refused("driving.side_m", ("0.45              # decision", "0.45              # derived"))
        self.refused("decided", ('{by: owner, date: "2026-12-29"}', "{by: owner}"))

    def test_the_file_is_read_strictly(self):
        self.refused("driving.front_m", ("0.95", ".nan"))
        self.refused("driving.rear_m", ("0.25", "-0.25"))
        self.refused("driving.rear_m.*twice", ("driving:\n", "driving:\n  rear_m: 0.3 # decision\n"))
        self.refused("rear_m", ("  rear_m: 0.25              # decision\n", ""))
        self.refused("top_m", ("driving:\n", "driving:\n  top_m: 1.5   # decision\n"))   # it would be dropped unseen
        self.refused("doorway", ("not_included:", "doorway: {}\nnot_included:"))
        self.refused("not_included", ("  - bags\n  - the stopping distance\n", ""))

    def test_the_manifest_names_their_source(self):
        m = json.loads(G.build(YAML.encode(), LIMITS.encode(), "a")["manifest.json"])
        self.assertEqual(m["limits_source"], {"path": G.LIMITS_PATH, "sha256": G.sha256(LIMITS.encode())})
        self.assertIn(G.LIMITS, m["outputs"])
        self.assertNotIn("front", m["status"])


class Verify(Case):
    def setUp(self):
        super().setUp()
        write(self.dir, G.build(YAML.encode(), LIMITS.encode(), "a" * 40))

    def test_good_other_pin_edited_and_missing(self):
        self.assertEqual(G.verify(self.dir, "a" * 40), [])
        self.assertIn("the lock pins", G.verify(self.dir, "b" * 40)[0])
        write(self.dir, {G.PLANT: "{}"})
        self.assertEqual(G.verify(self.dir, "a" * 40), [G.PLANT + " is not the generated file"])
        os.remove(os.path.join(self.dir, G.PLANT))
        self.assertEqual(G.verify(self.dir, "a" * 40), [G.PLANT + " is missing"])


class Check(Case):
    def test_fork_with_the_right_numbers(self):
        n, bad, known = self.fork()
        self.assertEqual((bad, len(known)), ([], 1))
        self.assertGreaterEqual(n, 12)

    def test_wrong_track_is_named(self):
        bad = self.fork(track="0.56")[1]
        self.assertEqual(bad, ["libraries/SITL/SIM_ChairPlant.h track_m: consumer 0.56, generated 0.565"])

    def test_wrong_track_in_the_plant_file_is_named(self):
        def wrong(files):
            files["config/chair_plant.json"]["geometry"]["track_m"] = 0.56
        self.assertEqual(self.workspace(wrong)[1],
                         ["config/chair_plant.json track_m: consumer 0.56, generated 0.565"])

    def test_a_value_that_is_gone_is_drift(self):
        self.assertIn("track_m: consumer NOT FOUND", self.fork(track="other.track")[1][0])

    def test_a_missing_file_is_drift(self):
        os.makedirs(os.path.join(self.dir, "empty"))
        n, bad, _ = G.check("ardupilot", G.Tree(os.path.join(self.dir, "empty")), self.gen)
        self.assertEqual((n, len(bad)), (0, 2))

    def test_patched_fork_needs_the_generated_header_unedited(self):
        names = {"track": "CHAIR_TRACK_M", "radius": "CHAIR_WHEEL_RADIUS_M"}
        self.assertIn("cannot read", self.fork(**names)[1][0])
        self.assertEqual(self.fork(**names, **{G.COPY: self.gen[G.HEADER]})[1], [])
        for old, new in (("0.565", "0.54"), ("status: measured", "status: decision")):
            self.assertIn("is not the generated", self.fork(**names, **{G.COPY: self.gen[G.HEADER].replace(old, new)})[1][0])

    def test_the_exercise_mount_is_one_unit(self):
        n, bad, known = self.fork()
        self.assertEqual((bad, len(known)), ([], 1))
        self.assertIn("CARLA bicycle", known[0])
        bad = self.fork(cam_x="0.7")[1]
        self.assertEqual(len(bad), 1)
        self.assertIn("fl.x: consumer 0.7, exercise mount 0.6", bad[0])
        # the chair's own value is no excuse: the other three cameras, and the other repository, stay where they are
        self.assertIn("fl.x: consumer 0.425, exercise mount 0.6", self.fork(cam_x="0.425")[1][0])

    def test_a_carla_camera_at_the_chairs_mount_is_drift(self):
        def mix(files):
            files[G._CARLA]["cameras"][0]["pose"]["x"] = 0.425
        self.assertEqual(len(self.workspace(mix)[1]), 1)

        def move_all(files):   # only this half of the pair
            files[G._CARLA]["cameras"] = json.loads(self.gen[G.RIG])["cameras"]
        self.assertTrue(self.workspace(move_all)[1])

    def test_the_firmwares_cameras_are_read_by_position(self):
        rows = SIM_STATE % "0.6"
        a, b = [x for x in rows.splitlines(True) if ".id" in x]
        self.assertTrue(self.fork(**{G._HIL: rows.replace(a + b, b + a)})[1])

    def test_workspace(self):
        n, bad, known = self.workspace()
        self.assertEqual((bad, len(known)), ([], 1))
        self.assertGreaterEqual(n, 97)

    def test_workspace_wrong_camera_is_named(self):
        def move(files):
            files["packages/camingest/config/rig.json"]["cameras"][0]["pose"]["x"] = 0.36
        self.assertEqual(self.workspace(move)[1],
                         ["packages/camingest/config/rig.json cameras[fl].pose.x: consumer 0.36, generated 0.425"])

    def test_workspace_camera_order_is_checked(self):
        # the readers take the list by position: camera 0's stream gets the first pose, whatever its name
        for path in ("packages/camingest/config/rig.json", "config/rig_sitl.json", G._CARLA):
            def swap(files):
                files[path]["cameras"].reverse()
            bad = self.workspace(swap)[1]
            self.assertEqual(len(bad), 1, path)
            self.assertIn("%s cameras order: consumer ['rr', 'rl', 'fr', 'fl']" % path, bad[0])

    def test_workspace_camera_list_must_be_complete_and_unique(self):
        def extra(files):
            files["packages/camingest/config/rig.json"]["cameras"].append({"name": "rear"})

        def twice(files):
            cams = files["packages/camingest/config/rig.json"]["cameras"]
            cams.append(cams[0])
        for edit in (extra, twice):
            self.assertTrue(self.workspace(edit)[1])

    def test_workspace_camera_number_must_match_its_place(self):
        def number(files):
            for c, k in zip(files["config/rig_sitl.json"]["cameras"], (0, 1, 3, 2)):
                c["cam"] = k
        self.assertEqual(self.workspace(number)[1],
                         ["config/rig_sitl.json cameras cam: consumer [0, 1, 3, 2], generated [0, 1, 2, 3]"])

    def test_workspace_json_is_strict(self):
        def nan(files):   # a value the check does not compare: the file is no JSON for its other readers
            files["config/chair_plant.json"]["drive"]["pwm_min"] = float("nan")
        self.assertIn("NaN", self.workspace(nan)[1][0])

        def flag(files):
            files["packages/camingest/config/rig.json"]["cameras"][0]["pose"]["roll_deg"] = False
        self.assertEqual(len(self.workspace(flag)[1]), 1)

    def test_a_json_key_given_twice_is_drift(self):
        # the simulator takes the first occurrence, Python the last
        self.workspace()
        path = os.path.join(self.dir, "config/chair_plant.json")
        with open(path) as f:
            text = f.read()
        write(self.dir, {"config/chair_plant.json": text.replace('"track_m"', '"track_m": 0.54, "track_m"', 1)})
        self.assertIn("track_m", G.check("chariot_ws", G.Tree(self.dir), self.gen)[1][0])


class Tracked(unittest.TestCase):
    """config/geometry as committed"""

    def test_matches_its_manifest_and_the_lock(self):
        self.assertEqual(run("verify"), (0, "geometry: verify ok\n"))

    @unittest.skipUnless(os.environ.get("CHARIOT_DEVICE_DIR"), "CHARIOT_DEVICE_DIR not set")
    def test_regenerates_identically(self):
        rc, text = run("generate", "--check", "--device", os.environ["CHARIOT_DEVICE_DIR"])
        self.assertEqual(rc, 0, text)

    @unittest.skipUnless(os.environ.get("CHARIOT_ARDUPILOT_DIR"), "CHARIOT_ARDUPILOT_DIR not set")
    def test_the_fork_at_1072915_drifts_in_both_fields(self):
        rc, text = run("check", "ardupilot", "--tree", os.environ["CHARIOT_ARDUPILOT_DIR"], "--rev", FORK)
        self.assertEqual([x for x in text.splitlines() if x.startswith("FAIL")], [
            "FAIL libraries/SITL/SIM_ChairPlant.h track_m: consumer 0.56, generated 0.565",
            "FAIL libraries/SITL/SIM_ChairPlant.h wheel_radius_m: consumer 0.1775, generated 0.15875"])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
