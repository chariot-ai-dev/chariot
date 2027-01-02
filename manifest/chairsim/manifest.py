"""AUTO-GENERATED from system/chairsim/component.art, DO NOT EDIT (regen via gen-manifest).

A base :class:`DeploymentLayer` on the orthogonal-ARA engine
(:mod:`artheia.manifest.deployment`). Each cluster member maps to one
EXECUTION-axis process; provided interfaces map to SERVICE-axis instances.

``machine`` is intentionally LEFT OPEN on every process: this is a BASE
manifest — a deploy variant binds each process to a machine (see
a rig variant like ``manifest/<name>/rig.py`` for the override idiom).
``validate()`` of THIS
base therefore reports ``machine`` Undefined; that is expected — the variant
makes it consistent.

Authoring style: inline + literal. The process / service rows ARE the table.
"""
from __future__ import annotations

from artheia.manifest.algebra import Default, Explicit
from artheia.manifest.deployment import (
    ApplicationLayer,
    ApplicationSetLayer,
    DeploymentLayer,
    ExecutionLayer,
    ProcessLayer,
    ServiceInstanceLayer,
    ServiceLayer,
)

DEPLOYMENT = DeploymentLayer(
    execution=ExecutionLayer(processes={
        ProcessLayer(
            name='world', executable=Explicit('//apps/WorldProc/main:chairsim'),
            start_cmd=Explicit('bin/world'), function_group=Explicit('chairsim'),
            fg_states={"Startup", "Running"},
        ),
    }),
    service=ServiceLayer(instances={
        ServiceInstanceLayer(
            name='world_groundmapfeed', interface=Explicit('system.chairsim.GroundMapFeed'),
            instance_id=Explicit(1),
            provided_by=Explicit('world'),
        ),
        ServiceInstanceLayer(
            name='world_trackfeed', interface=Explicit('system.chairsim.TrackFeed'),
            instance_id=Explicit(2),
            provided_by=Explicit('world'),
        ),
        ServiceInstanceLayer(
            name='world_wishfeed', interface=Explicit('system.chairsim.WishFeed'),
            instance_id=Explicit(3),
            provided_by=Explicit('world'),
        ),
        ServiceInstanceLayer(
            name='world_worldfeed', interface=Explicit('system.chairsim.WorldFeed'),
            instance_id=Explicit(4),
            provided_by=Explicit('world'),
        ),
    }),
    applications=ApplicationSetLayer(applications={
        # one AA bundling every process; host bound by the variant.
        ApplicationLayer(name='chairsim', processes={'world'}),
    }),
)


# Per-process supervisor metadata (modules + nodes) resolved from
# the .art at gen-manifest time. serialize-manifest folds this into the
# executor.json worker leaves. DeploymentLayer stays transport-free.
PROCESS_NODES = {   'world': {   'modules': ['apps/WorldProc'],
                 'nodes': [   {   'name': 'world',
                                  'reporting': True,
                                  'tipc_instance': '0',
                                  'tipc_type': '0xD07D2A01'}]}}


# Per-process static params defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config/<fc>.json per
# machine from this — no .art backtrack needed at install/deploy time.
PROCESS_PARAMS = {   'world': {   'aliases': {'world': 'chair_world'},
                 'nodes': {   'chair_world': {   'asks': False,
                                                 'density': 0.1,
                                                 'empty_ms': 0,
                                                 'look_ms': 55.0,
                                                 'seed': 1,
                                                 'shelf': '/chariot.ground_map',
                                                 'world': 'sidewalk'},
                              'world': {   'asks': False,
                                           'density': 0.1,
                                           'empty_ms': 0,
                                           'look_ms': 55.0,
                                           'seed': 1,
                                           'shelf': '/chariot.ground_map',
                                           'world': 'sidewalk'}},
                 'package': 'system.chairsim'}}


# Per-process etcd config-defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config-defaults.json per
# machine for the first-boot etcd seed (migration/seed.py).
PROCESS_CONFIG_DEFAULTS = {'world': {'configs': {}, 'package': 'system.chairsim'}}
