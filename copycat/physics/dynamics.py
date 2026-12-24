"""Image-constrained particle dynamics for ordered, sliding strings.

Integrate in the camera plane (metres). Each particle's depth comes from the
support geometry. Never displace a named contact or use Z to correct length.
"""
import numpy as np

from copycat.physics.cord import Groove, anchor, arc
from copycat.physics.factors import FactorGraph
from copycat.motion import CORD_RADIUS, GEOMETRY, contact_id, reference

# 7 mm finger capsule plus a small safety allowance and the physical cord.
FINGER_CLEARANCE = GEOMETRY["fingerGuardMm"]/1000+CORD_RADIUS
# Residuals in metres. Start a joint solve before the robust loss saturates.
WINDOW_ERROR = .015
HUBER_DISTANCE = .04


def closest(points, a, b, allowed=None):
    """Return segment indices, barycentric coordinates and closest points."""
    v = b-a
    rel = points[:,None]-a
    u = np.clip(np.einsum("nmd,md->nm",rel,v)/np.maximum(1e-12,(v*v).sum(1)),0,1)
    diff = rel-u[:,:,None]*v
    distances = np.einsum("nmd,nmd->nm",diff,diff)
    if allowed is not None:
        distances[~allowed] = np.inf
    j = distances.argmin(1)
    t = u[np.arange(len(j)),j,None]
    return j,t,a[j]+v[j]*t


def digits(frame):
    """Three phalanx capsules per digit. Keep fingers and hands separate."""
    bones = np.array([frame[k][1:] for k in ("L","R")]).reshape(10,4,3)
    return bones[:,:-1].reshape(-1,3),bones[:,1:].reshape(-1,3)


def finger_push(points, a, b, radius=FINGER_CLEARANCE):
    # Soft guard for free particles in the image-space prior. The final
    # surface solve fits the contact arcs and checks entire segments.
    _,_,near = closest(points,a,b)
    diff = points-near
    required = np.sqrt(np.maximum(0,radius**2-diff[:,2]**2))
    norm = np.linalg.norm(diff[:,:2],axis=1)
    direction = diff[:,:2]/np.maximum(1e-9,norm[:,None])
    direction[norm<1e-9] = [1,0]
    return direction*np.maximum(0,required-norm)[:,None]


def material(frame, fractions, index):
    xyz = np.array([anchor(frame,k) for k in frame["strings"][index]])
    s = arc(xyz)
    return np.stack([np.interp(fractions*s[-1],s,v) for v in xyz[:,:2].T],axis=1)


def predict(history, fractions, dt, index=0):
    """Damped Verlet step on equal material coordinates across remeshing."""
    last = history[-1]
    position = material(last,fractions,index)
    if len(history)>1:
        prev = history[-2]
        velocity = (position-material(prev,fractions,index))/(last["t"]-prev["t"])
        position += np.exp(-5*dt)*dt*velocity
    position[:,1] -= 9.81*dt*dt
    return position


