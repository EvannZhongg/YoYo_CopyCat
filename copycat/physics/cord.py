"""One ordered material path per physical cord. Lengths are in metres."""
from dataclasses import dataclass

import numpy as np
from copycat.motion import CORD_RADIUS, DIVISIONS, GEOMETRY, ball_profile, resolve_node
from copycat.physics.factors import FactorGraph


@dataclass(frozen=True)
class Groove:
    """Entry geometry in metres for all cords in a single solve."""
    rim: float
    throat: float
    half_gap: float
    slot: float
    flare: float

    @classmethod
    def for_division(cls, division):
        profile = ball_profile(division)
        radius, half_width, half_gap = (profile[k]/2000 for k in ("diameter","width","gap"))
        margin = GEOMETRY["grooveMarginMm"]/1000
        ratio = GEOMETRY["throatRatio"]
        run = radius*(profile["wallMidRatio"]-ratio)
        rise = half_width*GEOMETRY["wallMidWidthRatio"]-half_gap
        slot = half_gap-CORD_RADIUS-margin
        if run <= 0 or slot < 0 or rise < 0:
            raise ValueError(f"{division} 球槽尺寸无法容纳绳径和进槽余量，请检查球型参数")
        # Match the wall slope in web/groove.js. Free particles need an
        # extra stand-off at the lip before the rendered surface wrap.
        return cls(rim=radius+CORD_RADIUS+.001, throat=radius*ratio+margin,
                   half_gap=half_gap, slot=slot, flare=min(GEOMETRY["maxFlareSlope"],rise/run))

    def throat_depth(self, points, center, normal):
        """Closest camera Z in the entry cone, at measured X,Y.

        |n.v| <= slope * |v - n(n.v)|. At grazing camera angles a change in
        depth alone cannot guarantee entry. Leave those cases to surfaceCord.
        """
        n = np.asarray(normal)
        v = points-center
        slope = self.slot/self.throat
        c = slope**2/(1+slope**2)
        a = n[2]**2-c
        if a <= 1e-8:
            return points[:,2]
        b = v[:,:2] @ n[:2]
        half = np.sqrt(c*(b*b+a*(v[:,:2]**2).sum(1)))/a
        mid = center[2]-n[2]*b/a
        return np.clip(points[:,2],mid-half,mid+half)


def anchor(frame,key):
    return np.asarray(resolve_node(frame.get("L"), frame.get("R"), frame.get("balls"),
                                   frame.get("weight"), key))


def arc(points):
    return np.r_[0.,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]


def segment_distance(point,a,b):
    d = b-a
    return np.linalg.norm(point-a-d*np.clip((point-a)@d/max(1e-12,d@d),0.,1.))


def track_contacts(frames,index,budget):
    """Decode direct -> finger -> axle in time, even through missing detections.

    The per-frame classifier supplies observations, never a change of binding.
    No switch on a blurred observation or without a second supporting frame.
    The previous state must also be able to reach the proposed contact.
    """
    root = frames[0]["strings"][index][0]
    finger = ("L" if root[0]=="R" else "R")+"7"
    axle = "Y"+str(index)
    routes = [[root,axle],[root,finger,axle],[root,axle,finger,axle]]
    observations = np.array([routes.index(f["strings"][index]) for f in frames])
    scores = np.array([f["confidence"][index] for f in frames])
    valid = scores>=.6
    parents = []
    for i,f in enumerate(frames):
        r,h,y = [anchor(f,k) for k in (root,finger,axle)]
        rh,ry,hy = [np.linalg.norm(x) for x in (r-h,r-y,h-y)]
        feasible = np.array([ry,rh+hy,ry+2*hy])<=budget+1e-9
        costs = np.abs(np.arange(3,dtype=float)-observations[i])*(scores[i] if valid[i] else 0.)
        costs[~feasible] = np.inf
        if not i:
            best = costs+np.array([0.,.6,1.2])
            continue
        change = np.full((3,3),np.inf)
        np.fill_diagonal(change,0.)
        if valid[i]:
            # A swept contact can fall between two exposures. Test the closest
            # approach on that interval rather than a single 2D overlap.
            prev = [anchor(frames[i-1],k) for k in (root,finger,axle)]
            distances = np.array([np.inf,np.inf])
            for u in (0.,.25,.5,.75,1.):
                a,b,c = [p+(q-p)*u for p,q in zip(prev,(r,h,y))]
                distances = np.minimum(distances,[segment_distance(b,a,c),segment_distance(c,a,b)])
            for j,dist in enumerate(distances):
                for src,dst in ((j,j+1),(j+1,j)):
                    if dist<.055 and observations[i]==dst and i+1<len(frames) and (
                            valid[i+1] and observations[i+1]==dst):
                        change[src,dst] = .8+dist*8
        trial = best[:,None]+change
        parents.append(trial.argmin(0))
        best = costs+trial.min(0)
    if not np.isfinite(best).any():
        raise ValueError("球与系绳手的距离超过绳长，请复核标定")
    state = best.argmin()
    for i in range(len(frames)-1,-1,-1):
        frames[i]["strings"][index] = routes[state].copy()
        if i:
            state = parents[i-1][state]


