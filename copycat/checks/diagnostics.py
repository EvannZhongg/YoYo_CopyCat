"""Shared geometry for motion-only diagnostics and calibrated source review."""
from bisect import bisect_left

import numpy as np

from copycat.physics.armcord import LIMBS, TORSO, body_gaps, neck_frame
from copycat.physics.collision import ball_radius
from copycat.motion import CATALOG, DIVISIONS, RIG, ball_profile
from copycat.checks.ballcheck import audit_ball, inspect_surface
from copycat.physics.cord import anchor
from copycat.physics.length import path_length
from copycat.physics.fingers import audit, contact_timeline, finger_report, sampled_penetrations
from copycat.playback import sample
from copycat.checks.quality import metrics


def track_metrics(centers, scores):
    steps = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    i = int(steps.argmax())
    return dict(maxStepMm=round(float(steps[i])*1000, 3), between=[i, i+1],
                stepConfidence=scores[i:i+2],
                zeroConfidenceFrames=[j for j, s in enumerate(scores) if s == 0],
                missingConfidenceFrames=[j for j, s in enumerate(scores) if s is None])


def ball_track(frames, index):
    centers = np.array([f["balls"][index] for f in frames])
    scores = [f["confidence"][index] if f["confidence"] else None for f in frames]
    return dict(ball=index, **track_metrics(centers, scores))


def weight_track(frames, ball_radius_m):
    """Check the complete linear sweep, including passes between samples."""
    centers = np.array([f["weight"] for f in frames])
    scores = [f.get("weightConfidence") for f in frames]
    radius = CATALOG["counterweight"]["diameterMm"]/2000

    def sweep(obstacle, size):
        offset = centers - obstacle
        v = np.diff(offset, axis=0)
        u = np.clip(-(offset[:-1]*v).sum(1)/np.maximum((v*v).sum(1),1e-16),0,1)
        gap = np.linalg.norm(offset[:-1]+v*u[:,None],axis=1)-radius-size
        j = int(gap.argmin())
        return dict(minClearanceMm=round(float(gap[j])*1000,3), between=[j,j+1],
                    fraction=round(float(u[j]),6), reviewIntervals=np.flatnonzero(gap<0).tolist())

    return dict(**track_metrics(centers, scores),
                head=sweep(np.array([f["body"][3:5] for f in frames]).mean(1), RIG["headRadius"]),
                ball=sweep(np.array([f["balls"][0] for f in frames]), ball_radius_m))


def ball_head_mm(body, balls, radius):
    center = body[3:5].mean(0)
    gap = np.linalg.norm(balls-center,axis=1).min()-RIG["headRadius"]-radius
    return round(float(gap)*1000,3)


def nape_crossings(body,points):
    """Signed depth at each centre-plane crossing within the neck capsule's height."""
    basis = neck_frame(body)
    if basis is None or len(points)<2:
        return []
    base,length,up,rear,lateral = basis
    p = points-base
    side = p@lateral
    ids = np.flatnonzero((side[:-1]<0)!=(side[1:]<0))
    t = side[ids]/(side[ids]-side[ids+1])
    hits = p[ids]+(p[ids+1]-p[ids])*t[:,None]
    height = hits@up
    valid = (height>=-RIG["neckRadius"]) & (height<=length)
    return (1000*(hits[valid]@rear)).round(3).tolist()


def source_frame(i, frame, radius):
    body = np.asarray(frame["body"])
    paths = [np.array([anchor(frame,k) for k in path]) for path in frame["strings"]]
    gaps = np.min([body_gaps(body,p)[0].min(1) for p in paths],axis=0)
    return dict(frame=i, t=frame["t"], armClearanceMm=round(float(gaps[:len(LIMBS)].min())*1000, 3),
                unresolved=frame.get("unresolved"),
                cordTorsoClearanceMm=round(float(gaps[TORSO].min())*1000,3),
                cordNeckClearanceMm=round(float(gaps[-2])*1000,3),
                neckCrossingsMm=[nape_crossings(body,p) for p in paths],
                cordHeadClearanceMm=round(float(gaps[-1])*1000,3),
                ballHeadClearanceMm=ball_head_mm(body,np.asarray(frame["balls"]),radius),
                fingers=finger_report(frame))


