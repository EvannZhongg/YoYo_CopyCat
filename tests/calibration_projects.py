"""Exercise repository projects without walking a developer's private calibrations."""
from copycat.assets import digest
from copycat.motion import ROOT


def layered_projects():
    for folder in (ROOT/"resources"/"examples", ROOT/"tests"/"video_test"):
        for video in sorted(folder.glob("*.mp4")):
            project = ROOT/"calibrations"/digest(video)
            if (project/"hypotheses.json").is_file():
                yield project
