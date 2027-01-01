"""AUTO-GENERATED from system/chair/component.art, DO NOT EDIT (regen via gen-manifest).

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
            name='signals', executable=Explicit('//apps/SignalsProc/main:chair'),
            start_cmd=Explicit('bin/signals'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
    }),
    service=ServiceLayer(instances={
        ServiceInstanceLayer(
            name='signals_signalstatefeed', interface=Explicit('system.chair.SignalStateFeed'),
            instance_id=Explicit(1),
            provided_by=Explicit('signals'),
        ),
    }),
    applications=ApplicationSetLayer(applications={
        # one AA bundling every process; host bound by the variant.
        ApplicationLayer(name='chair', processes={'signals'}),
    }),
)


# Per-process supervisor metadata (modules + nodes) resolved from
# the .art at gen-manifest time. serialize-manifest folds this into the
# executor.json worker leaves. DeploymentLayer stays transport-free.
PROCESS_NODES = {   'signals': {   'modules': ['apps/SignalsProc'],
                   'nodes': [   {   'name': 'signals',
                                    'reporting': True,
                                    'tipc_instance': '0',
                                    'tipc_type': '0xD07D2603'}]}}


# Per-process static params defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config/<fc>.json per
# machine from this — no .art backtrack needed at install/deploy time.
PROCESS_PARAMS = {   'signals': {   'aliases': {'signals': 'chair_signals'},
                   'nodes': {   'chair_signals': {   'beep_every_ms': 1000,
                                                     'beep_ms': 200,
                                                     'blink_hz': 1.5,
                                                     'blinks_min': 3,
                                                     'chime_after_ms': 2000,
                                                     'chime_again_ms': 4000,
                                                     'chime_max': 3,
                                                     'chime_ms': 800,
                                                     'horn_gap_ms': 1000,
                                                     'horn_ms': 400,
                                                     'lamps': 'none',
                                                     'motion_ms': 1000,
                                                     'move_mps': 0.03,
                                                     'place_m': 1.0,
                                                     'slope_ms': 500,
                                                     'sounder': 'none',
                                                     'state_hz': 10.0,
                                                     'stop_decel': 0.3,
                                                     'stop_hold_ms': 500},
                                'signals': {   'beep_every_ms': 1000,
                                               'beep_ms': 200,
                                               'blink_hz': 1.5,
                                               'blinks_min': 3,
                                               'chime_after_ms': 2000,
                                               'chime_again_ms': 4000,
                                               'chime_max': 3,
                                               'chime_ms': 800,
                                               'horn_gap_ms': 1000,
                                               'horn_ms': 400,
                                               'lamps': 'none',
                                               'motion_ms': 1000,
                                               'move_mps': 0.03,
                                               'place_m': 1.0,
                                               'slope_ms': 500,
                                               'sounder': 'none',
                                               'state_hz': 10.0,
                                               'stop_decel': 0.3,
                                               'stop_hold_ms': 500}},
                   'package': 'system.chair'}}


# Per-process etcd config-defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config-defaults.json per
# machine for the first-boot etcd seed (migration/seed.py).
PROCESS_CONFIG_DEFAULTS = {'signals': {'configs': {}, 'package': 'system.chair'}}
