"""Finger articulation, ordered string contacts and phalanx clearance checks."""
from collections import Counter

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


def visits(path):
    """Do not collapse repeated passes through one joint or treat wrists as fingers."""
    for node,key in enumerate(path):
        if isinstance(key,str) and key[0] in "LR" and int(key[1:]):
            digit = (0 if key[0]=="L" else 5)+(int(key[1:])-1)//4
            yield node,key,digit


def contacts(path):
    return {digit for _,_,digit in visits(path)}


def contact_timeline(frames):
    """Inclusive runs of the exact named contacts. Resampling cannot create events."""
    ranges = {name:[] for name in NAMES}
    events = []
    previous = Counter()
    for i,f in enumerate(frames):
        states = {name:[] for name in NAMES}
        current = Counter()
        for cord,path in enumerate(f["strings"]):
            for node,joint,k in visits(path):
                role = "tie" if node==0 else "support"
                states[NAMES[k]].append(dict(cord=cord,joint=joint,role=role))
                current[cord,joint,role,NAMES[k]] += 1
        for name,state in states.items():
            runs = ranges[name]
            if runs and runs[-1]["contacts"]==state:
                runs[-1]["endFrame"] = i
            else:
                runs.append(dict(startFrame=i,endFrame=i,contacts=state))
        if i:
            for action,changes in (("release",previous-current),("pickup",current-previous)):
                for (cord,joint,role,name),count in changes.items():
                    events.append(dict(frame=i,t=f["t"],action=action,digit=name,
                                       cord=cord,joint=joint,role=role,count=count))
        previous = current
    return dict(digits=ranges,events=events,thresholdMm=RADIUS*1000)


def segment_pairs(a,b,c,d):
    """Closest points for every bone [a,b] and cord segment [c,d] pair."""
    u,w = (b-a)[:,None],a[:,None]-c
    v = d-c
    def dot(x,y):
        return np.einsum("...i,...i->...",x,y)
    aa,bb,cc = dot(u,u),dot(u,v),dot(v,v)
    dd,ee = dot(u,w),dot(v,w)
    # Minimize over the bone first. If the line solution is outside the
    # cord segment, clamp there and reproject onto the finite bone.
    det = aa*cc-bb*bb
    s = np.divide(bb*ee-cc*dd,det,out=np.zeros_like(bb,dtype=float),where=det>1e-16)
    t = np.clip((bb*s.clip(0,1)+ee)/np.maximum(cc,1e-15),0,1)
    s = np.clip((bb*t-dd)/np.maximum(aa,1e-15),0,1)
    p,q = a[:,None]+s[:,:,None]*u,c+t[:,:,None]*v
    return p,q


def closest_pairs(a,b,c,d):
    """Closest points of each bone [a,b] to any segment [c,d]."""
    p,q = segment_pairs(a,b,c,d)
    delta = p-q
    j = np.einsum("...i,...i->...",delta,delta).argmin(1)
    i = np.arange(len(a))
    return p[i,j],q[i,j]


def separation(frame):
    path = frame["strings"][0]
    xyz = np.array([anchor(frame,k) for k in path])
    a,b = digits(frame)
    p,q = closest_pairs(a,b,xyz[:-1],xyz[1:])
    gap = np.linalg.norm(p-q,axis=1).reshape(10,3)
    return gap.min(1)


