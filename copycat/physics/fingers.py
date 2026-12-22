"""Finger articulation, ordered string contacts and phalanx clearance checks."""
from collections import Counter, defaultdict
from itertools import zip_longest

import numpy as np
from copycat.physics.cord import anchor, arc
from copycat.playback import intervals
from copycat.physics.dynamics import digits, FINGER_CLEARANCE
from copycat.motion import CORD_RADIUS, GEOMETRY, reference

NAMES = [side+digit for side in ("L","R")
         for digit in ("Thumb","Index","Middle","Ring","Little")]
RADIUS = FINGER_CLEARANCE


# The pose fitter can use a soft guard. Reports always check the full tube
# against the finger capsules, including the interiors of the contact edges.
DISPLAY = np.array(GEOMETRY["fingerRadiiMm"]*2)/1000 + CORD_RADIUS
TOLERANCE = .000001  # 1 µm covers storage/rounding at tangent points.


def visits(path):
    """Do not collapse repeated passes through one joint or treat wrists as fingers."""
    for node,item in enumerate(path):
        key = reference(item)
        if key and key[0] in "LR" and int(key[1:]):
            digit = (0 if key[0]=="L" else 5)+(int(key[1:])-1)//4
            yield node,key,digit


def contacts(path):
    return {digit for _,_,digit in visits(path)}


def contact_timeline(frames):
    """Inclusive runs of the exact named contacts. Resampling cannot create events."""
    ranges = {name:[] for name in NAMES}
    events = []
    previous = defaultdict(list)
    for i,f in enumerate(frames):
        states = {name:[] for name in NAMES}
        current = defaultdict(list)
        for cord,path in enumerate(f["strings"]):
            for node,joint,k in visits(path):
                role = "tie" if node==0 else "support"
                item = path[node]
                contact = dict(cord=cord,joint=joint,role=role)
                if isinstance(item,dict):
                    contact.update(along=item["along"],side=item["side"])
                states[NAMES[k]].append(contact)
                current[cord,role,NAMES[k]].append((joint,contact.get("along",0.)))
        for name,state in states.items():
            runs = ranges[name]
            if runs and runs[-1]["contacts"]==state:
                runs[-1]["endFrame"] = i
            else:
                runs.append(dict(startFrame=i,endFrame=i,contacts=state))
        if i:
            for key in sorted(previous.keys() | current.keys()):
                before,after = previous[key],current[key]
                if len(before)!=len(after):
                    # Keep a repeated visit in place when the other visit drops.
                    shared = Counter(before) & Counter(after)
                    before = list((Counter(before)-shared).elements())
                    after = list((Counter(after)-shared).elements())
                cord,role,name = key
                for old,new in zip_longest(before,after):
                    if old==new:
                        continue
                    joint,along = new or old
                    action = "pickup" if old is None else "release" if new is None else "slide"
                    event = dict(frame=i,t=f["t"],action=action,digit=name,cord=cord,
                                 role=role,joint=joint,along=along,count=1)
                    if action=="slide":
                        event.update(fromJoint=old[0],fromAlong=old[1])
                    events.append(event)
        previous = current
    return dict(digits=ranges,events=events,thresholdMm=dict(zip(NAMES,(DISPLAY*1000).round(3).tolist())),
                toleranceMm=TOLERANCE*1000)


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
    s = np.divide(bb*ee-cc*dd,det,out=np.zeros_like(bb,dtype=float),where=det>1e-14*aa*cc)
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


