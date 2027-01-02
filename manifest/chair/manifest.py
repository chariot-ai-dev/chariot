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
            name='guard', executable=Explicit('//apps/GuardProc/main:chair'),
            start_cmd=Explicit('bin/guard'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
        ProcessLayer(
            name='perception', executable=Explicit('//apps/PerceptionProc/main:chair'),
            start_cmd=Explicit('bin/perception'), function_group=Explicit('chair'),
            fg_states={"Startup", "Running"},
        ),
        ProcessLayer(
            name='drive', executable=Explicit('//apps/DriveProc/main:chair'),
            start_cmd=Explicit('bin/drive'), function_group=Explicit('chair'),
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
            name='vehicle_poseodomfeed', interface=Explicit('system.chair.PoseOdomFeed'),
            instance_id=Explicit(3),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_stickfeed', interface=Explicit('system.chair.StickFeed'),
            instance_id=Explicit(4),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_mavstatefeed', interface=Explicit('system.chair.MavStateFeed'),
            instance_id=Explicit(5),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_mavhealthfeed', interface=Explicit('system.chair.MavHealthFeed'),
            instance_id=Explicit(6),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='vehicle_maveventfeed', interface=Explicit('system.chair.MavEventFeed'),
            instance_id=Explicit(7),
            provided_by=Explicit('vehicle'),
        ),
        ServiceInstanceLayer(
            name='guard_wcaskfeed', interface=Explicit('system.chair.WcAskFeed'),
            instance_id=Explicit(8),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_wcproposalfeed', interface=Explicit('system.chair.WcProposalFeed'),
            instance_id=Explicit(9),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_checkfeed', interface=Explicit('system.chair.CheckFeed'),
            instance_id=Explicit(10),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_guardfeed', interface=Explicit('system.chair.GuardFeed'),
            instance_id=Explicit(11),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_wcctlif', interface=Explicit('system.chair.WcCtlIf'),
            instance_id=Explicit(12),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_mavdrivecmdfeed', interface=Explicit('system.chair.MavDriveCmdFeed'),
            instance_id=Explicit(13),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_mavrequestfeed', interface=Explicit('system.chair.MavRequestFeed'),
            instance_id=Explicit(14),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='guard_wcmodefeed', interface=Explicit('system.chair.WcModeFeed'),
            instance_id=Explicit(15),
            provided_by=Explicit('guard'),
        ),
        ServiceInstanceLayer(
            name='perception_camctlif', interface=Explicit('system.chair.CamCtlIf'),
            instance_id=Explicit(16),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_camhealthfeed', interface=Explicit('system.chair.CamHealthFeed'),
            instance_id=Explicit(17),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_meteorctlif', interface=Explicit('system.chair.MeteorCtlIf'),
            instance_id=Explicit(18),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_sprframefeed', interface=Explicit('system.chair.SprFrameFeed'),
            instance_id=Explicit(19),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_meteorstatfeed', interface=Explicit('system.chair.MeteorStatFeed'),
            instance_id=Explicit(20),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_groundmapfeed', interface=Explicit('system.chair.GroundMapFeed'),
            instance_id=Explicit(21),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='perception_trackfeed', interface=Explicit('system.chair.TrackFeed'),
            instance_id=Explicit(22),
            provided_by=Explicit('perception'),
        ),
        ServiceInstanceLayer(
            name='drive_drivepermitfeed', interface=Explicit('system.chair.DrivePermitFeed'),
            instance_id=Explicit(23),
            provided_by=Explicit('drive'),
        ),
        ServiceInstanceLayer(
            name='drive_rulesfeed', interface=Explicit('system.chair.RulesFeed'),
            instance_id=Explicit(24),
            provided_by=Explicit('drive'),
        ),
        ServiceInstanceLayer(
            name='drive_driveplanfeed', interface=Explicit('system.chair.DrivePlanFeed'),
            instance_id=Explicit(25),
            provided_by=Explicit('drive'),
        ),
        ServiceInstanceLayer(
            name='drive_plannerfeed', interface=Explicit('system.chair.PlannerFeed'),
            instance_id=Explicit(26),
            provided_by=Explicit('drive'),
        ),
        ServiceInstanceLayer(
            name='signals_signalstatefeed', interface=Explicit('system.chair.SignalStateFeed'),
            instance_id=Explicit(27),
            provided_by=Explicit('signals'),
        ),
    }),
    applications=ApplicationSetLayer(applications={
        # one AA bundling every process; host bound by the variant.
        ApplicationLayer(name='chair', processes={'vehicle', 'guard', 'perception', 'drive', 'signals'}),
    }),
)


