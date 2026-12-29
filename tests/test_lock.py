"""Tests for scripts/lock.py (ADR-006). Run: python3 -m unittest discover -s tests -v
The Bazel cases run only when bazel is on PATH and CHARIOT_BAZEL_TESTS=1 (they fetch from BCR)."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import lock  # noqa: E402

SHA = "a" * 40
DIG = "sha256:" + "b" * 64
DEPS = {
    "version": 1,
    "implicit": {"ids": ["chariot-contracts"], "roles": ["platform"]},
    "allow": [
        {"from": "chariot-motion", "to": "chariot-spatial", "target": "spr", "kind": "pure-library"},
        {"from": "chariot-workbench", "to": "chariot-motion", "target": "control", "kind": "pure-library"},
    ],
    "forbid_reach": {"from_roles": ["component", "firmware", "device"],
                     "to_roles": ["workbench", "verification", "learning"]},
}


def src(i, role="component", modules=None, sha=SHA, remote=None):
    s = {"id": i, "remote": remote or "https://github.com/chariot-ai-dev/%s.git" % i,
         "sha": sha, "role": role, "license_review": "pending"}
    if modules is not None:
        s["modules"] = modules
    return s


def base_lock(sources=(), artifacts=()):
    return {"schema_version": 1, "status": "migration", "sources": list(sources), "artifacts": list(artifacts)}


class Root:
    """A throwaway master root with its own manifests."""

    def __init__(self, lockdoc, deps=None, profiles=None):
        self.dir = tempfile.mkdtemp(prefix="chariot-lock-")
        m = os.path.join(self.dir, "manifests")
        os.makedirs(os.path.join(m, "schema"))
        os.makedirs(os.path.join(m, "profiles"))
        shutil.copy(os.path.join(ROOT, "manifests", "schema", "sources.lock.schema.json"),
                    os.path.join(m, "schema"))
        json.dump(lockdoc, open(os.path.join(m, "sources.lock.json"), "w"))
        yaml.safe_dump(deps or DEPS, open(os.path.join(m, "dependencies.yaml"), "w"))
        for name, p in (profiles or {}).items():   # class: scope unless the test says otherwise; None leaves it out
            p = {k: v for k, v in dict({"class": "scope"}, **p).items() if v is not None}
            yaml.safe_dump(dict(p, profile=name), open(os.path.join(m, "profiles", name + ".yaml"), "w"))
        open(os.path.join(self.dir, ".bazelversion"), "w").write("9.1.1\n")

    def mf(self):
        return lock.Manifests(self.dir)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Case(unittest.TestCase):
    def mf(self, lockdoc, deps=None, profiles=None):
        r = Root(lockdoc, deps, profiles)
        self.addCleanup(r.close)
        return r.mf()

    def errs(self, lockdoc, **kw):
        return lock.validate(self.mf(lockdoc, **kw))

    def assertFails(self, errs, needle):
        self.assertTrue(any(needle in e for e in errs), "expected %r in %r" % (needle, errs))


class ValidateTest(Case):
    def test_committed_manifests_pass(self):
        self.assertEqual(lock.validate(lock.Manifests(ROOT)), [])

    def test_empty_migration_lock_is_structurally_valid(self):
        self.assertEqual(self.errs(base_lock()), [])

    def test_abbreviated_or_uppercase_sha_fails(self):
        self.assertFails(self.errs(base_lock([src("x", sha="a" * 7)])), "schema: sources/0/sha")
        self.assertFails(self.errs(base_lock([src("x", sha="A" * 40)])), "schema: sources/0/sha")

    def test_branch_name_instead_of_sha_fails(self):
        self.assertFails(self.errs(base_lock([src("x", sha="main")])), "schema: sources/0/sha")

    def test_unknown_schema_version_fails(self):
        d = base_lock()
        d["schema_version"] = 2
        self.assertFails(self.errs(d), "schema: schema_version")

    def test_duplicate_id_across_sources_and_artifacts_fails(self):
        a = {"id": "x", "role": "tooling", "uri": "https://example.org/x.tgz", "version": "1",
             "digest": DIG, "fetch": "script", "license_review": "pending"}
        self.assertFails(self.errs(base_lock([src("x")], [a])), "declared twice")

    def test_credentials_in_remote_fail(self):
        e = self.errs(base_lock([src("x", remote="https://user:tok@github.com/o/x.git")]))
        self.assertFails(e, "schema: sources/0/remote")

    def test_bad_digest_and_mutable_version_fail(self):
        a = {"id": "ort", "role": "component", "uri": "https://example.org/ort.tgz", "version": "latest",
             "digest": "sha256:xyz", "fetch": "bazel", "license_review": "pending", "bazel": {"repo": "ort"}}
        e = self.errs(base_lock([], [a]))
        self.assertFails(e, "schema: artifacts/0/digest")
        self.assertFails(e, "schema: artifacts/0/version")

    def test_master_in_its_own_lock_fails(self):
        self.assertFails(self.errs(base_lock([src("chariot", role="tooling")])), "never in its lock")

    def test_module_root_escaping_checkout_fails(self):
        self.assertFails(self.errs(base_lock([src("x", modules={"m": "../y"})])), "schema: sources/0/modules/m")

    def test_profile_with_missing_input_is_blocked(self):
        e = self.errs(base_lock([src("a")]), profiles={"v1": {"sources": ["a", "b"], "artifacts": ["carla"]}})
        self.assertFails(e, "source 'b' not in lock (closure BLOCKED)")
        self.assertFails(e, "artifact 'carla' not in lock (closure BLOCKED)")

    def test_conflicting_module_providers_fail_in_both_orders(self):
        a, b = src("a", modules={"spr": "."}), src("b", modules={"spr": "lib"})
        for order in ([a, b], [b, a]):
            e = self.errs(base_lock(order), profiles={"p": {"sources": [x["id"] for x in order]}})
            self.assertFails(e, "module 'spr' has 2 providers: a:., b:lib")

    def test_disjoint_profiles_resolve_independently(self):
        a, b = src("a", modules={"spr": "."}), src("b", modules={"spr": "lib"})
        self.assertEqual(self.errs(base_lock([a, b]), profiles={"pa": {"sources": ["a"]},
                                                               "pb": {"sources": ["b"]}}), [])

    def test_allowlist_cycle_fails(self):
        d = copy.deepcopy(DEPS)
        d["allow"].append({"from": "chariot-spatial", "to": "chariot-workbench", "target": "x", "kind": "pure-library"})
        self.assertFails(self.errs(base_lock(), deps=d), "allowlist has a cycle")


LOCKFILE = '{"lockFileVersion": 26, "registryFileHashes": {}, "selectedYankedVersions": {}, "moduleExtensions": {}}\n'


class SnapshotTest(Case):
    def setUp(self):
        self.r = Root(base_lock([src("a")]), profiles={"v1-control": {"sources": ["a"]}})
        self.addCleanup(self.r.close)
        open(os.path.join(self.r.dir, "MODULE.bazel.lock"), "w").write(LOCKFILE)

    def bind(self):
        mf = self.r.mf()
        snap = {"scope": "v1-control", "path": "MODULE.bazel.lock",
                "sha256": lock._sha256_file(os.path.join(self.r.dir, "MODULE.bazel.lock")),
                "selection_digest": lock.selection_digest(mf, "v1-control")}
        d = dict(mf.lock, resolution_snapshots=[snap])
        json.dump(d, open(os.path.join(self.r.dir, "manifests", "sources.lock.json"), "w"))

    def test_reviewed_snapshot_passes(self):
        self.bind()
        self.assertEqual(lock.validate(self.r.mf()), [])

    def test_changed_snapshot_bytes_fail(self):
        self.bind()
        open(os.path.join(self.r.dir, "MODULE.bazel.lock"), "a").write(" ")
        self.assertFails(lock.validate(self.r.mf()), "bytes changed since review")

    def test_alternate_selection_for_same_scope_fails(self):
        self.bind()
        mf = self.r.mf()
        d = mf.lock
        d["sources"][0]["sha"] = "c" * 40
        json.dump(d, open(os.path.join(self.r.dir, "manifests", "sources.lock.json"), "w"))
        self.assertFails(lock.validate(self.r.mf()), "selection digest mismatch")

    def test_free_form_file_as_snapshot_fails(self):
        open(os.path.join(self.r.dir, "README.md"), "w").write("not a lockfile\n")
        mf = self.r.mf()
        snap = {"scope": "v1-control", "path": "README.md",
                "sha256": lock._sha256_file(os.path.join(self.r.dir, "README.md")),
                "selection_digest": lock.selection_digest(mf, "v1-control")}
        json.dump(dict(mf.lock, resolution_snapshots=[snap]),
                  open(os.path.join(self.r.dir, "manifests", "sources.lock.json"), "w"))
        self.assertFails(lock.validate(self.r.mf()), "is not a Bazel module lockfile")

    def test_snapshot_that_is_not_the_enforced_lockfile_fails(self):
        alt = os.path.join(self.r.dir, "other.lock")
        open(alt, "w").write(LOCKFILE.replace("26", "27"))
        mf = self.r.mf()
        snap = {"scope": "v1-control", "path": "other.lock", "sha256": lock._sha256_file(alt),
                "selection_digest": lock.selection_digest(mf, "v1-control")}
        json.dump(dict(mf.lock, resolution_snapshots=[snap]),
                  open(os.path.join(self.r.dir, "manifests", "sources.lock.json"), "w"))
        self.assertFails(lock.validate(self.r.mf()), "is not the enforced MODULE.bazel.lock")

    def test_submodules_in_chariot_repository_entry_fail(self):
        s = src("chariot-motion")
        s["init_submodules"] = True
        self.assertFails(self.errs(base_lock([s])), "must not use submodules")


class BaselineAndIdsTest(Case):
    def test_baseline_blocks_unsupported_coverage(self):
        t = src("theia", role="platform", remote="https://github.com/perotheia/theia.git")
        t["init_submodules"] = True
        a = {"id": "sdk", "role": "component", "uri": "https://example.org/sdk.tgz", "version": "1.0",
             "digest": DIG, "fetch": "script", "license_review": "pending"}
        d = base_lock([t], [a, dict(a, id="carla", role="workbench")])
        d["status"] = "baseline"
        e = self.errs(d, profiles={"v1": {"class": "product", "sources": ["theia"], "artifacts": ["sdk"]},
                                   "bench": {"sources": [], "artifacts": ["carla"]}})
        self.assertFails(e, "BLOCKED baseline: profile v1 has no reviewed resolution snapshot")
        self.assertFails(e, "BLOCKED baseline: source theia fetches submodules without a reviewed gitlinks inventory")
        self.assertFails(e, "BLOCKED baseline: artifact sdk (fetch script): no verifier implemented yet")
        self.assertFalse([x for x in e if "carla" in x], e)   # only a scope profile selects it
        e = self.errs(d, profiles={"v1": {"sources": ["theia"], "artifacts": ["sdk"]}})
        self.assertFalse([x for x in e if "no verifier" in x], e)

    def test_migration_status_keeps_structural_validation(self):
        t = src("theia", role="platform", remote="https://github.com/perotheia/theia.git")
        t["init_submodules"] = True
        self.assertEqual(self.errs(base_lock([t])), [])

    def test_gitlinks_without_submodules_fail(self):
        t = src("theia", role="platform")
        t["gitlinks"] = {"artheia": "d" * 40}
        self.assertFails(self.errs(base_lock([t])), "gitlinks given but init_submodules is false")

    def test_same_repository_under_two_ids_fails(self):
        e = self.errs(base_lock([src("a", remote="https://github.com/Perotheia/theia.git"),
                                 src("b", remote="https://github.com/perotheia/theia/")]))
        self.assertFails(e, "name the same repository")


class ProfileIsolationTest(Case):
    def lockdoc(self, order):
        a = src("a", modules={"spr": "."}, remote="https://github.com/o/a.git")
        b = src("b", modules={"spr": "lib"}, remote="https://github.com/o/b.git")
        return base_lock([a, b] if order else [b, a])

    def test_disjoint_profiles_generate_independently_in_both_orders(self):
        for order in (True, False):
            mf = self.mf(self.lockdoc(order), profiles={"pa": {"sources": ["a"]}, "pb": {"sources": ["b"]}})
            ga, gb = lock.generate(mf, "pa"), lock.generate(mf, "pb")
            self.assertIn("github.com/o/a.git", ga)
            self.assertNotIn("github.com/o/b.git", ga)
            self.assertIn('strip_prefix = "lib"', gb)
            self.assertNotIn("github.com/o/a.git", gb)
            with self.assertRaises(lock.LockError) as cm:
                lock.generate(mf)
            self.assertIn("select one with --profile", str(cm.exception))

    def test_edge_owner_follows_the_selection(self):
        mf = self.mf(self.lockdoc(True), profiles={"pa": {"sources": ["a"]}, "pb": {"sources": ["b"]}})
        self.assertEqual(lock.label_owner("@@spr+//x:y", mf, sel=lock.Selection(mf, "pb"))[0], "b")
        self.assertEqual(lock.label_owner("@@spr+//x:y", mf, sel=lock.Selection(mf, "pa"))[0], "a")

    def test_unselected_endpoints_are_rejected(self):
        mf = self.mf(base_lock([src("chariot-contracts", modules={"chariot_contracts": "."}),
                                src("theia", role="platform", modules={"pero_theia": "."},
                                    remote="https://github.com/perotheia/theia.git")]),
                     profiles={"only-theia": {"sources": ["theia"]}, "only-contracts": {"sources": ["chariot-contracts"]}})
        edge = [("@@chariot_contracts+//proto:p", "@@pero_theia+//platform/runtime:r")]
        self.assertFails(lock.check_edges(mf, edge, "only-theia"), "module chariot_contracts is not selected by profile only-theia")
        self.assertFails(lock.check_edges(mf, edge, "only-contracts"), "module pero_theia is not selected by profile only-contracts")


def libs(edges):
    """Every edge target as a cc_library: the kinds of a graph with no forbidden target."""
    return {b: "cc_library" for _, b in edges}


class EdgesTest(Case):
    def setUp(self):
        self.m = self.mf(base_lock([
            src("chariot-contracts", modules={"chariot_contracts": "."}),
            src("chariot-spatial", modules={"chariot_spatial": "."}),
            src("chariot-motion", modules={"chariot_motion": "."}),
            src("chariot-workbench", role="workbench", modules={"chariot_workbench": "."}),
            src("theia", role="platform", modules={"pero_theia": "theia"}),
        ]))

    def test_two_hop_path_with_listed_direct_edges_passes(self):
        edges = [("@@chariot_workbench+//sim:x", "@@chariot_motion+//control:pp"),
                 ("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:grid"),
                 ("@@chariot_motion+//control:pp", "@@chariot_contracts+//system:msgs"),
                 ("@@chariot_motion+//control:pp", "@@pero_theia+//runtime:core"),
                 ("//system:rig", "@@chariot_workbench+//sim:x")]
        self.assertEqual(lock.check_edges(self.m, edges, kinds=libs(edges)), [])

    def test_forbidden_kind_beside_an_allowed_library_fails(self):
        lib = ("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:grid")
        for kind in ("cc_binary", "cc_test", "genrule", "alias", "source file", "generated file"):
            bad = ("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:node")
            e = lock.check_edges(self.m, [lib, bad], kinds={lib[1]: "cc_library", bad[1]: kind})
            self.assertEqual(len(e), 1, e)
            self.assertFails(e, "spr:node: target is %s, dependencies.yaml allows pure-library" % kind)

    def test_unknown_target_kind_fails(self):
        edge = [("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:grid")]
        self.assertFails(lock.check_edges(self.m, edge), "target is of unknown kind")

    def test_unknown_allowlist_kind_fails(self):
        d = copy.deepcopy(DEPS)
        d["allow"][0]["kind"] = "pure-libary"
        self.assertFails(self.errs(base_lock(), deps=d), "has an unknown kind")

    def test_label_kind_output_parsing(self):
        text = ("cc_library rule @chariot_spatial//spr:grid (df0c113)\n"
                "source file @chariot_spatial//spr:grid.hh (null)\n"
                "generated file @@pero_theia++x+nanopb//:pb.h (df0c113)\nalias rule //:a (df0c113)\n")
        self.assertEqual(lock.parse_kinds(text), {
            "@chariot_spatial//spr:grid": "cc_library", "@chariot_spatial//spr:grid.hh": "source file",
            "@@pero_theia++x+nanopb//:pb.h": "generated file", "//:a": "alias"})

    def test_saved_graph_is_checked_with_its_saved_kinds(self):
        r = Root(self.m.lock, profiles={"p": {"sources": ["chariot-motion", "chariot-spatial"]}})
        self.addCleanup(r.close)
        g, k = os.path.join(r.dir, "graph"), os.path.join(r.dir, "kinds")
        open(g, "w").write('digraph g {\n  "@chariot_motion//control:pp (1)" -> "@chariot_spatial//spr:x (1)"\n}\n')
        args = ["--root", r.dir, "edges", "--profile", "p", "--scope", "@chariot_motion//...", "--query", g]
        self.assertEqual(lock.main(args), 1)
        for kind, rc in (("cc_library", 0), ("cc_binary", 1)):
            open(k, "w").write("%s rule @chariot_spatial//spr:x (1)\n" % kind)
            self.assertEqual(lock.main(args + ["--kinds", k]), rc)

    def test_direct_unlisted_import_fails(self):
        e = lock.check_edges(self.m, [("@@chariot_workbench+//sim:x", "@@chariot_spatial+//spr:grid")])
        self.assertFails(e, "not in dependencies.yaml")

    def test_target_outside_listed_package_fails(self):
        e = lock.check_edges(self.m, [("@@chariot_motion+//wc:arb", "@@chariot_spatial+//terrain:t")])
        self.assertFails(e, "chariot-spatial//terrain")

    def test_production_reaching_workbench_through_library_fails(self):
        d = copy.deepcopy(DEPS)
        d["allow"].append({"from": "chariot-spatial", "to": "chariot-workbench", "target": "truth", "kind": "pure-library"})
        m = self.mf(self.m.lock, deps=d)
        e = lock.check_edges(m, [("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:grid"),
                                 ("@@chariot_spatial+//spr:grid", "@@chariot_workbench+//truth:t")])
        self.assertFails(e, "forbidden reach (component -> workbench): chariot-motion -> chariot-spatial -> chariot-workbench")

    def test_repository_cycle_fails(self):
        e = lock.check_edges(self.m, [("@@chariot_motion+//control:pp", "@@chariot_spatial+//spr:grid"),
                                      ("@@chariot_spatial+//spr:grid", "@@chariot_motion+//control:pp")])
        self.assertFails(e, "repository cycle")

    def test_graph_output_parsing(self):
        text = 'digraph mygraph {\n  node [shape=box];\n  "//a:b"\n  "//a:b" -> "@@x+//c:d"\n}\n'
        self.assertEqual(lock.parse_graph(text), [("//a:b", "@@x+//c:d")])

    def test_configured_graph_labels_lose_their_configuration(self):
        text = ('digraph mygraph {\n  "@chariot_contracts//t:w (7ec3423)" -> "@pero_theia//rt:r (df0c113)"\n'
                '  "@chariot_contracts//t:w (7ec3423)" -> "@chariot_contracts//t:w.cc (null)"\n}\n')
        self.assertEqual(lock.parse_graph(text), [("@chariot_contracts//t:w", "@chariot_contracts//t:w.cc"),
                                                  ("@chariot_contracts//t:w", "@pero_theia//rt:r")])
        self.assertEqual(lock.graph_nodes(text), {"@chariot_contracts//t:w", "@chariot_contracts//t:w.cc",
                                                  "@pero_theia//rt:r"})


def external(i="fork", sha=SHA, consumers=("chariot-firmware",), links=None, remote=None, modules=None):
    s = src(i, role="external", sha=sha, modules=modules, remote=remote or "https://github.com/perotheia/%s.git" % i)
    s["consumers"] = list(consumers)
    if links is not None:
        s.update(init_submodules=True, gitlinks=links)
    return s


class ExternalTest(Case):
    """A pinned third-party fork that only its named consumers may select or depend on."""
    FW = src("chariot-firmware", role="firmware", modules={"chariot_firmware": "."})
    HMI = src("chariot-hmi", modules={"chariot_hmi": "."})
    LINK = {"sha": "d" * 40, "remote": "https://github.com/org/lib.git"}

    def mf_ext(self, deps=None, **profiles):
        return self.mf(base_lock([external(modules={"fork": "."}), self.FW, self.HMI]), deps=deps, profiles=profiles)

    def test_external_with_its_consumer_passes(self):
        m = self.mf_ext(fw={"sources": ["fork", "chariot-firmware"]})
        self.assertEqual(lock.validate(m), [])
        self.assertIn('module_name = "fork"', lock.generate(m, "fw"))

    def test_profile_without_a_consumer_fails(self):
        for others in ([], ["chariot-hmi"]):
            m = self.mf_ext(p={"sources": ["fork"] + others})
            self.assertFails(lock.validate(m), "profile p: external source fork selected without a consumer")
            with self.assertRaises(lock.LockError):
                lock.generate(m, "p")

    def test_edge_only_from_a_consumer(self):
        m = self.mf_ext()
        into = "@@fork+//lib:l"
        self.assertEqual(lock.check_edges(m, [("@@chariot_firmware+//fw:f", into)]), [])
        for frm, who in (("@@chariot_hmi+//ui:u", "chariot-hmi"), ("//system:rig", "chariot")):
            self.assertFails(lock.check_edges(m, [(frm, into)], kinds={into: "cc_library"}),
                             "%s is not a consumer of external fork" % who)

    def test_dependencies_yaml_cannot_widen_the_consumers(self):
        d = copy.deepcopy(DEPS)
        d["allow"].append({"from": "chariot-hmi", "to": "fork", "target": "lib", "kind": "pure-library"})
        m = self.mf_ext(deps=d)
        self.assertFails(lock.validate(m), "only the lock names its consumers")
        self.assertFails(lock.check_edges(m, [("@@chariot_hmi+//ui:u", "@@fork+//lib:l")]), "not a consumer")
        d = copy.deepcopy(DEPS)
        d["implicit"]["roles"].append("external")
        self.assertFails(lock.validate(self.mf_ext(deps=d)), "role external cannot be implicit")

    def test_declared_bazel_dep_only_from_a_consumer(self):
        ws = tempfile.mkdtemp(prefix="chariot-ws-")
        self.addCleanup(shutil.rmtree, ws, True)
        mod = 'module(name = "%s", version = "0.0.0")\nbazel_dep(name = "fork", version = "0.0.0")\n'
        m = self.mf(base_lock([
            external(modules={"fork": "."}, sha=make_repo(os.path.join(ws, "fork"), {"MODULE.bazel": 'module(name = "fork")\n'})),
            dict(self.FW, sha=make_repo(os.path.join(ws, "chariot-firmware"), {"MODULE.bazel": mod % "chariot_firmware",
                                                                                         "build/inputs.lock": ""})),
            dict(self.HMI, sha=make_repo(os.path.join(ws, "chariot-hmi"), {"MODULE.bazel": mod % "chariot_hmi"}))]))
        self.assertEqual([e for e in lock.check_checkout(m, ws) if "bazel_dep" in e],
                         ["checkout chariot-hmi: bazel_dep 'fork': not a consumer of external fork"])

    def test_bazel_module_with_submodules_is_blocked(self):
        with self.assertRaises(lock.LockError):
            lock.generate(self.mf(base_lock([external(modules={"fork": "."}, links={"lib": self.LINK})])))

    def test_schema_ties_consumers_and_remotes_to_the_role(self):
        self.assertEqual(self.errs(base_lock([external(links={"lib": self.LINK})])), [])
        no_consumer = external()
        del no_consumer["consumers"]
        no_inventory = external()
        no_inventory["init_submodules"] = True
        platform = src("theia", role="platform", remote="https://github.com/perotheia/theia.git")
        bad = [no_consumer, no_inventory, external(consumers=()), external(links={"lib": "d" * 40}),
               external(links={"lib": dict(self.LINK, absent=" ")}),
               external(links={"lib": dict(self.LINK, remote="https://user:tok@github.com/org/lib.git")}),
               dict(platform, consumers=["chariot-firmware"]),
               dict(platform, init_submodules=True, gitlinks={"lib": self.LINK})]
        for s in bad:
            self.assertFails(self.errs(base_lock([s])), "schema: sources/0")

    def test_consumer_and_remote_must_fit_an_external_source(self):
        e = self.errs(base_lock([external(consumers=["chariot", "theia"]), src("theia", role="platform")]))
        self.assertFails(e, "consumer chariot has role integration")
        self.assertFails(e, "consumer theia has role platform")
        e = self.errs(base_lock([external(remote="https://github.com/chariot-ai-dev/fork.git")]))
        self.assertFails(e, "a chariot-ai-dev repository is not external")


class CoverageTest(Case):
    """A profile's dependency check must cover its roots and selected sources (codex, step 2)."""
    GOOD = ('digraph g {\n  "@chariot_contracts//t:w (1)" -> "@chariot_contracts//lib:l (1)"\n'
            '  "@chariot_contracts//lib:l (1)" -> "@pero_theia//rt:r (1)"\n}\n')

    def setUp(self):
        self.m = self.mf(base_lock([src("chariot-contracts", modules={"chariot_contracts": "."}),
                                    src("theia", role="platform", modules={"pero_theia": "."})]),
                         profiles={"cs": {"sources": ["chariot-contracts", "theia"],
                                          "edge_roots": ["@chariot_contracts//..."]}})

    def cov(self, text, roots=("@chariot_contracts//...",)):
        counts = {}
        return lock.check_coverage(self.m, text, list(roots), "cs", counts=counts), counts

    def test_profile_graph_passes_with_counts(self):
        e, c = self.cov(self.GOOD)
        self.assertEqual(e, [])
        self.assertEqual((c["nodes"], c["edges"], c["cross"]), (3, 2, {"chariot-contracts -> theia": 1}))

    def test_empty_graph_fails(self):
        e, _ = self.cov("digraph mygraph {\n  node [shape=box];\n}\n")
        self.assertFails(e, "0 nodes and 0 edges")

    def test_master_only_graph_fails(self):
        e, _ = self.cov('digraph g {\n  "//:a" -> "//:b"\n}\n')
        self.assertFails(e, "root @chariot_contracts//... is not in the graph")
        self.assertFails(e, "selected source theia owns no node reachable")

    def test_graph_not_reaching_a_selected_source_fails(self):
        e, _ = self.cov('digraph g {\n  "@chariot_contracts//t:w" -> "@chariot_contracts//lib:l"\n}\n')
        self.assertFails(e, "selected source theia owns no node reachable")

    def test_selected_source_present_but_unreachable_fails(self):
        # codex step 2: the contracts -> theia edge deleted, the theia node kept
        text = ('digraph g {\n  "@chariot_contracts//t:w (1)" -> "@chariot_contracts//lib:l (1)"\n'
                '  "@pero_theia//rt:r (1)"\n  "@pero_theia//rt:r (1)" -> "@pero_theia//rt:base (1)"\n}\n')
        e, c = self.cov(text)
        self.assertFails(e, "selected source theia owns no node reachable from the roots")

    def test_root_patterns(self):
        self.assertTrue(lock.root_matches("@chariot_contracts//...", "@chariot_contracts//t:w"))
        self.assertTrue(lock.root_matches("@chariot_contracts//t/...", "@chariot_contracts//t:w"))
        self.assertFalse(lock.root_matches("@chariot_contracts//t/...", "@chariot_contracts//tx:w"))
        self.assertTrue(lock.root_matches("@chariot_contracts//t:w", "@chariot_contracts//t:w"))

    def test_no_roots_is_blocked(self):
        m = self.mf(self.m.lock, profiles={"bare": {"sources": ["chariot-contracts", "theia"]}})
        with self.assertRaises(lock.LockError):
            lock.edge_roots(m, "bare")
        with self.assertRaises(lock.LockError):
            lock.edge_roots(m, None)
        self.assertEqual(lock.edge_roots(self.m, "cs"), ["@chariot_contracts//..."])
        self.assertEqual(lock.edge_roots(self.m, "cs", "@x//:y"), ["@x//:y"])

    def test_edge_roots_must_be_label_patterns(self):
        m = self.mf(self.m.lock, profiles={"bad": {"sources": ["theia"], "edge_roots": ["contracts"]}})
        self.assertFails(lock.check_profiles(m), "edge_roots must be a non-empty list of label patterns")


