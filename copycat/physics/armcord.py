"""Swept cord clearance against the articulated body."""
import numpy as np
from copycat.physics.cord import anchor, arc
from copycat.physics.factors import FactorGraph
from copycat.playback import sample
from copycat.physics.torso import chest_frame, chest_gaps
from copycat.motion import CORD_RADIUS, GEOMETRY, RIG

# Tapered capsules enclose the rendered shells and wrist bands.
# Include the visible cord radius (scene.js), even on the outer bend.
RADII = np.array(RIG["armGuardRadii"]*2+[[RIG["neckRadius"]]*2])+CORD_RADIUS
WRAP_SEGMENTS = 6
WRIST_SEGMENTS = RIG["wristSegments"]
LIMBS = ("LUpperArm","LForearm","RUpperArm","RForearm")


def wrist_arc(body,side,along,entry,exit_angle):
    """Material-ordered contact on a moving, tapered forearm, in degrees."""
    j = 7+"LR".index(side)
    elbow,wrist = np.asarray(body)[[j,j+2]]
    axis = wrist-elbow
    right = np.cross([0.,1.,0.],axis)
    if np.linalg.norm(right)<1e-8:
        raise ValueError("前臂竖直或长度为零，无法确定绕腕起始方向")
    right /= np.linalg.norm(right)
    up = np.cross(axis/np.linalg.norm(axis),right)
    center = wrist-along*axis
    angles = np.radians(np.linspace(entry,exit_angle,WRIST_SEGMENTS+1))[:,None]
    # Keep even the inside of each chord outside the collision capsule.
    radius = np.interp(along,[0.,1.],RADII[1,::-1])
    radius = (radius+.004)/np.cos((angles[-1,0]-angles[0,0])/(2*WRIST_SEGMENTS))
    return center+radius*(np.cos(angles)*right+np.sin(angles)*up)


def neck_frame(body):
    base = body[5:7].mean(0)
    axis = body[3:5].mean(0)-base
    length = np.linalg.norm(axis)
    rear = np.cross(axis,body[5]-body[6])
    if np.linalg.norm(rear)<1e-8:
        return None
    rear /= np.linalg.norm(rear)
    up = axis/length
    lateral = np.cross(rear,up)
    return base,length,up,rear,lateral


def nape_arc(body,entry,lift):
    """Route from one shoulder side to the other around the back of the neck."""
    basis = neck_frame(body)
    if basis is None:
        raise ValueError("无法由肩膀和双耳确定后颈方向")
    base,length,up,rear,lateral = basis
    # Clear both the neck and the lower hemisphere of the head, including
    # the chord between adjacent samples. Lower the arc as the chin drops.
    height = min(.068,max(.032,length-.106))
    height += (length-height)*min(1.,2*lift)
    angle = np.pi*max(0.,lift-.5)
    direction = np.cos(angle)*rear+np.sin(angle)*up
    pad = CORD_RADIUS+.006
    radius = max(RIG["neckRadius"]+pad,
                 np.sqrt(max(0.,(RIG["headRadius"]+pad)**2-(length-height)**2)))
    extent = np.pi/2+np.radians(33)*max(0.,1-2*lift)
    angles = np.linspace(-extent,extent,WRAP_SEGMENTS+1)[:,None]
    if entry=="L":
        angles = -angles
    return base+height*up+radius/np.cos(extent/WRAP_SEGMENTS)*(np.cos(angles)*direction+np.sin(angles)*lateral)


def elbow_arc(body,side,entry):
    """Loop around the visible outside of a bent elbow, in material order."""
    j = 7 if side=="L" else 8
    center = body[j]
    outward = center-(body[j-2]+body[j+2])/2
    outward[2] = 0
    if np.linalg.norm(outward)<1e-8:
        raise ValueError("无法由肩肘腕确定肘外侧")
    outward /= np.linalg.norm(outward)
    angles = np.radians(np.linspace(-25,90,WRAP_SEGMENTS+1))[:,None]
    if entry=="front":
        angles = -angles
    radius = (RADII[1,0]+.005)/np.cos(np.pi/(2*WRAP_SEGMENTS))
    return center+radius*(np.cos(angles)*outward+np.sin(angles)*[0.,0.,1.])


