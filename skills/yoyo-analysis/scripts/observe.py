"""Extract the analysis raster and optionally save separate unverified pixel tracks."""
import argparse
import sys
import json
from pathlib import Path

import cv2


sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from copycat.analysis.sampling import open_video
from copycat.assets import digest as file_digest
from copycat.analysis.cups import cup_pair
from copycat.analysis.calibration_spec import CALIBRATED
from copycat.motion import RIG


def prepare(video, output, *, division=None):
    rows = []

    def save(i, image):
        name = output/f"{i:05d}.png"
        if not cv2.imwrite(str(name), image):
            raise OSError(name)
        rows.append(dict(frame=i, status="pending", lines={}))

    digest = file_digest(video)
    output.mkdir(parents=True, exist_ok=False)
    if division is not None:
        from copycat.analysis.analyze import annotation_candidates, extract_pixels
        data = extract_pixels(video,division,save_frame=save)
        plan = data.plan
        draft = dict(sha256=digest, fps=plan.fps, **annotation_candidates(data,division))
        (output/"candidates.json").write_text(json.dumps(draft,allow_nan=False),encoding="utf8")
        pairs = []
        with open_video(video) as (_, images):
            for i, (im, span) in enumerate(zip(images, data.spans, strict=True)):
                if draft["exposureFrames"][i] != i:
                    continue
                for track in draft["tracks"]:
                    pair = cup_pair(im, track["samples"][i], division, span / RIG["shoulders"])
                    if pair:
                        pairs.append(dict(ball=track["ball"], frame=i, **pair))
        evidence = dict(sha256=digest, fps=plan.fps, division=division, samples=pairs)
        (output/"cups.json").write_text(json.dumps(evidence,allow_nan=False),encoding="utf8")
        print(f"双杯投影候选 {len(pairs)} 条逐球记录，须结合原片确认轴向与倾角")
        print(f"候选待复核，优先检查 {len(draft['reviewQueue'])} 个独立曝光")
    else:
        with open_video(video) as (plan, samples):
            for i, image in enumerate(samples):
                save(i,image)
    spec = dict(sha256=digest, fps=plan.fps, observations=rows)
    (output/"observations.json").write_text(json.dumps(spec, indent=2), encoding="utf8")
    print(f"{len(rows)} frames, stride {plan.stride}, {plan.fps:g} fps")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path)
    parser.add_argument("output",type=Path,help="新建目录，保留之前的标注")
    parser.add_argument("--candidates", action="store_true",help="额外生成未复核的球、双杯投影、握点和配重候选，需本地模型")
    parser.add_argument("-d","--division",choices=CALIBRATED)
    args = parser.parse_args()
    if args.candidates != (args.division is not None):
        parser.error("--candidates 和 -d 必须同时使用")
    prepare(args.video,args.output,division=args.division)