def separate_crossings(points, order, route, floating, junctions, center, axis, previous, groove):
    """Separate two distinct strands at an interior image crossing.

    Project the signed depth difference on the free guides. Repeated
    landmarks share a single variable, and explicit depth pins never move.
    Keep the previous over/under order while both edges remain visible.
    """
    edges = points[order, :2]
    starts = edges[:-1]
    directions = np.diff(edges,axis=0)
    rows = []
    for i,j in zip(*np.triu_indices(len(starts),2)):
        a,b = directions[i],directions[j]
        det = a[0]*b[1]-a[1]*b[0]
        if abs(det)<1e-10:
            continue
        x,y = starts[j]-starts[i]
        u,v = (x*b[1]-y*b[0])/det,(x*a[1]-y*a[0])/det
        if not (1e-5<u<1-1e-5 and 1e-5<v<1-1e-5):
            continue
        ids = [i,i+1,j,j+1]
        key = tuple(route[k] for k in ids)
        if len(set(key))<4:
            continue
        row = np.zeros(len(points))
        row[order[ids]] = [1-u,u,v-1,-v]
        sign = previous.get(key,1 if row@points[:,2]>=0 else -1)
        rows.append((key,sign,sign*row))
    for _ in range(6):
        changed = False
        for _,_,row in rows:
            g = row*floating
            for _ in range(len(junctions)+1):
                amount = 2*CORD_RADIUS+.0002-row@points[:,2]
                if amount<=1e-7 or g@g<1e-8:
                    break
                points[:,2] += g*(amount/(g@g))
                changed = True
                if not junctions:
                    break
                z = groove.throat_depth(points[junctions],center,axis)
                # Only free depth variables can provide the remainder
                # after an incoming guide hits the bearing cone.
                blocked = np.asarray(junctions)[z!=points[junctions,2]]
                points[junctions,2] = z
                if not len(blocked):
                    break
                g[blocked] = 0
        if not changed:
            break
    return {key:sign for key,sign,_ in rows}