def thigh_arc(body, side, entry, along):
    """Lower semicircle around a lifted thigh, in material order."""
    hip = 11 if side == "L" else 12
    axis = body[hip+2]-body[hip]
    center = body[hip]+along*axis
    lateral = np.cross([0.,1.,0.],axis)
    if np.linalg.norm(lateral) < 1e-6:
        raise ValueError("大腿竖直，无法确定膝下绕行方向")
    lateral /= np.linalg.norm(lateral)
    down = np.cross(lateral,axis)/np.linalg.norm(axis)
    if entry == "R":
        lateral = -lateral
    angles = np.linspace(0,np.pi,WRAP_SEGMENTS+1)[:,None]
    radius = np.interp(along,[TAPER_START,1],RIG["thighRadii"])+CORD_RADIUS+.005
    return center+radius/np.cos(np.pi/(2*WRAP_SEGMENTS))*(np.cos(angles)*lateral+np.sin(angles)*down)


def arm_gaps(body,p):
    return _capsule_gaps(body[[5,7,6,8]],body[[7,9,8,10]],p,RADII[:len(LIMBS)])


def _capsule_gaps(start,end,p,radii):
    """Minimize point-to-segment distance minus radius along each bone.

    The closest point on a strand is either an endpoint or an interior
    projection. Test all three minima on the finite bone. Works for parallel
    and degenerate edges, including several strands on one axle.
    """
    a = start[:,None]
    v = end[:,None]-a
    length = np.linalg.norm(v,axis=2)
    axis = v/np.maximum(length[:,:,None],1e-12)
    slope = (radii[:,1:]-radii[:,:1])/np.maximum(length,1e-12)
    edge = np.diff(p,axis=0)
    def dot(x,y):
        return np.einsum("...i,...i->...",x,y)
    denom = np.maximum(dot(edge,edge),1e-12)
    def perpendicular(x):
        return x-edge*(dot(x,edge)/denom)[:,:,None]
    def minimum(x,direction):
        speed2 = np.maximum(dot(direction,direction),1e-12)
        t = dot(x,direction)/speed2
        height = np.linalg.norm(x-direction*t[:,:,None],axis=2)
        shift = slope*height/np.sqrt(speed2*np.maximum(1e-12,speed2-slope**2))
        # For strands nearly parallel to the bone the radius decreases
        # faster than distance can fall. The wide end is then closest.
        return np.where(speed2<=slope**2,0,np.clip(t+shift,0,length))
    x = p[:-1]-a
    t = np.stack([minimum(x,axis),minimum(x+edge,axis),
                  minimum(perpendicular(x),perpendicular(axis))])
    diff = x-axis*t[:,:,:,None]
    u = np.clip(-dot(diff,edge)/denom,0,1)
    delta = diff+edge*u[:,:,:,None]
    norm = np.linalg.norm(delta,axis=3)
    gaps = norm-radii[:,0,None]-t*slope
    j,k = np.indices(gaps.shape[1:])
    idx = (gaps.argmin(0),j,k)
    normal = delta[idx]/np.maximum(norm[idx][:,:,None],1e-12)
    # At a centre-line intersection the radial vector vanishes. Choose a
    # transverse direction even for collinear or zero-length segments.
    for bone,segment in zip(*np.nonzero(norm[idx]<1e-10)):
        direction = axis[bone,0]
        tangent = edge[segment]
        n = np.cross(tangent,direction)
        if np.linalg.norm(n)<1e-12:
            v = direction if np.any(direction) else tangent
            n = np.cross(v,np.eye(3)[np.argmin(abs(v))]) if np.any(v) else np.array([0.,0.,1.])
        normal[bone,segment] = n/np.linalg.norm(n)
    return gaps[idx],u[idx],normal


def head_gaps(body,p):
    """The ear-centred sphere encloses the rotated shell, chin and ear caps."""
    x = p[:-1]-body[3:5].mean(0)
    edge = np.diff(p,axis=0)
    u = np.clip(-(x*edge).sum(1)/np.maximum((edge*edge).sum(1),1e-16),0,1)
    delta = x+u[:,None]*edge
    distance = np.linalg.norm(delta,axis=1)
    normal = delta/np.maximum(distance[:,None],1e-12)
    # A strand through the centre has no radial normal. Prefer the crown
    # unless the strand is vertical, then move towards the camera.
    for i in np.flatnonzero(distance<1e-10):
        axis = edge[i]/max(1e-12,np.linalg.norm(edge[i]))
        v = np.array([0.,1.,0.] if abs(axis[1])<.95 else [0.,0.,1.])
        v -= axis*(axis@v)
        normal[i] = v/np.linalg.norm(v)
    return distance-RIG["headRadius"]-CORD_RADIUS,u,normal


