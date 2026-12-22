"""Image-constrained particle dynamics for ordered, sliding strings.

Integrate in the camera plane (metres). Each particle's depth comes from the
support geometry. Never displace a named contact or use Z to correct length.
"""
import numpy as np

from copycat.physics.cord import Groove, anchor, arc
from copycat.motion import CORD_RADIUS, GEOMETRY, reference

# 7 mm finger capsule plus a small safety allowance and the physical cord.
FINGER_CLEARANCE = GEOMETRY["fingerGuardMm"]/1000+CORD_RADIUS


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


def length_gradient(p):
    edges = np.diff(p,axis=0)
    lengths = np.linalg.norm(edges,axis=1)
    unit = edges[:,:2]/np.maximum(lengths[:,None],1e-10)
    return lengths.sum(), -np.diff(unit,axis=0,prepend=[[0.,0.]],append=[[0.,0.]])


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


def motion_target(frames, i, index, s):
    """Time-centred Verlet constraint at fixed distances from the tie.

    A sliding support, a different mesh and a changing wound length need
    not move a material point. Only the overlapping *exposed* arc has
    neighbours on both sides of the time interval.
    """
    if not 0<i<len(frames)-1:
        return None
    t = frames[i]["t"]
    left,right = frames[i-1],frames[i+1]
    h,k = t-left["t"],right["t"]-t
    def at(f):
        p = np.array([anchor(f,key) for key in f["strings"][index]])
        a = arc(p)
        return np.stack([np.interp(s,a,v) for v in p[:,:2].T],axis=1),a[-1]
    prev,first = at(left)
    nxt,last = at(right)
    target = (k*prev+h*nxt)/(h+k)
    # Solving 2 * ((p+ - p)/k - (p - p-)/h)/(h+k) = g for p raises
    # the predicted point above its chord in a Y-up coordinate system.
    target[:,1] += .5*9.81*h*k
    return target,s<=min(first,last)


def settle(frames,index,budgets,locks,calibration,*,groove: Groove):
    """Fit the ridges first, then sweep both ways over the whole take."""
    records = {}
    # A side constraint selects an exit from deep arm penetration.
    # Let the swept arm projection handle those intervals and their two
    # bounding samples. An unconstrained XY average can invert the exit.
    arm_intervals = {i for a,b,*_ in (calibration or {}).get("armSide",[])
                     for i in range(max(0,a-1),min(len(frames),b+2))}
    for i,locked in locks.items():
        strokes,scale,hints = [],1,[]
        if calibration:
            marks = calibration.fit_observations[i]
            ball = np.array(calibration["ball"][i][:2])
            strokes = [np.asarray(line)-ball for line in marks["lines"]]
            hints = marks.get("lineHints", [])
            scale = calibration["pixelsPerMeter"]
        records[i] = strokes,scale,budgets[i],locked,hints
        if calibration:
            simulate(frames,i,index,*records[i],groove=groove)
    for order in (reversed(records),records):
        for i in order:
            if i not in arm_intervals:
                simulate(frames,i,index,*records[i],groove=groove,refine=True)