def fit_trace(frame, index, route, budget, tolerance, axial_offsets=None, previous=None,
              *, groove: Groove, adaptive=False):
    """Project a measured polyline onto the inextensible cord constraint.

    Each named bend has one unknown XY even if visited twice. A crossing
    inside two edges has no such constraint. References stay fixed. Solve
    the minimum-slope depth field on the resulting network, independently
    of the length residual. On a simple span this is arc interpolation.
    """
    path = frame["strings"][index]
    if len(path) != len(route) or not isinstance(path[0],str) or (
            not isinstance(path[-1],str) and route[-1] != "FREE"):
        raise ValueError("实测绳路须保留材料两端，不能包含自动曲线")
    names = list(dict.fromkeys(route))
    order = np.array([names.index(k) for k in route])
    first = [route.index(k) for k in names]
    nodes = [path[i] for i in first]
    free = np.array([not isinstance(k, str) for k in nodes])
    if route[-1] == "FREE":
        free[order[-1]] = False
    points = np.array([anchor(frame,k) for k in nodes], float)
    floating = free.copy()
    for name,offset in (axial_offsets or {}).items():
        if name not in names or not free[names.index(name)] or not np.isfinite(offset):
            raise ValueError("球槽附近的深度标定应指定本帧自由导向点")
        j = names.index(name)
        points[j,2] = frame["balls"][index][2]+offset/1000
        floating[j] = False
    observed = points[:,:2].copy()
    # Incidence matrix accumulates all visits to a junction in the same
    # column. Repeated passes through an axle remain distinct in the output.
    edges = np.diff(np.eye(len(names))[order], axis=0)
    # A shared junction leading directly into the bearing must satisfy
    # both visits at once. Do not move measured depth pins or named hands.
    adjacent = {j for i,k in enumerate(route) if k==f"Y{index}"
                for j in (i-1,i+1) if 0<=j<len(route)}
    junctions = sorted({int(order[j]) for j in adjacent
                        if floating[order[j]] and route.count(route[j])>1})
    for _ in range(24):
        widths = np.linalg.norm(edges @ points[:,:2], axis=1)
        lap = edges.T @ (edges / np.maximum(widths[:,None], 1e-8))
        points[floating,2] = np.linalg.solve(lap[floating][:,floating],
                                    -lap[floating][:,~floating] @ points[~floating,2])
        if junctions:
            incoming = points[junctions]
            z = groove.throat_depth(incoming,frame["balls"][index],frame["axes"][index])
            active = np.asarray(junctions)[z != incoming[:,2]]
            if len(active):
                points[junctions,2] = z
                rest = floating.copy()
                rest[active] = False
                points[rest,2] = np.linalg.solve(lap[rest][:,rest], -lap[rest][:,~rest] @ points[~rest,2])
        crossings = separate_crossings(points,order,route,floating,junctions,
                                       frame["balls"][index],frame["axes"][index] if junctions else None,
                                       previous or {},groove)
        path_points = points[order]
        error = budget - arc(path_points)[-1]
        if abs(error) < 1e-7 or (adaptive and error >= 0):
            if np.linalg.norm(points[:,:2]-observed,axis=1).max() <= tolerance:
                frame["strings"][index] = [
                    points[j].round(7).tolist() if free[j] else nodes[j] for j in order]
                return crossings
            break
        # A measured junction contributes one positional prior, while
        # every visit contributes both incident edges to material length.
        graph = FactorGraph(path_points,free[order],dims=2,labels=order)
        graph.add("tracking",graph.nodes[first],np.zeros_like(observed))
        points += graph.step(budget,adaptive)[first]
    raise ValueError(f'{frame["t"]:.3f} 秒的实测绳路无法在像素容差内满足绳长，请复核接触点')


# Number of inserted nodes per edge during the forearm-to-axle transfer.
TRANSFER_SAMPLES = np.array([11,2,5,6,1,1,6])


def transfer_pins(event, frame):
    """Follow the wrist intercept. At release the two sleeve guides and
    all samples between the tie and axle lie on one outgoing chord.
    """
    pickup = int((TRANSFER_SAMPLES[:3]+1).sum())
    return range(pickup+1) if frame==event["release"] else (pickup,)


def finger_return(frame, index, side, groove: Groove):
    """Resolve a marked axle -> finger -> axle turn in the groove plane.

    The two visits to the axle are material endpoints of this span. Keep
    the measured finger (or its release guide) between them, with separate
    exits on either side of the pad. An unconstrained guide between equal
    endpoints would otherwise be solved twice along the very same line.
    """
    axle, tip, end = frame["strings"][index][-3:]
    if axle != f"Y{index}" or end != axle or side not in (-1, 1):
        raise ValueError("绕指回股应从同一球轴出发并返回，方向为 ±1")
    center = anchor(frame, axle)
    axis = np.asarray(frame["axes"][index])
    point = anchor(frame, tip)
    span = point-center
    depth = span@axis
    radial = span-depth*axis
    reach = np.linalg.norm(radial)
    if reach <= groove.rim:
        raise ValueError(f'{frame["t"]:.3f} 秒绕指点位于杯缘投影内，请复核指位或单独描线')
    along = radial/reach
    across = side*np.cross(axis, along)
    # Leave an axial lane available for the other visit at the throat.
    inner = np.clip(depth*groove.throat/reach, -groove.slot/2, groove.slot/2)
    limit = groove.slot + groove.flare*(groove.rim-groove.throat)
    outer = np.clip(depth*groove.rim/reach, -limit, limit)
    pad = min(.008, (reach-groove.rim)/2)

    def guide(radius, height, offset):
        return (center + radius*along + height*axis + offset*across).round(7).tolist()

    def leg(sign):
        tangent = point - pad*span/np.linalg.norm(span) + sign*pad*across
        return [guide(groove.throat, inner, sign*groove.throat*.15),
                guide(groove.rim, outer, sign*groove.rim*.15), tangent.round(7).tolist()]

    return [axle, *leg(1), tip, *reversed(leg(-1)), end]