# The leg shells keep their widest radius near the proximal joint.
# A cylinder through 30% of the bone followed by a taper encloses the
# bulge, the joint sphere and the rim in scene.js.
TAPER_START = RIG["legTaperStart"]
LEG_RADII = np.repeat([RIG["thighRadii"],RIG["shinRadii"]],2,axis=0)
LEG_SHELLS = np.vstack((LEG_RADII[:,[0,0]],LEG_RADII))
LOWER_PARTS = ("LThigh","RThigh","LShin","RShin")*2+("LShoe","RShoe","pelvis","waist")
LOWER_BODY = slice(len(LIMBS),len(LIMBS)+len(LOWER_PARTS))
TORSO = slice(LOWER_BODY.stop,-2)
_ELLIPSOID_RATIO = min(min(r)/max(r) for r in (RIG["shoeRadii"],RIG["pelvisRadii"],RIG["waistRadii"]))


def body_step_limits(gaps,margin):
    """Per-knot displacement that cannot change any active contact plane.

    Every point on an edge moves at most as far as its faster endpoint.
    Capsule distances and chest plane margins can decrease by at most that
    amount. For an ellipsoid, bound the scaled closest distance using the
    longest axis, then convert back conservatively using the shortest.
    An edge already inside the margin may only reuse its planes at rest.
    """
    safe = gaps.min(axis=0)
    shells = gaps[LOWER_BODY.start+len(LEG_SHELLS):LOWER_BODY.stop].min(axis=0)
    safe = np.minimum(safe,(shells+CORD_RADIUS)*_ELLIPSOID_RATIO-CORD_RADIUS)
    safe = np.maximum(0.,safe-margin-1e-8)
    return np.minimum(np.r_[np.inf,safe],np.r_[safe,np.inf])


def _ellipsoid_gap(center,axes,radii,p):
    """Tangent-plane clearance at the closest point in unit-sphere space."""
    scaled = ((p-center)@axes.T)/radii
    delta = np.diff(scaled,axis=0)
    u = np.clip(-(scaled[:-1]*delta).sum(1)/np.maximum((delta*delta).sum(1),1e-16),0,1)
    closest = scaled[:-1]+delta*u[:,None]
    magnitude = np.linalg.norm(closest,axis=1)
    # At the centre the gradient vanishes. Use the shortest escape axis.
    radial = closest/np.maximum(magnitude[:,None],1e-12)
    radial[magnitude<1e-12] = np.eye(3)[np.argmin(radii)]
    gradient = (radial/radii)@axes
    scale = np.linalg.norm(gradient,axis=1)
    return (magnitude-1)/scale,u,gradient/scale[:,None]


def _pelvis_axes(lateral):
    # Same shortest rotation from +X onto the hip line as the renderer.
    x,y,z = lateral/np.linalg.norm(lateral)
    if 1+x<1e-14:
        return np.diag([-1.,1.,-1.])
    yz = y*z/(1+x)
    return np.array([[x,y,z],[-y,1-y*y/(1+x),-yz],[-z,-yz,1-z*z/(1+x)]])


def lower_body_gaps(body,p,basis,radius=CORD_RADIUS):
    """Free space for a polyline with a scalar or per-edge outer radius."""
    start,end = body[11:15],body[13:17]
    bend = start+TAPER_START*(end-start)
    gaps,u,normals = _capsule_gaps(np.vstack((start,bend)),np.vstack((bend,end)),p,LEG_SHELLS)
    # Some synthetic rigs omit the lower body. A zero-length limb has no
    # direction and must not introduce a phantom leg at the origin.
    gaps[np.tile(np.linalg.norm(end-start,axis=1)<1e-8,2)] = np.inf
    rows = [np.vstack((gaps,np.full((4,len(p)-1),np.inf))),
            np.vstack((u,np.zeros((4,len(p)-1)))),
            np.concatenate((normals,np.zeros((4,len(p)-1,3))))]
    lateral = body[11]-body[12]
    if np.linalg.norm(lateral)>1e-8:
        axes = _pelvis_axes(lateral)
        c,s = np.cos(RIG["shoeYaw"]),np.sin(RIG["shoeYaw"])
        for i,sine in enumerate((s,-s)):
            if np.linalg.norm(body[15+i]-body[13+i])<1e-8:
                continue
            shoe = np.array([[c,0,-sine],[0,1,0],[sine,0,c]])@axes
            center = body[15+i]+RIG["shoeOffsetZ"]*shoe[2]
            for row,v in zip(rows,_ellipsoid_gap(center,shoe,RIG["shoeRadii"],p)):
                row[i-4] = v
        hips = _ellipsoid_gap(body[11:13].mean(0),axes,RIG["pelvisRadii"],p)
        for row,v in zip(rows,hips):
            row[-2] = v
    if basis is not None:
        base,axes = basis
        waist = _ellipsoid_gap(base+axes[1]*RIG["waistOffsetY"],axes,RIG["waistRadii"],p)
        for row,v in zip(rows,waist):
            row[-1] = v
    rows[0] -= radius
    return rows