def deflect_strands(frames, fixed, index=0):
    """Slide a free strand around unbound phalanges before changing the pose.

    Test whole edges, including the interior of long ones. Split the reaction
    barycentrically, couple adjacent particles and reproject arc length.
    Measured junctions, axle entries and explicit pins have zero mobility.
    """
    for i,f in enumerate(frames):
        path = f["strings"][index]
        movable = np.array([not isinstance(k,str) and j not in fixed.get(i,())
                            for j,k in enumerate(path)])
        if not movable.any():
            continue
        rest = np.array([anchor(f,k) for k in path])
        movable &= np.linalg.norm(rest-f["balls"][index],axis=1)>.042
        bound = contacts(path)
        unbound = np.repeat([j not in bound for j in range(10)],3)
        a,b = [p[unbound] for p in digits(f)]
        if not movable.any() or not len(a):
            continue
        target = arc(rest)[-1]
        def distances(p):
            x,y = segment_pairs(a,b,p[:-1],p[1:])
            d = y-x
            return y,d,np.linalg.norm(d,axis=2)
        def penalty(gap):
            return np.sum(np.maximum(0,RADIUS+.001-gap)**2)
        p = rest.copy()
        best = penalty(distances(p)[-1])
        if best==0:
            continue
        eye = np.eye(len(p))
        bend = np.diff(eye,n=2,axis=0)[movable[1:-1]]
        inverse = np.zeros_like(eye)
        region = np.ix_(movable,movable)
        inverse[region] = np.linalg.inv((eye+1.2*bend.T@bend)[region])
        for _ in range(18):
            near,d,gap = distances(p)
            bone,edge = np.nonzero(gap<RADIUS+.001)
            if not len(edge):
                break
            v = p[edge+1]-p[edge]
            t = ((near[bone,edge]-p[edge])*v).sum(1)/np.maximum(1e-12,(v*v).sum(1))
            row = (1-t[:,None])*eye[edge]+t[:,None]*eye[edge+1]
            response = row@inverse
            weight = np.maximum(.05,(row*response).sum(1))
            depth = gap[bone,edge]
            push = (RADIUS+.0015-depth)/np.maximum(1e-8,depth)/weight
            reaction = response.T@(d[bone,edge]*push[:,None])
            p += reaction/max(1,np.max(np.linalg.norm(reaction,axis=1))/.004)
            for _ in range(8):
                edges = np.diff(p,axis=0)
                size = np.linalg.norm(edges,axis=1)
                residual = target-size.sum()
                if abs(residual)<1e-8:
                    break
                grad = np.diff(eye,axis=0).T@(edges/np.maximum(1e-10,size[:,None]))
                direction = inverse@grad
                p += direction*(residual/max(1e-10,np.sum(grad*direction)))
            if np.linalg.norm(p-rest,axis=1).max()>.024 or abs(arc(p)[-1]-target)>1e-7:
                break
            cost = penalty(distances(p)[-1])
            if cost<best:
                best = cost
                f["strings"][index] = [point.round(7).tolist() if free else k
                                   for point,free,k in zip(p,movable,path)]


def incident_edges(xyz,node):
    """Remeshing may insert tiny edges at a pin. Stop at its first exit on each side."""
    lo = hi = node
    while lo>0 and np.linalg.norm(xyz[lo]-xyz[node])<RADIUS:
        lo -= 1
    while hi+1<len(xyz) and np.linalg.norm(xyz[hi]-xyz[node])<RADIUS:
        hi += 1
    return slice(lo,hi)


def digit_gaps(frame,xyz,pins):
    """A later pass near a joint must have its own explicit pin."""
    p,q = segment_pairs(*digits(frame),xyz[:-1],xyz[1:])
    distances = np.linalg.norm(p-q,axis=2).reshape(10,3,-1)
    for node,k in pins:
        distances[k,:,incident_edges(xyz,node)] = np.inf
    return distances.min((1,2)),distances


def clearance_by_digit(frame,xyz,pins,bound,cord=0):
    gaps,distances = digit_gaps(frame,xyz,pins)
    hits = {}
    for k in sorted(bound):
        if gaps[k]<RADIUS:
            bone,edge = divmod(int(distances[k].argmin()),len(xyz)-1)
            start = 1+4*(k%5)+bone
            side = NAMES[k][0]
            hits[NAMES[k]] = dict(cord=cord,segment=edge,bone=[side+str(start),side+str(start+1)],
                                  distanceMm=round(float(gaps[k])*1000,3))
    return gaps,hits


def finger_report(frame):
    bound = set().union(*(contacts(path) for path in frame["strings"]))
    gap = np.full(10,np.inf)
    ordered,other = [],[]
    for cord,path in enumerate(frame["strings"]):
        xyz = np.array([anchor(frame,k) for k in path])
        s = arc(xyz)
        pins = []
        for node,joint,k in visits(path):
            pins.append((node,k))
            ordered.append(dict(cord=cord,node=node,joint=joint,digit=NAMES[k],
                                role="tie" if node==0 else "support",
                                arcMm=round(float(s[node])*1000,3)))
        distances,hits = clearance_by_digit(frame,xyz,pins,bound,cord)
        gap = np.minimum(gap,distances)
        other.extend(dict(digit=name,**hit) for name,hit in hits.items())
    return dict(attached=[NAMES[k] for k in sorted(bound)],contacts=ordered,
                otherStrandNear=other,
                nearMm={NAMES[k]:round(float(d)*1000,2) for k,d in enumerate(gap)
                        if k not in bound and d<RADIUS})


