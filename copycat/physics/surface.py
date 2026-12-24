"""Finite-radius hand contacts for a single continuous material path.

The tracking mesh supplies a topology and an image-space prior. Replace each
temporary bone reference by a surface visit, then enforce segment clearance
and the material budget together. All distances below are in metres.
"""
from collections import Counter
from typing import NamedTuple

import numpy as np

from copycat.motion import CORD_RADIUS, contact_id, inserted_contacts, reference, support_stacks
from copycat.physics.armcord import body_gaps, body_step_limits
from copycat.physics.cord import anchor, arc, transfer_pins
from copycat.physics.dynamics import digits
from copycat.physics.factors import FactorGraph
from copycat.physics.fingers import (DISPLAY, TOLERANCE, closest_pairs, finger_distances,
                                     finger_factors, incident_edges, segment_pairs, visits)
from copycat.physics.torso import arm_torso_gap

DIRECTIONS = dict(front=(0,0,1), back=(0,0,-1), right=(1,0,0),
                  left=(-1,0,0), up=(0,1,0), down=(0,-1,0))
RADII = np.repeat(DISPLAY, 3)
# The chord of two knots 20 degrees apart must also clear the capsule.
SKIN = .00022


def unit(v):
    return v/max(1e-12,np.linalg.norm(v))


def support_radius(digit, layer):
    return DISPLAY[digit]+layer*(2*CORD_RADIUS)


def section(hand, joint, along):
    """Centre and local direction, using the bisector at a bent knuckle."""
    i = int(joint[1:])
    if i%4==0 and along:
        raise ValueError(f"{joint} 指尖的 along 只能为 0")
    hand = np.asarray(hand)
    a = hand[i]
    b = hand[i+1] if i%4 else a
    prev = unit(a-hand[i-1]) if i%4!=1 else np.zeros(3)
    tangent = unit(b-a)
    if not along:
        tangent = unit(prev+tangent)
    if np.linalg.norm(tangent)<.5:
        tangent = prev if prev@prev>.5 else np.array([0.,1.,0.])
    return a+along*(b-a),tangent


