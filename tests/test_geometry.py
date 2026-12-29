"""Tests for scripts/geometry.py. Run: python3 -m unittest discover -s tests -v
CHARIOT_DEVICE_DIR (a chariot-device checkout) adds the regeneration of config/geometry; CHARIOT_ARDUPILOT_DIR (a git
repository holding the fork's commit) adds the check of the real SIM_ChairPlant.h. Without them those cases are skipped."""
import contextlib
import io
import json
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
            for k in c["pose"]:
                c["pose"][k] = G.KNOWN.get((G._CARLA, "cameras[%s].pose.%s" % (c["name"], k)), (c["pose"][k],))[0]
        files = {"config/chair_plant.json": {"geometry": json.loads(self.gen[G.PLANT]), "drive": {"pwm_min": 1000}},
                 "config/rig_sitl.json": json.loads(self.gen[G.SITL]),
                 "packages/camingest/config/rig.json": rig, G._CARLA: exercise}
        edit(files)
        write(self.dir, {**{p: json.dumps(d) for p, d in files.items()}, "packages/wc/core/wc_grid.hh": fp,
                         "packages/wc/system/wc/package.art": "ego_front : float = 0.848\nego_half_width : float = 0.32\n"})
        return G.check("chariot_ws", G.Tree(self.dir), self.gen)


class Generate(Case):
    def test_deterministic_and_independent_of_the_pin(self):
        a, b, c = (G.build(YAML.encode(), x) for x in ("a" * 40, "a" * 40, "b" * 40))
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
        self.assertEqual(json.loads(G.build(raw, "a")["manifest.json"])["status"]["track"], "estimate")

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

    def test_plant_values_come_before_other_mentions_of_their_key(self):
        # the simulator and the firmware's host test take the first occurrence of a key
        text = self.gen[G.PLANT]
        for k in ("track_m", "wheel_radius_m"):
            self.assertEqual(text.index('"%s"' % k), text.index('"%s": 0.' % k))

    def test_reads_the_pinned_commit_not_the_working_tree(self):
        dev, out = os.path.join(self.dir, "dev"), os.path.join(self.dir, "out")
        write(dev, {G.SOURCE_PATH: YAML})
        git = ["git", "-C", dev, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        for c in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run(git + c, check=True)
        sha = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        write(dev, {G.SOURCE_PATH: YAML.replace("0.640", "0.700")})
        locked, G.locked_commit = G.locked_commit, lambda: sha
        self.addCleanup(setattr, G, "locked_commit", locked)
        self.assertEqual(run("generate", "--device", dev, "--out", out)[0], 0)
        self.assertEqual(G.tree_files(out), G.build(YAML.encode(), sha))
        self.assertEqual(run("generate", "--device", dev, "--out", out, "--check")[0], 0)
        with open(os.path.join(out, G.HEADER), "a") as f:
            f.write("\n")
        rc, text = run("generate", "--device", dev, "--out", out, "--check")
        self.assertEqual((rc, "STALE " + G.HEADER in text), (1, True))
        G.locked_commit = lambda: "f" * 40
        self.assertEqual(run("generate", "--device", dev, "--out", out)[0], 2)


class Verify(Case):
    def setUp(self):
        super().setUp()
        write(self.dir, G.build(YAML.encode(), "a" * 40))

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
        self.assertEqual((n, bad, len(known)), (12, [], 8))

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

    def test_a_known_difference_is_pinned_to_its_value(self):
        n, bad, known = self.fork(cam_x="0.7")
        self.assertEqual((len(known), len(bad)), (7, 1))
        self.assertIn("fl.x: consumer 0.7", bad[0])

    def test_workspace(self):
        n, bad, known = self.workspace()
        self.assertEqual((n, bad, len(known)), (97, [], 16))

    def test_workspace_camera_is_matched_by_name(self):
        def swap(files):
            files["packages/camingest/config/rig.json"]["cameras"].reverse()
        self.assertEqual(self.workspace(swap)[1], [])

        def move(files):
            files["packages/camingest/config/rig.json"]["cameras"][0]["pose"]["x"] = 0.36
        self.assertEqual(self.workspace(move)[1],
                         ["packages/camingest/config/rig.json cameras[fl].pose.x: consumer 0.36, generated 0.425"])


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