def player_checks(frames, times, *, division, annotate=None):
    if not times:
        return []
    profile = ball_profile(division)
    radius = ball_radius(division)
    stamps = [f["t"] for f in frames]
    queries = []
    for t in times:
        if not stamps[0] <= t <= stamps[-1]:
            raise ValueError(f"--at 须在 {stamps[0]} 至 {stamps[-1]} 秒之间")
        j = bisect_left(stamps, t)
        queries.append((j if stamps[j] == t else j-1, j, t))
    rows = []
    for (i, j, t), item in zip(queries, sample(frames, queries, division=division, surface=True), strict=True):
        a, b = frames[i], frames[j]
        u = item["u"]
        body = (1-u)*np.asarray(a["body"]) + u*np.asarray(b["body"])
        gaps = body_gaps(body, np.asarray(item["path"]))[0].min(axis=1)
        drawn = np.asarray(item["surface"])
        surface = body_gaps(body,drawn)[0].min(axis=1) if len(drawn)>=2 else None
        balls = (1-u)*np.asarray(a["balls"])+u*np.asarray(b["balls"])
        shell, bearing = inspect_surface(a, b, item, profile)
        row = dict(t=t, between=[i, j], fraction=u, length=item["length"],
                         penetrations=sampled_penetrations(a,b,u,item["surface"]),
                         armClearanceMm=dict(zip(LIMBS, (gaps[:len(LIMBS)]*1000).round(3).tolist())),
                         cordTorsoClearanceMm=round(float(gaps[TORSO].min())*1000,3),
                         cordNeckClearanceMm=round(float(gaps[-2])*1000,3),
                         surfaceTorsoClearanceMm=round(float(surface[TORSO].min())*1000,3) if surface is not None else None,
                         surfaceNeckClearanceMm=round(float(surface[-2])*1000,3) if surface is not None else None,
                         surfaceNeckCrossingsMm=nape_crossings(body,drawn),
                         cordHeadClearanceMm=round(float(gaps[-1])*1000,3),
                         surfaceHeadClearanceMm=round(float(surface[-1])*1000,3) if surface is not None else None,
                         ballHeadClearanceMm=ball_head_mm(body,balls,radius),
                         shellClearanceMm=round(shell*1000, 3) if shell is not None else None,
                         bearingClearanceMm=round(bearing*1000, 3) if bearing is not None else None)
        if a.get("unresolved") is not None:
            def exposed(f):
                return path_length(f, f["strings"][0]) + f["unresolved"][0]
            row["exposed"] = (1-u)*exposed(a) + u*exposed(b)
            row["unresolved"] = max(0., row["exposed"]-item["length"])
        if annotate:
            annotate(row, np.asarray(item["path"]))
        rows.append(row)
    return rows


def diagnose(clip, substeps=None, at=None, *, frames=None, annotate=None):
    spec = DIVISIONS[clip.division]
    if (substeps is not None or at) and not spec["surfacePlayback"]:
        raise ValueError("--substeps 和 --at 仅支持 1A 和 5A，其他组别请省略这两个选项")
    if substeps is not None and not 2 <= substeps <= 128:
        raise ValueError("--substeps 须在 2 至 128 之间")
    if frames is None:
        frames = clip.model_dump()["frames"]
    player = player_checks(frames, at, division=clip.division, annotate=annotate)
    radius = ball_radius(clip.division)
    rows = [source_frame(i, f, radius) for i, f in enumerate(frames)]
    report = dict(metrics(clip, frames), division=clip.division, source=clip.source,
                  ballTracks=[ball_track(frames, i) for i in range(len(frames[0]["balls"]))],
                  fingerTimeline=contact_timeline(frames),
                  penetrationReview=[r["frame"] for r in rows if r["fingers"]["penetrations"]],
                  fingerReview=[r["frame"] for r in rows if r["fingers"]["nearMm"]],
                  otherStrandReview=[r["frame"] for r in rows if r["fingers"]["otherStrandNear"]],
                  minArmClearanceMm=min(r["armClearanceMm"] for r in rows),
                  minCordTorsoClearanceMm=min(r["cordTorsoClearanceMm"] for r in rows),
                  minCordNeckClearanceMm=min(r["cordNeckClearanceMm"] for r in rows),
                  minCordHeadClearanceMm=min(r["cordHeadClearanceMm"] for r in rows),
                  minBallHeadClearanceMm=min(r["ballHeadClearanceMm"] for r in rows), sourceFrames=rows)
    if spec["counterweight"]:
        report["weightTrack"] = weight_track(frames, radius)
    if substeps is not None:
        report.update(substeps=substeps, subframes=audit(frames, clip.division, substeps),
                      ballSurface=audit_ball(frames, clip.division, substeps))
    if at:
        report["player"] = player
    return report