def rotate(points, pivot, axis, angle):
    """Rodrigues rotation for a batch of poses (angles in radians)."""
    delta = np.cross(axis,points-pivot)
    return points+np.sin(angle)*delta+(1-np.cos(angle))*np.cross(axis,delta)


def candidates(rest, combined, thumb=False):
    """Flex about the knuckle and PIP, leaving the palm and all lengths intact."""
    first,second = np.diff(rest,axis=0)[:2]
    axis = first/max(1e-12,np.linalg.norm(first))
    normal = np.cross(first,second)
    initial = np.arctan2(np.linalg.norm(normal),first@second)
    if np.linalg.norm(normal)<1e-8:
        normal = np.cross(axis,np.eye(3)[np.argmin(abs(axis))])
    normal /= max(1e-12,np.linalg.norm(normal))
    lateral = np.cross(normal,axis)
    if combined:
        # Low-discrepancy samples of spread, flexion and coupled distal curl.
        lattice = np.arange(1,769)[:,None]*np.sqrt([2,3,5])
        splay,bend,curl = (2*(lattice%1)-1).T
        splay,bend,curl = 17*splay,38*bend,48*curl
    else:
        splay,bend = np.meshgrid(np.arange(-12,13,3),np.arange(-20,21,4))
        splay,bend = splay.ravel(),bend.ravel()
        curl = .45*bend
    turn = np.clip(np.radians(curl),-initial,np.radians(105)-initial)[:,None,None]
    poses = np.broadcast_to(rest,(len(turn),4,3)).copy()
    poses[:,3:] = rotate(poses[:,3:],rest[2],normal,.65*turn)
    poses[:,2:] = rotate(poses[:,2:],rest[1],normal,turn)
    poses = rotate(poses,rest[0],normal,np.radians(bend)[:,None,None])
    poses = rotate(poses,rest[0],lateral,np.radians(splay)[:,None,None])
    if not thumb:
        return poses
    # Thumb opposition also rotates the first metacarpal at the wrist.
    # The other four knuckles belong to the rigid arch.
    axis = rest[0]/max(1e-12,np.linalg.norm(rest[0]))
    u = np.cross(axis,np.eye(3)[np.argmin(abs(axis))])
    u /= max(1e-12,np.linalg.norm(u))
    v = np.cross(axis,u)
    theta = np.arange(24)[:,None]*(np.pi/12)
    axes = np.cos(theta)*u+np.sin(theta)*v
    tilt = np.radians(np.arange(2,17,2))[:,None,None,None]
    swivel = rotate(rest,0,axes[:,None],tilt)
    return np.concatenate([poses,swivel.reshape(-1,4,3)])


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


def trajectory_gap(poses, xyz, radius, exclude=()):
    """Restrict the distance matrix to segments within reach of this digit."""
    low,high = poses.min((0,1))-radius,poses.max((0,1))+radius
    a,b = xyz[:-1],xyz[1:]
    near = ((np.minimum(a,b)<=high)&(np.maximum(a,b)>=low)).all(1)
    for node in exclude:
        near[incident_edges(xyz,node)] = False
    if not near.any():
        return np.full(len(poses),np.inf)
    return bone_gaps(poses,a[near],b[near])


def options(frames,i,k,rest,neighbors,guard,combined,visual=False):
    key = "L" if k<5 else "R"
    start = 1+4*(k%5)
    hand = np.array(frames[i][key])
    poses = (candidates(rest-hand[0],combined,k%5==0)+hand[0]).round(6)
    if k%5:
        # Screen out backwards knuckles in the palm's local frame, even
        # if a later pass starts from an already adjusted position.
        forward = .5*(hand[9]+hand[13])-hand[0]
        normal = np.cross(hand[5]-hand[17],forward)*(1 if key=="R" else -1)
        normal /= max(1e-12,np.linalg.norm(normal))
        proximal = poses[:,1]-poses[:,0]
        poses = poses[proximal@normal>=-.36*np.linalg.norm(proximal,axis=1)]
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
    # A feasible source pose takes priority over a tiny residual overlap.
    # Keep index zero as the incumbent for pair searches and later sweeps.
    retain = gap>=min(RADIUS,gap[0])
    poses,gap = poses[retain],gap[retain]
    score = 100*np.maximum(0,RADIUS-gap)**2
    if gap.max()>=RADIUS:
        score[gap<RADIUS] += 1.
    if visual:
        score += .002*np.maximum(0,radius-gap)**2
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
    offset = poses-rest
    score += .0012*np.sum(offset**2,axis=(1,2))
    for j in (i-1,i+1):
        if 0<=j<len(frames):
            other = np.asarray(frames[j][key][start:start+4])
            # Compare the articulation relative to each knuckle, not the
            # (possibly very fast) translation of the hand.
            motion = (poses-poses[:,:1])-(other-other[:1])
            score += .0018*np.sum(motion**2,axis=(1,2))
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
        valid = np.flatnonzero(cost<=cost[0]+2e-5)
        ids = valid[np.linspace(0,len(valid)-1,min(32,len(valid)),dtype=int)]
        pools.append((poses[ids],cost[ids]))
    (left,cl),(right,cr) = pools
    a,b = np.repeat(left,len(right),axis=0),np.tile(right,(len(left),1,1))
    score = (cl[:,None]+cr).ravel()
    shift = (b-b[:,:1])-(a-a[:,:1])
    score += .004*np.sum(shift**2,axis=(1,2))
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


