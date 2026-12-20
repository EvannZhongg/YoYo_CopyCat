"""One ordered material path per physical cord. Lengths are in metres."""
import numpy as np


def anchor(frame,key):
    if not isinstance(key,str):
        return np.asarray(key)
    if key=="CW":
        return np.asarray(frame["weight"])
    if key[0]=="Y":
        return np.asarray(frame["balls"][int(key[1:])])
    return np.asarray(frame[key[0]][int(key[1:])])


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
        feasible = np.array([ry,rh+hy,ry+2*hy])<=budget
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


def fit_trace(frame, index, route, budget, tolerance, axial_offsets=None):
    """Project a measured polyline onto the inextensible cord constraint.

    Each named bend has one unknown XY even if visited twice. A crossing
    inside two edges has no such constraint. References stay fixed. Solve
    the minimum-slope depth field on the resulting network, independently
    of the length residual. On a simple span this is arc interpolation.
    """
    path = frame["strings"][index]
    if len(path) != len(route) or not all(isinstance(path[j], str) for j in (0,-1)):
        raise ValueError("实测绳路须从固定端到球轴，不能包含自动曲线")
    names = list(dict.fromkeys(route))
    order = np.array([names.index(k) for k in route])
    nodes = [path[route.index(k)] for k in names]
    free = np.array([not isinstance(k, str) for k in nodes])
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
    for _ in range(16):
        widths = np.linalg.norm(edges @ points[:,:2], axis=1)
        lap = edges.T @ (edges / np.maximum(widths[:,None], 1e-8))
        points[floating,2] = np.linalg.solve(lap[floating][:,floating],
                                    -lap[floating][:,~floating] @ points[~floating,2])
        segments = edges @ points
        lengths = np.linalg.norm(segments, axis=1)
        error = budget - lengths.sum()
        if abs(error) < 1e-7:
            if np.linalg.norm(points[:,:2]-observed,axis=1).max() <= tolerance:
                frame["strings"][index] = [
                    points[j].round(7).tolist() if free[j] else nodes[j] for j in order]
                return
            break
        gradient = edges[:,free].T @ (segments[:,:2] / np.maximum(lengths[:,None],1e-8))
        points[free,:2] += gradient * (error / max(1e-12, (gradient**2).sum()))
    raise ValueError(f'{frame["t"]:.3f} 秒的实测绳路无法在像素容差内满足绳长，请复核接触点')


# Number of inserted nodes per edge during the forearm-to-axle transfer.
TRANSFER_SAMPLES = np.array([11,2,5,6,1,1,6])


def fit_slack(frame,index,budget,transfer=False,arm=False):
    """Keep Z on the observed segments. Only the image plane can absorb slack."""
    path = frame["strings"][index]
    points = np.array([anchor(frame,k) for k in path])
    s = arc(points)
    if s[-1]>budget+.00001:
        raise ValueError(f'{frame["t"]:.3f} 秒的接触路径长 {s[-1]:.3f} 米，超过可用绳长')
    if budget-s[-1]<.00001:
        return set(range(len(path)))
    pinned = [j for j,k in enumerate(path) if j in (0,len(path)-1)
              or isinstance(k,(str,tuple)) or transfer or (arm and j==1)]
    samples = min(32,64-len(path))
    if samples<1 or s[-1]<1e-8:
        raise ValueError("缺少可用的自由绳段，请复核标定")
    widths = np.diff(s)
    share = widths/s[-1]*samples
    extra = np.floor(share).astype(int)
    extra[np.argsort(extra-share)[:samples-extra.sum()]] += 1
    if transfer:
        extra = TRANSFER_SAMPLES
    positions = [points[0]]
    locked = {0}
    labels = [path[0]]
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
        if transfer and first<3:
            weight = 0.
        for j in range(first,last):
            for k in range(1,extra[j]+2):
                t = k/(extra[j]+1)
                p = points[j]+(points[j+1]-points[j])*t
                positions.append(p)
                if (transfer and j<3) or (k==extra[j]+1 and j+1 in pinned):
                    locked.add(len(positions)-1)
                labels.append(path[j+1] if k==extra[j]+1 else None)
                u = (s[j]-s[first]+t*widths[j])/max(span,1e-12)
                if observed:
                    offsets.append(2*(p[:2]-points[first,:2]-u*chord))
                else:
                    offsets.append(np.array([0.,-weight*4*u*(1-u)]))
    positions,offsets = np.array(positions),np.array(offsets)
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
    frame["strings"][index] = [k if isinstance(k,str) else p
                               for k,p in zip(labels,positions.round(6).tolist())]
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


def constrain(frames,division,calibration=None):
    if division not in ("1A","3A"):
        return
    for f in frames:
        f["phase"],f["wound"] = [],[]
    for index in range(len(frames[0]["strings"])):
        if calibration is None:
            reach = max(np.linalg.norm(anchor(f,f["strings"][index][0])-f["balls"][index])
                        for f in frames)
            budget = max(1.12,reach)
            track_contacts(frames,index,budget)
        else:
            budget = float(calibration["cordLength"])
        tags,wound = phase_schedule(frames,index,budget,calibration)
        routes = dict(calibration["routes"]) if calibration else {}
        traced = {}
        if calibration:
            for start,stop,pixels in calibration.get("traced",[]):
                if not 0<=start<=stop<len(frames) or pixels<=0:
                    raise ValueError("无效的实测绳路范围或像素容差")
                traced.update(dict.fromkeys(range(start,stop+1),pixels/calibration["pixelsPerMeter"]))
        route = []
        offsets = dict(calibration.get("guideDepthMm",[])) if calibration else {}
        if not offsets.keys()<=traced.keys():
            raise ValueError("球槽导向点深度需在实测绳路范围内")
        for i,f in enumerate(frames):
            f["phase"].append(tags[i])
            f["wound"].append(round(float(wound[i]),6))
            if i in routes:
                route = routes[i].split()
            if i in traced:
                fit_trace(f,index,route,budget-wound[i],traced[i],offsets.get(i))
                continue
            transfer = calibration and any(e["start"]<=i<=e["release"]
                                          for e in calibration.get("armTransfers",[]))
            locked = fit_slack(f,index,budget-wound[i],transfer,"arm" in route)
            if calibration:
                from dynamics import simulate
                marks = calibration["observations"][i]
                ball = np.array(calibration["ball"][i][:2])
                strokes = [np.asarray(line)-ball for line in marks["lines"]]
                simulate(frames,i,strokes,calibration["pixelsPerMeter"],budget-wound[i],locked)
        if calibration:
            from armcord import clear_arms
            # Preserve measured junctions and the outer tangent / wrist
            # intercept from the lift until the outgoing strand is straight.
            fixed = {i:range(len(frames[i]["strings"][index])) for i in traced}
            outer,pickup = np.cumsum(TRANSFER_SAMPLES+1)[1:3]
            for e in calibration.get("armTransfers",[]):
                for i in range(e["lift"],e["release"]+1):
                    fixed[i] = (outer,pickup)
            clear_arms(frames,calibration,fixed)