def guide_rim(p, path, free, axis, budget, index=0, *, groove: Groove, adaptive=False):
    """Route steep, well-sampled free spans over the lip of the cup.

    A strand approaching from behind cannot go straight down the axle.
    Reserve two particles at the throat and the rim when the rest of
    the cord can accommodate that detour. Keep measured supports fixed.
    """
    mobile = free.copy()
    axis = np.asarray(axis)
    for i,key in enumerate(path):
        if key!=f"Y{index}":
            continue
        for step in (-1,1):
            ids = i+step*np.arange(1,4)
            if not np.all((ids>=0)&(ids<len(path))) or not mobile[ids].all():
                continue
            offsets = p[ids]-p[i]
            z = offsets@axis
            radial = offsets-z[:,None]*axis
            r = np.linalg.norm(radial,axis=1)
            if r[0]>=groove.rim or r[1]>=groove.rim or abs(z[1])<groove.half_gap:
                continue
            # The first particle can lie inside the hub. Take the direction
            # further out to avoid a 180 degree reversal from sub-mm noise.
            d = radial.sum(0)
            if np.linalg.norm(d)<1e-6:
                continue
            d /= np.linalg.norm(d)
            # On a short, densely sampled leg forcing the second particle
            # to the lip can send the third straight back into the cup.
            # Leave that local surface wrap to the bearing renderer.
            if adaptive and radial[2] @ d < groove.rim:
                continue
            side = np.sign(z[1])
            a,b,_ = ids
            proposal = p.copy()
            proposal[a] = p[i]+groove.throat*d+min(.0008,groove.slot)*side*axis
            proposal[b] = p[i]+groove.rim*d+min(abs(z[1]),.009)*side*axis
            # With all other depths fixed, the shortest remaining length
            # follows straight XY chords parameterized by absolute Z travel.
            trial = mobile.copy()
            trial[[a,b]] = False
            at = np.flatnonzero(~trial)
            dz = np.r_[0.,np.cumsum(abs(np.diff(proposal[:,2])))]
            chords = np.diff(np.c_[proposal[at,:2],dz[at]],axis=0)
            if np.linalg.norm(chords,axis=1).sum() < budget-.002:
                p[[a,b]] = proposal[[a,b]]
                mobile = trial
    return mobile


def _sample(points, s):
    """Linear material interpolation, with the same weights for positions and Jacobians."""
    a = arc(points)
    j = np.searchsorted(a,s,side="right").clip(1,len(a)-1)
    u = np.clip((s-a[j-1])/np.maximum(1e-12,a[j]-a[j-1]),0,1)
    rows = np.zeros((len(s),len(a)))
    rows[np.arange(len(s)),j-1] = 1-u
    rows[np.arange(len(s)),j] = u
    return rows,s<=a[-1]


def _stencil(frames, i, s, left, right):
    t = frames[i]["t"]
    h,k = t-frames[i-1]["t"],frames[i+1]["t"]-t
    a,first = _sample(left,s)
    b,last = _sample(right,s)
    a *= k/(h+k)
    b *= h/(h+k)
    target = a@left[:,:2]+b@right[:,:2]
    # Solving the nonuniform second difference for p raises the
    # predicted point above its chord in a Y-up coordinate system.
    target[:,1] += .5*9.81*h*k
    return target,first & last,a,b


def _points(frame,index):
    return np.array([anchor(frame,key) for key in frame["strings"][index]],float)


def motion_target(frames, i, index, s):
    """Time-centred Verlet constraint on the overlapping exposed arc."""
    if not 0<i<len(frames)-1:
        return None
    return _stencil(frames,i,s,_points(frames[i-1],index),_points(frames[i+1],index))[:2]


def _inertia(graph,rows,diff,visible):
    # IRLS gives a bounded impulse at a fast remount. Include the constant
    # term of the Huber loss when comparing different linearizations.
    distance = np.linalg.norm(diff,axis=1)
    weight = 1.5*visible/np.maximum(1,distance/HUBER_DISTANCE)
    graph.add("inertia",rows,diff,weight)
    tail = HUBER_DISTANCE*np.maximum(0,distance-HUBER_DISTANCE)
    graph.loss["inertia"] += float((1.5*visible*tail).sum())


