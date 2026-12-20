"""检查 yoyo/1 回放几何，无需原片或标定。帧间采样仅支持 1A，需要 Node。"""
import argparse
from bisect import bisect_left
import json
from pathlib import Path
import sys

import numpy as np

project = Path(__file__).resolve().parents[3]
if not (project / "yoyo.py").is_file():
    project = Path.cwd()  # A separately installed skill can run from the project root.
if not (project / "yoyo.py").is_file():
    raise SystemExit("请在含 yoyo.py 的 YoYo CopyCat 项目根目录运行")
sys.path.insert(0, str(project))
from armcord import LIMBS, arm_gaps
from ballcheck import audit_ball, inspect_surface
from cord import anchor
from fingers import audit, contact_timeline, finger_report
from motion import Motion
from playback import sample
from quality import metrics


def ball_track(frames, index):
    centers = np.array([f["balls"][index] for f in frames])
    steps = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    i = int(steps.argmax())
    scores = [f["confidence"][index] if f["confidence"] else None for f in frames]
    return dict(ball=index, maxStepMm=round(float(steps[i])*1000, 3), between=[i, i+1],
                zeroConfidenceFrames=[j for j, s in enumerate(scores) if s == 0],
                missingConfidenceFrames=[j for j, s in enumerate(scores) if s is None])


def source_frame(i, frame):
    body = np.asarray(frame["body"])
    gap = min(arm_gaps(body, np.array([anchor(frame, k) for k in path]))[0].min()
              for path in frame["strings"])
    return dict(frame=i, t=frame["t"], armClearanceMm=round(float(gap)*1000, 3),
                fingers=finger_report(frame))


def player_checks(frames, times):
    stamps = [f["t"] for f in frames]
    queries = []
    for t in times:
        if not stamps[0] <= t <= stamps[-1]:
            raise ValueError(f"--at 须在 {stamps[0]} 至 {stamps[-1]} 秒之间")
        j = bisect_left(stamps, t)
        queries.append((j if stamps[j] == t else j-1, j, t))
    rows = []
    for (i, j, t), item in zip(queries, sample(frames, queries, surface=True), strict=True):
        a, b = frames[i], frames[j]
        u = item["u"]
        body = (1-u)*np.asarray(a["body"]) + u*np.asarray(b["body"])
        gaps = arm_gaps(body, np.asarray(item["path"]))[0].min(axis=1)
        shell, bearing = inspect_surface(a, b, item)
        rows.append(dict(t=t, between=[i, j], fraction=u, length=item["length"],
                         armClearanceMm=dict(zip(LIMBS, (gaps*1000).round(3).tolist())),
                         shellClearanceMm=round(shell*1000, 3),
                         bearingClearanceMm=round(bearing*1000, 3)))
    return rows


def diagnose(clip, substeps=None, at=None):
    if (substeps is not None or at) and clip.division != "1A":
        raise ValueError("--substeps 和 --at 仅支持 1A，其他组别请省略这两个选项")
    if substeps is not None and not 2 <= substeps <= 128:
        raise ValueError("--substeps 须在 2 至 128 之间")
    frames = clip.model_dump()["frames"]
    player = player_checks(frames, at) if at else []
    rows = [source_frame(i, f) for i, f in enumerate(frames)]
    report = dict(metrics(clip), division=clip.division, source=clip.source,
                  ballTracks=[ball_track(frames, i) for i in range(len(frames[0]["balls"]))],
                  fingerTimeline=contact_timeline(frames),
                  fingerReview=[r["frame"] for r in rows if r["fingers"]["nearMm"]],
                  otherStrandReview=[r["frame"] for r in rows if r["fingers"]["otherStrandNear"]],
                  minArmClearanceMm=min(r["armClearanceMm"] for r in rows), sourceFrames=rows)
    if substeps is not None:
        report.update(substeps=substeps, subframes=audit(frames, substeps),
                      ballSurface=audit_ball(frames, substeps))
    if at:
        report["player"] = player
    return report


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("motion", type=Path)
    parser.add_argument("--report", type=Path, required=True, help="新建 JSON 报告路径")
    parser.add_argument("--substeps", type=int, help="每个帧间隔的等分数，2 至 128")
    parser.add_argument("--at", type=float, nargs="+", help="用播放器抽检的秒数")
    args = parser.parse_args()
    if args.report.exists():
        parser.error(f"报告路径已存在，请更换路径 {args.report}")
    try:
        clip = Motion.model_validate_json(args.motion.read_bytes())
        result = diagnose(clip, args.substeps, args.at)
        payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        with args.report.open("x", encoding="utf8") as out:
            out.write(payload)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"{clip.division} {len(clip.frames)} 帧，已写入几何检查结果 {args.report}")
