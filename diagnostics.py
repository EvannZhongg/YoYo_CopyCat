"""Shared geometry for motion-only diagnostics and calibrated source review."""
from bisect import bisect_left

import numpy as np

from armcord import LIMBS, arm_gaps
from ballcheck import audit_ball, inspect_surface
from cord import anchor
from fingers import audit, contact_timeline, finger_report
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


def player_checks(frames, times, *, annotate=None):
    if not times:
        return []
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
        row = dict(t=t, between=[i, j], fraction=u, length=item["length"],
                         armClearanceMm=dict(zip(LIMBS, (gaps*1000).round(3).tolist())),
                         shellClearanceMm=round(shell*1000, 3),
                         bearingClearanceMm=round(bearing*1000, 3))
        if annotate:
            annotate(row, np.asarray(item["path"]))
        rows.append(row)
    return rows


def diagnose(clip, substeps=None, at=None, *, frames=None, annotate=None):
    if (substeps is not None or at) and clip.division != "1A":
        raise ValueError("--substeps 和 --at 仅支持 1A，其他组别请省略这两个选项")
    if substeps is not None and not 2 <= substeps <= 128:
        raise ValueError("--substeps 须在 2 至 128 之间")
    if frames is None:
        frames = clip.model_dump()["frames"]
    player = player_checks(frames, at, annotate=annotate)
    rows = [source_frame(i, f) for i, f in enumerate(frames)]
    report = dict(metrics(clip, frames), division=clip.division, source=clip.source,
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
