"""Exercise repository projects without walking a developer's private calibrations."""
from copycat.assets import digest
from copycat.motion import ROOT


def layered_projects():
    for folder in (ROOT/"resources"/"examples", ROOT/"tests"/"video_test"):
        for video in sorted(folder.glob("*.mp4")):
            project = ROOT/"calibrations"/digest(video)
            if (project/"hypotheses.json").is_file():
                yield project


def single_track(fields):
    """Build a one-rope fixture using the same track fields as the solver."""
    from copycat.analysis.calibration_spec import Track
    shared = fields.copy()
    track = {k:shared.pop(k) for k in Track.model_fields if k in shared}
    return dict(shared,tracks=[track])


def single_plan(fields):
    from copycat.analysis.calibration_spec import CalibrationPlan
    return CalibrationPlan(single_track(fields))