def _ridges(f,index,marks,ball,scale):
    """Prepare the same held-in stroke samples for all sweeps and windows."""
    if not marks["lines"]:
        return None
    path = f["strings"][index]
    hints = marks.get("lineHints", [])
    strokes = [np.asarray(line)-ball for line in marks["lines"]]
    forward = reverse = None
    # Strokes are measured relative to the ball even in a free flight.
    center = f["balls"][index][:2]
    lines = [np.asarray(line)/[scale,-scale]+center for line in strokes]
    a,b = (np.concatenate([line[part] for line in lines])
           for part in (slice(None,-1),slice(1,None)))
    chunks = [np.linspace(x,y,2+int(np.linalg.norm(x-y)*scale/5)) for x,y in zip(a,b)]
    observed = np.concatenate(chunks)
    if hints:
        # Match both directions within a material visit. Every observed
        # edge and all of its samples inherit the same weight and span.
        edges = np.repeat(np.arange(len(lines)),[len(line)-1 for line in lines])
        edge_weights = np.array([h.get("weight",1.) for h in hints])[edges]
        point_edges = np.repeat(np.arange(len(edges)),list(map(len,chunks)))
        if any("span" in h for h in hints):
            spans = np.array([h.get("span",-1) for h in hints])[edges]
            path_spans = np.cumsum([reference(k) is not None for k in path])-1
            reverse = (spans == -1) | (path_spans[:,None] == spans)
            forward = reverse[:-1,point_edges].T

    def add(graph,nodes,xy,measurement):
        j,u,hit = closest(observed,xy[:-1],xy[1:],forward)
        rows = nodes[j]*(1-u)+nodes[j+1]*u
        weight = measurement*edge_weights[point_edges] if hints else measurement
        graph.add("image_to_cord",rows,observed-hit,weight)
        nearest,_,near = closest(xy,a,b,reverse)
        strength = .65/(1+(np.linalg.norm(xy-near,axis=1)/.046)**4)
        if hints:
            strength *= edge_weights[nearest]
        if reverse is not None:
            strength[~reverse.any(axis=1)] = 0.
        graph.add("cord_to_image",nodes,near-xy,strength)
    return add


def _shape(graph,nodes,xy,free,prior,rest,adaptive,ridges,refine):
    interior = free[1:-1]
    tether,measurement = (.3,6) if refine else (.09,1)
    if adaptive and ridges:
        tether,measurement = (1.,12) if refine else (.5,2)
    elif adaptive:
        tether = 1.5
    if refine:
        widths = np.linalg.norm(np.diff(rest[:,:2],axis=0),axis=1)
        gap = np.minimum(.042,np.sqrt(2)*np.minimum(widths[1:],widths[:-1])[interior])
    graph.add("tracking",nodes,prior-xy,tether)
    # Only the initial fit preserves curvature of the measured bends.
    bend = np.diff(nodes,n=2,axis=0)[interior]
    residual = np.diff(-xy if refine else rest[:,:2]-xy,n=2,axis=0)[interior]
    graph.add("bend",bend,residual,8 if refine else 3)
    if refine:
        edges = np.diff(xy,axis=0)
        strain = widths/np.maximum(1e-9,np.linalg.norm(edges,axis=1))-1
        graph.add("stretch",np.diff(nodes,axis=0),edges*strain[:,None],16)
        span = (xy[2:]-xy[:-2])[interior]
        length = np.linalg.norm(span,axis=1)
        active = length<gap
        if active.any():
            bridge = (nodes[2:]-nodes[:-2])[interior][active]
            direction = span[active]/np.maximum(1e-8,length[active,None])
            graph.add("fold",bridge,direction*(gap-length)[active,None],8)
    if ridges:
        ridges(graph,nodes,xy,measurement)


def settle(frames,index,budgets,locks,calibration,*,groove: Groove):
    """Seed with the image fit and two sweeps, then revisit local conflicts jointly."""
    records = {}
    # A side constraint selects an exit from deep arm penetration.
    # Let the swept arm projection handle those intervals and their two
    # bounding samples. An unconstrained XY average can invert the exit.
    arm_intervals = {i for a,b,*_ in (calibration or {}).get("armSide",[])
                     for i in range(max(0,a-1),min(len(frames),b+2))}
    directed = arm_intervals | calibration.rope.transfers if calibration else arm_intervals
    for i,locked in sorted(locks.items()):
        path = frames[i]["strings"][index]
        free = np.array([reference(k) is None and j not in locked for j,k in enumerate(path)])
        if not free.any():
            continue
        ridges = None
        if calibration:
            ridges = _ridges(frames[i],index,calibration.fit_observations[i],
                             np.asarray(calibration["ball"][i][:2]),calibration["pixelsPerMeter"])
            simulate(frames,i,index,ridges,budgets[i],free,groove=groove,directed=i in directed)
        if i not in arm_intervals:
            records[i] = ridges,free
    mobile = {}
    for order in (reversed(records),records):
        for i in order:
            ridges,free = records[i]
            mobile[i] = simulate(frames,i,index,ridges,budgets[i],free,
                                 groove=groove,refine=True,directed=i in directed)
    joint = {i:(ridges,mobile[i]) for i,(ridges,_) in records.items()
             if i not in directed and mobile[i].any()}
    if len(frames)>=3 and joint:
        _refine_windows(frames,index,budgets,joint,groove)
    if calibration and joint and frames[0].get("unresolved") is not None:
        from copycat.physics.transition import fit_transitions
        fit_transitions(frames,index,budgets,calibration,records,groove)


