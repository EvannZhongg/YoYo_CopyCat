"""Keep unbound fingers clear of the entire cord, including segment interiors."""
import numpy as np
from cord import anchor, arc
from playback import intervals
from dynamics import digits, FINGER_CLEARANCE
from motion import CORD_RADIUS

NAMES = [side+digit for side in ("L","R")
         for digit in ("Thumb","Index","Middle","Ring","Little")]
RADIUS = FINGER_CLEARANCE


# Phalanx radii in scene.js, plus the rendered string.
DISPLAY = np.array([.011,.0095,.0095,.0095,.008]*2)+CORD_RADIUS


def contacts(path):
    return {(0 if k[0]=="L" else 5)+(int(k[1:])-1)//4
            for k in path if isinstance(k,str) and k[0] in "LR" and int(k[1:])}


def closest_pairs(a,b,c,d):
    """Closest points of each bone [a,b] to any segment [c,d]."""
    u,w = (b-a)[:,None],a[:,None]-c
    v = d-c
    def dot(x,y):
        return np.einsum("...i,...i->...",x,y)
    aa,bb,cc = dot(u,u),dot(u,v),dot(v,v)
    dd,ee = dot(u,w),dot(v,w)
    # Minimize over the bone first. If the line solution is outside the
    # cord segment, clamp there and reproject onto the finite bone.
    det = aa*cc-bb*bb
    s = np.divide(bb*ee-cc*dd,det,out=np.zeros_like(bb),where=det>1e-16)
    t = np.clip((bb*s.clip(0,1)+ee)/np.maximum(cc,1e-15),0,1)
    s = np.clip((bb*t-dd)/np.maximum(aa,1e-15),0,1)
    p,q = a[:,None]+s[:,:,None]*u,c+t[:,:,None]*v
    delta = p-q
    j = dot(delta,delta).argmin(1)
    i = np.arange(len(a))
    return p[i,j],q[i,j]


def separation(frame):
    path = frame["strings"][0]
    xyz = np.array([anchor(frame,k) for k in path])
    a,b = digits(frame)
    p,q = closest_pairs(a,b,xyz[:-1],xyz[1:])
    gap = np.linalg.norm(p-q,axis=1).reshape(10,3)
    return gap.min(1)


def finger_report(frame):
    bound = contacts(frame["strings"][0])
    gap = separation(frame)
    return dict(attached=[NAMES[k] for k in sorted(bound)],
                nearMm={NAMES[k]:round(float(d)*1000,2) for k,d in enumerate(gap)
                        if k not in bound and d<RADIUS})


def rotate(points, pivot, axis, angle):
    """Rodrigues rotation for a batch of poses (angles in radians)."""
    delta = np.cross(axis,points-pivot)
    return points+np.sin(angle)*delta+(1-np.cos(angle))*np.cross(axis,delta)


def candidates(rest, combined):
    """Rotate the metacarpal, base and middle joints, preserving bone lengths."""
    axis = rest[0]/max(1e-12,np.linalg.norm(rest[0]))
    u = np.cross(axis,np.eye(3)[np.argmin(abs(axis))])
    u /= max(1e-12,np.linalg.norm(u))
    v = np.cross(axis,u)
    first,second = np.diff(rest,axis=0)[:2]
    normal = np.cross(first,second)
    initial = np.arctan2(np.linalg.norm(normal),first@second)
    normal /= max(1e-12,np.linalg.norm(normal))
    if not combined:
        theta = np.arange(24)[:,None]*(np.pi/12)
        axes = np.cos(theta)*u+np.sin(theta)*v
        angles = np.radians(np.arange(1,9))[:,None,None,None]
        spread = rotate(rest,0,axes[:,None],angles)
        bend = np.radians(np.arange(-30,31,5))[:,None,None]
        flexed = rotate(rest,rest[0],normal,bend)
        return np.concatenate([rest[None],spread.reshape(-1,4,3),flexed])
    # Sample coupled rotations on a deterministic lattice. Keep the middle
    # joint from bending backwards, even at full extension.
    lattice = np.arange(1,3073)[:,None]*np.sqrt([2,3,5,7,11])
    yaw,radius,splay,bend,curl = (2*(lattice%1)-1).T[:,:,None,None]
    axes = np.cos(np.pi*yaw)*u+np.sin(np.pi*yaw)*v
    turn = np.clip(curl*np.radians(35),-initial,np.radians(110)-initial)
    poses = np.broadcast_to(rest,(len(turn),4,3)).copy()
    poses[:,1:] = rotate(rest[1:],rest[1],normal,turn)
    poses = rotate(poses,rest[0],normal,bend*np.radians(30))
    lateral = np.cross(normal,first)
    lateral /= max(1e-12,np.linalg.norm(lateral))
    poses = rotate(poses,rest[0],lateral,splay*np.radians(15))
    return rotate(poses,0,axes,radius*np.radians(8))


