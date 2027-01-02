"""The chair's settings that are not the nodes' defaults: one place for every rig.

Theia writes them to config/<process>.json. A package carries that file for `perception` in manifest/<machine>/, from where the updater
lays it into config/, and the calibration files that it names in share/perception (scripts/package_files.py): a process starts in the
folder of the release that runs, so these paths hold on every machine and go back with the release. The network itself is never in a
package: it is put on the board, into MODEL. Without it there is no perception and the chair does not drive by itself; the log says so.
"""
CALIBRATION = "share/perception"
MODEL = "/var/lib/chair/model"                       # of the board: model.onnx, options.json, artifacts/, near.txt for four views a call; side/: the same network for one

PERCEPTION = {
    "cam_ctrl": {
        "pixels": "lens",                            # whole pictures, inside this process only; nothing on shared-memory streams
        "poses": CALIBRATION + "/rig_poses.json",
        "lenses": CALIBRATION + "/lenses.json",
        # front left, front right, rear left, rear right
        "url0": "rawudp://:5600", "url1": "rawudp://:5601", "url2": "rawudp://:5602", "url3": "rawudp://:5603",
    },
    "spr_meteor": {
        "poses": CALIBRATION + "/rig_poses.json",
        "lenses": CALIBRATION + "/lenses.json",
        "model_name": "S_widelong",                  # named, so that the node looks for it and says what is missing
        "model_dir": MODEL,
        "side_dir": MODEL + "/side",
    },
}


def apply(params):
    """PROCESS_PARAMS with the chair's settings."""
    for node, values in PERCEPTION.items():
        known = params["perception"]["nodes"][node]
        for k, v in values.items():
            if k not in known:
                raise KeyError("%s has no parameter %s" % (node, k))
            known[k] = v
    return params