def body_gaps(body,p):
    # Keep the neck separate from both the directional arm hints and the head.
    start = np.vstack((body[[5,7,6,8]],body[5:7].mean(0)))
    end = np.vstack((body[[7,9,8,10]],body[3:5].mean(0)))
    basis = chest_frame(body)
    shoulders = body[5:7]
    if basis is None:
        start = np.vstack((start[:-1],shoulders,start[-1]))
        end = np.vstack((end[:-1],shoulders,end[-1]))
        radii = np.vstack((RADII[:-1],np.full((2,2),RIG["shoulderRadius"]+CORD_RADIUS),RADII[-1]))
    else:
        base,axes = basis
        collars = np.array([RIG["collar"]]*2)
        collars[1,0] *= -1
        start = np.vstack((start[:-1],shoulders,base+collars@axes,start[-1]))
        end = np.vstack((end[:-1],shoulders,shoulders,end[-1]))
        shell = np.repeat([RIG["shoulderRadius"],RIG["clavicleRadius"]],2)
        radii = np.vstack((RADII[:-1],np.tile(shell[:,None],(1,2))+CORD_RADIUS,RADII[-1]))
    capsules = _capsule_gaps(start,end,p,radii)
    if basis is not None:
        capsules = tuple(np.concatenate((a[:-1],b[None],a[-1:]))
                         for a,b in zip(capsules,chest_gaps(basis,p)))
    lower = lower_body_gaps(body,p,basis)
    return tuple(np.concatenate((a[:len(LIMBS)],b,a[len(LIMBS):],h[None]))
                 for a,b,h in zip(capsules,lower,head_gaps(body,p)))


class BodyProjectionError(ValueError):
    """No length-preserving clearance solution was found for these pins."""


def environment_gaps(body,p,hands,path):
    gaps,u,normal = body_gaps(body,p)
    if hands is None:
        return gaps,u,normal
    from copycat.physics.fingers import palm_contacts
    # A wrist wrap may brush either palm between the forearm and the
    # phalanges. Add only the active support planes for the two hands.
    palms = np.full((2,len(p)-1),np.inf)
    at = np.zeros_like(palms)
    normals = np.zeros((*palms.shape,3))
    for side,j,t,gap,n in palm_contacts(hands,p,path):
        row = "LR".index(side)
        palms[row,j],at[row,j],normals[row,j] = gap,t,n
    return np.vstack((gaps,palms)),np.vstack((u,at)),np.vstack((normal,normals))