def bone_gaps(poses,a,b):
    p,q = closest_pairs(poses[:,:3].reshape(-1,3),poses[:,1:].reshape(-1,3),a,b)
    return np.linalg.norm(p-q,axis=1).reshape(-1,3).min(1)


def swept_distance(frames,i,key,start,poses):
    """Closest approach of each moving joint/midpoint to the moving ball."""
    def relative(frame,p):
        mid = .5*(p[...,:3,:]+p[...,1:,:])
        return np.concatenate([p,mid],axis=-2)-frame["balls"][0]
    points = relative(frames[i],poses)
    best = np.linalg.norm(points,axis=2).min(1)
    for j in (i-1,i+1):
        if not 0<=j<len(frames):
            continue
        other = frames[j]
        delta = relative(other,np.array(other[key][start:start+4]))-points
        t = -(points*delta).sum(2)/np.maximum((delta*delta).sum(2),1e-12)
        nearest = points+np.clip(t,0,1)[...,None]*delta
        best = np.minimum(best,np.linalg.norm(nearest,axis=2).min(1))
    return best


def trajectory_gap(poses, xyz, radius):
    """Restrict the distance matrix to segments within reach of this digit."""
    low,high = poses.min((0,1))-radius,poses.max((0,1))+radius
    a,b = xyz[:-1],xyz[1:]
    near = ((np.minimum(a,b)<=high)&(np.maximum(a,b)>=low)).all(1)
    if not near.any():
        return np.full(len(poses),np.inf)
    return bone_gaps(poses,a[near],b[near])


def options(frames,i,k,rest,neighbors,guard,combined,visual=False):
    key = "L" if k<5 else "R"
    start = 1+4*(k%5)
    hand = np.array(frames[i][key])
    poses = (candidates(rest-hand[0],combined)+hand[0]).round(5)
    # Keep the current feasible choice in the search during later sweeps.
    poses = np.concatenate([hand[None,start:start+4],poses])
    others = np.delete(hand[1:].reshape(5,4,3),k%5,axis=0)
    spacing = bone_gaps(poses,others[:,:3].reshape(-1,3),others[:,1:].reshape(-1,3))
    ball = swept_distance(frames,i,key,start,poses)
    feasible = (ball>=min(guard,ball[0])) & (spacing>=min(.012,spacing[0]))
    poses = poses[feasible]
    f = frames[i]
    xyz = np.array([anchor(f,j) for j in f["strings"][0]])
    radius = DISPLAY[k] if visual else RADIUS
    gap = trajectory_gap(poses,xyz,radius)
    retain = gap>=min(RADIUS,gap[0])
    poses = poses[retain]
    deficit = np.maximum(0,RADIUS-gap[retain])
    score = 100*deficit**2
    if visual:
        score += .002*np.maximum(0,radius-gap[retain])**2
    for j,bound,paths in neighbors:
        if k in bound:
            continue
        other = np.array(frames[j][key][start:start+4])
        for h,path in enumerate(paths,1):
            u = h/(len(paths)+1)
            d = trajectory_gap(poses*(1-u)+other*u,path,radius)
            score += np.maximum(0,RADIUS-d)**2
            if visual:
                score[d<min(RADIUS,d[0])] = np.inf
                score += .002*np.maximum(0,radius-d)**2
    # Prefer the smallest departure from the original tracking solution.
    score += .0000001*np.sum((poses-rest)**2,axis=(1,2))
    return poses,score


def pair_adjust(frames,i,k,rest,neighbors,guard):
    """Move both ends together when changing either pose alone would cross the string."""
    key = "L" if k<5 else "R"
    start = 1+4*(k%5)
    paths = neighbors[i][-1][2]
    pools = []
    for t,other in ((i,i+1),(i+1,i)):
        adj = [row for row in neighbors[t] if row[0]!=other]
        poses,cost = options(frames,t,k,rest[t,k],adj,guard,True)
        # Include rotations across the full angular range, with the
        # current choice first. Limit the Cartesian product.
        valid = np.flatnonzero(cost<=cost[0]+1e-8)
        ids = valid[np.linspace(0,len(valid)-1,min(64,len(valid)),dtype=int)]
        pools.append((poses[ids],cost[ids]))
    (left,cl),(right,cr) = pools
    a,b = np.repeat(left,len(right),axis=0),np.tile(right,(len(left),1,1))
    score = (cl[:,None]+cr).ravel()
    for h,path in enumerate(paths,1):
        u = h/(len(paths)+1)
        d = trajectory_gap(a*(1-u)+b*u,path,RADIUS)
        score += np.maximum(0,RADIUS-d)**2
    for idx in score.argsort():
        if score[idx]>=score[0]:
            break
        # Recheck the moving ball against the joint choice.
        frames[i][key][start:start+4] = a[idx].tolist()
        ball = swept_distance(frames,i+1,key,start,b[idx:idx+1])[0]
        if ball>=guard:
            frames[i+1][key][start:start+4] = b[idx].tolist()
            return
        frames[i][key][start:start+4] = a[0].tolist()


