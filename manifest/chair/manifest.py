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
            name='vehicle', executable=Explicit('//apps/VehicleProc/main:chair'),
            start_cmd=Explicit('bin/vehicle'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
        ProcessLayer(
            name='motion', executable=Explicit('//apps/MotionProc/main:chair'),
            start_cmd=Explicit('bin/motion'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
        ProcessLayer(
            name='signals', executable=Explicit('//apps/SignalsProc/main:chair'),
            start_cmd=Explicit('bin/signals'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
    }),
    service=ServiceLayer(instances={
        ServiceInstanceLayer(
            name='vehicle_mavctlif', interface=Explicit('system.chair.MavCtlIf'),
            instance_id=Explicit(1),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_egostatefeed', interface=Explicit('system.chair.EgoStateFeed'),
            instance_id=Explicit(2),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_mavstatefeed', interface=Explicit('system.chair.MavStateFeed'),
            instance_id=Explicit(3),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_mavhealthfeed', interface=Explicit('system.chair.MavHealthFeed'),
            instance_id=Explicit(4),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_maveventfeed', interface=Explicit('system.chair.MavEventFeed'),
            instance_id=Explicit(5),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='motion_wctrajif', interface=Explicit('system.chair.WcTrajIf'),
            instance_id=Explicit(6),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_trajectoryfeed', interface=Explicit('system.chair.TrajectoryFeed'),
            instance_id=Explicit(7),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_wcproposalfeed', interface=Explicit('system.chair.WcProposalFeed'),
            instance_id=Explicit(8),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_controldiagnosticsfeed', interface=Explicit('system.chair.ControlDiagnosticsFeed'),
            instance_id=Explicit(9),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_wcctlif', interface=Explicit('system.chair.WcCtlIf'),
            instance_id=Explicit(10),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_mavdrivecmdfeed', interface=Explicit('system.chair.MavDriveCmdFeed'),
            instance_id=Explicit(11),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_mavrequestfeed', interface=Explicit('system.chair.MavRequestFeed'),
            instance_id=Explicit(12),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='motion_wcmodefeed', interface=Explicit('system.chair.WcModeFeed'),
            instance_id=Explicit(13),
            provided_by=Explicit('motion'),
        ),
        ServiceInstanceLayer(
            name='signals_signalstatefeed', interface=Explicit('system.chair.SignalStateFeed'),
            instance_id=Explicit(14),
            provided_by=Explicit('signals'),
        ),
    }),
    applications=ApplicationSetLayer(applications={
        # one AA bundling every process; host bound by the variant.
        ApplicationLayer(name='chair', processes={'vehicle', 'motion', 'signals'}),
    }),
)


# Per-process supervisor metadata (modules + nodes) resolved from
# the .art at gen-manifest time. serialize-manifest folds this into the
# executor.json worker leaves. DeploymentLayer stays transport-free.
PROCESS_NODES = {   'motion': {   'modules': ['apps/MotionProc'],
                  'nodes': [   {   'name': 'wc_traj',
                                   'reporting': True,
                                   'tipc_instance': '0',
                                   'tipc_type': '0xD07D2701'},
                               {   'name': 'wc_ctrl',
                                   'reporting': True,
                                   'tipc_instance': '0',
                                   'tipc_type': '0xD07D2702'},
                               {   'name': 'wc_arbiter',
                                   'reporting': True,
                                   'tipc_instance': '0',
                                   'tipc_type': '0xD07D2703'}]},
    'signals': {   'modules': ['apps/SignalsProc'],
                   'nodes': [   {   'name': 'signals',
                                    'reporting': True,
                                    'tipc_instance': '0',
                                    'tipc_type': '0xD07D2603'}]},
    'vehicle': {   'modules': ['apps/VehicleProc'],
                   'nodes': [   {   'name': 'mav_ctrl',
                                    'reporting': True,
                                    'tipc_instance': '0',
                                    'tipc_type': '0xD07D2601'},
                                {   'name': 'mav_link',
                                    'reporting': True,
                                    'tipc_instance': '0',
                                    'tipc_type': '0xD07D2602'}]}}


# Per-process static params defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config/<fc>.json per
# machine from this — no .art backtrack needed at install/deploy time.
PROCESS_PARAMS = {   'motion': {   'nodes': {   'wc_arbiter': {   'arm_timeout_ms': 30000,
                                                 'health_timeout_ms': 1500},
                               'wc_ctrl': {   'comfort_decel': 0.5,
                                              'lookahead_min': 0.6,
                                              'lookahead_time': 0.8,
                                              'max_steer': 1.2,
                                              'steer_rate': 3.0,
                                              'v_max': 1.5,
                                              'wheelbase': 0.6},
                               'wc_traj': {   'accel': 0.4,
                                              'decel': 0.5,
                                              'grid_min_cells': 3,
                                              'grid_range': 8.0,
                                              'grid_stop': False,
                                              'horizon': 6.0,
                                              'length': 10.0,
                                              'limits_file': '',
                                              'min_gap': 0.6,
                                              'period_s': 0.1,
                                              'persist_k': 2,
                                              'persist_n': 3,
                                              'profile': 'off',
                                              'radius': 3.0,
                                              'stop_decel': 0.7,
                                              'v_cruise': 0.8}},
                  'package': 'system.chair'},
    'signals': {   'aliases': {'signals': 'chair_signals'},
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
                   'package': 'system.chair'},
    'vehicle': {   'nodes': {   'mav_ctrl': {   'accel_max': 1.0,
                                                'accept_ackermann': True,
                                                'alpha_max': 3.0,
                                                'arm_needs_position': False,
                                                'cmd_fresh_ms': 300,
                                                'compid': 191,
                                                'decel_max': 2.5,
                                                'down_ms': 5000,
                                                'endpoint': 'serial:/dev/ttyRPMSG0',
                                                'first_cmd_ms': 1000,
                                                'hz_attitude': 25.0,
                                                'hz_local_pos': 25.0,
                                                'omega_max': 1.0,
                                                'rc_deadband': 60,
                                                'rc_steer_ch': 1,
                                                'rc_thr_ch': 3,
                                                'stale_ms': 1500,
                                                'state_hz': 10.0,
                                                'steer_max': 1.2,
                                                'sysid': 1,
                                                'v_max': 1.5,
                                                'wheelbase': 0.6}},
                   'package': 'system.chair'}}


# Per-process etcd config-defaults derived from the .art at
# gen-manifest time. serialize-manifest emits config-defaults.json per
# machine for the first-boot etcd seed (migration/seed.py).
PROCESS_CONFIG_DEFAULTS = {   'motion': {'configs': {}, 'package': 'system.chair'},
    'signals': {'configs': {}, 'package': 'system.chair'},
    'vehicle': {'configs': {}, 'package': 'system.chair'}}
