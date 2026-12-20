"""Diagnostics at the original exposure times. Coordinates are in metres."""
import argparse
import json
from pathlib import Path

from copycat.motion import MotionFile
from copycat.checks.quality import metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips",type=Path,nargs="+")
    args = parser.parse_args()
    for file in args.clips:
        print(json.dumps(metrics(MotionFile.model_validate_json(file.read_bytes()).expanded),
                         ensure_ascii=False,indent=2,allow_nan=False))