def swept_gaps(a,b,paths):
    worst = np.full(10,np.inf)
    for h,xyz in enumerate(paths,1):
        u = h/(len(paths)+1)
        fingers = {k:(1-u)*np.array(a[k])+u*np.array(b[k]) for k in ("L","R")}
        gap = separation(dict(strings=[xyz],**fingers))
        worst = np.minimum(worst,gap)
    return worst


def articulate(frames):
    """Solve digit rotations at source times against the player's swept cord."""
    from motion import CATALOG
    profile = CATALOG["profiles"][CATALOG["divisions"]["1A"]["profile"]]
    guard = np.hypot(profile["diameter"],profile["width"])/2000+.013+.004
    rest = np.array([[f["L"][1:],f["R"][1:]] for f in frames]).reshape(len(frames),10,4,3)
    neighbors = [[] for _ in frames]
    for i,paths in intervals(frames):
        bound = contacts(frames[i]["strings"][0]) | contacts(frames[i+1]["strings"][0])
        neighbors[i].append((i+1,bound,paths))
        neighbors[i+1].append((i,bound,paths[::-1]))
    # Resolve source frames first. Next sweep in both directions using
    # the actual interpolated paths. Unbound digits may move independently.
    for temporal,combined,reverse in [(False,False,False),(False,True,False),
                                      (True,False,False),(True,True,True),(True,True,False)]:
        active = [set(np.flatnonzero(separation(f)<RADIUS)) for f in frames]
        if temporal:
            for i,f in enumerate(frames[:-1]):
                j,bound,paths = neighbors[i][-1]
                near = set(np.flatnonzero(swept_gaps(f,frames[j],paths)<RADIUS))-bound
                active[i].update(near)
                active[j].update(near)
        order = range(len(frames))
        for i in (reversed(order) if reverse else order):
            for k in sorted(active[i]-contacts(frames[i]["strings"][0])):
                adj = neighbors[i] if temporal else []
                poses,score = options(frames,i,k,rest[i,k],adj,guard,combined)
                key = "L" if k<5 else "R"
                start = 1+4*(k%5)
                frames[i][key][start:start+4] = poses[score.argmin()].tolist()
        if temporal and combined:
            for i,f in enumerate(frames[:-1]):
                j,bound,paths = neighbors[i][-1]
                for k in np.flatnonzero(swept_gaps(f,frames[j],paths)<RADIUS):
                    if k not in bound:
                        pair_adjust(frames,i,k,rest,neighbors,guard)


    refine_display(frames,neighbors,guard)


def refine_display(frames,neighbors,guard):
    # Prefer visible clearance, while keeping the tighter physical
    # constraint dominant for narrow passages between the fingers.
    for i,f in enumerate(frames):
        gaps = separation(f)
        for j,bound,paths in neighbors[i]:
            swept = swept_gaps(f,frames[j],paths)
            swept[list(bound)] = np.inf
            gaps = np.minimum(gaps,swept)
        for k in np.flatnonzero(gaps<DISPLAY):
            if k in contacts(f["strings"][0]):
                continue
            key = "L" if k<5 else "R"
            start = 1+4*(k%5)
            current = np.array(f[key][start:start+4])
            poses,score = options(frames,i,k,current,neighbors[i],guard,
                                  combined=gaps[k]<RADIUS,visual=True)
            f[key][start:start+4] = poses[score.argmin()].tolist()


def audit(frames):
    """Exclude digits that pick up or release a strand during the interval."""
    from armcord import arm_gaps
    arm_min = np.inf
    count,exceptions,drift = 0,[],0.
    for i,paths in intervals(frames):
        bound = contacts(frames[i]["strings"][0]) | contacts(frames[i+1]["strings"][0])
        a,b = frames[i:i+2]
        length = []
        for f in (a,b):
            length.append(arc(np.array([anchor(f,k) for k in f["strings"][0]]))[-1])
        worst = swept_gaps(a,b,paths)
        for h,xyz in enumerate(paths,1):
            count += 1
            u = h/(len(paths)+1)
            body = (1-u)*np.asarray(a["body"])+u*np.asarray(b["body"])
            arm_min = min(arm_min,arm_gaps(body,xyz)[0].min())
            drift = max(drift,abs(arc(xyz)[-1]-((1-u)*length[0]+u*length[1])))
        near = {NAMES[k]:round(float(d)*1000,2) for k,d in enumerate(worst)
                if k not in bound and d<RADIUS}
        if near:
            exceptions.append(dict(between=[i,i+1],nearMm=near))
    return dict(samples=count,maxLengthErrorMm=float(drift*1000),fingerReview=exceptions,
                minArmClearanceMm=round(float(arm_min)*1000,3))