def fit_return(frame, index, budget, side, *, groove: Groove, adaptive=False, pin_guides=False):
    """Reserve the full return length before distributing the remaining slack."""
    tail = finger_return(frame, index, side, groove)
    used = arc(np.array([anchor(frame, k) for k in tail]))[-1]
    prefix = frame["strings"][index][:-2]
    if len(prefix)+len(tail)-1 > 64:
        raise ValueError("绕指后绳路超过 64 个节点")
    # Fit only the prefix, but keep the complete chain for the subsequent
    # dynamics pass so it can match the preceding frame by material length.
    head = dict(frame, strings=[prefix])
    locked = fit_slack(head, 0, budget-used, reserve=len(tail)-1, adaptive=adaptive,
                       pin_guides=pin_guides)
    start = len(head["strings"][0])-1
    frame["strings"][index] = head["strings"][0] + tail[1:]
    locked.update(range(start, start+len(tail)))
    return locked


INTERLOCK_PROFILE = ((-4,3),(-.5,2.4),(.5,1.25),(.5,-1.25),(-.5,-2.4),(-4,-3))


class FoldPoint(tuple):
    """All samples of both returns at one interlock share one translation."""
    def __new__(cls, point, group):
        obj = super().__new__(cls,point)
        obj.group = group
        return obj


def interlock(frame, marks):
    """Thread two returns through each other at an explicitly observed fold.

    The central segments run in perpendicular planes and touch at a distance
    of one cord diameter. Their ends pass on opposite sides of the other
    return. Keep these samples fixed through remeshing and material fitting.
    """
    paths = frame["strings"]
    bends = [[], []]
    for group,(stations, upper_front) in enumerate(marks):
        center = np.mean([path[j] for path,j in zip(paths,stations,strict=True)],axis=0)
        side = 1 if anchor(frame,paths[0][0])[0] <= anchor(frame,paths[1][0])[0] else -1
        for k,j in enumerate(stations):
            hand = 1 if k==0 else -1
            across = np.array([side*hand,0.,0.])
            transverse = np.array([0.,-hand,-1. if upper_front=="R" else 1.])/np.sqrt(2.)
            # Dimensions in cord diameters. A straight throat keeps the
            # tubes tangent even though the surrounding turn is polygonal.
            arc = [FoldPoint((center+2*CORD_RADIUS*(u*across+v*transverse)).round(9),group)
                   for u,v in INTERLOCK_PROFILE]
            bends[k].append((j,arc))
    for path, turns in zip(paths,bends,strict=True):
        for j,arc in sorted(turns,reverse=True):
            path[j:j+1] = arc


