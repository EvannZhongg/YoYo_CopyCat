"""Reconcile the estimated depth and guide positions with the available cord."""
import numpy as np

from copycat.physics.cord import Groove, anchor, arc, fit_trace
from copycat.checks.linecheck import compare_lines, line_targets, projection
from copycat.rig.skeleton import normalize


class ArmAnchor(tuple):
    """A sliding sleeve contact. Retain its identity for remeshing after reach fitting."""


def catch_volume(target, ball_xy, free):
    """Depth limit in the throwing finger's frame for an unwound short span."""
    diff = ball_xy-target[:,:2]
    reach2 = free**2-(diff*diff).sum(1)
    active = (free<.15) & (reach2>0)
    if not active.any():
        return None
    return np.c_[diff,np.sqrt(np.maximum(0,reach2))],active


def compress_guides(frame, budget, index=0):
    """Bring soft estimates within reach, preserving the ordered hard pins.

    Project along the gradient of total arc length. A series of points on
    a straight line has zero gradient, so only bends can absorb a mismatch.
    Arm clearance is resolved subsequently against the entire strand.
    """
    path = frame["strings"][index]
    free = np.array([not isinstance(k,str) for k in path])
    if not free.any():
        return
    xyz = np.array([anchor(frame,k) for k in path])
    if arc(xyz)[-1]<=budget:
        return
    for _ in range(32):
        direction = normalize(np.diff(xyz,axis=0))
        grad = -np.diff(direction,axis=0,prepend=[[0.,0.,0.]],append=[[0.,0.,0.]])[free]
        residual = arc(xyz)[-1]-budget
        if residual<0:
            break
        step = grad*((residual+.0001)/max(1e-12,(grad*grad).sum()))
        xyz[free] -= step/max(1,np.max(np.linalg.norm(step,axis=1))/.015)
    for j in np.flatnonzero(free):
        point = xyz[j].round(7).tolist()
        path[j] = ArmAnchor(point) if isinstance(path[j],ArmAnchor) else point


def fit_depth(frames, spec, bounds):
    """Find feasible depths near the occlusion solution for taut exposures.

    Visible guides have a strict projection tolerance. Only the axle Z
    changes during the search. Keep feasible samples fixed and diffuse
    corrections over adjacent exposures to avoid isolated depth spikes.
    """
    index = spec.index
    lower,upper = bounds
    traced, offsets = spec.traced, spec.offsets
    groove = Groove.for_division(spec["division"]) if traced else None
    budgets = spec.budgets
    z = np.array([f["balls"][index][2] for f in frames])
    correction = np.zeros(len(frames))
    crossings = {}
    for i,(f,budget) in enumerate(zip(frames,budgets)):
        route = spec.routes[i]
        path = f["strings"][index]
        # Sleeve marks are estimates on a moving arm. Like other guides they
        # may slide to meet the budget before swept arm clearance is solved.
        pins = [k for k in path if isinstance(k,str)]
        if i not in traced:
            crossings = {}
        if i not in traced and arc(np.array([anchor(f,k) for k in pins]))[-1]<=budget:
            continue

        def feasible(depth):
            nonlocal crossings
            g = dict(f,balls=f["balls"].copy(),strings=f["strings"].copy())
            g["balls"][index] = [*f["balls"][index][:2],depth]
            g["strings"][index] = path.copy()
            if i not in traced:
                return arc(np.array([anchor(g,k) for k in pins]))[-1]<=budget
            try:
                order = fit_trace(g,index,route,budget,traced[i],offsets.get(i),crossings,
                                  groove=groove,adaptive=spec["lengthMode"]=="adaptive")
            except ValueError:
                return False
            marks = spec.fit_observations[i]
            if marks["status"]=="visible":
                xy = projection(g,np.asarray(spec["ball"][i][:2]),spec["pixelsPerMeter"],index)
                errors,extra = compare_lines(xy,marks["lines"],marks["masks"],
                                             line_targets(g["strings"][index],xy,marks))
                if max(extra or 0.,*errors)>marks["limit"]:
                    return False
            crossings = order
            return True

        if feasible(z[i]):
            continue
        for dz in (sign*mm*.001 for mm in range(2,81,2) for sign in (1,-1)):
            depth = round(z[i]+dz,5)
            if lower[i]<=depth<=upper[i] and feasible(depth):
                correction[i] = dz
                break
        else:
            raise ValueError(f"第 {i} 帧球深度与绳长、可见线位或手部避让冲突")

    fixed = correction!=0
    fixed[list(traced)] = True
    for _ in range(12):
        prior = np.pad(correction,1,mode="edge")
        prediction = np.clip(.46*(prior[:-2]+prior[2:]),lower-z,upper-z)
        correction[~fixed] = prediction[~fixed]
    for i,f in enumerate(frames):
        f["balls"][index][2] = round(float(z[i]+correction[i]),5)
        if i not in traced and len(f["strings"])==1:
            compress_guides(f,budgets[i],index)