class GenerateTest(Case):
    def lockdoc(self, order):
        s = [src("theia", role="platform", modules={"pero_theia": "theia", "artheia": "artheia"}),
             src("chariot-contracts", modules={"chariot_contracts": "."})]
        s[0]["init_submodules"] = True
        a = [{"id": "onnxruntime", "role": "component", "uri": "https://example.org/ort-1.24.4.tgz",
              "version": "1.24.4", "digest": DIG, "fetch": "bazel", "license_review": "pending",
              "bazel": {"repo": "onnxruntime", "strip_prefix": "ort", "build_file": "//third_party:ort.BUILD"}},
             {"id": "carla", "role": "workbench", "uri": "https://example.org/carla.tgz", "version": "0.9.15",
              "digest": DIG, "fetch": "script", "license_review": "pending"}]
        return base_lock(s if order else s[::-1], a if order else a[::-1])

    def test_generation_is_deterministic_and_order_independent(self):
        g1 = lock.generate(self.mf(self.lockdoc(True)))
        g2 = lock.generate(self.mf(self.lockdoc(False)))
        self.assertEqual(g1, g2)
        self.assertIn('strip_prefix = "theia"', g1)
        self.assertIn("init_submodules = True", g1)
        self.assertIn('sha256 = "%s"' % ("b" * 64), g1)
        self.assertNotIn("carla", g1.split("http_archive(")[-1])  # script artefacts are not Bazel inputs
        self.assertNotIn("local_path_override", g1)

    def test_check_detects_stale_file(self):
        r = Root(self.lockdoc(True))
        self.addCleanup(r.close)
        self.assertEqual(lock.main(["--root", r.dir, "generate"]), 0)
        self.assertEqual(lock.main(["--root", r.dir, "generate", "--check"]), 0)
        with open(os.path.join(r.dir, "lock.MODULE.bazel"), "a") as f:
            f.write("# hand edit\n")
        self.assertEqual(lock.main(["--root", r.dir, "generate", "--check"]), 1)

    def test_committed_generated_file_is_current(self):
        self.assertEqual(lock.main(["--root", ROOT, "generate", "--check"]), 0)

    def test_dev_flags_use_override_module_only(self):
        f = lock.dev_flags(self.mf(self.lockdoc(True)), ["theia=/w/theia"])
        self.assertIn("--override_module=artheia=/w/theia/artheia", f)
        self.assertIn("--lockfile_mode=update", f)


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout.strip()