def simulate(frames, i, index, ridges, budget, free, *,
             groove: Groove, refine=False, directed=False):
    """Fit inertia, measured ridges and contact within the exposed length.

    A bending energy couples neighbours so an isolated measurement cannot
    move just one vertex. Use an implicit solve, with a Lagrange multiplier
    for total length. Material may slide through intermediate supports.
    """
    f = frames[i]
    adaptive = f.get("unresolved") is not None
    path = f["strings"][index]
    p = _points(f,index)
    rest = p.copy()
    s = arc(p)
    if i and not refine:
        dt = f["t"]-frames[i-1]["t"]
        target = predict(frames[max(0,i-2):i],s/s[-1],dt,index)
        move = target-p[:,:2]
        # Limit the influence of a previous exposure during fast remounts.
        movement = move/np.maximum(1,np.linalg.norm(move,axis=1,keepdims=True)/.045)
        p[free,:2] += .12*movement[free]
    prior = p[:,:2].copy()
    bones = digits(f)
    temporal = motion_target(frames,i,index,s) if refine else None
    # Keep one tangent plane per close edge for this image fit. Only
    # XY is free here. The 3-D pass relinearises full shells and chooses
    # the exit side of deep crossings with annotated arm directions.
    obstacles = None
    if "body" in f and not directed:
        from copycat.physics.armcord import environment_gaps
        clearance,along,direction = environment_gaps(np.asarray(f["body"]),p,f,path)
        row,col = np.nonzero(clearance<.003)
        if len(col):
            t = along[row,col]
            normal = direction[row,col]
            obstacles = p.copy(),col,t,normal,clearance[row,col]
    for _ in range(7 if refine else 16):
        xy = p[:,:2]
        graph = FactorGraph(p,free,dims=2)
        nodes = graph.nodes
        _shape(graph,nodes,xy,free,prior,rest,adaptive,ridges,refine)
        if temporal is not None:
            target,visible = temporal
            _inertia(graph,nodes,target-xy,visible)
        push = finger_push(p,*bones)
        graph.add("finger",nodes,push,4*np.any(push!=0,axis=1))
        if obstacles is not None:
            origin,col,t,normal,distance = obstacles
            move = p-origin
            shift = (1-t[:,None])*move[col]+t[:,None]*move[col+1]
            graph.contacts("body",col,t,normal,-distance-(shift*normal).sum(1),weight=4.)
        p += .75*graph.step(budget,adaptive)
    # Slide the first free particle of a resolved entry edge into the
    # throat before removing length error. Never pull a remote guide or
    # the hidden return strand into the gap.
    mobile = guide_rim(p,path,free,f["axes"][index],budget,index,groove=groove,adaptive=adaptive)
    remaining = mobile[free]
    if _project(p,f,index,budget,mobile,graph.info[np.ix_(remaining,remaining)],groove):
        f["strings"][index] = _path(p,free,path)
        return mobile
    # At full extension the measured endpoints can use the entire budget.
    # Even the first throat guide may then be infeasible. Keep the input
    # solution (no in-place edits) and let surfaceCord route over the lip.
    # Only an already inextensible path is admissible as a fallback.
    if abs(s[-1]-budget)>1e-6 and not (adaptive and s[-1] <= budget):
        raise ValueError(f"第 {i} 帧绳长投影未收敛，请检查观测与固定点")
    return np.zeros_like(free)