def fit_slack(frame,index,budget,transfer=False,reserve=0,*,free_swing=False,
              adaptive=False, straight=(), pin_guides=False):
    """Remesh evidence without adding slack unless exact length was requested."""
    path = frame["strings"][index]
    points = np.array([anchor(frame,k) for k in path])
    s = arc(points)
    if s[-1]>budget+.000001:
        raise ValueError(f'{frame["t"]:.3f} 秒的接触路径长 {s[-1]:.3f} 米，超过可用绳长')
    if budget-s[-1]<1e-7 or (adaptive and len(path)+reserve == 64):
        return set(range(len(path)))
    # Independent smoothing must not separate a measured crossing in the
    # image. Keep the observed vertices, leaving the added samples free.
    pinned = [j for j,k in enumerate(path) if j in (0,len(path)-1)
              or isinstance(k,(str,tuple)) or transfer or (adaptive and pin_guides)]
    samples = min(32,64-len(path)-reserve)
    if samples<1 or s[-1]<1e-8:
        raise ValueError("缺少可用的自由绳段，请复核标定")
    widths = np.diff(s)
    # Do not insert extra material inside the contact throat. Preserve
    # its tuple markers until the finger surface solve has finished.
    preserve = (str,tuple) if pin_guides else str
    if pin_guides and any(isinstance(p,tuple) for p in path):
        widths = widths.copy()
        for j in range(len(widths)):
            if isinstance(path[j],tuple) and isinstance(path[j+1],tuple):
                widths[j] = 0.
        if widths.sum()<1e-8:
            raise ValueError("穿套点两侧缺少可用绳段")
        share = widths/widths.sum()*samples
    else:
        share = widths/s[-1]*samples
    extra = np.floor(share).astype(int)
    extra[np.argsort(extra-share)[:samples-extra.sum()]] += 1
    if transfer:
        extra = TRANSFER_SAMPLES
    positions = [points[0]]
    locked = {0}
    labels = [path[0]]
    refs = [j for j,k in enumerate(path) if isinstance(k,str) or j == len(path)-1]
    protected = {refs[n] for n in straight if refs[n+1] == refs[n]+1}
    offsets = [np.zeros(2)]
    for first,last in zip(pinned,pinned[1:]):
        span = s[last]-s[first]
        chord = points[last,:2]-points[first,:2]
        # The projected departure from the chord records a visible whip or
        # loop. Grow that existing curve before adding gravitational sag.
        fractions = (s[first:last+1]-s[first])/max(span,1e-12)
        curve = points[first:last+1,:2]-points[first,:2]-fractions[:,None]*chord
        observed = np.linalg.norm(curve,axis=1).max()>.025
        # A vertical taut strand barely sags. Distribute free length mostly
        # over horizontal spans, keeping the sliding forearm contact clear.
        weight = .08*span+.92*abs(chord[0])
        # A purely vertical parabola retraces itself when both ends lie
        # on the same vertical line. Seed a small, continuous lateral
        # swing for unobserved spans so the fold has two distinct legs.
        swing = .18*max(0.,1-2*abs(chord[0])/max(span,1e-12))**2 if free_swing else 0.
        if transfer and first<3:
            weight = 0.
        for j in range(first,last):
            for k in range(1,extra[j]+2):
                t = k/(extra[j]+1)
                p = points[j]+(points[j+1]-points[j])*t
                positions.append(p)
                if j in protected or (transfer and j<3) or (k==extra[j]+1 and j+1 in pinned):
                    locked.add(len(positions)-1)
                labels.append(path[j+1] if k==extra[j]+1 else None)
                if adaptive or j in protected:
                    offsets.append(np.zeros(2))
                    continue
                u = (s[j]-s[first]+t*widths[j])/max(span,1e-12)
                if observed:
                    offsets.append(2*(p[:2]-points[first,:2]-u*chord))
                else:
                    offsets.append(weight*np.array([swing*np.sin(2*np.pi*u),-4*u*(1-u)]))
    positions,offsets = np.array(positions),np.array(offsets)
    if adaptive:
        frame["strings"][index] = [k if isinstance(k,preserve) else p
                                   for k,p in zip(labels,positions.round(7).tolist())]
        return locked
    base = np.diff(positions,axis=0)
    delta = np.diff(offsets,axis=0)
    capacity = np.linalg.norm(delta,axis=1).sum()
    if capacity<1e-9:
        raise ValueError("无法在观测平面拟合绳长，请复核接触点")
    lo,hi = 0.,(budget+s[-1])/capacity
    for _ in range(27):
        mid = (lo+hi)/2
        xy = base[:,:2]+mid*delta
        length = np.sqrt((xy*xy).sum(1)+base[:,2]**2).sum()
        if length<budget:
            lo = mid
        else:
            hi = mid
    positions[:,:2] += hi*offsets
    frame["strings"][index] = [k if isinstance(k,preserve) else p
                               for k,p in zip(labels,positions.round(7).tolist())]
    return locked