def finger_directions(paths,annotations):
    """Validate and interpolate the optional wrist-relative measurements."""
    changed = set()
    for row in annotations:
        name,keys = row["digit"],row["keys"]
        if name not in NAMES or not row["evidence"].strip() or not keys:
            raise ValueError("指姿需要手指名称、画面依据和关键帧")
        k = NAMES.index(name)
        times = [key[0] for key in keys]
        if (not all(type(i) is int and 0<=i<len(paths) for i in times)
                or any(a>=b for a,b in zip(times,times[1:]))):
            raise ValueError("指姿帧号必须在片内且递增")
        local = np.asarray([key[1:] for key in keys],float)/1000
        if local.shape!=(len(keys),4,3) or not np.isfinite(local).all():
            raise ValueError("每个指姿须有相对手腕的四个三维点，单位毫米")
        indices = range(times[0],times[-1]+1)
        positions = np.stack([np.interp(indices,times,x) for x in local.reshape(len(keys),12).T],
                             axis=1).reshape(-1,4,3)
        links = np.diff(positions,axis=1,prepend=np.zeros((len(indices),1,3)))
        size = np.linalg.norm(links,axis=2,keepdims=True)
        if size.min()<1e-8:
            raise ValueError("指姿包含重合关节或相反方向，请补充中间姿势")
        for i,directions in zip(indices,links/size,strict=True):
            if (i,k) in changed or any(k in contacts(path) for path in paths[i]):
                raise ValueError(f"第 {i} 帧 {name} 已有指姿或挂绳，不能移动")
            changed.add((i,k))
            yield i,k,directions


def pose_free_digits(frames,annotations,guard):
    """Apply explicit direction keys to an already reconstructed track."""
    from motion import RIG
    changed = set()
    for i,k,directions in finger_directions([f["strings"] for f in frames],annotations):
        side,start = NAMES[k][0],1+4*(k%5)
        hand = frames[i][side]
        base = np.linalg.norm(np.asarray(hand[start])-hand[0])
        lengths = np.r_[base,RIG["fingers"][k%5]]
        points = hand[0]+np.cumsum(directions*lengths[:,None],axis=0)
        hand[start:start+4] = points.round(7).tolist()
        changed.add((i,k))
    for i,k in sorted(changed):
        side,start = NAMES[k][0],1+4*(k%5)
        pose = np.asarray(frames[i][side][start:start+4])
        if swept_distance(frames,i,side,start,pose[None])[0]<guard:
            raise ValueError(f"第 {i} 帧 {NAMES[k]} 指姿与球过近")


def articulate(frames,spec):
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
    refine_supports(frames,neighbors,guard)
    refine_fast_passes(frames,guard)


def refine_fast_passes(frames,guard):
    """Recheck interpolated free digits at four times the normal density.

    Only revisit the ends of a close pass. Keep the current pose in the
    candidate set, protect both adjacent intervals and cap the correction.
    """
    neighbors = [[] for _ in frames]
    affected = set()
    for i,paths in intervals(frames,32):
        bound = contacts(frames[i]["strings"][0]) | contacts(frames[i+1]["strings"][0])
        near = set(np.flatnonzero(swept_gaps(frames[i],frames[i+1],paths)<RADIUS))-bound
        for k in near:
            affected.update([(i,k),(i+1,k)])
        neighbors[i].append((i+1,bound,paths))
        neighbors[i+1].append((i,bound,paths[::-1]))
    for i,k in sorted(affected):
        side,start = NAMES[k][0],1+4*(k%5)
        joints = slice(start,start+4)
        rest = np.asarray(frames[i][side][joints])
        poses,cost = options(frames,i,k,rest,neighbors[i],guard,True,visual=True)
        offset = np.linalg.norm(poses-rest,axis=2).max(1)
        cost[offset>.012] = np.inf
        best = cost.argmin()
        if best and cost[best]<cost[0]:
            frames[i][side][joints] = poses[best].tolist()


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