def simulate(frames, i, index, strokes, scale, budget, locked, hints=(), *, groove: Groove, refine=False):
    """Fit inertia, measured ridges and contact within the exposed length.

    A bending energy couples neighbours so an isolated measurement cannot
    move just one vertex. Use an implicit solve, with a Lagrange multiplier
    for total length. Material may slide through intermediate supports.
    """
    f = frames[i]
    adaptive = f.get("unresolved") is not None
    path = f["strings"][index]
    free = np.array([not isinstance(k,str) and j not in locked for j,k in enumerate(path)])
    if not free.any():
        return
    p = np.array([anchor(f,k) for k in path],float)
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
    forward = reverse = None
    if strokes:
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
    n = len(p)
    eye = np.eye(n)
    # Second differences only within spans, never across an attachment.
    interior = free[1:-1]
    bend = np.diff(eye,n=2,axis=0)[interior]
    elastic = (8 if refine else 3)*bend.T@bend
    # The initial image fit regularises *changes* to the measured bends.
    # In the temporal solves the cord itself resists curvature. A soft
    # stretch constraint limits local bunching while supports can slide.
    tether,measurement = (.3,6) if refine else (.09,1)
    if adaptive and strokes:
        # The prior contains authored bends as well as straight chords.
        # Resist pulling an unrelated strand onto a neighbouring ridge.
        tether,measurement = (1.,12) if refine else (.5,2)
    elif adaptive:
        tether = 1.5
    base = tether*eye+elastic
    rest_force = np.zeros_like(prior) if refine else elastic@rest[:,:2]
    if refine:
        stretch = np.diff(eye,axis=0)
        width = np.linalg.norm(stretch@rest[:,:2],axis=1)
        base += 16*stretch.T@stretch
        # Keep a collapsing, unsupported fold open. For equal neighbouring
        # edges a right-angle bend has chord sqrt(2) times the edge length.
        bridge = (eye[2:]-eye[:-2])[interior]
        gap = np.minimum(.042,np.sqrt(2)*np.minimum(width[1:],width[:-1])[interior])
    temporal = motion_target(frames,i,index,s) if refine else None
    for _ in range(7 if refine else 16):
        xy = p[:,:2]
        system = base.copy()
        force = tether*(prior-xy)+rest_force-elastic@xy
        if refine:
            edges = stretch@xy
            strain = width/np.maximum(1e-9,np.linalg.norm(edges,axis=1))-1
            force += 16*stretch.T@(edges*strain[:,None])
            span = bridge@xy
            length = np.linalg.norm(span,axis=1)
            active = length<gap
            if active.any():
                h = bridge[active]
                direction = span[active]/np.maximum(1e-8,length[active,None])
                force += 8*h.T@(direction*(gap-length)[active,None])
                system += 8*h.T@h
        if temporal is not None:
            target,visible = temporal
            diff = target-xy
            # Huber loss caps the impulse near a fast throw or remount.
            strength = 1.5*visible/np.maximum(1,np.linalg.norm(diff,axis=1)/.04)
            force += diff*strength[:,None]
            system += np.diag(strength)
        if strokes:
            # Observation -> cord. Use both ends of the hit segment. No
            # constraint joins two separate strokes across an occlusion.
            j,u,hit = closest(observed,xy[:-1],xy[1:],forward)
            weights = eye[j]*(1-u)+eye[j+1]*u
            pull = measurement*weights.T
            if hints:
                pull *= edge_weights[point_edges]
            force += pull@(observed-hit)
            system += pull@weights
            # The reverse pull fades outside the measured neighbourhood.
            nearest,_,near = closest(xy,a,b,reverse)
            strength = .65/(1+(np.linalg.norm(xy-near,axis=1)/.046)**4)
            if hints:
                strength *= edge_weights[nearest]
            if reverse is not None:
                strength[~reverse.any(axis=1)] = 0.
            force += (near-xy)*strength[:,None]
            system += np.diag(strength)
        push = finger_push(p,*bones)
        force += 4*push
        system += np.diag(4*np.any(push!=0,axis=1))
        length,gradient = length_gradient(p)
        g = gradient[free]
        sol = np.linalg.solve(system[free][:,free],np.hstack([force[free],g]))
        step,normal = sol[:,:2],sol[:,2:]
        residual = budget-length-(step*g).sum()
        # A cord can pull, but the unobserved remainder cannot push a
        # straight span into a buckle. Activate tension only at the limit.
        if not adaptive or residual < 0:
            step += normal*(residual/max(1e-12,(normal*g).sum()))
        xy[free] += .75*step
    # Slide the first free particle of a resolved entry edge into the
    # throat before removing length error. Never pull a remote guide or
    # the hidden return strand into the gap.
    mobile = guide_rim(p,path,free,f["axes"][index],budget,index,groove=groove,adaptive=adaptive)
    # A long edge crosses the same throat as a short one. Test its slope
    # even when the nearest free vertex is outside the cup envelope.
    incoming = [j for k,key in enumerate(path) if key==f"Y{index}"
                for j in (k-1,k+1) if 0<=j<n and mobile[j]]
    for _ in range(48):
        if incoming:
            p[incoming,2] = groove.throat_depth(p[incoming],f["balls"][index],f["axes"][index])
        length,gradient = length_gradient(p)
        if abs(length-budget)<1e-7 or (adaptive and length <= budget):
            f["strings"][index] = [point.round(7).tolist() if movable else key
                                   for point,movable,key in zip(p,free,path)]
            return
        g = gradient[mobile]
        normal = np.linalg.solve(system[mobile][:,mobile],g)
        p[mobile,:2] += normal*((budget-length)/max(1e-12,(normal*g).sum()))
    # At full extension the measured endpoints can use the entire budget.
    # Even the first throat guide may then be infeasible. Keep the input
    # solution (no in-place edits) and let surfaceCord route over the lip.
    # Only an already inextensible path is admissible as a fallback.
    if abs(s[-1]-budget)>1e-6 and not (adaptive and s[-1] <= budget):
        raise ValueError(f"第 {i} 帧绳长投影未收敛，请检查观测与固定点")
