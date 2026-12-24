"""Shared geometry for motion-only diagnostics and calibrated source review."""
from bisect import bisect_left
from itertools import zip_longest

import numpy as np

from copycat.physics.armcord import (LIMBS, LOWER_BODY, TORSO, body_gaps, forearm_lower_gaps,
                                     hand_lower_gaps, hand_pair_gap, neck_frame)
from copycat.physics.collision import ball_radius
from copycat.motion import CATALOG, CORD_RADIUS, DIVISIONS, RIG, ball_profile, contact_id, cross_mount_runs
from copycat.checks.ballcheck import audit_ball, inspect_surface
from copycat.physics.cord import anchor, arc
from copycat.physics.length import path_length
from copycat.physics.fingers import (audit, clearance_mm, contact_timeline, finger_report,
                                     hand_shell_penetrations, sampled_penetrations, segment_pairs)
from copycat.physics.surface import section, transport_normal, unit
from copycat.physics.torso import arm_torso_gap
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


def sweep(offset, clearance):
    """Minimize relative distance over each complete linear interpolation."""
    v = np.diff(offset, axis=0)
    u = np.clip(-(offset[:-1]*v).sum(1)/np.maximum((v*v).sum(1),1e-16),0,1)
    gap = np.linalg.norm(offset[:-1]+v*u[:,None],axis=1)-clearance
    j = int(gap.argmin())
    return dict(minClearanceMm=round(float(gap[j])*1000,3), between=[j,j+1],
                fraction=round(float(u[j]),6), reviewIntervals=np.flatnonzero(gap<0).tolist())


def weight_track(frames, ball_radius_m):
    centers = np.array([f["weight"] for f in frames])
    scores = [f.get("weightConfidence") for f in frames]
    radius = CATALOG["counterweight"]["diameterMm"]/2000

    return dict(**track_metrics(centers, scores),
                head=sweep(centers-np.array([f["body"][3:5] for f in frames]).mean(1), radius+RIG["headRadius"]),
                ball=sweep(centers-np.array([f["balls"][0] for f in frames]), radius+ball_radius_m))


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


def pose_proximity(body,hands):
    """Per-side pose observations, independent of cord clearance and acceptance."""
    palms,forearms = {},{}
    for side in "LR":
        hand = np.asarray(hands[side])
        palms[side] = clearance_mm(hand_lower_gaps(body,hand,side=side).min())
        forearms[side] = clearance_mm(forearm_lower_gaps(body,side).min())
    return dict(handLowerBodyClearanceMm=palms,forearmLowerBodyClearanceMm=forearms,
                handPairClearanceMm=clearance_mm(hand_pair_gap(hands["L"],hands["R"])),
                armTorsoClearanceMm={s:clearance_mm(arm_torso_gap(body,s)) for s in "LR"})


def source_frame(i, frame, radius):
    from copycat.physics.strands import contacts
    body = np.asarray(frame["body"])
    paths = [np.array([anchor(frame,k) for k in path]) for path in frame["strings"]]
    gaps = np.min([body_gaps(body,p)[0].min(1) for p in paths],axis=0)
    shell_hits = [hit for k,path in enumerate(paths)
                  for hit in hand_shell_penetrations(frame,path,frame["strings"][k],k)]
    overlaps = []
    for k,l,a,b,t,u,_,gap in contacts(paths):
        item = dict(cords=[k,l],segments=[a,b],penetrationMm=round(float(gap)*1000,3))
        # An axle visit is encoded at the centre. Its final contact curve
        # exists only after the player's groove projection.
        if min(t,1-t)<1e-8 and min(u,1-u)<1e-8:
            key = frame["strings"][k][a+round(t)]
            if isinstance(key,str) and key.startswith("Y") and key==frame["strings"][l][b+round(u)]:
                item["sharedAxle"] = key
        overlaps.append(item)
    return dict(frame=i, t=frame["t"], strandOverlaps=overlaps, armClearanceMm=round(float(gaps[:len(LIMBS)].min())*1000, 3),
                handShellPenetrations=shell_hits,
                unresolved=frame.get("unresolved"),
                cordLowerBodyClearanceMm=clearance_mm(gaps[LOWER_BODY].min()),
                cordTorsoClearanceMm=round(float(gaps[TORSO].min())*1000,3),
                cordNeckClearanceMm=round(float(gaps[-2])*1000,3),
                neckCrossingsMm=[nape_crossings(body,p) for p in paths],
                cordHeadClearanceMm=round(float(gaps[-1])*1000,3),
                ballHeadClearanceMm=ball_head_mm(body,np.asarray(frame["balls"]),radius),
                fingers=finger_report(frame),**pose_proximity(body,frame))