def phase_schedule(frames,index,budget,calibration):
    """Phase describes the interval ending at this sample. Wound is in metres."""
    n = len(frames)
    tags = ["normal"]*n
    wound = np.zeros(n)
    if calibration:
        keys = calibration.get("phases",[[0,"normal",0.]])
        for j,(start,phase,value) in enumerate(keys):
            if not 0<=start<n or (not j and start!=0) or (j and start<=keys[j-1][0]):
                raise ValueError("收放绳关键帧须从零开始且递增")
            if phase not in ("throw","normal","return") or not 0<=value<budget:
                raise ValueError("无效的收放绳状态或卷绕量")
            if j:
                prior = keys[j-1][0]
                previous = keys[j-1][2]
                if ((phase == "normal" and value != previous) or (phase == "throw" and value > previous)
                        or (phase == "return" and value < previous)):
                    raise ValueError(f"第 {start} 帧卷绕量与 {phase} 状态冲突")
                tags[prior+1:start+1] = [phase]*(start-prior)
                wound[prior:start+1] = np.linspace(keys[j-1][2],value,start-prior+1)
            else:
                tags[0] = phase
            wound[start:] = value
        return tags,wound
    # Only a sustained, directly visible excursion from/to a close catch
    # at a clip boundary qualifies. A short inner swing never changes phase.
    for reverse,phase in [(False,"throw"),(True,"return")]:
        order = list(range(n))
        if reverse:
            order.reverse()
        reach = []
        for i in order:
            f = frames[i]
            route = f["strings"][index]
            if len(route)!=2 or f["confidence"][index]<.6:
                break
            distance = np.linalg.norm(anchor(f,route[0])-anchor(f,route[-1]))
            if (not reach and distance>.14) or (reach and distance<reach[-1]-.025):
                break
            reach.append(distance)
            if distance>=budget*.85:
                break
        if len(reach)<4 or reach[-1]<budget*.85:
            continue
        # The fully extended pose supplies the remaining release distance.
        released = np.maximum.accumulate(reach)
        released += (budget-released[-1])*np.linspace(0,1,len(reach))
        for j,i in enumerate(order[:len(reach)]):
            if reverse and j==len(reach)-1:
                continue
            tags[i] = phase
            wound[i] = max(0.,budget-released[j])
    return tags,wound


def constrain(frames,division,calibration=None,*,length_mode=None,cord_lengths=None,
              refine_hands=False):
    """Fit the tracking mesh, then resolve all ten fingers before export."""
    from copycat.physics.surface import solve_surfaces
    from copycat.physics.length import path_length, validate_options
    validate_options(division,length_mode,cord_lengths)
    if not DIVISIONS[division]["lengthSolver"]:
        for index in range(len(frames[0]["strings"])):
            solve_surfaces(frames,index)
        return
    adaptive = (calibration["lengthMode"] if calibration else length_mode or "adaptive") == "adaptive"
    from copycat.physics.strands import solve_strands
    if calibration:
        for i,marks in enumerate(calibration.interlocks):
            if marks:
                # The common turn must be reachable by BOTH materials before
                # allocating slack. Fixed lengths are upper bounds at this stage.
                solve_strands(frames[i],[r.budgets[i] for r in calibration.ropes],True,folds_only=True)
    totals = _fit_material(frames,division,calibration,adaptive,cord_lengths)
    if refine_hands:
        from copycat.physics.fingers import articulate
        articulate(frames, division)
    inferred = adaptive and calibration is None and not cord_lengths
    for index,total in enumerate(totals):
        wound = np.array([f["wound"][index] for f in frames])
        solve_surfaces(frames,index,None if inferred else total-wound,
                       calibration=calibration.ropes[index] if calibration else None,adaptive=adaptive)
    for i,frame in enumerate(frames):
        limits = [None if inferred else total-frame["wound"][k] for k,total in enumerate(totals)]
        solve_strands(frame,limits,adaptive,division=division,
                      plans=calibration.ropes if calibration else (),frame_index=i)
    for index,total in enumerate(totals):
        wound = np.array([f["wound"][index] for f in frames])
        if adaptive:
            used = wound+[path_length(f,f["strings"][index]) for f in frames]
            if inferred:
                total = max(used)
            for f,rest in zip(frames,total-used):
                f["unresolved"][index] = round(max(0.,float(rest)),7)