def make_repo(d, files):
    os.makedirs(d, exist_ok=True)
    git(d, "init", "-q", "-b", "main")
    for p, t in files.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True)
        open(os.path.join(d, p), "w").write(t)
    git(d, "add", "-A")
    git(d, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "init")
    return git(d, "rev-parse", "HEAD")


class CheckoutTest(Case):
    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="chariot-ws-")
        self.addCleanup(shutil.rmtree, self.ws, True)

    def run_check(self, files, role="component", sha=None, mutate=None):
        d = os.path.join(self.ws, "chariot-motion")
        head = make_repo(d, files)
        if mutate:
            mutate(d)
        m = self.mf(base_lock([src("chariot-motion", role=role, sha=sha or head, modules={"chariot_motion": "."}),
                               src("chariot-spatial", modules={"chariot_spatial": "."}),
                               src("chariot-workbench", role="workbench", modules={"chariot_workbench": "."})]))
        os.makedirs(os.path.join(self.ws, "chariot-spatial"), exist_ok=True)
        return [e for e in lock.check_checkout(m, self.ws) if "chariot-motion" in e]

    MOD = 'module(name = "chariot_motion", version = "0.0.0")\nbazel_dep(name = "chariot_spatial", version = "0.0.0")\n'

    def test_clean_pinned_checkout_passes(self):
        self.assertEqual(self.run_check({"MODULE.bazel": self.MOD, ".bazelversion": "9.1.1\n"}), [])

    def test_mismatched_head_fails(self):
        self.assertFails(self.run_check({"MODULE.bazel": self.MOD}, sha="c" * 40), "!= locked")

    def test_dirty_tree_fails(self):
        e = self.run_check({"MODULE.bazel": self.MOD},
                           mutate=lambda d: open(os.path.join(d, "x.txt"), "w").write("x"))
        self.assertFails(e, "dirty")

    def test_platform_bazelversion_is_recorded_not_failed(self):
        d = os.path.join(self.ws, "theia")
        head = make_repo(d, {"MODULE.bazel": 'module(name = "pero_theia", version = "0.1.0")\n', ".bazelversion": "9.1.0\n"})
        mf = self.mf(base_lock([src("theia", role="platform", sha=head, modules={"pero_theia": "."},
                                    remote="https://github.com/perotheia/theia.git")]))
        notes = []
        self.assertEqual(lock.check_checkout(mf, self.ws, notes=notes), [])
        self.assertTrue(any("platform: not used" in n for n in notes), notes)

    def test_profile_limits_checkout_to_its_sources(self):
        d = os.path.join(self.ws, "chariot-motion")
        head = make_repo(d, {"MODULE.bazel": self.MOD})
        mf = self.mf(base_lock([src("chariot-motion", sha=head, modules={"chariot_motion": "."}),
                                src("chariot-spatial", modules={"chariot_spatial": "."},
                                    remote="https://github.com/chariot-ai-dev/x-spatial.git")]),
                     profiles={"m": {"sources": ["chariot-motion"]}})
        self.assertEqual(lock.check_checkout(mf, self.ws, profile="m"), [])
        self.assertFails(lock.check_checkout(mf, self.ws), "chariot-spatial: missing")

    def test_gitlinks_inventory_is_compared(self):
        sub = os.path.join(self.ws, "subsrc")
        subsha = make_repo(sub, {"f": "x"})
        d = os.path.join(self.ws, "theia")
        make_repo(d, {"MODULE.bazel": 'module(name = "pero_theia", version = "0.1.0")\n'})
        subprocess.run(["git", "-C", d, "-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "artheia"],
                       check=True, capture_output=True)
        git(d, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "sub")
        head = git(d, "rev-parse", "HEAD")
        for links, ok in (({"artheia": subsha}, True), ({"artheia": "e" * 40}, False), ({}, False)):
            t = src("theia", role="platform", sha=head, modules={"pero_theia": "."},
                    remote="https://github.com/perotheia/theia.git")
            t.update(init_submodules=True, gitlinks=links)
            e = lock.check_checkout(self.mf(base_lock([t])), self.ws)
            if ok:
                self.assertEqual(e, [])
            else:
                self.assertFails(e, "submodule artheia at")

    def test_bazelversion_drift_fails(self):
        self.assertFails(self.run_check({"MODULE.bazel": self.MOD, ".bazelversion": "9.1.0\n"}), ".bazelversion 9.1.0")

    def test_unlisted_bazel_dep_fails(self):
        mod = self.MOD + 'bazel_dep(name = "chariot_workbench", version = "0.0.0")\n'
        self.assertFails(self.run_check({"MODULE.bazel": mod}), "bazel_dep 'chariot_workbench'")

    def test_tracked_local_path_override_fails(self):
        mod = self.MOD + 'local_path_override(module_name = "chariot_spatial", path = "../spatial")\n'
        self.assertFails(self.run_check({"MODULE.bazel": mod}), "local_path_override")

    def test_wrong_module_name_fails(self):
        self.assertFails(self.run_check({"MODULE.bazel": 'module(name = "other")\n'}), "does not declare module")

    def test_submodule_in_chariot_repository_fails(self):
        sub = os.path.join(self.ws, "subsrc")
        make_repo(sub, {"f": "x"})

        def add_sub(d):
            subprocess.run(["git", "-C", d, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
                            sub, "ext"], check=True, capture_output=True)
            git(d, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "sub")
        d = os.path.join(self.ws, "chariot-motion")
        e = self.run_check({"MODULE.bazel": self.MOD}, mutate=add_sub)
        # HEAD moved by the submodule commit; the submodule rule must fire regardless
        self.assertFails(e, "carry no submodules")


ID = ("-c", "user.name=t", "-c", "user.email=t@example.org")


def add_submodule(d, url, path):
    git(d, "-c", "protocol.file.allow=always", "submodule", "add", "-q", url, path)
    git(d, *ID, "commit", "-qm", "add " + path)
    return git(d, "rev-parse", "HEAD")


class ExternalSubmodulesTest(Case):
    """fork -> mid -> mid/leaf from file:// remotes, the leaf by a relative URL; the inventory covers both."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="chariot-ext-")
        self.addCleanup(shutil.rmtree, self.t, True)
        at = lambda n: os.path.join(self.t, n)
        self.leaf, self.mid = "file://" + at("leaf"), "file://" + at("mid")
        leaf = make_repo(at("leaf"), {"f": "x"})
        make_repo(at("mid"), {"g": "x"})
        git(at("mid"), "remote", "add", "origin", self.mid)   # what ../leaf is relative to
        mid = add_submodule(at("mid"), "../leaf", "leaf")
        make_repo(at("fork-src"), {"h": "x"})
        self.head = add_submodule(at("fork-src"), self.mid, "mods/mid")
        self.links = {"mods/mid": {"sha": mid, "remote": self.mid},
                      "mods/mid/leaf": {"sha": leaf, "remote": self.leaf}}
        self.ws = at("ws")
        self.co = os.path.join(self.ws, "fork")
        git(self.t, "-c", "protocol.file.allow=always", "clone", "-q", "--recursive", at("fork-src"), self.co)

    def check(self, links=None, **kw):
        s = external(sha=self.head, links=self.links if links is None else links, **kw)
        return lock.check_checkout(self.mf(base_lock([s])), self.ws)

    def test_recursive_inventory_passes(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(lock.submodule_inventory(self.co, "file://%s/fork-src" % self.t), (self.links, []))

    def test_changed_nested_remote_fails_at_the_same_commit(self):
        leaf = os.path.join(self.co, "mods/mid/leaf")
        head = git(leaf, "rev-parse", "HEAD")
        git(leaf, "remote", "set-url", "origin", "https://user:tok@evil.example/leaf.git")
        self.assertEqual(git(leaf, "rev-parse", "HEAD"), head)
        e = self.check()
        self.assertFails(e, "submodule mods/mid/leaf: fetched from https://evil.example/leaf.git")
        self.assertNotIn("tok", " ".join(e))

    def test_inventory_differences_fail(self):
        def links(path, **kw):
            return dict(self.links, **{path: dict(self.links[path], **kw)})
        missing = dict(self.links)
        del missing["mods/mid/leaf"]
        for inv, needle in (
                (links("mods/mid/leaf", remote="https://github.com/org/leaf.git"), "submodule mods/mid/leaf remote is"),
                (links("mods/mid/leaf", sha="e" * 40), "submodule mods/mid/leaf sha is"),
                (missing, "submodule mods/mid/leaf sha is"),
                (dict(self.links, gone=self.links["mods/mid"]), "submodule gone sha is absent")):
            self.assertFails(self.check(inv), needle)

    def test_submodules_without_an_inventory_fail(self):
        s = external(sha=self.head)
        self.assertFails(lock.check_checkout(self.mf(base_lock([s])), self.ws), "submodule mods/mid sha is")

    def test_submodule_not_checked_out_fails(self):
        git(os.path.join(self.co, "mods/mid"), "submodule", "--quiet", "deinit", "-f", "leaf")
        self.assertFails(self.check(), "submodule mods/mid/leaf is not checked out")

    def test_nested_commit_or_edit_fails(self):
        leaf = os.path.join(self.co, "mods/mid/leaf")
        open(os.path.join(leaf, "f"), "w").write("y")
        self.assertFails(self.check(), "submodule mods/mid/leaf: working tree is dirty")
        git(leaf, *ID, "commit", "-qam", "moved")
        self.assertFails(self.check(), "submodule mods/mid/leaf: HEAD")

    def absent(self, *paths):
        return {p: dict(v, absent="the build uses another tree") if p in paths else v for p, v in self.links.items()}

    def test_deliberately_absent_submodule_passes_only_when_absent(self):
        links = self.absent("mods/mid/leaf")
        self.assertFails(self.check(links), "submodule mods/mid/leaf is checked out, inventory says it is deliberately absent")
        git(os.path.join(self.co, "mods/mid"), "submodule", "--quiet", "deinit", "-f", "leaf")
        self.assertEqual(self.check(links), [])
        self.assertFails(self.check(), "submodule mods/mid/leaf is not checked out")   # without the record
        # its commit and remote stay checked, against the parent's tree
        moved = dict(links, **{"mods/mid/leaf": dict(links["mods/mid/leaf"], sha="e" * 40)})
        self.assertFails(self.check(moved), "submodule mods/mid/leaf sha is")

    def test_absent_covers_only_its_own_path(self):
        links = self.absent("mods/mid")
        del links["mods/mid/leaf"]
        git(self.co, "submodule", "--quiet", "deinit", "-f", "mods/mid")
        self.assertEqual(self.check(links), [])
        os.makedirs(os.path.join(self.co, "mods/mid"), exist_ok=True)
        open(os.path.join(self.co, "mods/mid/stray"), "w").write("x")
        self.assertFails(self.check(links), "deliberately absent")

    def test_clone_lock_fetches_what_the_inventory_requires(self):
        env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="protocol.file.allow", GIT_CONFIG_VALUE_0="always")
        for n, links in enumerate((self.links, self.absent("mods/mid/leaf"))):
            r = Root(base_lock([external(sha=self.head, links=links, remote="file://%s/fork-src" % self.t)]))
            self.addCleanup(r.close)
            os.makedirs(os.path.join(r.dir, "scripts"))
            for f in ("clone-lock.sh", "lock.py"):
                shutil.copy(os.path.join(ROOT, "scripts", f), os.path.join(r.dir, "scripts"))
            ws = os.path.join(self.t, "cloned%d" % n)
            subprocess.run(["sh", os.path.join(r.dir, "scripts", "clone-lock.sh"), ws], check=True, capture_output=True, env=env)
            self.assertEqual(lock.check_checkout(r.mf(), ws), [])
            self.assertEqual(os.path.exists(os.path.join(ws, "fork/mods/mid/leaf/f")), n == 0)

    def test_same_checkout_under_a_chariot_role_still_fails(self):
        s = src("fork", role="firmware", sha=self.head)
        self.assertFails(lock.check_checkout(self.mf(base_lock([s])), self.ws), "carry no submodules")


class FirmwareInputsTest(Case):
    """chariot-firmware's build/inputs.lock and the master lock name the same inputs."""
    AP, WAF, MAV, PY, Z = ("https://github.com/org/%s.git" % n for n in ("ap", "waf", "mav", "py", "z"))
    ROWS = [("git", "ap", AP, "1" * 40, "1"),
            ("git", "ap/modules/waf", WAF, "2" * 40, "1"),
            ("git", "ap/modules/mav", MAV, "3" * 40, "1"),
            ("git", "ap/modules/mav/py", PY, "4" * 40, "1"),
            ("git", "ws/zephyr", Z, "5" * 40, "44"),
            ("tag", "ws/zephyr", "https://github.com/up/z.git", "v4.5.0", "6" * 40),
            ("image", "org/box:v1", "sha256:" + "7" * 64, "sha256:" + "8" * 64)]

    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="chariot-ws-")
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.d = os.path.join(self.ws, "chariot-firmware")

    def sources(self):
        links = {"modules/waf": {"sha": "2" * 40, "remote": self.WAF},
                 "modules/mav": {"sha": "3" * 40, "remote": self.MAV},
                 "modules/mav/py": {"sha": "4" * 40, "remote": self.PY},
                 "modules/zephyr": {"sha": "9" * 40, "remote": "https://github.com/up/z.git", "absent": "wrong tree"}}
        return [external("ap", sha="1" * 40, remote=self.AP, links=links), external("zephyr", sha="5" * 40, remote=self.Z)]

    def lockdoc(self, rows=None, sources=None, text=None):
        if text is None:
            text = "# comment\n" + "".join("\t".join(r) + "\n" for r in (self.ROWS if rows is None else rows))
        shutil.rmtree(self.d, True)
        head = make_repo(self.d, {"build/inputs.lock": text})
        return base_lock([src("chariot-firmware", role="firmware", sha=head)] + (sources or self.sources()))

    def check(self, notes=None, **kw):
        m = self.mf(self.lockdoc(**kw))
        return lock.check_firmware_inputs(m, self.d, m.sources, notes)

    def row(self, path, **kw):
        """ROWS with one git row's remote or sha replaced."""
        return [(k, p, kw.get("remote", u), kw.get("sha", c), *x) if (k, p) == ("git", path) else (k, p, u, c, *x)
                for k, p, u, c, *x in self.ROWS]

    def test_equal_files_pass_and_the_uncovered_rows_are_named(self):
        notes = []
        self.assertEqual(self.check(notes), [])
        self.assertEqual(len(notes), 2, notes)
        self.assertIn("tag ws/zephyr", notes[0])
        self.assertIn("image org/box:v1", notes[1])
        self.assertEqual(lock.validate(self.mf(self.lockdoc())), [])

    def test_a_moved_commit_fails_at_every_level(self):
        for path in ("ap", "ap/modules/waf", "ap/modules/mav/py", "ws/zephyr"):
            e = self.check(rows=self.row(path, sha="e" * 40))
            self.assertEqual(len(e), 1, e)
            self.assertFails(e, "build/inputs.lock: %s is " % path)

    def test_a_changed_remote_fails(self):
        self.assertFails(self.check(rows=self.row("ap/modules/waf", remote="https://evil.example/waf.git")),
                         "ap/modules/waf is https://evil.example/waf.git")
        e = self.check(rows=self.row("ws/zephyr", remote="https://evil.example/z.git"))
        self.assertFails(e, "no row for source zephyr")
        self.assertFails(e, "ws/zephyr (https://evil.example/z.git) is no external source")

    def test_required_submodules_must_be_the_same_set(self):
        no_waf = [r for r in self.ROWS if r[1] != "ap/modules/waf"]
        self.assertFails(self.check(rows=no_waf), "ap/modules/waf is not listed")
        extra = self.ROWS + [("git", "ap/modules/zephyr", "https://github.com/up/z.git", "9" * 40, "1")]
        self.assertFails(self.check(rows=extra), "source ap requires no such submodule")   # absent in the master
        s = self.sources()
        s[0]["gitlinks"]["modules/waf"]["absent"] = "no longer needed"
        self.assertFails(self.check(sources=s), "source ap requires no such submodule")

    def test_a_source_on_one_side_only_fails(self):
        self.assertFails(self.check(rows=[r for r in self.ROWS if r[1] != "ws/zephyr"]), "no row for source zephyr")
        self.assertFails(self.check(sources=self.sources()[:1]), "ws/zephyr (%s) is no external source" % self.Z)
        other = self.sources() + [external("theirs", consumers=["chariot-hmi"])]
        self.assertEqual(self.check(sources=other), [])   # another consumer's source is not a firmware input

    def test_unreadable_input_fails(self):
        self.assertFails(self.check(text="git ap %s\n" % self.AP), "inputs.lock:1: not a git, tag or image row")
        self.assertFails(self.check(rows=self.ROWS + [("blob", "x", "y", "z")]), "not a git, tag or image row")
        self.assertFails(self.check(rows=self.ROWS + [self.ROWS[1]]), "ap/modules/waf is listed twice")
        self.assertFails(self.check(rows=self.ROWS + [("git", "ap2") + self.ROWS[0][2:]]), "ap and ap2 have the same remote")
        m = self.mf(self.lockdoc())
        m.sources["chariot-firmware"]["sha"] = "f" * 40
        self.assertFails(lock.check_firmware_inputs(m, self.d, m.sources), "cannot read")

    def test_check_checkout_and_the_command_run_it(self):
        for rows, bad in ((self.ROWS, 0), (self.row("ap", sha="e" * 40), 1)):
            r = Root(self.lockdoc(rows=rows), profiles={"fw": {"sources": ["chariot-firmware", "ap", "zephyr"]},
                                                        "partial": {"sources": ["chariot-firmware", "ap"]}})
            self.addCleanup(r.close)
            hits = lambda p: [e for e in lock.check_checkout(r.mf(), self.ws, profile=p) if "inputs.lock" in e]
            self.assertEqual(len(hits("fw")), bad)
            self.assertFails(hits("partial"), "ws/zephyr")   # a profile without all the inputs is not closed
            self.assertEqual(lock.main(["--root", r.dir, "check-inputs", "--firmware", self.d]), bad)

    def test_edits_in_the_working_tree_have_no_influence(self):
        m = self.mf(self.lockdoc())
        open(os.path.join(self.d, "build", "inputs.lock"), "w").write("")
        self.assertEqual(lock.check_firmware_inputs(m, self.d, m.sources), [])


