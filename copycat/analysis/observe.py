"""Extract the analysis raster and optionally save separate unverified pixel tracks."""
import json

import cv2

from copycat.analysis.sampling import open_video
from copycat.assets import digest as file_digest
from copycat.analysis.cups import cup_pair
from copycat.motion import RIG


def prepare(video, output, *, division=None):
    rows = []

    def save(i, image):
        name = output/f"{i:05d}.png"
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise OSError(name)
        name.write_bytes(png.tobytes())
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