def support_pairs(first, second):
    """Pair visits in material order. A changing multiplicity is ambiguous."""
    def indices(path):
        groups = {}
        for node, entry in enumerate(path):
            if isinstance(entry, dict):
                groups.setdefault(contact_id(entry), []).append(node)
        return groups
    left, right = indices(first), indices(second)
    for digit in left | right:
        a, b = left.get(digit, []), right.get(digit, [])
        if a and b and len(a) != len(b):
            continue
        yield from zip_longest(a, b)


def support_turns(frames):
    """Flag changes over a quarter turn after removing the finger's swing."""
    def normal(frame, visit):
        joint = visit["joint"]
        center, axis = section(frame[joint[0]], joint, visit["along"])
        offset = visit["point"] - center
        return unit(offset - axis * (axis @ offset)), axis
    rows = []
    for i, (a, b) in enumerate(zip(frames, frames[1:])):
        for cord, (first, second) in enumerate(zip(a["strings"], b["strings"], strict=True)):
            for j, k in support_pairs(first, second):
                if j is None or k is None:
                    continue
                before, old_axis = normal(a, first[j])
                after, axis = normal(b, second[k])
                cosine = transport_normal(before, old_axis, axis) @ after
                if cosine < -1e-10:
                    rows.append(dict(between=[i, i+1], cord=cord, nodes=[j, k], layer=first[j]["layer"],
                                     joints=[first[j]["joint"], second[k]["joint"]],
                                     angleDeg=round(float(np.degrees(np.arccos(max(-1., cosine)))), 3)))
    return rows


def support_offsets(a, b, cord, u, drawn):
    """Probe the rendered cord at an estimated arc fraction, never the closest unrelated leg.

    At pickup/release only one source fraction exists. Changing slack and
    bearing arcs can shift the sample, so the offset is not a contact test.
    """
    first, second = a["strings"][cord], b["strings"][cord]
    pairs = list(support_pairs(first, second))
    if not pairs or len(drawn) < 2:
        return []
    def fractions(frame, path):
        s = arc(np.array([anchor(frame, node) for node in path]))
        return s / max(s[-1], 1e-12)
    left, right = fractions(a, first), fractions(b, second)
    s = arc(drawn)
    rows = []
    for j, k in pairs:
        visits = [path[n] for path, n in ((first, j), (second, k)) if n is not None]
        side = visits[0]["joint"][0]
        start, end = (int(v["joint"][1:]) + v["along"] for v in (visits[0], visits[-1]))
        station = start + u * (end - start)
        joint, along = side + str(int(station)), station % 1
        hand = (1-u)*np.asarray(a[side]) + u*np.asarray(b[side])
        center, _ = section(hand, joint, along)
        if j is None:
            state, fraction = "pickup", right[k]
        elif k is None:
            state, fraction = "release", left[j]
        else:
            state, fraction = "held", (1-u)*left[j] + u*right[k]
        point = np.array([np.interp(fraction*s[-1], s, x) for x in drawn.T])
        rows.append(dict(joint=joint, along=round(along, 6), layer=visits[0]["layer"], state=state, nodes=[j, k],
                         arcFraction=round(float(fraction), 6), offsetMm=((point-center)*1000).round(3).tolist()))
    return rows