class IntentPinsTest(Case):
    """chariot-intent's behaviour/world/*.pin and the master lock name the same Metis commits."""
    W = "behaviour/world/"
    PINS = {W + "catalog.pin": "1" * 40 + "\n",
            W + "semantic-world.pin": "# why\n" + "2" * 40 + "\n",
            W + "toolchain.pin": "# comment\nmetis-lang %s\nmetispy %s\n" % ("3" * 40, "4" * 40)}
    SHAS = {"metis-catalog": "1" * 40, "metis-worlds": "2" * 40, "metis-lang": "3" * 40, "metispy": "4" * 40}

    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="chariot-ws-")
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.d = os.path.join(self.ws, "chariot-intent")

    def sources(self, **shas):
        return [external(i, sha=s, consumers=["chariot-intent"]) for i, s in dict(self.SHAS, **shas).items()]

    def lockdoc(self, pins=None, sources=None):
        """`pins` replaces files of PINS; None removes one."""
        files = {p: t for p, t in dict(self.PINS, **(pins or {})).items() if t is not None}
        shutil.rmtree(self.d, True)
        head = make_repo(self.d, dict(files, **{"README.md": ""}))
        return base_lock([src("chariot-intent", sha=head)] + (self.sources() if sources is None else sources))

    def check(self, **kw):
        m = self.mf(self.lockdoc(**kw))
        return lock.check_intent_pins(m, self.d, m.sources)

    def test_equal_pins_pass(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(lock.validate(self.mf(self.lockdoc())), [])

    def test_a_moved_commit_fails_on_either_side(self):
        for sid in self.SHAS:
            e = self.check(sources=self.sources(**{sid: "e" * 40}))
            self.assertEqual(len(e), 1, e)
            self.assertFails(e, "%s is %s, the lock says %s" % (sid, self.SHAS[sid], "e" * 40))
        e = self.check(pins={self.W + "catalog.pin": "e" * 40 + "\n"})
        self.assertEqual(len(e), 1, e)
        self.assertFails(e, "catalog.pin: metis-catalog is " + "e" * 40)

    def test_a_source_on_one_side_only_fails(self):
        self.assertFails(self.check(sources=self.sources()[1:]), "metis-catalog is no external source of chariot-intent")
        self.assertFails(self.check(pins={self.W + "toolchain.pin": "metis-lang %s\n" % ("3" * 40)}), "no pin for source metispy")
        self.assertFails(self.check(pins={self.W + "catalog.pin": None}), "no pin for source metis-catalog")
        self.assertEqual(self.check(sources=self.sources() + [external("theirs")]), [])   # another consumer's source
        wrong = self.sources()
        wrong[0]["consumers"] = ["chariot-hmi"]
        self.assertFails(self.check(sources=wrong), "metis-catalog is no external source of chariot-intent")

    def test_unreadable_pins_fail(self):
        for name, text, want in (("catalog.pin", "main\n", "catalog.pin:1: not a commit"),
                                 ("catalog.pin", "1" * 12 + "\n", "catalog.pin:1: not a commit"),
                                 ("catalog.pin", ("1" * 40 + "\n") * 2, "metis-catalog is pinned twice"),
                                 ("catalog.pin", "", "no pin for source metis-catalog"),
                                 ("toolchain.pin", "metispy\n", "toolchain.pin:1: not a repository and a commit"),
                                 ("toolchain.pin", self.PINS[self.W + "toolchain.pin"] + "metispy %s\n" % ("4" * 40),
                                  "metispy is pinned twice"),
                                 ("other.pin", "5" * 40 + "\n", "other.pin: unknown pin file")):
            self.assertFails(self.check(pins={self.W + name: text}), want)
        m = self.mf(self.lockdoc())
        m.sources["chariot-intent"]["sha"] = "f" * 40
        self.assertFails(lock.check_intent_pins(m, self.d, m.sources), "cannot read")

    def test_check_checkout_and_the_command_run_it(self):
        for shas, bad in (({}, 0), ({"metispy": "e" * 40}, 1)):
            r = Root(self.lockdoc(sources=self.sources(**shas)), profiles={
                "in": {"sources": ["chariot-intent", *self.SHAS]},
                "partial": {"sources": ["chariot-intent", *list(self.SHAS)[1:]]}})
            self.addCleanup(r.close)
            hits = lambda p: [e for e in lock.check_checkout(r.mf(), self.ws, profile=p) if ".pin" in e]
            self.assertEqual(len(hits("in")), bad)
            self.assertFails(hits("partial"), "metis-catalog is no external source")   # not closed
            self.assertEqual(lock.main(["--root", r.dir, "check-inputs", "--intent", self.d]), bad)

    def test_edits_in_the_working_tree_have_no_influence(self):
        m = self.mf(self.lockdoc())
        open(os.path.join(self.d, self.W + "catalog.pin"), "w").write("")
        self.assertEqual(lock.check_intent_pins(m, self.d, m.sources), [])


class ProfileClassTest(Case):
    """Test-only sources and artefacts stay out of a product profile."""
    TOOL = {"id": "sumo", "role": "workbench", "uri": "https://example.org/sumo.tgz", "version": "1",
            "digest": DIG, "fetch": "bazel", "license_review": "pending", "bazel": {"repo": "sumo_tool"}}

    def mf_with(self, **profiles):
        return self.mf(base_lock([src("theia", role="platform", modules={"pero_theia": "."}),
                                  src("chariot-vehicle", modules={"chariot_vehicle": "."}),
                                  src("chariot-workbench", role="workbench", modules={"chariot_workbench": "."}),
                                  src("chariot-testing", role="verification"),
                                  src("chariot-learning", role="learning")], [self.TOOL]), profiles=profiles)

    def test_v3_chair_with_test_only_entries_fails(self):
        chair = {"sources": ["theia", "chariot-vehicle", "chariot-workbench", "chariot-testing", "chariot-learning"],
                 "artifacts": ["sumo"]}
        m = self.mf_with(**{"v3-chair": dict(chair, **{"class": "product"})})
        e = lock.validate(m)
        self.assertEqual(len(e), 4, e)
        for what in ("source chariot-workbench, whose role workbench", "source chariot-testing, whose role verification",
                     "source chariot-learning, whose role learning", "artifact sumo, whose role workbench"):
            self.assertFails(e, "profile v3-chair: class product selects %s is test-only" % what)
        with self.assertRaises(lock.LockError):
            lock.generate(m, "v3-chair")
        self.assertEqual(lock.validate(self.mf_with(bench=chair)), [])   # the same selection as a scope
        clean = {"class": "product", "sources": ["theia", "chariot-vehicle"]}
        self.assertEqual(lock.validate(self.mf_with(**{"v3-chair": clean})), [])

    def test_missing_or_unknown_class_fails(self):
        for given, said in ((None, "missing"), ("test", "test"), ("Product", "Product")):
            m = self.mf_with(p={"class": given, "sources": ["theia"]})
            self.assertFails(lock.validate(m), "profile p: class is %s, not one of: scope, product" % said)
            with self.assertRaises(lock.LockError):   # nor can the other commands use it
                lock.generate(m, "p")

    def test_the_roles_do_not_depend_on_dependencies_yaml_naming_them(self):
        d = copy.deepcopy(DEPS)
        del d["forbid_reach"]
        m = self.mf(base_lock([src("chariot-testing", role="verification")]), deps=d,
                    profiles={"p": {"class": "product", "sources": ["chariot-testing"]}})
        self.assertFails(lock.validate(m), "is test-only")

    def test_product_graph_reaching_test_only_entries_fails(self):
        both = {"sources": ["theia", "chariot-vehicle"]}
        m = self.mf_with(chair=dict(both, **{"class": "product"}), scope=both)
        bench = [("//system:rig", "@@chariot_workbench+//sim:x")]
        self.assertFails(lock.check_edges(m, bench, "chair"), "module chariot_workbench is not selected by profile chair")
        for repo in ("@sumo_tool", "@@+http_archive+sumo_tool"):
            tool = [("@@chariot_vehicle+//:a", repo + "//:bin"), ("@@chariot_vehicle+//:b", repo + "//:bin")]
            e = lock.check_edges(m, tool, "chair")
            self.assertEqual(len(e), 1, e)
            self.assertFails(e, "product profile chair reaches artifact sumo, whose role workbench is test-only")
            self.assertEqual(lock.check_edges(m, tool, "scope"), [])
        other = [("@@pero_theia+//:a", "@@pero_theia++http_archive+sumo_tool//:bin")]   # Theia's own repository
        self.assertEqual(lock.check_edges(m, other, "chair"), [])


class SimulatesTest(Case):
    """A simulation profile: the product's selection, plus test-only entries."""

    def errs_with(self, adds, **more):
        doc = base_lock([src("theia", role="platform"), src("chariot-vehicle"), src("chariot-motion"),
                         src("chariot-testing", role="verification"), src("chariot-workbench", role="workbench"),
                         external("tool", consumers=["chariot-workbench"]), external("lib", consumers=["chariot-vehicle"])])
        m = self.mf(doc, profiles={"v1": {"class": "product", "sources": ["theia", "chariot-vehicle"]},
                                   "sim": dict({"simulates": "v1", "sources": adds}, **more)})
        return m, lock.validate(m)

    def test_takes_the_product_and_adds_test_only(self):
        m, e = self.errs_with(["chariot-testing", "chariot-workbench", "tool"])
        self.assertEqual(e, [])
        self.assertEqual(lock.Selection(m, "sim").sources,
                         ["chariot-testing", "chariot-vehicle", "chariot-workbench", "theia", "tool"])

    def test_a_product_part_cannot_hide_in_it(self):
        self.assertFails(self.errs_with(["chariot-motion"])[1], "whose role component is not test-only: it belongs in v1")
        self.assertFails(self.errs_with(["lib"])[1], "whose role external is not test-only")
        self.assertFails(self.errs_with(["chariot-vehicle"])[1], "comes with v1 already")

    def test_simulates_a_product_as_a_scope(self):
        self.assertFails(self.errs_with([], **{"class": "product"})[1], "its class must be scope")
        self.assertFails(self.errs_with([], simulates="sim")[1], "sim, which is no product profile")
        self.assertFails(self.errs_with([], simulates="none")[1], "none, which is no product profile")


class BenchPinsTest(Case):
    """chariot-workbench's sumo/sources.pin may lag behind the lock; its SUMO must be the locked one."""
    PINS = "# why\nchariot-intent %s\nchariot %s\nchariot-testing %s\n" % ("1" * 40, "9" * 40, "2" * 40)
    SUMO = "# SUMO\neclipse-sumo==1.18.0 --hash=%s\n" % DIG
    TOOL = {"id": "eclipse-sumo", "role": "workbench", "uri": "https://example.org/sumo.whl", "version": "1.18.0",
            "digest": DIG, "fetch": "script", "license_review": "pending"}

    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="chariot-ws-")
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.d = os.path.join(self.ws, "chariot-workbench")

    def lockdoc(self, pins=PINS, sumo=SUMO, intent="1" * 40, tools=(TOOL,)):
        shutil.rmtree(self.d, True)
        head = make_repo(self.d, {"sumo/sources.pin": pins, "sumo/sumo.txt": sumo})
        return base_lock([src("chariot-workbench", role="workbench", sha=head), src("chariot-intent", sha=intent),
                          src("chariot-testing", role="verification", sha="2" * 40)], tools)

    def check(self, **kw):
        m, notes = self.mf(self.lockdoc(**kw)), []
        return lock.check_bench_pins(m, self.d, m.sources, notes), notes

    def test_equal_pins_pass_and_the_master_is_only_named(self):
        e, notes = self.check()
        self.assertEqual(e, [])
        self.assertEqual(notes, ["sumo/sources.pin: reads this master at %s; a bench cannot name the commit that pins it" % ("9" * 40)])
        self.assertEqual(lock.validate(self.mf(self.lockdoc())), [])

    def test_an_older_commit_is_reported_and_passes(self):
        e, notes = self.check(intent="e" * 40)
        self.assertEqual(e, [])
        self.assertTrue(any("reads chariot-intent at %s, the lock says %s" % ("1" * 40, "e" * 40) in n for n in notes), notes)

    def test_unreadable_or_unknown_pins_fail(self):
        for pins, want in (("chariot-intent main\n", "sources.pin:1: not a repository and a commit"),
                           (self.PINS + "chariot-intent %s\n" % ("1" * 40), "chariot-intent is pinned twice"),
                           (self.PINS + "chariot-hmi %s\n" % ("3" * 40), "chariot-hmi is no source of this selection"),
                           ("# nothing\n", "pins nothing")):
            self.assertFails(self.check(pins=pins)[0], want)
        m = self.mf(self.lockdoc())
        m.sources["chariot-workbench"]["sha"] = "f" * 40
        self.assertFails(lock.check_bench_pins(m, self.d, m.sources), "cannot read")

    def test_another_sumo_fails(self):
        for sumo in (self.SUMO.replace("1.18.0", "1.19.0"), self.SUMO.replace("b" * 64, "c" * 64), "",
                     "eclipse-sumo==1.18.0\n", self.SUMO + "other==1.0\n"):
            self.assertFails(self.check(sumo=sumo)[0], "sumo/sumo.txt: installs ")
        self.assertFails(self.check(tools=())[0], "the lock says nothing")

    def test_check_checkout_and_the_command_run_it(self):
        full = ["chariot-workbench", "chariot-intent", "chariot-testing"]
        for sumo, bad in ((self.SUMO, 0), (self.SUMO.replace("1.18.0", "1.19.0"), 1)):
            r = Root(self.lockdoc(sumo=sumo, intent="e" * 40), profiles={
                "bench": {"sources": full, "artifacts": ["eclipse-sumo"]}, "partial": {"sources": full[:2]}})
            self.addCleanup(r.close)
            notes = []
            hits = lambda p: [e for e in lock.check_checkout(r.mf(), self.ws, profile=p, notes=notes) if "sumo/" in e]
            self.assertEqual(len(hits("bench")), bad)
            self.assertTrue(any("reads chariot-intent" in n for n in notes), notes)
            self.assertFails(hits("partial"), "chariot-testing is no source of this selection")
            self.assertEqual(lock.main(["--root", r.dir, "check-inputs", "--workbench", self.d]), bad)