def project(frame, locked=(), side=None, padding=.003, corrections=(), *, index=0, budget=None):
    """Solve body, finger, sweep and material factors on the same 3-D knots."""
    from copycat.physics.fingers import finger_factors, unloaded_distances
    from copycat.physics.reach import ArmAnchor

    path = frame["strings"][index]
    body = np.asarray(frame["body"])
    p = np.array([anchor(frame,k) for k in path],float)
    hands = frame if any(isinstance(k,ArmAnchor) for k in path) else None
    free = np.array([not isinstance(k,(str,dict)) and j not in locked for j,k in enumerate(path)])
    target = arc(p)[-1] if budget is None else budget
    # Before articulation, loaded digits still contain centre-line placeholders.
    # Their exact geometry enters with the surface mesh. Do not displace an
    # already solved wrist or sleeve to improve a preliminary finger prior.
    guard = free.any() and all(len(frame[k])==21 for k in "LR") and not corrections
    for iteration in range(150):
        gaps,u,normal = environment_gaps(body,p,hands,path)
        if not free.any():
            if gaps.min()<0:
                raise BodyProjectionError(f'{frame["t"]:.3f} 秒固定绳段穿过身体，请检查标定')
            return
        graph = FactorGraph(p,free)
        if guard:
            distances = unloaded_distances(frame,path,p)
            finger_factors(graph,distances,weight=40.,margin=.0001)
        # Unloaded fingers may themselves move later. Their soft clearance
        # must never invalidate a feasible material or body constraint.
        finger_loss = graph.loss.get("finger",0.)
        error = arc(p)[-1]-target
        feasible = gaps.min()>=padding-.00001 and (error if budget is not None else abs(error))<1e-7
        if feasible and (iteration or not corrections):
            if not iteration and not finger_loss:
                return
            if iteration or not graph.planes:
                frame["strings"][index] = [v.round(7).tolist() if movable else k
                                           for v,movable,k in zip(p,free,path)]
                return
        graph.regularize(free,bend=12.,stretch=2.)
        if iteration==0:
            # A deep contact has two exits. Initialise the branch using
            # the authored direction, then relinearise at the chosen side.
            arms = gaps[:len(LIMBS)]
            if side is not None and arms.min()<-.005:
                arm,j = np.unravel_index(arms.argmin(),arms.shape)
                t = u[arm,j]
                row = (1-t)*graph.nodes[j]+t*graph.nodes[j+1]
                graph.add("exit",row[None],np.asarray(side)[None]*(padding-gaps[arm,j]+.012),1e8)
                p += graph.step(None,True)
                continue
            if corrections:
                # A swept crossing may require the opposite exit even
                # when both source frames clear the obstacle. Initialise
                # that branch before choosing the new contact planes.
                s = arc(p)
                for fraction,delta in corrections:
                    j = np.argmin(np.where(free,abs(s-s[-1]*fraction),np.inf))
                    graph.add("sweep",graph.nodes[j:j+1],delta[None],1e6)
                p += graph.step(None,True)
                continue
        row,col = np.nonzero(gaps<padding+.0001)
        graph.contacts("body",col,u[row,col],normal[row,col],padding-gaps[row,col],weight=1e8)
        step = graph.step(target,budget is not None)
        maximum = np.linalg.norm(step,axis=1).max()
        if maximum<1e-12:
            break
        p += step/max(1.,maximum/(.004 if feasible and not corrections else .03))
        # Condition on the new finger estimate on subsequent iterations.
        # Hard contact planes and the length multiplier remain active.
        guard = False
    raise BodyProjectionError(f'{frame["t"]:.3f} 秒身体避让与绳长约束未收敛，请复核绳路')


