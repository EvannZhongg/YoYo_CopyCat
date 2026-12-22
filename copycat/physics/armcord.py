"""Swept cord clearance against the head, neck, torso and both arms."""
import numpy as np
from copycat.physics.cord import anchor, arc
from copycat.playback import sample
from copycat.physics.torso import chest_frame, chest_gaps
from copycat.motion import CORD_RADIUS, RIG

# Tapered capsules enclose the rendered shells and wrist bands.
# Include the visible cord radius (scene.js), even on the outer bend.
RADII = np.array([[.066,.050],[.059,.035]]*2+[[RIG["neckRadius"]]*2])+CORD_RADIUS
WRAP_SEGMENTS = 6
LIMBS = ("LUpperArm","LForearm","RUpperArm","RForearm")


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


TORSO = slice(len(LIMBS),-2)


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
    return tuple(np.concatenate((a,h[None])) for a,h in zip(capsules,head_gaps(body,p)))


class BodyProjectionError(ValueError):
    """No length-preserving clearance solution was found for these pins."""


def project(frame, locked=(), side=None, padding=.003, corrections=(), *, index=0, budget=None):
    """Distribute a contact reaction and enforce exact length or an upper bound."""
    path = frame["strings"][index]
    body = np.asarray(frame["body"])
    p = np.array([anchor(frame,k) for k in path],float)
    gaps,u,_ = body_gaps(body,p)
    if not corrections and gaps.min()>=padding:
        return
    target = arc(p)[-1] if budget is None else budget
    free = np.array([not isinstance(k,(str,dict)) and j not in locked for j,k in enumerate(path)])
    if not free.any():
        if gaps.min()<0:
            raise BodyProjectionError(f'{frame["t"]:.3f} 秒固定绳段穿过头颈、胸肩或手臂，请检查标定')
        return
    eye = np.eye(len(p))
    bend = np.diff(eye,n=2,axis=0)[free[1:-1]]
    stretch = np.diff(eye,axis=0)
    smooth = eye+12*bend.T@bend+2*stretch.T@stretch
    mobility = np.zeros_like(smooth)
    mobility[np.ix_(free,free)] = np.linalg.inv(smooth[np.ix_(free,free)])

    def push(j,fraction,delta):
        h = (1-fraction)*eye[j]+fraction*eye[j+1]
        w = mobility@h
        if w@h<1e-12 or np.linalg.norm(delta)<1e-12:
            raise BodyProjectionError(f'{frame["t"]:.3f} 秒碰撞处缺少可移动节点或避让方向')
        p[:] += np.outer(w,delta)/(w@h)

    # Deep intersections have two possible exits. Use the annotated side
    # of the limb to avoid switching sides between consecutive exposures.
    arms = gaps[:len(LIMBS)]
    if side is not None and arms.min()<-.005:
        arm,j = np.unravel_index(arms.argmin(),arms.shape)
        push(j,u[arm,j],np.asarray(side)*(padding-gaps[arm,j]+.012))
    for fraction,delta in corrections:
        s = arc(p)
        j = np.argmin(np.where(free,abs(s-s[-1]*fraction),np.inf))
        p += np.outer(mobility[:,j]/mobility[j,j],delta)

    for _ in range(150):
        gaps,u,normal = body_gaps(body,p)
        if gaps.min()<padding-.00001:
            arm,j = np.unravel_index(gaps.argmin(),gaps.shape)
            push(j,u[arm,j],normal[arm,j]*(padding-gaps[arm,j]))
            continue
        edges = np.diff(p,axis=0)
        lens = np.linalg.norm(edges,axis=1)
        error = target-lens.sum()
        if abs(error)<1e-7 or (budget is not None and error>=0):
            frame["strings"][index] = [v.round(7).tolist() if movable else k
                                       for v,movable,k in zip(p,free,path)]
            return
        unit = edges/np.maximum(lens[:,None],1e-10)
        gradient = stretch.T@unit
        w = mobility@gradient
        # A taut wrap cannot shorten through the obstacle. Remove inward
        # motion at active edges before taking the length step, allowing
        # material to slide tangentially instead of cycling between pushes.
        rows,cols = np.nonzero(gaps < padding+.0001)
        if budget is not None and len(rows):
            t = u[rows,cols,None]
            h = (1-t)*eye[cols]+t*eye[cols+1]
            normals = normal[rows,cols]
            rate = ((h@w)*normals).sum(1)
            inward = rate*error<0
            if inward.any():
                h,normals = h[inward],normals[inward]
                response = mobility@h.T
                system = (h@response)*(normals@normals.T)
                reaction = np.linalg.solve(system+1e-8*np.eye(len(h)),rate[inward])
                w -= response@(reaction[:,None]*normals)
        p += w*(error/max(1e-12,(gradient*w).sum()))
    raise BodyProjectionError(f'{frame["t"]:.3f} 秒头颈、胸肩或手臂避让与绳长约束未收敛，请复核绳路')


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
        project(f,locked.get(i,()),*args,index=index,budget=budget,**kwargs)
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
            raise ValueError(f"帧间头颈、胸肩或手臂避让未收敛，请复核帧 {sorted(hits)}")
        corrections = {}
        for i,(gap,u,fraction,normal) in hits.items():
            for j,w in ((i,1-u),(i+1,u)):
                corrections.setdefault(j,[]).append((fraction,normal*(.002-gap)*w*2))
        for i,rows in corrections.items():
            apply(i,padding=sides.get(i,(None,.003))[1],corrections=rows)
        active = sorted({j for i in corrections for j in (i-1,i) if 0<=j<len(frames)-1})