@unittest.skipUnless(shutil.which("bazel") and os.environ.get("CHARIOT_BAZEL_TESTS") == "1",
                     "set CHARIOT_BAZEL_TESTS=1 to run the Bazel cases")
class BazelTest(Case):
    """End to end with file:// remotes: generated git_override resolution, actual query edges,
    and lockfile drift on a cold cache."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="chariot-bzl-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.servers = set()                                 # (output root, workspace): shut down before rmtree
        self.addCleanup(self.shutdown_all)

    def shutdown_all(self):
        for root, cwd in self.servers:
            subprocess.run(["bazel", "--output_user_root=%s" % root, "shutdown"], cwd=cwd, capture_output=True)

    def out_root(self, out_root=None):
        return out_root or os.path.join(self.t, ".ob")

    def bazel(self, cwd, *args, out_root=None):
        root = self.out_root(out_root)
        self.servers.add((root, cwd))
        cmd = ["bazel", "--output_user_root=%s" % root] + list(args)
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

    def edges(self, root, scope):
        self.servers.add((self.out_root(), root))
        return lock.bazel_edges(root, scope, startup=["--output_user_root=%s" % self.out_root()])

    def kinds(self, root, scope):
        return lock.bazel_kinds(root, [scope], startup=["--output_user_root=%s" % self.out_root()])

    def lib_repo(self, name, mod, pkg, deps=(), sub="."):
        files = {
            os.path.join(sub, "MODULE.bazel"): 'module(name = "%s", version = "0.0.0")\nbazel_dep(name = "rules_cc", version = "0.2.4")\n' % mod
            + "".join('bazel_dep(name = "%s", version = "0.0.0")\n' % m for m, _ in deps),
            os.path.join(sub, pkg, "BUILD.bazel"): 'load("@rules_cc//cc:defs.bzl", "cc_library")\n'
            'cc_library(name = "lib", hdrs = ["%s.h"], deps = [%s], visibility = ["//visibility:public"])\n'
            % (pkg, ", ".join('"@%s//%s:lib"' % (m, p) for m, p in deps)),
            os.path.join(sub, pkg, pkg + ".h"): "#pragma once\n",
        }
        return make_repo(os.path.join(self.t, name), files)

    def test_generated_resolution_builds_and_edges_check(self):
        sp = self.lib_repo("spatial", "chariot_spatial", "spr", sub="mod")
        mo = self.lib_repo("motion", "chariot_motion", "control", deps=[("chariot_spatial", "spr")])
        root = os.path.join(self.t, "master")
        r = Root(base_lock([
            src("chariot-spatial", modules={"chariot_spatial": "mod"}, sha=sp, remote="file://%s/spatial" % self.t),
            src("chariot-motion", modules={"chariot_motion": "."}, sha=mo, remote="file://%s/motion" % self.t)]))
        self.addCleanup(r.close)
        shutil.copytree(r.dir, root)
        open(os.path.join(root, "MODULE.bazel"), "w").write(
            'module(name = "chariot")\nbazel_dep(name = "rules_cc", version = "0.2.4")\n'
            'bazel_dep(name = "chariot_motion", version = "0.0.0")\n'
            'bazel_dep(name = "chariot_spatial", version = "0.0.0")\ninclude("//:lock.MODULE.bazel")\n')
        open(os.path.join(root, "BUILD.bazel"), "w").write(
            'load("@rules_cc//cc:defs.bzl", "cc_library")\n'
            'cc_library(name = "app", deps = ["@chariot_motion//control:lib"])\n')
        self.assertEqual(lock.main(["--root", root, "generate"]), 0)
        b = self.bazel(root, "build", "--lockfile_mode=update", "//:app")
        self.assertEqual(b.returncode, 0, b.stderr[-2000:])
        mf = lock.Manifests(root)
        self.assertEqual(lock.check_edges(mf, self.edges(root, "//:app"), kinds=self.kinds(root, "//:app")), [])
        # the same graph with the direct edge removed from the allowlist must fail
        mf.deps["allow"] = [x for x in mf.deps["allow"] if x["from"] != "chariot-motion"]
        self.assertFails(lock.check_edges(mf, self.edges(root, "//:app")), "not in dependencies.yaml")
        self.bazel(root, "shutdown")

    def test_binary_beside_an_allowed_library_fails(self):
        """The kinds Bazel reports for a binary, an alias to it and a raw file in an allowed package."""
        spatial = os.path.join(self.t, "spatial")
        self.lib_repo("spatial", "chariot_spatial", "spr")
        with open(os.path.join(spatial, "spr", "BUILD.bazel"), "a") as f:
            f.write('load("@rules_cc//cc:defs.bzl", "cc_binary")\nexports_files(["spr.h"])\n'
                    'cc_binary(name = "node", srcs = ["node.cc"], visibility = ["//visibility:public"])\n'
                    'alias(name = "nick", actual = ":node", visibility = ["//visibility:public"])\n')
        open(os.path.join(spatial, "spr", "node.cc"), "w").write("int main() {}\n")
        root = os.path.join(self.t, "motion")
        self.lib_repo("motion", "chariot_motion", "control", deps=[("chariot_spatial", "spr")])
        with open(os.path.join(root, "MODULE.bazel"), "a") as f:
            f.write('local_path_override(module_name = "chariot_spatial", path = "../spatial")\n')
        with open(os.path.join(root, "control", "BUILD.bazel"), "a") as f:
            f.write('cc_library(name = "bad", data = ["@chariot_spatial//spr:%s" % t for t in ("node", "nick", "spr.h")])\n')
        open(os.path.join(root, ".bazelversion"), "w").write("9.1.1\n")
        m = self.mf(base_lock([src("chariot-spatial", modules={"chariot_spatial": "."}),
                               src("chariot-motion", modules={"chariot_motion": "."})]))

        def check(target):  # the workspace is motion itself: name its main-repository labels as the master sees them
            own = lambda x: "@chariot_motion" + x if x.startswith("//") else x
            edges = [(own(a), own(b)) for a, b in self.edges(root, target)]
            return lock.check_edges(m, edges, kinds={own(k): v for k, v in self.kinds(root, target).items()})
        self.assertEqual(check("//control:lib"), [])
        e = check("//control:bad")
        self.assertEqual(len(e), 3, e)
        for target, kind in (("node", "cc_binary"), ("nick", "alias"), ("spr.h", "source file")):
            self.assertFails(e, "spr:%s: target is %s" % (target, kind))

    def test_input_missing_from_reviewed_lockfile_fails(self):
        root = os.path.join(self.t, "m")
        os.makedirs(root)
        open(os.path.join(root, ".bazelversion"), "w").write("9.1.1\n")
        open(os.path.join(root, "MODULE.bazel"), "w").write('module(name = "m")\n')
        open(os.path.join(root, "BUILD.bazel"), "w").write("")
        b = self.bazel(root, "build", "--lockfile_mode=update", "//...")
        self.assertEqual(b.returncode, 0, b.stderr[-2000:])
        with open(os.path.join(root, "MODULE.bazel"), "a") as f:  # a new transitive input, not reviewed
            f.write('bazel_dep(name = "rules_cc", version = "0.2.4")\n')
        b = self.bazel(root, "build", "--lockfile_mode=error", "//...")
        self.assertNotEqual(b.returncode, 0)
        self.assertIn("lockfile", b.stderr.lower())
        self.bazel(root, "shutdown")

    def test_registry_drift_fails_on_cold_cache_with_lockfile(self):
        reg = os.path.join(self.t, "srv")
        os.makedirs(os.path.join(reg, "reg", "modules", "foo", "1.0"))
        open(os.path.join(reg, "reg", "bazel_registry.json"), "w").write("{}")
        open(os.path.join(reg, "reg", "modules", "foo", "metadata.json"), "w").write('{"versions":["1.0"]}')
        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), partial(Quiet, directory=reg))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        url = "http://127.0.0.1:%d" % srv.server_port

        def publish(content):
            import base64, hashlib, tarfile, io
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                for n, t in (("foo/MODULE.bazel", 'module(name = "foo", version = "1.0")\n'),
                             ("foo/BUILD.bazel", 'filegroup(name = "f", srcs = ["v.txt"], visibility = ["//visibility:public"])\n'),
                             ("foo/v.txt", content)):
                    data = t.encode()
                    ti = tarfile.TarInfo(n)
                    ti.size = len(data)
                    tf.addfile(ti, io.BytesIO(data))
            open(os.path.join(reg, "foo.tgz"), "wb").write(buf.getvalue())
            h = base64.b64encode(hashlib.sha256(buf.getvalue()).digest()).decode()
            open(os.path.join(reg, "reg", "modules", "foo", "1.0", "MODULE.bazel"), "w").write('module(name = "foo", version = "1.0")\n')
            json.dump({"url": url + "/foo.tgz", "integrity": "sha256-" + h, "strip_prefix": "foo"},
                      open(os.path.join(reg, "reg", "modules", "foo", "1.0", "source.json"), "w"))

        root = os.path.join(self.t, "root")
        os.makedirs(root)
        open(os.path.join(root, ".bazelversion"), "w").write("9.1.1\n")
        open(os.path.join(root, "MODULE.bazel"), "w").write('module(name = "root")\nbazel_dep(name = "foo", version = "1.0")\n')
        open(os.path.join(root, "BUILD.bazel"), "w").write('filegroup(name = "r", srcs = ["@foo//:f"])\n')
        regs = ["--registry=%s/reg" % url, "--registry=https://bcr.bazel.build"]
        publish("A\n")
        b = self.bazel(root, "build", "--lockfile_mode=update", *regs, "//:r")
        self.assertEqual(b.returncode, 0, b.stderr[-2000:])
        self.bazel(root, "shutdown")
        publish("B\n")  # registry content changes, no pin edits
        cold = os.path.join(self.t, ".cold")
        b = self.bazel(root, "build", "--lockfile_mode=error", *regs, "//:r", out_root=cold)
        self.assertNotEqual(b.returncode, 0)
        self.assertIn("Checksum was", b.stderr)
        self.bazel(root, "shutdown", out_root=cold)


if __name__ == "__main__":
    unittest.main()