def swept_contacts(frames,active,division,steps=12,*,index=0):
    """Return each affected interval's worst hit in normalized material coordinates."""
    worst = {}
    for start in range(0,len(active),64):
        ids = active[start:start+64]
        block = [frames[j] for i in ids for j in (i,i+1)]
        queries = [(2*k,2*k+1,frames[i]["t"]*(1-h/steps)+frames[i+1]["t"]*(h/steps))
                   for k,i in enumerate(ids) for h in range(1,steps)]
        for (k,_,_),result in zip(queries,sample(block,queries,division=division,cord=index),strict=True):
            i = ids[k//2]
            u = result["u"]
            body = (1-u)*np.asarray(frames[i]["body"])+u*np.asarray(frames[i+1]["body"])
            p = np.asarray(result["path"])
            gaps,a,normal = body_gaps(body,p)
            arm,j = np.unravel_index(gaps.argmin(),gaps.shape)
            gap = gaps[arm,j]
            if gap>.001 or (i in worst and worst[i][0]<=gap):
                continue
            s = arc(p)
            fraction = (s[j]*(1-a[arm,j])+s[j+1]*a[arm,j])/s[-1]
            worst[i] = gap,u,fraction,normal[arm,j]
    return worst


def clear_body(frames,spec,locked,*,budgets=None,intervals=None,index=0):
    from copycat.physics.length import path_length

    def apply(i, *args, **kwargs):
        f = frames[i]
        budget = budgets[i] if budgets is not None else None
        try:
            project(f,locked.get(i,()),*args,index=index,budget=budget,**kwargs)
        except BodyProjectionError as exc:
            raise BodyProjectionError(f"第 {index+1} 根绳 {exc}") from exc
        if budget is not None:
            f["unresolved"][index] = max(0., budget-path_length(f,f["strings"][index]))

    sides = {}
    for first,last,direction,margin in spec.get("armSide",[]):
        if (not 0<=first<=last<len(frames) or len(direction)!=3 or
                not np.isfinite(direction).all() or not 0<margin<.05):
            raise ValueError("无效的绕臂方向或间距")
        sides.update(dict.fromkeys(range(first,last+1),(direction,margin)))
    if intervals is None:
        for i,f in enumerate(frames):
            direction,margin = sides.get(i,(None,.003))
            apply(i,direction,margin)

    # Different knot counts and length compensation make a straight
    # interpolation of vertices unreliable. Re-sample the actual player.
    active = list(range(len(frames)-1)) if intervals is None else intervals
    # Deep wrap transfers may need several alternating pushes on opposite
    # sides of the same fold. Recheck only intervals changed by a push.
    max_passes = 24
    for iteration in range(max_passes+1):
        hits = swept_contacts(frames,active,spec["division"],index=index)
        if not hits:
            return
        if iteration==max_passes:
            raise BodyProjectionError(f"第 {index+1} 根绳帧间身体避让未收敛，请复核帧 {sorted(hits)}")
        corrections = {}
        for i,(gap,u,fraction,normal) in hits.items():
            for j,w in ((i,1-u),(i+1,u)):
                corrections.setdefault(j,[]).append((fraction,normal*(.002-gap)*w*2))
        for i,rows in corrections.items():
            apply(i,padding=sides.get(i,(None,.003))[1],corrections=rows)
        active = sorted({j for i in corrections for j in (i-1,i) if 0<=j<len(frames)-1})


def _rim_extent(before,after,radial,along,u):
    # Both rims project onto the separating plane at the closest point
    # along the axis. The whole strip lies behind the farther projected rim.
    return np.maximum(before*radial+u*along,after*radial-(1-u)*along)


def _hand_shell(hand):
    """Match the hand-local basis, width and thumb saddle in scene.js."""
    shell = RIG["handShell"]
    wrist = hand[0]
    thumb = hand[1]+shell["thumbAlong"]*(hand[2]-hand[1])-wrist
    spread = hand[5]-hand[17]
    forward = .5*(hand[9]+hand[13])-wrist
    normal = np.cross(spread,forward)
    if np.linalg.norm(normal)>1e-12:
        forward /= np.linalg.norm(forward)
        normal /= np.linalg.norm(normal)
    else:
        forward,normal = np.eye(3)[1:]
    axes = np.array([np.cross(forward,normal),forward,normal])
    width = np.clip(np.linalg.norm(spread)/shell["palmSpread"],*shell["widthScale"])
    return axes,width,thumb


_PALM_RADIUS,_PALM_HEIGHT = np.asarray(RIG["handShell"]["palmProfile"]).T
_FINGER_RADII = np.outer(np.array(GEOMETRY["fingerRadiiMm"])/1000,
                         [1.,1.,RIG["handShell"]["tipScale"]]).ravel()


def _phalanges(hand):
    fingers = hand[1:].reshape(5,4,3)
    return np.stack((fingers[:,:-1],fingers[:,1:]),axis=2).reshape(-1,2,3)


# Sample opposing separating planes including the exact camera axes.
# A missed direction underestimates clearance, never overestimates it.
_PLANES = np.indices((7,7,7)).reshape(3,-1).T-3
_PLANES = _PLANES[np.max(abs(_PLANES),axis=1)==3]
_PLANES = _PLANES / np.linalg.norm(_PLANES,axis=1,keepdims=True)


def _hand_support(hand,n):
    """Furthest projection of each solid. Keep gaps between fingers open."""
    shell = RIG["handShell"]
    axes,width,thumb = _hand_shell(hand)
    lateral,forward,normal = axes
    base = n@hand[0]
    wrist = base+np.linalg.norm(n*shell["wristRadii"],axis=1)
    along = n@thumb
    radial = np.linalg.norm(np.cross(n,thumb/max(np.linalg.norm(thumb),1e-12)),axis=1)
    saddle = base+.5*along+np.hypot(shell["thumbRadius"]*radial,shell["thumbScale"]*along)
    extent = np.hypot(width*(n@lateral),shell["depthScale"]*(n@normal))
    palm = base+(_PALM_RADIUS[:,None]*extent+_PALM_HEIGHT[:,None]*(n@forward)).max(0)
    fingers = (_phalanges(hand)@n.T).max(1)+_FINGER_RADII[:,None]
    return np.vstack((wrist,saddle,palm,fingers))


def hand_pair_gap(left,right):
    """Signed metres between hands, testing each pair of solids separately."""
    a = _hand_support(np.asarray(left),_PLANES)
    b = _hand_support(np.asarray(right),-_PLANES)
    return (-a[:,None,:]-b[None,:,:]).max(-1).min()


# The radius is concave along the forward axis. Each consecutive pair of
# rings supplies one supporting line in the circular lathe's meridian.
_PALM_LINES = np.stack((np.diff(_PALM_HEIGHT),-np.diff(_PALM_RADIUS)),axis=1)
_PALM_LINES /= np.linalg.norm(_PALM_LINES,axis=1)[:,None]
_PALM_OFFSETS = (_PALM_LINES[:,0]*_PALM_RADIUS[:-1]+_PALM_LINES[:,1]*_PALM_HEIGHT[:-1])


def _palm_gaps(wrist,axes,width,xyz):
    """Minimize the convex meridian margin on each complete strand edge.

    Undo the visual scale for the lathe test. The active tangent's gradient
    converts the signed gap and outward normal back to world metres.
    """
    transform = axes/np.array([width,1.,RIG["handShell"]["depthScale"]])[:,None]
    local = (xyz-wrist)@transform.T
    edge = np.diff(local,axis=0)

    def evaluate(points):
        radius = np.hypot(points[:,0],points[:,2])
        margins = np.column_stack((radius,points[:,1]))@_PALM_LINES.T-_PALM_OFFSETS
        k = margins.argmax(1)
        radial = points/np.maximum(radius[:,None],1e-12)
        radial[radius<1e-12] = [0.,0.,1.]
        normal = radial*_PALM_LINES[k,:1]
        normal[:,1] = _PALM_LINES[k,1]
        return margins[np.arange(len(k)),k],normal

    # Most short edges attain their minimum at one end. Only bisect where
    # the directional derivative changes sign inside an edge.
    _,grad = evaluate(local)
    left = (edge*grad[:-1]).sum(1)<0
    right = (edge*grad[1:]).sum(1)>0
    u = left.astype(float)
    inside = left & right
    if inside.any():
        a,d = local[:-1][inside],edge[inside]
        low,high = np.zeros(len(a)),np.ones(len(a))
        for _ in range(24):
            mid = .5*(low+high)
            _,n = evaluate(a+mid[:,None]*d)
            decreasing = (d*n).sum(1)<0
            low[decreasing] = mid[decreasing]
            high[~decreasing] = mid[~decreasing]
        u[inside] = .5*(low+high)
    gap,grad = evaluate(local[:-1]+u[:,None]*edge)
    normal = grad@transform
    scale = np.linalg.norm(normal,axis=1)
    return gap/scale,u,normal/scale[:,None]


def hand_shell_gaps(side,hand,xyz):
    """Per-edge cord gap (m), edge fraction and outward normal for one hand.

    The ellipsoidal wrist, thumb saddle and flattened palm rotate with the
    measured rig. Fingers and forearm bands have separate guards. No tied
    departure exemption is applied to these geometric measurements.
    """
    if side not in ("L","R"):
        raise ValueError("手部标识应为 L 或 R")
    hand,xyz = np.asarray(hand,float),np.asarray(xyz,float)
    shell = RIG["handShell"]
    wrist = hand[0]
    axes,width,thumb = _hand_shell(hand)
    parts = [_ellipsoid_gap(wrist,np.eye(3),shell["wristRadii"],xyz),
             _palm_gaps(wrist,axes,width,xyz)]
    length = np.linalg.norm(thumb)
    if length>1e-10:
        axis = thumb/length
        tangent = np.cross(axis,np.eye(3)[np.argmin(abs(axis))])
        tangent /= np.linalg.norm(tangent)
        basis = np.array([axis,tangent,np.cross(axis,tangent)])
        radii = np.array([shell["thumbScale"]*length,shell["thumbRadius"],shell["thumbRadius"]])
        parts.append(_ellipsoid_gap(wrist+.5*thumb,basis,radii,xyz))
    gaps,u,normal = map(np.stack,zip(*parts))
    idx = gaps.argmin(0),np.arange(len(xyz)-1)
    return gaps[idx]-CORD_RADIUS,u[idx],normal[idx]


def hand_lower_gaps(body,hand,*,side=None):
    """Signed metres by lower-body shell and hand part, without the cord.

    Columns are the 15 phalanges (thumb first), wrist, thumb saddle,
    both wrist bands, then the consecutive rings of the palm shell.
    """
    shell = RIG["handShell"]
    wrist = hand[0]
    bones = _phalanges(hand)
    axes,width,thumb = _hand_shell(hand)
    lateral,forward,normal = axes
    center = wrist+.5*thumb
    # If the wrists meet, the side supplied by the frame disambiguates the bands.
    index = "LR".index(side) if side is not None else np.linalg.norm(body[9:11]-wrist,axis=1).argmin()
    elbow = body[7+index]
    a = elbow+shell["bandStart"]*(wrist-elbow)
    b = a+shell["bandExtent"]*(wrist-a)
    trim = a+shell["bandTrim"]*(b-a)
    radius,height = _PALM_RADIUS,_PALM_HEIGHT
    palm = wrist+height[:,None]*forward

    # Interleaved connecting edges are not part of the hand. In particular
    # no edge runs from one fingertip to the base of the next finger.
    points = np.vstack((bones.reshape(-1,3),wrist,wrist,center,center,a,b,a,trim,palm))
    gaps,u,n = lower_body_gaps(body,points,chest_frame(body),radius=0.)
    keep = np.r_[np.arange(0,2*len(bones)+8,2),np.arange(2*len(bones)+8,len(points)-1)]
    gaps,u,n = (values[:,keep] for values in (gaps,u,n))
    gaps[:,:15] -= _FINGER_RADII
    gaps[:,15] -= np.linalg.norm(n[:,15]*shell["wristRadii"],axis=1)
    axis = thumb/max(np.linalg.norm(thumb),1e-12)
    radial = np.linalg.norm(np.cross(n[:,16],axis),axis=1)
    gaps[:,16] -= np.hypot(shell["thumbRadius"]*radial,shell["thumbScale"]*(n[:,16]@thumb))
    axis = (b-a)/max(np.linalg.norm(b-a),1e-12)
    gaps[:,17:19] -= np.linalg.norm(np.cross(n[:,17:19],axis),axis=2)*shell["bandRadii"]

    planes = n[:,19:]
    extent = np.hypot(width*(planes@lateral),shell["depthScale"]*(planes@normal))
    slope = np.diff(height)*(planes@forward)
    gaps[:,19:] -= _rim_extent(radius[:-1],radius[1:],extent,slope,u[:,19:])
    return gaps


# Each row in scene.js mixes the elbow and wrist radii and sets an axial
# coordinate relative to the midpoint. Keep the three surfaces separate.
_FOREARM_EDGES = np.array([(a,b) for name in ("outer","inner","rim")
                           for a,b in zip(RIG["limbShell"][name],RIG["limbShell"][name][1:])])
_FOREARM_RADII = _FOREARM_EDGES[:,:,:2]@RIG["forearmRadii"]
_FOREARM_T = _FOREARM_EDGES[:,:,2]+.5


def forearm_lower_gaps(body,side):
    """Signed metres by lower-body shell and elbow, shell, joint and rim."""
    i = 7+"LR".index(side)
    elbow = body[i]
    span = body[i+2]-elbow
    axis = span/max(np.linalg.norm(span),1e-12)
    points = elbow+_FOREARM_T.reshape(-1,1)*span
    gaps,u,n = lower_body_gaps(body,np.vstack((elbow,elbow,points)),chest_frame(body),radius=0.)
    gaps = gaps[:,::2]
    gaps[:,0] -= RIG["forearmRadii"][0]*RIG["limbShell"]["jointScale"]
    planes = n[:,2::2]
    radial = np.linalg.norm(np.cross(planes,axis),axis=2)
    along = (_FOREARM_T[:,1]-_FOREARM_T[:,0])*(planes@span)
    gaps[:,1:] -= _rim_extent(*_FOREARM_RADII.T,radial,along,u[:,2::2])
    return gaps
