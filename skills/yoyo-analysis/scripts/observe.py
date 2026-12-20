"""Extract the same 1A analysis raster and prepare a blank observation ledger."""
import argparse
import sys
import json
from pathlib import Path

import cv2


project = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(project if (project / "yoyo.py").exists() else Path.cwd()))
from copycat.analysis.sampling import open_video
from copycat.assets import digest as file_digest


def prepare(video, output):
    rows = []
    with open_video(video) as (plan, samples):
        output.mkdir(parents=True, exist_ok=False)
        for i, image in enumerate(samples):
            name = output/f"{i:05d}.png"
            if not cv2.imwrite(str(name), image):
                raise OSError(name)
            rows.append(dict(frame=i, status="pending", lines=[]))
    spec = dict(sha256=file_digest(video), fps=plan.fps, observations=rows)
    (output/"observations.json").write_text(json.dumps(spec, indent=2), encoding="utf8")
    print(f"{len(rows)} frames, stride {plan.stride}, {plan.fps:g} fps")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path)
    parser.add_argument("output",type=Path,help="新建目录，保留之前的标注")
    prepare(**vars(parser.parse_args()))