def _path(p,free,path):
    return [point.round(7).tolist() if movable else key for point,movable,key in zip(p,free,path)]


def _project(p,f,index,budget,mobile,info,groove):
    path = f["strings"][index]
    adaptive = f.get("unresolved") is not None
    # A long edge crosses the same throat as a short one. Test its slope
    # even when the nearest free vertex is outside the cup envelope.
    incoming = [j for k,key in enumerate(path) if key==f"Y{index}"
                for j in (k-1,k+1) if 0<=j<len(p) and mobile[j]]
    # Condition the same quadratic metric on the newly fixed rim knots.
    projection = FactorGraph(p,mobile,dims=2)
    projection.info = info
    for _ in range(48):
        if incoming:
            p[incoming,2] = groove.throat_depth(p[incoming],f["balls"][index],f["axes"][index])
        length = arc(p)[-1]
        if abs(length-budget)<1e-7 or (adaptive and length <= budget):
            return True
        p += projection.step(budget,adaptive)
    return False


def _clearances(f,index,p):
    from copycat.physics.armcord import environment_gaps
    from copycat.physics.fingers import unloaded_distances
    path = f["strings"][index]
    body = environment_gaps(np.asarray(f["body"]),p,f,path) if "body" in f else None
    return unloaded_distances(f,path,p),body


def _window_graph(frames,index,paths,sections,records,rest):
    """One column per mobile knot across the window, no edges between frames."""
    from copycat.physics.fingers import finger_factors
    graph = FactorGraph(np.vstack([paths[i] for i in sections]),
                        np.concatenate([records[i][1] for i in sections]),dims=2)
    nodes = {i:graph.nodes[section] for i,section in sections.items()}
    for i,section in sections.items():
        f,p = frames[i],paths[i]
        ridges,free = records[i]
        _shape(graph,nodes[i],p[:,:2],free,rest[i][:,:2],rest[i],
               f.get("unresolved") is not None,ridges,True)
        # A short chord incident on a support sets the tangent for the
        # subsequent surface wrap. Preserve its direction during smoothing.
        edges = np.diff(rest[i],axis=0)
        incident = (free[1:] != free[:-1]) & (np.linalg.norm(edges,axis=1)<.04)
        if incident.any():
            graph.add("tangent",np.diff(nodes[i],axis=0)[incident],
                      np.diff(rest[i][:,:2]-p[:,:2],axis=0)[incident],16.)
        fingers,body = _clearances(f,index,p)
        finger_factors(graph,fingers,weight=40.,margin=.001,offset=section.start)
        if body is not None:
            gaps,u,normal = body
            r,c = np.nonzero(gaps<.003)
            graph.contacts("body",section.start+c,u[r,c],normal[r,c],-gaps[r,c],weight=40.)

    # Include triplets centred just outside the window. Otherwise a step
    # could improve the interior at the cost of a kink across either seam.
    centers = {i+d for i in sections for d in (-1,0,1) if 0<i+d<len(frames)-1}
    for i in sorted(centers):
        p = paths[i]
        target,visible,a,b = _stencil(frames,i,arc(p),paths[i-1],paths[i+1])
        rows = np.zeros((len(p),graph.nodes.shape[1]))
        if i in nodes:
            rows += nodes[i]
        if i-1 in nodes:
            rows -= a@nodes[i-1]
        if i+1 in nodes:
            rows -= b@nodes[i+1]
        _inertia(graph,rows,target-p[:,:2],visible)
    return graph


