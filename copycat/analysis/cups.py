"""Side-view cup pairs are evidence for an undirected image axis, never depth."""
from math import atan2, degrees, hypot

import cv2
import numpy as np

from copycat.motion import ball_profile


def cup_pair(image, ball, division, pixels_per_meter):
    """Look for two similarly sized, separated lobes around a measured centre."""
    x, y, confidence = ball
    profile = ball_profile(division)
    diameter = profile["diameter"] * pixels_per_meter / 1000
    width = profile["width"] * pixels_per_meter / 1000
    if confidence <= 0 or diameter < 8:
        return None
    r = int(np.ceil(diameter))
    left, top = round(x) - r, round(y) - r
    if min(left, top) < 0 or left + 2*r > image.shape[1] or top + 2*r > image.shape[0]:
        return None
    tile = image[top:top+2*r, left:left+2*r].astype(np.float32)
    background = np.median(np.concatenate([tile[0], tile[-1], tile[:,0], tile[:,-1]]), axis=0)
    contrast = np.linalg.norm(tile - background, axis=2)
    peak = np.percentile(contrast, 98)
    if peak < 45:
        return None
    # Reject single highlights, clipped trails and off-centre pairs. Changing
    # the threshold helps separate two cups bridged by the axle or a glint.
    for fraction in (.55, .7, .82):
        mask = (contrast > peak * fraction).astype(np.uint8)
        _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
        candidates = []
        for (u,v,w,h,area), center in zip(stats[1:], centers[1:]):
            center = center + [left, top]
            if (min(u,v) > 0 and max(u+w,v+h) < 2*r
                    and .035*diameter**2 <= area <= .55*diameter**2
                    and np.linalg.norm(center - [x,y]) < .7*width):
                candidates.append((area, center))
        if len(candidates) != 2:
            continue
        (a,p), (b,q) = candidates
        delta = q - p
        distance = np.linalg.norm(delta)
        if (min(a,b) < .4*max(a,b) or not .38*width <= distance <= 1.12*width
                or np.linalg.norm((p+q)/2 - [x,y]) > .18*diameter):
            continue
        # Positive angles point up in the unmirrored scene. Axle ends are interchangeable.
        angle = degrees(atan2(-delta[1], delta[0])) % 180
        return dict(centersPx=[p.round(2).tolist(), q.round(2).tolist()],
                    angleDeg=round(angle, 2) % 180)
    return None


def compare_cups(pairs, axes):
    """Keep image disagreements separate from calibrated-plan consistency."""
    rows = []
    for i, (pair, axis) in enumerate(zip(pairs, axes, strict=True)):
        if pair is None:
            continue
        x, y = axis[:2]
        error = None
        if hypot(x,y) > 1e-6:
            error = round(abs((degrees(atan2(y,x)) - pair["angleDeg"] + 90) % 180 - 90), 2)
        rows.append(dict(frame=i, **pair, errorDeg=error))
    # This is a review queue, not an acceptance threshold or pose confidence.
    return dict(measured=len(rows), samples=rows, reviewFrames=[
        row["frame"] for row in rows if row["errorDeg"] is None or row["errorDeg"] > 15
    ])