def cord_pair(first, second):
    """Nearest rendered edges and transverse XY crossings in the first cord's order.

    Positive depth means cord 0 is closer to the camera. The order is a
    geometric observation only. Open curves need not be under tension.
    """
    a,b = (np.asarray(path,float).reshape(-1,3) for path in (first,second))
    da,db = np.diff(a,axis=0),np.diff(b,axis=0)
    # Skip the same zero-size links as scene.js, preserving viewer indices.
    ia,ib = (np.flatnonzero((v*v).sum(1)>=1e-16) for v in (da,db))
    if not len(ia) or not len(ib):
        return None

    def cross(x,y):
        return x[...,0]*y[...,1]-x[...,1]*y[...,0]

    eps = 1e-9
    nearest = np.inf
    crossings = []
    # A long bearing arc can generate many links. Bound the pair matrices.
    size = max(1,65536//len(ib))
    for start in range(0,len(ia),size):
        rows = ia[start:start+size]
        p,q = segment_pairs(a[rows],a[rows+1],b[ib],b[ib+1])
        distances = np.linalg.norm(p-q,axis=2)
        r,c = np.unravel_index(distances.argmin(),distances.shape)
        if distances[r,c]<nearest:
            nearest = float(distances[r,c])
            segments = [int(rows[r]),int(ib[c])]
            points = np.array([p[r,c],q[r,c]])

        x,y = da[rows,None],db[ib]
        delta = b[ib]-a[rows,None]
        det = cross(x,y)
        det[abs(det)<1e-18] = np.nan
        s,t = cross(delta,y)/det,cross(delta,x)/det
        # Half-open intervals count a crossing through a vertex only once.
        inside = (s>=-eps)&(s<1-eps)&(t>=-eps)&(t<1-eps)
        for r,c in zip(*np.nonzero(inside)):
            i,j = int(rows[r]),int(ib[c])
            u,v = float(s[r,c]),float(t[r,c])
            if u<=eps or v<=eps:
                # Exclude endpoints and tangencies. At a true crossing the
                # four incident rays alternate owners in a circular sweep.
                h = start+r
                if (u<=eps and h==0) or (v<=eps and c==0):
                    continue
                rays = np.array([-da[ia[h-1]] if u<=eps else -da[i], da[i],
                                 -db[ib[c-1]] if v<=eps else -db[j], db[j]])
                if np.any(np.linalg.norm(rays[:,:2],axis=1)<1e-12):
                    continue
                angles = np.arctan2(rays[:,1],rays[:,0])
                order = angles.argsort()
                if np.any(order//2 == np.roll(order//2,1)) or np.any(
                        np.diff(angles[order],append=angles[order[0]]+2*np.pi)<eps):
                    continue
            hit = a[i]+u*da[i]
            dz = hit[2]-(b[j,2]+v*db[j,2])
            crossings.append((i+u,j+v,dict(segments=[i,j],xyMm=(1000*hit[:2]).round(4).tolist(),
                             depthDeltaMm=round(float(1000*dz),6),
                             edgeDistanceMm=round(float(1000*distances[r,c]),6))))
    crossings.sort(key=lambda pair:pair[:2])
    rows = [row for _,_,row in crossings]
    alternates = any(l["depthDeltaMm"]*r["depthDeltaMm"]<0 for l,r in zip(rows,rows[1:]))
    return dict(centerDistanceMm=round(nearest*1000,6),clearanceMm=round((nearest-2*CORD_RADIUS)*1000,6),
                segments=segments,closestPointsMm=(1000*points).round(4).tolist(),crossingCount=len(rows),
                crossings=rows,depthAlternates=alternates)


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
    tracks = [sample(frames,queries,division=division,surface=True,cord=cord)
              for cord in range(len(frames[0]["strings"]))]
    for (i, j, t), items in zip(queries,zip(*tracks,strict=True),strict=True):
        a, b = frames[i], frames[j]
        u = items[0]["u"]
        body = (1-u)*np.asarray(a["body"]) + u*np.asarray(b["body"])
        balls = (1-u)*np.asarray(a["balls"])+u*np.asarray(b["balls"])
        hands = {side:(1-u)*np.asarray(a[side])+u*np.asarray(b[side]) for side in "LR"}
        proximity = pose_proximity(body,hands)
        if len(items)==2:
            pair = cord_pair(items[0]["surface"],items[1]["surface"])
            if pair is not None:
                pair["ballDepthDeltaMm"] = round(float(1000*(balls[0,2]-balls[1,2])),6)
        for cord,item in enumerate(items):
            gaps = body_gaps(body, np.asarray(item["path"]))[0].min(axis=1)
            drawn = np.asarray(item["surface"])
            surface = body_gaps(body,drawn)[0].min(axis=1) if len(drawn)>=2 else None
            clearances = []
            if surface is not None:
                for ball in range(len(balls)):
                    shell,bearing = inspect_surface(a,b,item,profile,ball)
                    clearances.append(dict(ball=ball,shellClearanceMm=round(shell*1000,3),
                                           bearingClearanceMm=round(bearing*1000,3)))
            row = dict(t=t, between=[i, j], fraction=u, cord=cord, length=item["length"],
                         supportOffsets=support_offsets(a,b,cord,u,drawn),
                         penetrations=sampled_penetrations(a,b,u,item["surface"],cord),
                         cordHandShellPenetrations=hand_shell_penetrations(hands,item["path"],a["strings"][cord],cord),
                         handShellPenetrations=hand_shell_penetrations(hands,drawn,a["strings"][cord],cord),
                         armClearanceMm=dict(zip(LIMBS, (gaps[:len(LIMBS)]*1000).round(3).tolist())),
                         cordLowerBodyClearanceMm=clearance_mm(gaps[LOWER_BODY].min()),
                         cordTorsoClearanceMm=round(float(gaps[TORSO].min())*1000,3),
                         cordNeckClearanceMm=round(float(gaps[-2])*1000,3),
                         surfaceLowerBodyClearanceMm=clearance_mm(surface[LOWER_BODY].min()) if surface is not None else None,
                         surfaceTorsoClearanceMm=round(float(surface[TORSO].min())*1000,3) if surface is not None else None,
                         surfaceNeckClearanceMm=round(float(surface[-2])*1000,3) if surface is not None else None,
                         surfaceNeckCrossingsMm=nape_crossings(body,drawn),
                         cordHeadClearanceMm=round(float(gaps[-1])*1000,3),
                         surfaceHeadClearanceMm=round(float(surface[-1])*1000,3) if surface is not None else None,
                         ballHeadClearanceMm=ball_head_mm(body,balls,radius),
                         ballClearances=clearances,
                         shellClearanceMm=min((c["shellClearanceMm"] for c in clearances),default=None),
                         bearingClearanceMm=min((c["bearingClearanceMm"] for c in clearances),default=None),
                         **proximity)
            if len(items)==2:
                row["cordPair"] = pair
            row["mountAnglesDeg"] = [round(float(np.degrees(v)),3) if v is not None else None
                                     for v in item["turns"]]
            if a.get("unresolved") is not None:
                def exposed(f):
                    return path_length(f, f["strings"][cord]) + f["unresolved"][cord]
                row["exposed"] = (1-u)*exposed(a) + u*exposed(b)
                row["unresolved"] = max(0., row["exposed"]-item["length"])
            if annotate:
                annotate(row, np.asarray(item["path"]), balls[cord])
            rows.append(row)
    return rows


def diagnose(clip, substeps=None, at=None, *, frames=None, annotate=None):
    spec = DIVISIONS[clip.division]
    if (substeps is not None or at) and not spec["surfacePlayback"]:
        raise ValueError(f"{clip.division} 不支持球槽绘制，请省略 --substeps 和 --at")
    if substeps is not None and not 2 <= substeps <= 128:
        raise ValueError("--substeps 须在 2 至 128 之间")
    if frames is None:
        frames = clip.model_dump()["frames"]
    player = player_checks(frames, at, division=clip.division, annotate=annotate)
    radius = ball_radius(clip.division)
    rows = [source_frame(i, f, radius) for i, f in enumerate(frames)]
    lower = {r["frame"]:r["cordLowerBodyClearanceMm"] for r in rows if r["cordLowerBodyClearanceMm"] is not None}
    report = dict(metrics(clip, frames), division=clip.division, source=clip.source,
                  ballTracks=[ball_track(frames, i) for i in range(len(frames[0]["balls"]))],
                  fingerTimeline=contact_timeline(frames),
                  supportTurns=support_turns(frames),
                  strandReview=[r["frame"] for r in rows if r["strandOverlaps"]],
                  penetrationReview=[r["frame"] for r in rows if r["fingers"]["penetrations"]],
                  handShellReview=[r["frame"] for r in rows if r["handShellPenetrations"]],
                  handPairReview=[r["frame"] for r in rows if r["handPairClearanceMm"]<0],
                  armTorsoReview=[r["frame"] for r in rows
                                  if any(v is not None and v<0 for v in r["armTorsoClearanceMm"].values())],
                  fingerReview=[r["frame"] for r in rows if r["fingers"]["nearMm"]],
                  otherStrandReview=[r["frame"] for r in rows if r["fingers"]["otherStrandNear"]],
                  minArmClearanceMm=min(r["armClearanceMm"] for r in rows),
                  minCordLowerBodyClearanceMm=min(lower.values(),default=None),
                  lowerBodyReview=[i for i,gap in lower.items() if gap<0],
                  minCordTorsoClearanceMm=min(r["cordTorsoClearanceMm"] for r in rows),
                  minCordNeckClearanceMm=min(r["cordNeckClearanceMm"] for r in rows),
                  minCordHeadClearanceMm=min(r["cordHeadClearanceMm"] for r in rows),
                  minBallHeadClearanceMm=min(r["ballHeadClearanceMm"] for r in rows), sourceFrames=rows)
    if spec["counterweight"]:
        report["weightTrack"] = weight_track(frames, radius)
    if spec.get("pairedCords"):
        report["crossMountRuns"] = cross_mount_runs(f["strings"] for f in frames)
    if spec["count"] == 2:
        balls = np.asarray([f["balls"] for f in frames])
        report["ballSweep"] = sweep(balls[:,0]-balls[:,1], 2*radius)
    if substeps is not None:
        report.update(substeps=substeps, subframes=audit(frames, clip.division, substeps),
                      ballSurface=audit_ball(frames, clip.division, substeps,
                                             cross_mounts=report.get("crossMountRuns", ())))
    if at:
        report["player"] = player
    return report