def _solve_window(frames,index,budgets,paths,records,rest,center,alternative,groove):
    sections = {}
    size = 0
    for i in range(center-1,center+2):
        if i in records:
            sections[i] = slice(size,size+len(paths[i]))
            size += len(paths[i])
    limits = [(s,budgets[i],frames[i].get("unresolved") is not None) for i,s in sections.items()]

    def linearize(points):
        return _window_graph(frames,index,points,sections,records,rest)

    def reversals(p):
        edges = np.diff(p,axis=0)
        return (edges[:-1]*edges[1:]).sum(axis=1)<0

    def project(points,graph):
        for i,s in sections.items():
            free = records[i][1]
            active = graph.nodes[s].any(axis=0)
            info = graph.info[np.ix_(active,active)]
            p = points[i]
            if not _project(p,frames[i],index,budgets[i],free,info,groove):
                return False
            p[free] = p[free].round(7)
            error = arc(p)[-1]-budgets[i]
            if error>1e-6 or (frames[i].get("unresolved") is None and error < -1e-6):
                return False
            # Do not trade an acceleration spike for a new local fold.
            if (free[1:-1] & reversals(p) & ~reversals(current[i])).any():
                return False
        return True

    # A triplet centred just outside the window needs one more fixed sample.
    current = {i:paths[i] for i in range(max(0,center-3),min(len(frames),center+4))}
    graph = linearize(current)
    best = initial = sum(graph.loss.values())
    # A taut two-leg bend can have two disconnected feasible positions.
    # A local linearization on the wrong side cannot reach the other one.
    if alternative is not None:
        trial = current.copy()
        trial.update({i:current[i].copy() for i in sections})
        trial[center] = alternative
        if project(trial,graph):
            candidate = linearize(trial)
            cost = sum(candidate.loss.values())
            if cost<best:
                current,graph,best = trial,candidate,cost
    for _ in range(5):
        delta = graph.solve(limits)
        peak = np.linalg.norm(delta,axis=1).max()
        if peak<1e-6:
            break
        scale = min(.75,.015/peak)
        for _ in range(3):
            trial = current.copy()
            trial.update({i:current[i]+scale*delta[s] for i,s in sections.items()})
            if project(trial,graph):
                candidate = linearize(trial)
                cost = sum(candidate.loss.values())
                if cost<best-1e-12:
                    current,graph,best = trial,candidate,cost
                    break
            scale *= .5
        else:
            break
    if best<initial:
        for i in sections:
            paths[i] = current[i]
            f = frames[i]
            f["strings"][index] = _path(paths[i],records[i][1],f["strings"][index])


def _refine_windows(frames,index,budgets,records,groove):
    """Slide a three-exposure solve over conflicts, keeping authored exits fixed."""
    paths = {i:_points(f,index) for i,f in enumerate(frames)}
    # All overlapping windows use the same tracking and strain priors.
    rest = paths.copy()
    contacts = [tuple(contact_id(k) for k in f["strings"][index] if reference(k)) for f in frames]
    for i in range(1,len(frames)-1):
        if i not in records:
            continue
        ridges,free = records[i]
        p = paths[i]
        target,visible,_,_ = _stencil(frames,i,arc(p),paths[i-1],paths[i+1])
        common = free & visible
        error = np.linalg.norm((target-p[:,:2])[common],axis=1).max(initial=0.)
        missing = ridges is None and all(j in records and records[j][0] for j in (i-1,i+1))
        # With unresolved slack, an apparent material jump alone cannot
        # contradict a measured strand. Still include it as a variable for
        # neighbouring gaps or when the measured shape intersects a shell.
        measured = ridges is not None and frames[i].get("unresolved") is not None
        if not missing and (measured or error<WINDOW_ERROR):
            fingers,body = _clearances(frames[i],index,p)
            edges = free[:-1] | free[1:]
            if not any((gap[0][:,edges]<-.001).any() for gap in (fingers,body) if gap is not None):
                continue
        alternative = None
        if ridges is None and error>HUBER_DISTANCE and contacts[i-1]==contacts[i]==contacts[i+1]:
            alternative = p.copy()
            alternative[common,:2] = target[common]
        _solve_window(frames,index,budgets,paths,records,rest,i,alternative,groove)