def visit_arcs(frame):
    """Material distances distinguish two visits to the very same joint."""
    path = frame["strings"][0]
    s = arc(np.array([anchor(frame,k) for k in path]))
    positions = {}
    for node,joint,k in visits(path):
        positions.setdefault((joint,k),[]).append(s[node])
    return s[-1],positions


def sample_pins(hands,xyz,s,u,common):
    """Locate retained anchors on the player's re-meshed path.

    Only common named references can be pins. A spatial coincidence alone
    never creates a new attachment. Resolve ties in material coordinates.
    """
    for (joint,k),left,right in common:
        mask = np.linalg.norm(xyz-anchor(hands,joint),axis=1)<1e-8
        for a,b in zip(left,right):
            if not mask.any():
                break
            j = int(np.argmin(np.where(mask,abs(s-((1-u)*a+u*b)),np.inf)))
            mask[j] = False
            yield j,k


def interval_contacts(a,b,paths):
    """Share the same remeshed pins between the solver and the independent audit."""
    la,left = visit_arcs(a)
    lb,right = visit_arcs(b)
    common = [(key,left[key],right[key]) for key in left.keys() & right.keys()]
    bound = {k for _,k in left.keys() | right.keys()}
    changed = {NAMES[key[1]] for key in left.keys() | right.keys()
               if len(left.get(key,()))!=len(right.get(key,()))}
    samples = []
    for h,xyz in enumerate(paths,1):
        u = h/(len(paths)+1)
        pose = {k:(1-u)*np.asarray(a[k])+u*np.asarray(b[k]) for k in ("L","R","body")}
        s = arc(xyz)
        pins = list(sample_pins(pose,xyz,s,u,common))
        samples.append((u,pose,xyz,pins,abs(s[-1]-((1-u)*la+u*lb))))
    return bound,changed,samples


def pinned_poses(rest,pin):
    """Swivel around base-to-pin, flex the distal chain, preserve both anchors."""
    a,b = np.diff(rest,axis=0)[pin-1:pin+1]
    normal = np.cross(a,b)
    axis = rest[pin]-rest[0]
    span = np.linalg.norm(axis)
    area = np.linalg.norm(normal)
    if span<1e-8 or area<1e-10:
        # A straight or folded joint has no measured bend plane.
        return rest[None]
    angle = np.arctan2(area,a@b)
    bend,turn = np.meshgrid(np.arange(-18,19,3),np.arange(-16,17,4))
    flex = np.clip(np.radians(bend.ravel())[:,None,None],-angle,max(0,np.radians(95)-angle))
    poses = np.repeat(rest[None],len(flex),axis=0)
    poses[:,pin+1:] = rotate(poses[:,pin+1:],rest[pin],normal/area,flex)
    poses = rotate(poses,rest[0],axis/span,np.radians(turn.ravel())[:,None,None]).round(7)
    poses[:,[0,pin]] = rest[[0,pin]]
    return np.unique(poses,axis=0)


def adjust_support(frames,i,k,pin,rest,samples,guard):
    """Accept only improvements without sacrificing any sampled clearance."""
    side,start = NAMES[k][0],1+4*(k%5)
    joints = slice(start,start+4)
    current = np.array(frames[i][side][joints])
    poses = np.concatenate([current[None],pinned_poses(rest[i,k],pin)])
    ball = swept_distance(frames,i,side,start,poses)
    delta = poses-rest[i,k]
    valid = (ball>=min(guard,ball[0])) & (np.linalg.norm(delta,axis=2).max(1)<.012)
    cost = .005*(delta**2).sum((1,2))
    lengths = np.linalg.norm(np.diff(rest[i,k],axis=0),axis=1)
    for j in sorted({j for j,_,_,_ in samples if j!=i}):
        # Bound the extra per-frame motion to 5 mm and each bone's
        # change in direction correction to about eight degrees.
        shift = delta-(np.asarray(frames[j][side][joints])-rest[j,k])
        valid &= np.linalg.norm(shift,axis=2).max(1)<.005
        valid &= (np.linalg.norm(np.diff(shift,axis=1),axis=2)<=.14*lengths).all(1)
        cost += .015*(shift**2).sum((1,2))
    valid[0] = True  # The incumbent is always the reference for the clearance tests.
    if not valid[1:].any():
        return False
    poses,cost = poses[valid],cost[valid]
    hand = np.asarray(frames[i][side])
    for j,u,xyz,pins in samples:
        other = np.asarray(frames[j][side])
        moving = poses*(1-u)+other[joints]*u
        peers = np.delete((hand[1:]*(1-u)+other[1:]*u).reshape(5,4,3),k%5,axis=0)
        spacing = bone_gaps(moving,peers[:,:3].reshape(-1,3),peers[:,1:].reshape(-1,3))
        gap = trajectory_gap(moving,xyz,RADIUS,(node for node,digit in pins if digit==k))
        cost[(spacing<min(.012,spacing[0])) | (gap<min(RADIUS,gap[0]))] = np.inf
        cost += (4. if i==j else 1.)*np.maximum(0,RADIUS-gap)**2
        if not np.isfinite(cost[1:]).any():
            return False
    best = cost.argmin()
    if cost[best]>=cost[0]-1e-12:
        return False
    frames[i][side][joints] = poses[best].tolist()
    return True