def deflect_strands(frames, fixed, index=0, *, budgets=None):
    """Slide a free strand around unbound phalanges before changing the pose.

    Test whole edges, including the interior of long ones. Split the reaction
    barycentrically, couple adjacent particles and reproject arc length.
    Measured junctions, axle entries and explicit pins have zero mobility.
    """
    for i,f in enumerate(frames):
        path = f["strings"][index]
        movable = np.array([reference(k) is None and j not in fixed.get(i,())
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
        target = arc(rest)[-1] if budgets is None else budgets[i]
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
                if budgets is not None:
                    residual = min(0., residual)
                if abs(residual)<1e-8:
                    break
                grad = np.diff(eye,axis=0).T@(edges/np.maximum(1e-10,size[:,None]))
                direction = inverse@grad
                p += direction*(residual/max(1e-10,np.sum(grad*direction)))
            error = arc(p)[-1]-target
            if np.linalg.norm(p-rest,axis=1).max()>.024 or (
                    abs(error) if budgets is None else error)>1e-7:
                break
            cost = penalty(distances(p)[-1])
            if cost<best:
                best = cost
                f["strings"][index] = [point.round(7).tolist() if free else k
                                   for point,free,k in zip(p,movable,path)]


def incident_edges(xyz,node,radius=RADIUS):
    """Remeshing may insert tiny edges at a pin. Stop at its first exit on each side."""
    lo = hi = node
    while lo>0 and np.linalg.norm(xyz[lo]-xyz[node])<radius:
        lo -= 1
    while hi+1<len(xyz) and np.linalg.norm(xyz[hi]-xyz[node])<radius:
        hi += 1
    return slice(lo,hi)


def digit_gaps(frame,xyz,pins,*,radii=None):
    """The preliminary pose fit ignores unsolved pins. Final checks pass only the tie."""
    p,q = segment_pairs(*digits(frame),xyz[:-1],xyz[1:])
    distances = np.linalg.norm(p-q,axis=2).reshape(10,3,-1)
    for node,k in pins:
        radius = RADIUS if radii is None else radii[k]
        distances[k,:,incident_edges(xyz,node,radius)] = np.inf
    return distances.min((1,2)),distances


def penetrations(frame,xyz,path,cord=0):
    """Worst full-segment penetration per digit. Only this cord's own tie can exit inside."""
    tied = [(0,k) for node,joint,k in visits(path) if node==0 and joint in ("L10","R10")]
    gaps,distances = digit_gaps(frame,xyz,tied,radii=DISPLAY)
    hits = []
    for k in np.flatnonzero(gaps<DISPLAY-TOLERANCE):
        bone,edge = divmod(int(distances[k].argmin()),len(xyz)-1)
        start = 1+4*(k%5)+bone
        side = NAMES[k][0]
        hits.append(dict(digit=NAMES[k],cord=cord,segment=edge,bone=[side+str(start),side+str(start+1)],
                         distanceMm=round(float(gaps[k])*1000,3),
                         clearanceMm=round(float(gaps[k]-DISPLAY[k])*1000,3)))
    return hits


def sampled_penetrations(a,b,u,xyz,cord=0):
    """Evaluate a rendered path independently of remeshing and support identities."""
    if len(xyz)<2:
        return []
    pose = {k:(1-u)*np.asarray(a[k])+u*np.asarray(b[k]) for k in ("L","R")}
    return penetrations(pose,np.asarray(xyz),a["strings"][cord],cord)


def palm_contacts(frame,xyz,path):
    """Each hand's closest shell contact, excluding only the initial tie exit."""
    from copycat.physics.armcord import hand_shell_gaps
    if len(xyz)<2:
        return
    xyz = np.asarray(xyz,float)
    for side in "LR":
        points = xyz
        first,start = 0,0.
        if path[0]==side+"10":
            # Exempt just the contiguous piece inside the tie joint. A long
            # first edge can cross the palm after it leaves that joint.
            radius = DISPLAY[2]
            first = incident_edges(xyz,0,radius).stop-1
            if np.linalg.norm(xyz[first+1]-xyz[0])<radius:
                continue
            edge = xyz[first+1]-xyz[first]
            v = xyz[first]-xyz[0]
            along = v@edge
            start = (np.sqrt(along**2+(edge@edge)*(radius**2-v@v))-along)/(edge@edge)
            points = xyz[first:].copy()
            points[0] += start*edge
        gaps,u,normal = hand_shell_gaps(side,frame[side],points)
        j = int(gaps.argmin())
        along = u[j] if j else start+(1-start)*u[j]
        yield side,first+j,along,gaps[j],normal[j]


def hand_shell_penetrations(frame,xyz,path,cord=0):
    """Worst wrist, palm or thumb-saddle intersection per hand and cord."""
    return [dict(side=side,cord=cord,segment=j,along=round(float(u),6),
                 clearanceMm=clearance_mm(gap))
            for side,j,u,gap,_ in palm_contacts(frame,xyz,path) if gap < -TOLERANCE]


def finger_report(frame):
    bound = [NAMES[k] for k in sorted(set().union(*(contacts(path) for path in frame["strings"])))]
    ordered,hits = [],[]
    for cord,path in enumerate(frame["strings"]):
        xyz = np.array([anchor(frame,k) for k in path])
        s = arc(xyz)
        for node,joint,k in visits(path):
            item = path[node]
            contact = dict(cord=cord,node=node,joint=joint,digit=NAMES[k],
                           role="tie" if node==0 else "support",
                           arcMm=round(float(s[node])*1000,3))
            if isinstance(item,dict):
                axis_point = anchor(frame,joint)
                if item["along"]:
                    end = anchor(frame,joint[0]+str(int(joint[1:])+1))
                    axis_point = axis_point + item["along"]*(end-axis_point)
                contact.update(point=item["point"],along=item["along"],side=item["side"],
                               offsetMm=((xyz[node]-axis_point)*1000).round(3).tolist())
            ordered.append(contact)
        hits.extend(penetrations(frame,xyz,path,cord))
    near = {}
    for hit in hits:
        name = hit["digit"]
        if name not in bound:
            near[name] = min(near.get(name,np.inf),hit["distanceMm"])
    return dict(attached=bound,contacts=ordered,penetrations=hits,
                otherStrandNear=[hit for hit in hits if hit["digit"] in bound],nearMm=near)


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
        near[incident_edges(xyz,node,radius)] = False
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


def articulate(frames, division):
    """Solve digit rotations at source times against the player's swept cord."""
    from copycat.physics.collision import ball_radius
    guard = ball_radius(division)+.013+.004
    rest = np.array([[f["L"][1:],f["R"][1:]] for f in frames]).reshape(len(frames),10,4,3)
    neighbors = [[] for _ in frames]
    for i,paths in intervals(frames,division):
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
    refine_fast_passes(frames,guard,division)


def refine_fast_passes(frames,guard,division):
    """Recheck interpolated free digits at four times the normal density.

    Only revisit the ends of a close pass. Keep the current pose in the
    candidate set, protect both adjacent intervals and cap the correction.
    """
    neighbors = [[] for _ in frames]
    affected = set()
    for i,paths in intervals(frames,division,32):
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


def visit_arcs(frame,cord):
    """Material distances distinguish two visits to the very same joint."""
    path = frame["strings"][cord]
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


def interval_contacts(a,b,paths,*,for_fit=False,cord=0):
    """Only the preliminary pose fit needs to locate in-bone placeholders."""
    la,left = visit_arcs(a,cord)
    lb,right = visit_arcs(b,cord)
    common = [(key,left[key],right[key]) for key in left.keys() & right.keys()]
    bound = {k for _,k in left.keys() | right.keys()}
    def counts(track):
        total = Counter()
        for (_,k),positions in track.items():
            total[k] += len(positions)
        return total
    starts,ends = counts(left),counts(right)
    changed = {NAMES[k] for k in bound if starts[k]!=ends[k]}
    samples = []
    for h,xyz in enumerate(paths,1):
        u = h/(len(paths)+1)
        pose = {k:(1-u)*np.asarray(a[k])+u*np.asarray(b[k]) for k in ("L","R","body")}
        s = arc(xyz)
        pins = list(sample_pins(pose,xyz,s,u,common)) if for_fit else []
        error = s[-1]-((1-u)*la+u*lb)
        if a.get("unresolved") is not None:
            error = max(0., error - ((1-u)*a["unresolved"][cord]+u*b["unresolved"][cord]))
        samples.append((u,pose,xyz,pins,abs(error)))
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
        gap = trajectory_gap(moving,xyz,DISPLAY[k],(node for node,digit in pins if digit==k))
        cost[(spacing<min(.012,spacing[0])) | (gap<min(DISPLAY[k],gap[0]))] = np.inf
        cost += (4. if i==j else 1.)*np.maximum(0,DISPLAY[k]-gap)**2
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
        gap = digit_gaps(f,xyz,pins,radii=DISPLAY)[0]
        active[i].update(k for _,k in pins if gap[k]<DISPLAY[k])
        for j,_,paths in neighbors[i]:
            if j<=i:
                continue
            bound,changed,rows = interval_contacts(f,frames[j],paths,for_fit=True)
            changing[i].update(changed)
            changing[j].update(changed)
            for u,pose,xyz,pins,_ in rows:
                samples[i].append((j,u,xyz,pins))
                samples[j].append((i,1-u,xyz,pins))
                gap = digit_gaps(pose,xyz,pins,radii=DISPLAY)[0]
                for h in (i,j):
                    active[h].update(k for k in bound if gap[k]<DISPLAY[k])
    targets = []
    for i,group in enumerate(active):
        for k in sorted(group):
            path = frames[i]["strings"][0]
            if any(isinstance(path[node],dict) for node,_,digit in visits(path) if digit==k):
                continue  # A projected contact must stay on its solved phalanx.
            pins = {(int(key[1:])-1)%4 for _,key,digit in visits(path) if k==digit}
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


def clearance_mm(m):
    """Omitted body geometry or an undrawn surface has no measurable gap."""
    return round(float(m)*1000,3) if np.isfinite(m) else None


def audit(frames,division,steps=8):
    """Sample each independent cord. Only its own tie may exit inside a digit."""
    from copycat.physics.torso import arm_torso_gap
    from copycat.physics.armcord import (LIMBS, LOWER_BODY, TORSO, body_gaps,
                                         forearm_lower_gaps, hand_lower_gaps, hand_pair_gap)
    arm_min = torso_min = lower_min = neck_min = head_min = np.inf
    lower_hits = set()
    hand_min,forearm_min = (dict.fromkeys("LR",np.inf) for _ in range(2))
    pose_review = []
    arm_torso_min = dict.fromkeys("LR",np.inf)
    arm_torso_review = []
    pair_min,pair_review = np.inf,[]
    count,exceptions,drift = 0,[],0.
    other,transitions,collisions,shell_hits = [],[],[],[]
    cords = range(len(frames[0]["strings"]))
    batches = ((cord,i,paths) for cord in cords for i,paths in intervals(frames,division,steps,cord=cord))
    for cord,i,paths in batches:
        a,b = frames[i:i+2]
        _,changed,rows = interval_contacts(a,b,paths,cord=cord)
        attached = {NAMES[k] for f in (a,b) for path in f["strings"] for k in contacts(path)}
        closest,shell = {},{}
        for u,pose,xyz,_,error in rows:
            count += 1
            body_gap = body_gaps(pose["body"],xyz)[0]
            # The pose is common to both cords. A negative shell gap calls for
            # visual review even if every strand stays clear of the body.
            if cord==0:
                pair_gap = hand_pair_gap(pose["L"],pose["R"])
                pair_min = min(pair_min,pair_gap)
                if pair_gap<0:
                    pair_review.append(round(a["t"]+u*(b["t"]-a["t"]),6))
                closest_part = np.inf
                closest_arm = np.inf
                for side in "LR":
                    gap = arm_torso_gap(pose["body"],side)
                    arm_torso_min[side] = min(arm_torso_min[side],gap)
                    closest_arm = min(closest_arm,gap)
                    hand = hand_lower_gaps(pose["body"],pose[side],side=side).min()
                    forearm = forearm_lower_gaps(pose["body"],side).min()
                    hand_min[side] = min(hand_min[side],hand)
                    forearm_min[side] = min(forearm_min[side],forearm)
                    closest_part = min(closest_part,hand,forearm)
                if closest_part<0:
                    pose_review.append(round(a["t"]+u*(b["t"]-a["t"]),6))
                if closest_arm<0:
                    arm_torso_review.append(round(a["t"]+u*(b["t"]-a["t"]),6))
            arm_min = min(arm_min,body_gap[:len(LIMBS)].min())
            torso_min = min(torso_min,body_gap[TORSO].min())
            lower = body_gap[LOWER_BODY].min()
            lower_min = min(lower_min,lower)
            if lower<0:
                lower_hits.add(round(a["t"]+u*(b["t"]-a["t"]),6))
            neck_min = min(neck_min,body_gap[-2].min())
            head_min = min(head_min,body_gap[-1].min())
            drift = max(drift,error)
            for hit in penetrations(pose,xyz,a["strings"][cord],cord):
                name = hit["digit"]
                if name not in closest or hit["distanceMm"]<closest[name]["distanceMm"]:
                    closest[name] = dict(between=[i,i+1],fraction=u,**hit)
            for hit in hand_shell_penetrations(pose,xyz,a["strings"][cord],cord):
                side = hit["side"]
                if side not in shell or hit["clearanceMm"]<shell[side]["clearanceMm"]:
                    shell[side] = dict(between=[i,i+1],fraction=u,
                                       t=round(a["t"]+u*(b["t"]-a["t"]),6),**hit)
        shell_hits.extend(shell.values())
        collisions.extend(closest.values())
        for name,hit in closest.items():
            if name in attached:
                (transitions if name in changed else other).append(hit)
        near = {name:hit["distanceMm"] for name,hit in closest.items() if name not in attached}
        if near:
            exceptions.append(dict(between=[i,i+1],cord=cord,nearMm=near))
    return dict(samples=count,maxLengthErrorMm=float(drift*1000),fingerReview=exceptions,
                otherStrandReview=other,transitionReview=transitions,penetrations=collisions,
                handShellPenetrations=shell_hits,
                minArmClearanceMm=round(float(arm_min)*1000,3),
                minCordLowerBodyClearanceMm=clearance_mm(lower_min),
                lowerBodyFailedSeconds=sorted(lower_hits),
                minHandLowerBodyClearanceMm={s:clearance_mm(v) for s,v in hand_min.items()},
                minForearmLowerBodyClearanceMm={s:clearance_mm(v) for s,v in forearm_min.items()},
                handLowerBodyReviewSeconds=pose_review,
                minArmTorsoClearanceMm={s:clearance_mm(v) for s,v in arm_torso_min.items()},
                armTorsoReviewSeconds=arm_torso_review,
                minHandPairClearanceMm=clearance_mm(pair_min),
                handPairReviewSeconds=pair_review,
                minCordTorsoClearanceMm=round(float(torso_min)*1000,3),
                minCordNeckClearanceMm=round(float(neck_min)*1000,3),
                minCordHeadClearanceMm=round(float(head_min)*1000,3))