# Per-process supervisor metadata (modules + nodes) resolved from
# the .art at gen-manifest time. serialize-manifest folds this into the
# executor.json worker leaves. DeploymentLayer stays transport-free.
PROCESS_NODES = {   'drive': {   'modules': ['apps/DriveProc'],
                 'nodes': [   {   'name': 'chair_rules',
                                  'reporting': True,
                                  'tipc_instance': '0',
                                  'tipc_type': '0xD07D2B01'},
                              {   'name': 'chair_planner',
                                  'reporting': True,
                                  'tipc_instance': '0',
                                  'tipc_type': '0xD07D2711'}]},
    'guard': {   'modules': ['apps/GuardProc'],
                 'nodes': [   {   'name': 'chair_guard',
                                  'reporting': True,
                                  'tipc_instance': '0',
                                  'tipc_type': '0xD07D2710'},
                              {   'name': 'wc_arbiter',
                                  'reporting': True,
                                  'tipc_instance': '0',
                                  'tipc_type': '0xD07D2703'}]},
    'perception': {   'modules': ['apps/PerceptionProc'],
                      'nodes': [   {   'name': 'cam_ctrl',
                                       'reporting': True,
                                       'tipc_instance': '0',
                                       'tipc_type': '0xD07D2801'},
                                   {   'name': 'cam_source',
                                       'reporting': True,
                                       'tipc_instance': '0',
                                       'tipc_type': '0xD07D2802'},
                                   {   'name': 'spr_meteor',
                                       'reporting': True,
                                       'tipc_instance': '0',
                                       'tipc_type': '0xD07D2901'},
                                   {   'name': 'ground_mapper',
                                       'reporting': True,
                                       'tipc_instance': '0',
                                       'tipc_type': '0xD07D2902'}]},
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
PROCESS_PARAMS = {   'drive': {'nodes': {}, 'package': 'system.chair'},
    'guard': {   'nodes': {   'wc_arbiter': {   'arm_timeout_ms': 30000,
                                                'health_timeout_ms': 1500}},
                 'package': 'system.chair'},
    'perception': {   'nodes': {   'cam_ctrl': {   'lenses': '',
                                                   'pixels': 'lens',
                                                   'poses': '',
                                                   'stall_ms': 200,
                                                   'threads': 1,
                                                   'url0': '',
                                                   'url1': '',
                                                   'url2': '',
                                                   'url3': ''},
                                   'ground_mapper': {   'calibration': 0,
                                                        'gap_ms': 40,
                                                        'person_error': '',
                                                        'quiet_ms': 100,
                                                        'shelf': '/chariot.ground_map',
                                                        'views': '0,0,25,50;1,1,-25,50;2,2,140,50;3,3,-140,50'},
                                   'spr_meteor': {   'caution_pct': 0,
                                                     'gather_ms': 25,
                                                     'lenses': '',
                                                     'lock_file': '/run/lock/chair-accelerator.lock',
                                                     'max_theta_deg': 0,
                                                     'model_dir': '',
                                                     'model_name': '',
                                                     'model_sha256': '',
                                                     'poses': '',
                                                     'side_dir': '',
                                                     'side_yaw_deg': 70,
                                                     'stale_ms': 200,
                                                     'start_s': 30}},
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
PROCESS_CONFIG_DEFAULTS = {   'drive': {'configs': {}, 'package': 'system.chair'},
    'guard': {'configs': {}, 'package': 'system.chair'},
    'perception': {'configs': {}, 'package': 'system.chair'},
    'signals': {'configs': {}, 'package': 'system.chair'},
    'vehicle': {'configs': {}, 'package': 'system.chair'}}