def refine_supports(frames,neighbors,guard):
    """Resolve other strands against supported fingers without moving any string node."""
    rest = np.array([[f["L"][1:],f["R"][1:]] for f in frames]).reshape(len(frames),10,4,3)
    samples = [[] for _ in frames]
    active = [set() for _ in frames]
    changing = [set() for _ in frames]
    for i,f in enumerate(frames):
        path = f["strings"][0]
        xyz = np.array([anchor(f,key) for key in path])
        pins = [(node,k) for node,_,k in visits(path)]
        samples[i].append((i,0.,xyz,pins))
        gap = digit_gaps(f,xyz,pins)[0]
        active[i].update(k for _,k in pins if gap[k]<RADIUS)
        for j,_,paths in neighbors[i]:
            if j<=i:
                continue
            bound,changed,rows = interval_contacts(f,frames[j],paths)
            changing[i].update(changed)
            changing[j].update(changed)
            for u,pose,xyz,pins,_ in rows:
                samples[i].append((j,u,xyz,pins))
                samples[j].append((i,1-u,xyz,pins))
                gap = digit_gaps(pose,xyz,pins)[0]
                for h in (i,j):
                    active[h].update(k for k in bound if gap[k]<RADIUS)
    targets = []
    for i,group in enumerate(active):
        for k in sorted(group):
            pins = {(int(key[1:])-1)%4 for _,key,digit in visits(frames[i]["strings"][0])
                    if k==digit}
            if NAMES[k] not in changing[i] and len(pins)==1 and pins<={1,2}:
                targets.append((i,k,pins.pop()))
    # Never alter a handoff or a digit constrained at several distinct joints.
    for _ in range(6):
        changed = False
        for i,k,pin in targets:
            changed |= adjust_support(frames,i,k,pin,rest,samples[i],guard)
        if not changed:
            break
        targets.reverse()


def audit(frames,steps=8):
    """Sample the single-cord player. Separate handoffs from other near passes."""
    from armcord import arm_gaps
    arm_min = np.inf
    count,exceptions,drift = 0,[],0.
    other,transitions = [],[]
    for i,paths in intervals(frames,steps):
        a,b = frames[i:i+2]
        bound,changed,rows = interval_contacts(a,b,paths)
        worst = np.full(10,np.inf)
        closest = {}
        for u,pose,xyz,pins,error in rows:
            count += 1
            arm_min = min(arm_min,arm_gaps(pose["body"],xyz)[0].min())
            drift = max(drift,error)
            gaps,hits = clearance_by_digit(pose,xyz,pins,bound)
            worst = np.minimum(worst,gaps)
            for name,hit in hits.items():
                if name not in closest or hit["distanceMm"]<closest[name]["distanceMm"]:
                    closest[name] = dict(between=[i,i+1],fraction=u,digit=name,**hit)
        for name,hit in closest.items():
            (transitions if name in changed else other).append(hit)
        near = {NAMES[k]:round(float(d)*1000,2) for k,d in enumerate(worst)
                if k not in bound and d<RADIUS}
        if near:
            exceptions.append(dict(between=[i,i+1],nearMm=near))
    return dict(samples=count,maxLengthErrorMm=float(drift*1000),fingerReview=exceptions,
                otherStrandReview=other,transitionReview=transitions,
                minArmClearanceMm=round(float(arm_min)*1000,3))