def validate_support(hand, node, frame):
    joint = node["joint"]
    center,axis = section(hand,joint,node["along"])
    delta = np.asarray(node["point"])-center
    radius = support_radius((int(joint[1:])-1)//4,node["layer"])
    if not radius-1e-6 <= np.linalg.norm(delta) <= radius+.00035:
        raise ValueError(f"第 {frame} 帧 {joint} 支点偏离指节表面，请重新求解")
    if abs(delta@axis)>1e-6:
        raise ValueError(f"第 {frame} 帧 {joint} 支点偏离 along 指定的截面，法线须垂直于指骨轴")
    start = 1+4*((int(joint[1:])-1)//4)
    finger = np.asarray(hand[start:start+4])
    edges = np.diff(finger,axis=0)
    offsets = np.asarray(node["point"])-finger[:-1]
    t = np.clip((offsets*edges).sum(1)/np.maximum(1e-15,(edges*edges).sum(1)),0,1)
    if np.linalg.norm(offsets-t[:,None]*edges,axis=1).min()<radius-1e-6:
        raise ValueError(f"第 {frame} 帧 {joint} 支点进入指骨，请重新求解")
    if node["side"]!="auto":
        direction = np.asarray(DIRECTIONS[node["side"]])
        if delta@(direction-axis*(axis@direction)) < -1e-7:
            raise ValueError(f"第 {frame} 帧 {joint} 支点与标注的绕行侧不符")
    return unit(delta)


def clearance(points, a, b, radii=RADII):
    bones = b-a
    d = points[:,None]-a
    t = np.clip((d*bones).sum(2)/np.maximum(1e-15,(bones*bones).sum(1)),0,1)
    return np.linalg.norm(d-t[:,:,None]*bones,axis=2)-radii


class WrapState(NamedTuple):
    normal: np.ndarray
    axis: np.ndarray
    entry: float
    folded: bool
    neighbors: tuple


def transport_normal(normal, old_axis, axis):
    """Carry a pad normal by the shortest rotation between unit finger axes."""
    cosine = old_axis@axis
    if cosine<=-1+1e-10:
        # A half turn has no unique rotation axis. Preserve the radial side.
        return unit(normal-axis*(axis@normal))
    turn = np.cross(old_axis,axis)
    change = np.cross(turn,normal)
    return normal+change+np.cross(turn,change)/(1+cosine)


def wrap(center, axis, radius, ends, side, previous, bones, neighbors, approach=None, *,
         adaptive, shared=None, layers=1, roll=None):
    """Tangents from the two free legs to a circular section of the pad.

    A fold must take opposite tangents even for two coincident axle visits.
    The selected side is a hemisphere in the source camera frame. In auto
    mode the reaction opposes the sum of the tensions. At a straightening
    span, the arriving strand determines which side of the pad it occupies.
    """
    def radial(v):
        return v-axis*(axis@v)

    legs = [radial(p-center) for p in ends]
    folded = len(legs)==2 and unit(legs[0])@unit(legs[1])>.5
    pull = sum(unit(v) for v in legs)
    if side=="auto":
        desired = -pull
        # For an open span the bisector of the two legs has two branches.
        # The pull vanishes and reverses at collinearity. Changing branch
        # there would teleport the strand through the finger.
        if previous is not None:
            prior = transport_normal(previous.normal,previous.axis,axis)
            if previous.neighbors==neighbors:
                approach = prior
        if approach is not None and len(legs)==2 and legs[0]@legs[1]<=0:
            direction = np.cross(axis,unit(legs[0])-unit(legs[1]))
            if direction@approach<0:
                direction = -direction
            if abs(direction@approach)>1e-7:
                desired = unit(direction)
        if previous is not None:
            desired += .6*prior
            if roll is not None:
                desired = np.cos(roll)*prior+np.sin(roll)*np.cross(axis,prior)
    else:
        desired = radial(np.asarray(DIRECTIONS[side]))
        if np.linalg.norm(desired)<1e-6:
            raise ValueError(f"绕行侧 {side} 与手指方向平行，请选择另一侧")
    if np.linalg.norm(desired)<1e-7:
        desired = np.cross(axis,legs[0])
    if np.linalg.norm(desired)<1e-7:
        desired = radial(np.eye(3)[np.argmin(abs(axis))])
    desired = unit(desired)
    across = np.cross(axis,desired)
    # A bent digit can occlude part of the ring. Select an exposed normal
    # on the specified side rather than projecting through a neighbouring bone.
    theta = np.linspace(-np.pi,np.pi,73)
    normals = np.cos(theta)[:,None]*desired+np.sin(theta)[:,None]*across
    r = radius+SKIN
    # A radial stack has one angular degree of freedom. Test every layer
    # against neighbouring fingers before fixing the shared normal.
    gaps = np.minimum.reduce([clearance(center+(r+h*2*CORD_RADIUS)*normals,*bones).min(1)
                              for h in range(layers)])
    cost = abs(theta) + 1e5*np.maximum(0,.00005-gaps)
    if side!="auto":
        cost[abs(theta)>np.pi/2+1e-7] = np.inf
    elif previous is not None:
        # A fold can tighten as the neighbouring contact changes. Allow
        # rolling around the pad, but keep the next sample on its visible
        # hemisphere instead of jumping directly to the far face.
        cost[normals@prior < -1e-7] = np.inf
    normal = normals[cost.argmin()] if shared is None else shared
    across = np.cross(axis,normal)
    turns = []
    for v in legs:
        alpha = np.arctan2(v@across,v@normal)
        beta = np.arccos(min(1.,r/max(1e-10,np.linalg.norm(v))))
        turns.append((alpha,beta))
    if len(turns)==2:
        # Minimise total wrap while keeping the two legs on different
        # sides of the support. At a hairpin preserve a consistent order.
        def angle(i, sign):
            alpha,beta = turns[i]
            if abs(alpha)<=beta:
                return 0.
            return sign*((sign*alpha)%(2*np.pi)-beta)
        choices = [(angle(0,s),angle(1,-s)) for s in (-1,1)]
        # When both legs still double back, swapping the two tangents
        # unwinds the loop through the finger. Keep their material order
        # on a continuing span. With adaptive slack, a single pickup or
        # release can also keep the order. A fixed-length remount needs
        # both branches available to satisfy the material constraint.
        if folded and previous and previous.folded and (
                previous.neighbors==neighbors or
                adaptive and any(a==b for a,b in zip(previous.neighbors,neighbors))):
            angles = choices[int(previous.entry>0)]
        else:
            def score(pair):
                flip = previous is not None and pair[0]*previous.entry<0
                return round(sum(map(abs,pair)),6)+(.3 if flip else 0.)
            angles = min(choices,key=score)
    else:
        alpha,beta = turns[0]
        angles = [np.sign(alpha)*max(0,abs(alpha)-beta),0.]

    def knots(angle):
        step = min(np.deg2rad(20),2*np.arccos(radius/r))
        n = int(np.ceil(abs(angle)/step))
        t = np.linspace(0.,angle,n+1)[1:,None]
        def ring(a):
            return np.cos(a)*normal+np.sin(a)*across
        if shared is not None and n:
            # The inner polyline is inscribed. For the outer visit use
            # intersections of successive tangents: an inscribed chord
            # here would eat into the backing strand between the samples.
            half = angle/(2*n)
            points = center+r*np.vstack((ring(t-half)/np.cos(half),ring(t[-1:])))
        else:
            points = center+r*ring(t)
        # An adjacent finger may block one of the theoretical tangents.
        # Let the segment solve below find the exit around both capsules.
        blocked = np.flatnonzero(clearance(points,*bones).min(1)<-.0005)
        return list(points[:blocked[0]] if len(blocked) else points)

    state = WrapState(normal,axis,angles[0],folded and angles[0]*angles[1]<0,neighbors)
    return knots(angles[0])[::-1],center+r*normal,knots(angles[1]),state


def support_legs(route, xyz, counts, i):
    ends,skip,neighbors = [],[],[]
    for step in (-1,1):
        j = i+step
        if j==len(route):
            break
        while (0<j<len(route)-1 and not isinstance(route[j],(str,tuple))
               and counts[tuple(xyz[j])]==1 and np.linalg.norm(xyz[j]-xyz[i])<.022):
            skip.append(j)
            j += step
        ends.append(xyz[j])
        neighbor = next((contact_id(route[h]) for h in range(j,-1 if step<0 else len(route),step)
                         if isinstance(route[h],str)),None)
        neighbors.append(neighbor)
    return ends,skip,tuple(neighbors)


def reserve_folds(frames,i,marks,prior,division,*,adaptive=False):
    """Keep an unloaded neighbour out of a continuing return's contact arc."""
    from copycat.physics.collision import ball_radius
    from copycat.physics.fingers import contacts, options, trajectory_gap

    f = frames[i]
    route = f["strings"][0]
    bound = contacts(route)
    xyz = np.array([anchor(f,key) for key in route])
    counts = Counter(tuple(p) for p in xyz)
    ordinal = Counter()
    # Fit the intended arc first with the supporting fingers fixed. A
    # neighbour closing over that arc should yield before either tangent
    # gets trimmed. Only consider fingers on the same hand with no load.
    a,b = digits(f)
    locked = np.repeat([k in bound for k in range(len(DISPLAY))],3)
    obstacles = a[locked],b[locked],RADII[locked]
    for (j,key,k),mark in zip((v for v in visits(route) if v[0]),marks,strict=True):
        prev = prior.get((k,ordinal[k]))
        ordinal[k] += 1
        if prev is None or not prev.folded:
            continue
        ends,_,neighbors = support_legs(route,xyz,counts,j)
        center,axis = section(f[key[0]],key,mark["along"])
        left,p,right,state = wrap(center,axis,support_radius(k,mark["layer"]),ends,mark["side"],
                                  prev,obstacles,neighbors,adaptive=adaptive)
        if not state.folded or not left or not right:
            continue
        pad = np.array([*left,p,*right])
        start = (k//5)*5
        for other in range(start,start+5):
            if other in bound:
                continue
            joints = slice(1+4*(other%5),5+4*(other%5))
            rest = np.asarray(f[key[0]][joints])
            radius = DISPLAY[other]+SKIN
            if trajectory_gap(rest[None],pad,radius)[0]>=radius:
                continue
            guard = ball_radius(division)+.017
            poses,cost = options(frames,i,other,rest,[],guard,True,visual=True)
            gap = trajectory_gap(poses,pad,radius)
            cost[gap<radius] = np.inf
            cost[np.linalg.norm(poses-rest,axis=2).max(1)>.012] = np.inf
            if np.isfinite(cost).any():
                f[key[0]][joints] = poses[cost.argmin()].tolist()


def pickup_normal(previous, index, route, i, mark, axis, annotations):
    """Find the incoming material span before a new support splits it."""
    path = previous["strings"][index]
    pins = [j for j,node in enumerate(path) if reference(node)]
    before = [contact_id(path[j]) for j in pins]
    after = [contact_id(annotations.get(j,key)) for j,key in enumerate(route) if isinstance(key,str)]
    pos = sum(isinstance(key,str) for key in route[:i])
    if not 0<pos<len(pins) or pos not in inserted_contacts(before,after):
        return None
    a,b = pins[pos-1:pos+1]
    xyz = np.array([anchor(previous,node) for node in path[a:b+1]])
    joint = mark["joint"]
    center,old_axis = section(previous[joint[0]],joint,mark["along"])
    _,point = closest_pairs(center[None],center[None],xyz[:-1],xyz[1:])
    delta = point[0]-center
    return transport_normal(unit(delta-old_axis*(old_axis@delta)),old_axis,axis)


def seed(frame, index, marks, prior, bones, previous, *, adaptive, roll=None):
    route = frame["strings"][index]
    entries = [(i,key,k) for i,key,k in visits(route) if i]
    if marks is None:
        marks = [dict(joint=key,along=0.,side="auto",layer=0) for _,key,_ in entries]
    annotations = {i:mark for (i,_,_),mark in zip(entries,marks,strict=True)}
    xyz = np.array([anchor(frame,k) for k in route],float)
    counts = Counter(tuple(p) for p in xyz)
    skip,arcs,state = set(),{},{}
    # Retain real junctions and all material references. Discard only the
    # local samples of the old centre line replaced by the two tangents.
    # Compute inner layers first, then emit arcs and history in material
    # order. Either leg can be the outer strand in a reversed mount.
    stacks = {j:group for group in support_stacks(marks) for j in group}
    ordinal = Counter()
    visits_in_order = []
    for _,_,k in entries:
        visits_in_order.append((k,ordinal[k]))
        ordinal[k] += 1
    for j in sorted(range(len(entries)),key=lambda j:marks[j]["layer"]):
        (i,key,k),mark = entries[j],marks[j]
        if mark["joint"]!=key:
            raise ValueError(f"绳路接触与标注不符 {key}")
        center,axis = section(frame[key[0]],key,mark["along"])
        ends,local,neighbors = support_legs(route,xyz,counts,i)
        skip.update(local)
        visit = visits_in_order[j]
        stack = stacks.get(j,[j])
        shared = state[visits_in_order[stack[0]]].normal if mark["layer"] else None
        approach = None
        if previous and mark["side"]=="auto" and visit not in prior:
            approach = pickup_normal(previous,index,route,i,mark,axis,annotations)
        left,p,right,state[visit] = wrap(center,axis,support_radius(k,mark["layer"]),ends,mark["side"],
                                         prior.get(visit),bones,neighbors,approach,adaptive=adaptive,
                                         shared=shared,layers=1 if mark["layer"] else len(stack),roll=roll)
        arcs[i] = left,dict(mark,point=p.tolist()),right
    path,ids = [],[]
    for i,key in enumerate(route):
        if i in arcs:
            left,mark,right = arcs[i]
            path.extend([*left,mark,*right])
            ids.extend([None]*(1+len(left)+len(right)))
        elif i not in skip:
            path.append(key)
            ids.append(i)
    return path,ids,{key:state[key] for key in visits_in_order}


def sphere_samples(n):
    i = np.arange(n)
    angle = np.pi*(3-np.sqrt(5))*i
    z = 1-(2*i+1)/n
    radius = np.sqrt(1-z*z)
    return np.c_[radius*np.cos(angle),radius*np.sin(angle),z]


DIRECTIONS_3D = sphere_samples(96)


def detour(a,b,point,normal,depth,bones,tie):
    """Shortest sampled two-edge detour with both chords outside the hand."""
    # Test only capsules within reach of a candidate segment's bounding box.
    start,end = bones
    lo,hi = np.minimum(a,b)-.052,np.maximum(a,b)+.052
    test = ((np.minimum(start,end)<=hi) & (np.maximum(start,end)>=lo)).all(1)
    start,end,radii = start[test],end[test],RADII[test,None]
    def clear(p,q,first):
        x,y = segment_pairs(start,end,p,q)
        gap = np.linalg.norm(x-y,axis=2)-radii
        if first and tie is not None:
            gap[np.flatnonzero(test)//3==tie] = np.inf
        return gap.min(0)>=-1e-7
    for size in (1.,3.,9.,24.):
        r = min(.04,size*(depth+SKIN))
        if size==1.:
            options = point+r*normal[None]
        else:
            options = point+r*np.vstack([normal,DIRECTIONS_3D])
        valid = options[clear(a[None],options,True)]
        valid = valid[clear(valid,b[None],False)]
        if len(valid):
            score = np.linalg.norm(valid-a,axis=1)+np.linalg.norm(valid-b,axis=1)
            return valid[score.argmin()]
        if r==.04:
            break
    return None


def project(frame, index, marks=None, prior=None, *, budget=None, adaptive=True, locked=(),
            preserve_depth=False, previous=None, body_constraint=False, roll=None):
    """Solve the final mesh. Return the route and next exposure's contact normals."""
    from copycat.physics.reach import ArmAnchor
    from copycat.physics.cord import FoldPoint
    bones = digits(frame)
    path,ids,state = seed(frame,index,marks,prior or {},bones,previous,adaptive=adaptive,roll=roll)
    xyz = np.array([anchor(frame,k) for k in path],float)
    root = path[0]
    tie = (2 if root=="L10" else 7) if root in ("L10","R10") else None
    fixed = [isinstance(k,(dict,str,tuple)) or i in locked for k,i in zip(path,ids)]
    fixed[-1] = True
    # Equal measured guides are one variable even after remeshing.
    groups = {}
    source = [groups.setdefault(tuple(p),j) if ids[j] is not None and isinstance(path[j],list) else j
              for j,p in enumerate(xyz)]
    pinned = {label for label,lock in zip(source,fixed) if lock}
    fixed = [label in pinned for label in source]
    body = np.asarray(frame["body"]) if body_constraint else None
    margin = .003
    reference_points = limits = planes = None
    # No remeshing or displacement can shorten the chords between hard pins.
    if budget is not None and arc(xyz[fixed])[-1] > budget+2e-8:
        raise ValueError(f"固定支点之间的最短绳路超过预算 {budget}")

    def violations(points,merit=None):
        nonlocal reference_points,limits,planes
        error = 0. if budget is None else arc(points)[-1]-budget
        length_error = max(0.,error) if adaptive else abs(error)
        # Penetration only adds to the merit. Reject a non-improving
        # length before evaluating any body geometry during backtracking.
        if merit is not None and length_error**2>=merit:
            return None
        if body is None:
            return length_error,0.,None
        if reference_points is None or np.any(np.linalg.norm(points-reference_points,axis=1)>limits):
            planes = body_gaps(body,points)
            limits = body_step_limits(planes[0],margin)
            reference_points = points
        penetration = max(0.,-float(planes[0].min()))
        return length_error,penetration,planes

    pending = None
    split_edges = set()
    for iteration in range(100):
        gap,diff,near = finger_distances(xyz,bones,RADII,tie)
        depth = -float(gap.min())
        if depth<=1e-7:
            residual,penetration,contacts = pending or violations(xyz)
            if residual<2e-8 and not penetration:
                return [k if isinstance(k,(str,dict,ArmAnchor,FoldPoint)) else p.round(9).tolist()
                        for k,p in zip(path,xyz)],state
            # Tangent chords belong to the contact mesh. Moving just one
            # endpoint changes the selected entry/exit on the finger.
            mobile = ~np.asarray(fixed) & np.array([i is not None for i in ids])
            touching = gap.min(0)<=.0001
            mobile[:-1] &= ~touching
            mobile[1:] &= ~touching
            graph = FactorGraph(xyz,mobile,dims=2 if preserve_depth else 3,labels=source)
            if not graph.nodes.shape[1]:
                break
            graph.add("tracking",graph.nodes,np.zeros((len(xyz),graph.dims)))
            finger_factors(graph,(gap,diff,near),weight=1e8,margin=.003)
            if contacts is not None:
                gaps,u,normal = contacts
                r,c = np.nonzero(gaps<margin)
                # Leave room for finite contact stiffness and export rounding.
                graph.contacts("body",c,u[r,c],normal[r,c],TOLERANCE-gaps[r,c],weight=1e8)
            step = graph.step(budget,adaptive)
            if not step.any():
                break
            step /= max(1.,np.linalg.norm(step,axis=1).max()/.003)
            # A first-order length-preserving escape can introduce a small
            # second-order length error. Test both actual violations in metres.
            merit = residual**2+penetration**2
            for _ in range(12):
                trial = xyz+step
                candidate = violations(trial,merit)
                if candidate is not None and candidate[0]**2+candidate[1]**2<merit:
                    xyz,pending = trial,candidate
                    break
                step *= .5
            else:
                break
            continue
        # A mesh edit invalidates the closest pairs from the accepted step.
        pending = reference_points = None
        bone,j = np.unravel_index(gap.argmin(),gap.shape)
        edge = xyz[j+1]-xyz[j]
        t = np.clip((near[bone,j]-xyz[j])@edge/max(1e-15,edge@edge),0,1)
        normal = unit(diff[bone,j])
        if normal@normal<.5:
            normal = unit(np.cross(bones[1][bone]-bones[0][bone],edge))
            if normal@normal<.5:
                normal = np.eye(3)[np.argmin(abs(edge))]
        # Trim a clipped sample before inserting a tangent. Subdividing
        # between two overlapping capsules cannot open a real passage.
        # Retain interior measurements, including both occurrences of a
        # junction. Start by pushing an embedded vertex out of the skin.
        pick = j+int(t>.5)
        if min(t,1-t)<.02 and not fixed[pick] and ids[pick] is not None:
            candidate = xyz[pick]+normal*(depth+SKIN)
            if clearance(candidate[None],*bones).min()>=0:
                xyz[np.array(source)==source[pick]] = candidate
                continue
        removable = [k for k in (j,j+1) if not fixed[k] and source.count(source[k])==1]
        # Splitting cannot clear a chord whose endpoint is itself inside
        # the blocking capsule. Trim that endpoint before its neighbour.
        blocked = []
        if removable:
            inside = clearance(xyz[removable],*bones)[:,bone] < -1e-7
            blocked = [k for k,hit in zip(removable,inside) if hit]
        point = None
        if not blocked and min(t,1-t)>1e-5:
            # A dense mesh can have several knots inside the tie. Apply
            # the same local exit rule as the whole-segment check.
            exiting = tie is not None and j < incident_edges(xyz,0,DISPLAY[tie]).stop
            point = detour(xyz[j],xyz[j+1],near[bone,j],normal,depth,bones,tie if exiting else None)
        signature = tuple(xyz[j:j+2].round(7).flat)
        if not blocked and point is None and signature not in split_edges:
            # Do not discard a measured bend on the other end of a
            # long edge. Keep the local normal and progressively split.
            if min(t,1-t)>.03 and np.linalg.norm(edge)>.018:
                candidate = near[bone,j]+normal*(depth+SKIN)
                if (clearance(candidate[None],*bones).min()>=0
                        and np.linalg.norm(xyz-candidate,axis=1).min()>.002):
                    point = candidate
                    split_edges.add(signature)
        if point is not None and len(path)<256:
            xyz = np.insert(xyz,j+1,point,axis=0)
            path.insert(j+1,None)
            ids.insert(j+1,None)
            fixed.insert(j+1,False)
            source.insert(j+1,max(source)+1)
        elif removable:
            cut = min(blocked or removable,key=lambda k:(ids[k] is not None,abs(j+t-k)))
            xyz = np.delete(xyz,cut,axis=0)
            for values in (source,ids,fixed,path):
                values.pop(cut)
        else:
            raise ValueError(f"指骨 {bone} 与不可移动绳段 {j} 重叠 {depth*1000:.2f} mm")
    actual = arc(xyz)[-1]
    if body is not None:
        _,penetration,_ = pending or violations(xyz)
        if penetration:
            raise ValueError(f"指面绕行后绳与身体间隙不足，穿透 {penetration*1000:.3f} mm，绳长 {actual:.5f} m，预算 {budget}")
    raise ValueError(f"指面绕行后绳长 {actual:.5f} m，预算 {budget}，穿透 {depth*1000:.3f} mm")


def align_grip(frame,index=0,scale=1.):
    """A tracked grip locates the bend, not the centre of the finger.
    Move a rigid hand towards the two legs by the length of the rounded
    corner divided by their combined pull. Refit the two-link arm on the
    elbow circle nearest its original observation.
    """
    path = frame["strings"][index]
    points = np.array([anchor(frame,k) for k in path])
    for hand in "LR":
        forces = []
        for i,key,k in visits(path):
            if not i or key[0]!=hand:
                continue
            legs = []
            for step in (-1,1):
                j = i+step
                while 0<j<len(path)-1 and not isinstance(path[j],str) and np.linalg.norm(points[j]-points[i])<.054:
                    j += step
                if 0<=j<len(points):
                    legs.append(unit(points[j]-points[i]))
            if len(legs)==2:
                pull = legs[0]+legs[1]
                angle = np.arccos(np.clip(-legs[0]@legs[1],-1,1))
                forces.append(DISPLAY[k]*angle*pull/max(.5,pull@pull))
        if not forces:
            continue
        delta = scale*np.mean(forces,axis=0)
        shift_hand(frame,hand,delta)


def shift_hand(frame,hand,delta):
    sh = 5 if hand=="L" else 6
    body = frame["body"]
    root,elbow,wrist = np.array(body[sh:sh+5:2])
    a,b = np.linalg.norm(elbow-root),np.linalg.norm(wrist-elbow)
    d = np.linalg.norm(wrist+delta-root)
    if min(a,b,d)<.01:
        return
    axis = (wrist+delta-root)/d
    d = np.clip(d,abs(a-b)+1e-5,a+b-1e-5)
    target = root+d*axis
    h = (d*d+a*a-b*b)/(2*d)
    direction = unit(elbow-root-axis*((elbow-root)@axis))
    if np.linalg.norm(direction)<.5:
        return
    candidate = root+axis*h+direction*np.sqrt(max(0.,a*a-h*h))
    # A cord adjustment must not push the arm back through the chest.
    pose = np.asarray(body)
    gap = arm_torso_gap(pose,hand,candidate,target)
    if gap<.001 and gap<arm_torso_gap(pose,hand):
        return
    body[sh+2] = candidate.tolist()
    frame[hand] = (np.asarray(frame[hand])+(target-wrist)).tolist()
    body[sh+4] = frame[hand][0]


def registration_candidates(frame,index,calibrated,transfer,visible=True):
    """Search a small neighbourhood of the observed grip, with fixed ball XY."""
    def clone():
        return dict(frame,body=frame["body"].copy(),strings=frame["strings"].copy())
    hands = sorted({key[0] for i,key,k in visits(frame["strings"][index]) if i})
    root = frame["strings"][index][0]
    if transfer:
        # The wrist intercept fixes one hand. Recover the extra wrap
        # length from the other hand along the departing strand.
        direction = unit(anchor(frame,frame["strings"][index][1])-anchor(frame,root))
        for amount in (0.,.006,.012,.018,.024,.03):
            trial = clone()
            if amount:
                shift_hand(trial,root[0],amount*direction)
            yield trial
        return
    if not calibrated:
        yield clone()
        if root!="CW":
            return
    if hands:
        # Prefer a smaller correction when the grip is occluded.
        scales = (1.,.75) if visible else (.75,1.)
        for scale in (*scales,1.25,.5,1.5,0.,1.75,2.):
            trial = clone()
            if scale:
                align_grip(trial,index,scale)
            yield trial
    else:
        yield clone()
    # A short catch or two opposing contacts on the same hand can have
    # zero net pull. Vary the uncertain wrist depth before changing XY.
    if root!="CW" and root[0] not in hands:
        hands.append(root[0])
    if root=="CW" and not hands:
        hands = ["R","L"]
    for distance in (.006,.012,.020):
        for hand in hands:
            for direction in DIRECTIONS.values():
                trial = clone()
                align_grip(trial,index)
                shift_hand(trial,hand,distance*np.array(direction))
                yield trial
    if root=="CW" and not calibrated:
        # Only raw estimates may move the endpoints here. A calibrated
        # path already has coupled sweep bounds and a fixed weight track.
        for dz in (.012,-.012,.024,-.024,.04,-.04,.06,-.06):
            for scale in (1.,.5,1.5):
                trial = clone()
                align_grip(trial,index,scale)
                ball = np.array(frame["balls"][index])
                ball[2] += dz
                if np.linalg.norm(ball-frame["weight"])<.05:
                    continue
                trial["balls"] = [ball.tolist()]
                yield trial
        # Resolve a counterweight hidden inside a grasp along the camera
        # axis. Its image position and the hand's bone lengths stay fixed.
        for dz in (.015,-.015,.03,-.03):
            for scale in (1.,1.5,2.):
                trial = clone()
                trial["weight"] = [*frame["weight"][:2],frame["weight"][2]+dz]
                align_grip(trial,index,scale)
                yield trial


def guard_grip(trial,spec,i,previous):
    """Keep the swept hand on its measured side of the moving ball."""
    from copycat.physics.collision import HAND_RADII, ball_radius, hand_samples
    radius = ball_radius(spec["division"])
    for side in "LR":
        back = any(a<=i<=b and key==side for a,b,key in spec.get("behind",()))
        sign = 1 if back else -1
        def relative(frame):
            return hand_samples(np.asarray(frame[side]))-frame["balls"][0]
        offsets = relative(trial)
        if np.linalg.norm(offsets,axis=1).min()>.18:
            continue
        u = (np.arange(1,9)[:,None,None]/8 if previous else np.ones((1,1,1)))
        offsets = offsets*u
        if previous:
            offsets += relative(previous)*(1-u)
        required = (radius+HAND_RADII+.004)**2
        z2 = required-(offsets[:,:,:2]**2).sum(2)
        shift = np.where(z2>0,(np.sqrt(np.maximum(z2,0))-sign*offsets[:,:,2])/u[:,:,0],0).max()
        if shift>.00001:
            shift_hand(trial,side,np.array([0.,0.,sign*min(.035,shift+.0003)]))


def crossing_penalty(points):
    """Prefer separated layers where two long, observed legs cross in XY."""
    edges = np.diff(points,axis=0)
    long = np.flatnonzero(np.linalg.norm(edges[:,:2],axis=1)>.03)
    i,j = long[np.asarray(np.triu_indices(len(long),1))]
    def cross(a,b):
        return a[:,0]*b[:,1]-a[:,1]*b[:,0]
    a,b = edges[i],edges[j]
    delta = points[j]-points[i]
    det = cross(a,b)
    det[abs(det)<1e-9] = np.inf
    u,v = cross(delta,b)/det,cross(delta,a)/det
    inside = (u>0.01)&(u<.99)&(v>.01)&(v<.99)
    gap = abs(u*a[:,2]-v*b[:,2]-delta[:,2])
    return np.maximum(0,2*CORD_RADIUS-gap[inside]).sum()


def register(frame,index,marks,prior,budget,adaptive,spec,i,previous=None):
    """Find an exterior route within the measured length and line tolerance."""
    from copycat.checks.linecheck import compare_lines, distances, line_targets, projection, samples
    from copycat.physics.fingers import hand_shell_penetrations

    row = spec.fit_observations[i] if spec else {}
    visible = row.get("status")=="visible"
    failure = None
    best = None
    target = row["limit"]*.6 if visible else 5.
    strokes = [samples(line) for line in row.get("lines",[])] if row.get("status")=="partial" else []
    weights = [h.get("weight",1.) for h in row.get("lineHints",[])] or [1.]*len(strokes)
    # Until the axle intercepts the strand, both the measured wrist and
    # the pickup guide in its local frame are independent observations.
    event = spec and next((e for e in spec.get("armTransfers",()) if e["lift"]<=i<=e["release"]),None)
    locked = transfer_pins(event,i) if event else ()
    transfer = event and i<=event["contact"]
    shared_rig = len(frame["strings"])>1

    def candidates():
        # Moving a shared hand here would invalidate the other cord's
        # solution. On a continuing auto contact try rolling around the
        # same visible hemisphere while retaining the ordered tangents.
        for trial in registration_candidates(frame,index,spec is not None and not shared_rig,transfer,visible):
            yield trial,None
            if (not best and shared_rig and spec and adaptive and len(spec.routes[i])==2
                    and not marks and i not in spec.traced and not row.get("lines")
                    and spec.routes[i][-1]==f"Y{index}"):
                # A short return can trap several interpolated samples inside
                # the tie. Reseed just this unobserved chord; all clearance
                # and length tests still apply, including the finger exit.
                direct = dict(frame,strings=frame["strings"].copy())
                direct["strings"][index] = [frame["strings"][index][j] for j in (0,-1)]
                yield direct,None
            if shared_rig and prior and marks and any(m["side"]=="auto" for m in marks):
                for angle in (20,-20,40,-40,60,-60,80,-80):
                    if best:
                        break
                    yield dict(frame,strings=frame["strings"].copy()),np.radians(angle)

    for attempt,(trial,roll) in enumerate(candidates()):
        if best and not best[0] and (best[1]<=target or attempt>=(12 if visible else 7)):
            break
        try:
            if spec and not transfer and not shared_rig:
                guard_grip(trial,spec,i,previous)
            path,state = project(trial,index,marks,prior,budget=budget,adaptive=adaptive,locked=locked,
                                 previous=previous,body_constraint=spec is not None and not shared_rig,roll=roll,
                                 preserve_depth=bool(spec and i in spec.traced))
            trial["strings"][index] = path
            if transfer:
                from copycat.physics.armcord import project as project_body
                from copycat.physics.fingers import finger_report
                xyz = np.array([anchor(trial,k) for k in path])
                keep = clearance(xyz,*digits(trial)).min(1)<.004
                keep[locked[0]:] = True
                project_body(trial,locked=np.flatnonzero(keep),padding=.001,
                             budget=budget if adaptive else None)
                if finger_report(trial)["penetrations"]:
                    raise ValueError("绕臂校正后绳线与手指冲突")
                path = trial["strings"][index]
            error = 0.
            if visible or strokes:
                xy = projection(trial,np.asarray(spec["ball"][i][:2]),spec["pixelsPerMeter"],index)
                targets = line_targets(path,xy,row)
            if visible:
                errors,extra = compare_lines(xy,row["lines"],row["masks"],targets)
                error = max(*errors,extra or 0.)
                if error>row["limit"]:
                    raise ValueError(f'线位超限 {error:.2f} px')
            elif strokes:
                error = max(w*distances(line,[target]).max()
                            for line,target,w in zip(strokes,targets,weights,strict=True))
            if spec and not shared_rig:
                points = np.array([anchor(trial,k) for k in path])
                if body_gaps(np.array(trial["body"]),points)[0].min()<0:
                    raise ValueError("绳与身体间隙不足")
                if visible and i in spec.traced:
                    error += 8*spec["pixelsPerMeter"]*crossing_penalty(points)
        except ValueError as exc:
            if failure is None:
                failure = exc
            continue
        # Only adaptive spans can shorten after a grip adjustment. On fixed
        # spans a local palm improvement can force a fold between exposures.
        if best and not best[0] and error>=best[1]-.1:
            continue
        depth = 0.
        if spec and adaptive and not shared_rig:
            hits = hand_shell_penetrations(trial,points,path,index)
            depth = max((-hit["clearanceMm"] for hit in hits),default=0.)
        if best is None or depth<best[0] or (depth==best[0] and error<best[1]-.1):
            best = depth,error,trial,state
    if best is None:
        # An inferred support can slide along its own phalanx. Never move
        # an annotated contact or change the sequence of visits.
        if spec is None and marks is None:
            joints = [key for j,key,_ in visits(frame["strings"][index]) if j]
            if len(joints)==1 and int(joints[0][1:])%4:
                for along in (.25,.5,.75,1.):
                    contact = dict(joint=joints[0],along=along,side="auto",layer=0)
                    try:
                        return register(frame,index,[contact],prior,budget,adaptive,spec,i,previous)
                    except ValueError:
                        continue
        raise failure
    frame.update(best[2])
    return best[3]


def match_wraps(prior, previous, current, route):
    """Preserve a continuing visit's wrap when an earlier visit to the same finger drops."""
    if previous is None or current is None or previous == current:
        return prior
    named = dict(zip(previous, prior.values(), strict=True))
    ordinal = Counter()
    result = {}
    for name, digit in zip(current,(k for j,_,k in visits(route) if j),strict=True):
        if name in named:
            result[digit,ordinal[digit]] = named[name]
        ordinal[digit] += 1
    return result


def solve_surfaces(frames,index,budgets=None,*,calibration=None,adaptive=True,supports=None,support_ids=None):
    if calibration:
        supports = calibration.supports
        support_ids = calibration.support_ids
    prior = {}
    for i,f in enumerate(frames):
        marks = supports[i] if supports is not None else None
        budget = budgets[i] if budgets is not None else None
        try:
            if prior and marks:
                a,b = support_ids[i-1:i+1] if support_ids else (None,None)
                if a is None or b is None:
                    def implicit(row):
                        seen = Counter()
                        for mark in row:
                            key = contact_id(mark)
                            seen[key] += 1
                            yield key,seen[key]
                    a,b = list(implicit(supports[i-1])),list(implicit(marks))
                prior = match_wraps(prior,a,b,f["strings"][index])
            if calibration and prior and marks and len(f["strings"])==1:
                reserve_folds(frames,i,marks,prior,calibration["division"],adaptive=adaptive)
            prior = register(f,index,marks,prior,budget,adaptive,calibration,i,frames[i-1] if i else None)
        except ValueError as exc:
            raise ValueError(f"第 {i} 帧第 {index+1} 根绳 {exc}，请复核绕行侧、指姿和绳长") from exc
    if calibration:
        recheck_arms(frames,calibration,budgets if adaptive else None,index=index)


def recheck_arms(frames,spec,budgets,*,index=0):
    """A new wrap changes the material correspondence over a moving sleeve."""
    from copycat.physics.armcord import BodyProjectionError, clear_body
    from copycat.physics.fingers import hand_shell_penetrations, sampled_penetrations
    from copycat.physics.reach import ArmAnchor
    # A hand correction also moves the elbow. Check the complete swept
    # pose, including catches and head passes without an explicit armSide.
    intervals = list(range(len(frames)-1))
    locked = {}
    for i,f in enumerate(frames):
        path = f["strings"][index]
        xyz = np.array([anchor(f,k) for k in path])
        bones = digits(f)
        close = clearance(xyz,*bones).min(1)<.004
        close |= np.array([isinstance(k,tuple) for k in path])
        # Even a long chord with both ends far from the hand can be
        # tangent to a finger. Keep both ends of these chords together.
        tie = {"L10":2,"R10":7}.get(path[0])
        touching = finger_distances(xyz,bones,RADII,tie)[0].min(0)<.001
        close[:-1] |= touching
        close[1:] |= touching
        for ball in f["balls"]:
            close |= np.linalg.norm(xyz-ball,axis=1)<.041
        locked[i] = np.flatnonzero(close)
    clear_body(frames,spec,locked,budgets=budgets,intervals=intervals,index=index)
    for i,f in enumerate(frames):
        xyz = np.array([anchor(f,k) for k in f["strings"][index]])
        if body_gaps(np.asarray(f["body"]),xyz)[0].min() < -1e-6:
            raise BodyProjectionError(f"第 {i} 帧第 {index+1} 根绳指面绕行后穿过身体，请复核转折点与手臂深度")
        if sampled_penetrations(f,f,0.,xyz,index):
            raise ValueError(f"第 {i} 帧第 {index+1} 根绳绕臂约束与指面冲突，请复核绕行侧或指姿")
        path = f["strings"][index]
        if any(isinstance(k,ArmAnchor) for k in path) and hand_shell_penetrations(f,xyz,path,index):
            raise ValueError(f"第 {i} 帧第 {index+1} 根绳绕腕后穿过手掌，请复核入绳角、出绳角及掌向")