def _fit_material(frames,division,calibration,adaptive,cord_lengths):
    from copycat.physics.length import candidate_limit, path_length, track_freehand
    groove = Groove.for_division(division)
    spec = DIVISIONS[division]
    freehand = spec["counterweight"]
    plans = calibration.ropes if calibration else None
    shared = bool(plans and len(plans)>1)
    totals = []
    for f in frames:
        f["phase"],f["wound"] = [],[]
        if adaptive:
            f["unresolved"] = [0.] * len(f["strings"])
        else:
            f.pop("unresolved",None)
    for index in range(len(frames[0]["strings"])):
        plan = plans[index] if plans else None
        if plan is None:
            budget = (cord_lengths[index % len(cord_lengths)] if cord_lengths
                      else candidate_limit(frames,index))
            if freehand:
                track_freehand(frames,budget)
            elif not spec["freeEnd"]:
                track_contacts(frames,index,budget)
            if not cord_lengths:
                # Discard the allowance for proposed mounts rejected by the
                # sequence decoder. Length is independent for each cord.
                budget = max(path_length(f, f["strings"][index]) for f in frames)
            if freehand or spec["freeEnd"]:
                tags, wound = ["normal"]*len(frames), np.zeros(len(frames))
            else:
                tags, wound = phase_schedule(frames,index,budget,None)
        else:
            budget = plan["cordLength"]
            tags, wound = plan.tags, plan.wound
        totals.append(budget)
        fixed = {}
        crossings = {}
        locked_by_frame = {}
        for i,f in enumerate(frames):
            f["phase"].append(tags[i])
            f["wound"].append(round(float(wound[i]),6))
            if plan and i in plan.traced:
                crossings = fit_trace(f,index,plan.routes[i],budget-wound[i],plan.traced[i],plan.offsets.get(i),
                                      crossings,groove=groove,adaptive=adaptive)
                fixed[i] = range(len(f["strings"][index]))
                continue
            crossings = {}
            transfer = calibration and i in plan.transfers
            try:
                if plan and i in plan.returns:
                    _, side = plan.returns[i]
                    locked = fit_return(f,index,budget-wound[i],side,groove=groove,adaptive=adaptive,
                                        pin_guides=shared)
                else:
                    straight = set(plan.straight.get(i, ())) if calibration else set()
                    if adaptive and calibration and not transfer:
                        from copycat.checks.straight import match_straight
                        straight.update(match_straight(f,plan,i))
                    locked = fit_slack(f,index,budget-wound[i],transfer,
                                       free_swing=plan is None,
                                       adaptive=adaptive,straight=straight,
                                       pin_guides=shared)
            except ValueError as exc:
                raise ValueError(f"第 {i} 帧第 {index+1} 根绳 {exc}") from exc
            if calibration and (i in plan.returns or i in plan.straight):
                fixed[i] = locked
            locked_by_frame[i] = locked
        from copycat.physics.dynamics import settle
        from copycat.physics.armcord import BodyProjectionError, clear_body, project
        budgets = budget-wound
        settle(frames, index, budgets, locked_by_frame, plan, groove=groove)
        if calibration:
            for e in plan.get("armTransfers",[]):
                for i in range(e["lift"],e["release"]+1):
                    fixed[i] = transfer_pins(e,i)
            if shared:
                fixed.update(locked_by_frame)
            clear_body(frames,plan,fixed,index=index,budgets=budgets if adaptive else None)
        else:
            for i,f in enumerate(frames):
                try:
                    project(f,locked_by_frame[i],index=index,budget=budgets[i] if adaptive else None)
                except BodyProjectionError:
                    # With no annotated wrap side a noisy pose can put a
                    # fixed contact inside an arm. Keep the last solution
                    # at the observed ball and hand locations in that case.
                    continue
        if adaptive:
            for i,f in enumerate(frames):
                rest = budgets[i] - path_length(f,f["strings"][index])
                if rest < -1e-6:
                    raise ValueError(f"第 {i} 帧绳路超过放出预算，请复核长度和接触")
                f["unresolved"][index] = round(max(0.,float(rest)),7)
    return totals
