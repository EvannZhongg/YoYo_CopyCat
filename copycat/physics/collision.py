"""Contact guards for the parametric rig. Shoulder midpoint is the origin."""
import numpy as np
from copycat.motion import CATALOG, DIVISIONS, RIG, ball_profile
from copycat.rig.skeleton import filtered


def ball_radius(division):
    spec = ball_profile(division)
    return np.hypot(spec["width"],spec["diameter"])/2000


def _depth_limits(frames, spec):
    """Resolve signed ball gaps against the current pose, including hand refinement."""
    for i,orders in spec.depth_order.items():
        f = frames[i]
        for key,gap in orders.items():
            if key == "Y1":
                point = f["balls"][1]
            elif key == "CW":
                point = f["weight"]
            else:
                point = f[key][spec.grip_indices[key]]
            yield i,key,gap>0,point[2]+gap


def _depth_ceil(z):
    """Smallest exported depth at or above the bound, ignoring binary roundoff."""
    return np.ceil(z*1e5-1e-8)/1e5


def _restrict_depth(lower, upper, limits):
    for i,key,front,bound in limits:
        # Round outwards to the depth grid used by fit_depth and export.
        if front:
            lower[i] = max(lower[i],_depth_ceil(bound))
        else:
            upper[i] = min(upper[i],-_depth_ceil(-bound))
        if lower[i]>upper[i]:
            raise ValueError(f"第 {i} 帧 depthOrder 与 {key} 的相对深度和其他深度或避让约束冲突")


def check_depth_order(frames, spec):
    for i,key,front,bound in _depth_limits(frames,spec):
        z = frames[i]["balls"][0][2]
        if (z-bound if front else bound-z) < -1e-9:
            raise ValueError(f"第 {i} 帧手部和绳路拟合后，球与 {key} 的相对深度违反 depthOrder")


def freehand_bounds(frames, division, limits=(), *, body_bounds=None):
    """Keep the swept 5A axle outside the moving counterweight's envelope.

    At closest approach a separating plane bounds both relative endpoints,
    hence every linear interpolation. On a collision use the nearest point
    in XY and keep both depths on the estimated side of the weight.
    """
    ball = np.array([f["balls"][0] for f in frames], float)
    weight = np.array([f["weight"] for f in frames], float)
    lower, upper = ball[:,2]-.08, ball[:,2]+.08
    if body_bounds is not None:
        lower = np.maximum(lower, body_bounds[0])
        upper = np.minimum(upper, body_bounds[1])
        if (lower > upper).any():
            raise ValueError(f"球深度与骨架避让冲突，请复核 depth 和 behind，帧 {np.flatnonzero(lower>upper)}")
    if limits or body_bounds is not None:
        # Measured depths are rounded to five decimals. Keep exact ±80 mm
        # requests feasible even when binary addition rounds inwards.
        lower,upper = lower.round(5),upper.round(5)
        _restrict_depth(lower,upper,limits)
        ball[:,2] = np.clip(ball[:,2],lower,upper)
    delta = ball-weight
    radius = ball_radius(division)+CATALOG["counterweight"]["diameterMm"]/2000+.0001
    for i, (a,b) in enumerate(zip(delta,delta[1:])):
        v = b-a
        xy = v[:2]
        t = np.clip(-(a[:2]@xy)/max(xy@xy,1e-16),0,1)
        nearest = a[:2]+t*xy
        need = radius**2-nearest@nearest
        if need<=0:
            continue
        pair = slice(i,i+2)
        closest = a+np.clip(-(a@v)/max(v@v,1e-16),0,1)*v
        distance = np.linalg.norm(closest)
        if distance>=radius:
            normal = closest/distance
            side = normal[2]
            bound = (radius-delta[pair,:2]@normal[:2])/side
        else:
            side = a[2]+t*v[2]
            bound = np.sqrt(need) if side>=0 else -np.sqrt(need)
        limit = weight[pair,2]+bound
        # A single annotated endpoint may rule out the prior's crossing side.
        # Try the opposite separating plane before declaring the sweep infeasible.
        if (limits or body_bounds is not None) and ((side>=0 and (limit>upper[pair]).any()) or
                       (side<0 and (limit<lower[pair]).any())):
            side = -1 if side>=0 else 1
            limit = weight[pair,2]+side*np.sqrt(need)
        if side>=0:
            lower[pair] = np.maximum(lower[pair],limit)
        else:
            upper[pair] = np.minimum(upper[pair],limit)
    if (lower>upper).any():
        detail = "，请复核 depthOrder" if limits else "，请复核前后层次"
        raise ValueError(f"{division} 配重与球体扫掠冲突{detail}，帧 {np.flatnonzero(lower>upper)}")
    for f,z in zip(frames,np.clip(ball[:,2],lower,upper)):
        f["balls"][0][2] = round(float(z),5)
    return lower,upper


def head_depth(body, centers, radius):
    """Front depth bound for the entire linear sweep between two exposures.

    In the ear midpoint's frame, minimize projected distance analytically.
    A common bound on relative Z at both ends then holds throughout the
    interval, even if a fast crossing falls between all player samples.
    """
    head = body[:,3:5].mean(1)
    xy = centers[:,:2]-head[:,:2]
    bound = swept_depth_gap(xy, RIG["headRadius"]+radius+.004)
    return np.where(bound>0,head[:,2]+bound,-np.inf)


def swept_depth_gap(xy, reach):
    """Conservative depth gap at both ends of every overlapping XY sweep."""
    delta = np.diff(xy,axis=0)
    u = np.clip(-(xy[:-1]*delta).sum(1)/np.maximum((delta*delta).sum(1),1e-16),0,1)
    nearest = xy[:-1]+delta*u[:,None]
    dz = np.sqrt(np.maximum(0,reach**2-(nearest*nearest).sum(1)))
    return np.maximum(np.r_[0,dz],np.r_[dz,0])


def finger_midpoints(hand):
    # Each group starts a new digit. Never connect a tip to the next MCP.
    fingers = hand[...,1:,:].reshape(*hand.shape[:-2],5,4,3)
    return ((fingers[...,1:,:]+fingers[...,:-1,:])*.5).reshape(*hand.shape[:-2],15,3)


def _arm_bounds(frame, radius, index):
    """Bound the ball against the hand/arm capsules on the working side."""
    ball = np.array(frame["balls"][index])
    body = np.array(frame["body"])
    back,front = np.inf,-np.inf
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = np.asarray(frame[side])
        # Sample cylinders as overlapping spheres, padding for sample spacing.
        palm = np.linspace(hand[0],hand[9],6)
        arm_pts = np.linspace(body[el],body[wr],16)
        upper = np.linspace(body[el-2],body[el],16)
        pts = np.vstack([hand, finger_midpoints(hand), palm, arm_pts, upper])
        buffer = np.r_[np.full(36,.013),np.full(6,.042),np.linspace(.056,.035,16),
                       np.linspace(.069,.052,16)]
        inside = (radius+buffer+.003)**2-((pts[:,:2]-ball[:2])**2).sum(axis=1)
        mask = inside>0
        if mask.any():
            z = pts[mask,2]
            dz = np.sqrt(inside[mask])
            back = min(back,(z-dz).min())
            front = max(front,(z+dz).max())
    return back,front


def clearance(frame, radius, index):
    return max(.155,_arm_bounds(frame,radius,index)[1],frame["balls"][index][2])


def _turn_depth(frames,body,points,radius,index,facing):
    """Fit a continuous camera depth when the working plane changes sides."""
    prior = np.asarray(points)[:,2]
    predicted = filtered(prior,8)
    head_z = body[:,3:5,2].mean(1)
    bound = head_depth(body,np.asarray(points),radius)-head_z
    lower = np.full(len(points),-np.inf)
    upper = np.full(len(points),np.inf)
    # Keep the same side throughout a swept head crossing.
    edges = np.flatnonzero(np.diff(np.r_[False,np.isfinite(bound),False]))
    for start,stop in edges.reshape(-1,2):
        s = slice(start,stop)
        if facing[s].max()>.5 or (predicted[s]-head_z[s]).mean()>=0:
            lower[s] = head_z[s]+bound[s]
        else:
            upper[s] = head_z[s]-bound[s]
    if index is not None:
        for j,f in enumerate(frames):
            back,front = _arm_bounds(f,radius,index)
            if facing[j]>.5:
                lower[j] = max(lower[j],front,.155)
                continue
            # In profile the ball can pass the shoulder plane in open space.
            if abs(points[j][0])<.25 and -.55<points[j][1]<.06:
                back,front = min(back,-.155),max(front,.155)
            if back>front:
                continue
            if lower[j]>back or (upper[j]>=front and predicted[j]>(back+front)/2):
                lower[j] = max(lower[j],front)
            else:
                upper[j] = min(upper[j],back)
    return _smooth_depth(prior,lower,upper)


def separate(frames,division):
    body = np.array([f["body"] for f in frames])
    facing = (body[:,5,0]-body[:,6,0])/RIG["shoulders"]

    def apply(points, radius, index=None):
        if (facing<0).any():
            depth = _turn_depth(frames,body,points,radius,index,facing)
        else:
            depth = np.asarray(points)[:,2] if index is None else [
                clearance(f,radius,index) for f in frames]
            depth = np.maximum(depth,head_depth(body,np.asarray(points),radius))
            # Ease in/out on both sides of an occlusion, including frame zero.
            for seq in (range(1,len(depth)),range(len(depth)-2,-1,-1)):
                for j in seq:
                    k = j-seq.step
                    dt = abs(frames[j]["t"]-frames[k]["t"])
                    depth[j] = max(depth[j],depth[k]-dt*1.25)
        for p,z in zip(points,depth):
            p[2] = round(float(z),5)

    radius = ball_radius(division)
    for i in range(len(frames[0]["balls"])):
        apply([f["balls"][i] for f in frames],radius,i)
    if DIVISIONS[division]["counterweight"]:
        points = [f["weight"] for f in frames]
        apply(points,CATALOG["counterweight"]["diameterMm"]/2000)
    return frames


HAND_RADII = np.r_[np.full(36,.013),np.full(7,.042)]


def hand_samples(hand):
    """Joint, phalanx and palm samples in HAND_RADII order, optionally batched."""
    palm = np.linspace(hand[...,0,:], hand[...,9,:], 7, axis=-2)
    return np.concatenate([hand, finger_midpoints(hand), palm], axis=-2)


def capsule_bounds(poses, behind, radius, *, moving_depth=False):
    """Evaluate eight samples per interval, in bounded blocks of frames."""
    n = len(behind)
    rear = np.array(["head" in h for h in behind])
    front = head_depth(poses["body"],poses["balls"][:,0],radius)
    lower = np.where(rear,-1.1,np.maximum(.155,front))
    upper = np.full(n,1.1)
    upper[rear] = np.minimum(1.1,2*poses["body"][rear,3:5,2].mean(1)-front[rear])
    radii = np.r_[HAND_RADII,
                  np.linspace(.056,.035,21),np.linspace(.069,.052,21)]
    guard2 = (radius+radii+.004)**2
    body = poses["body"]
    # During a fast throw the hand and its ball travel together. Bound
    # corrections to the measured Z trajectory in that moving frame.
    origin = poses["balls"][:,0,2] if moving_depth else np.zeros(n)
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = poses[side]
        # The capsule samples move linearly with the joints. Form them once
        # and interpolate relative to the measured ball in the image.
        pts = np.concatenate([hand_samples(hand),
                              np.linspace(body[:,el],body[:,wr],21,axis=1),
                              np.linspace(body[:,el-2],body[:,el],21,axis=1)],axis=1)
        pts[:,:,:2] -= poses["balls"][:,:,:2]
        pts[:,:,2] -= origin[:,None]
        hidden = np.array([side in h for h in behind])
        for start in range(0,n,128):
            step = np.arange(start*8,min((start+128)*8,8*n-7))
            left = step//8
            right = (step+7)//8
            u = (step%8)[:,None,None]/8
            xyz = pts[left]*(1-u)+pts[right]*u
            dz2 = guard2-xyz[:,:,0]**2-xyz[:,:,1]**2
            dz = np.sqrt(np.maximum(0,dz2))
            back = hidden[(step+4)//8,None]
            lo = np.where((dz2>0)&~back,xyz[:,:,2]+dz,-np.inf).max(1)
            hi = np.where((dz2>0)&back,xyz[:,:,2]-dz,np.inf).min(1)
            # Constrain both endpoints of an interpolated sample.
            for index in (left,right):
                np.maximum.at(lower,index,lo+origin[index])
                np.minimum.at(upper,index,hi+origin[index])
    return lower, upper


def _pair_bounds(balls, radius, orders, lower, upper):
    """Keep one front/back order over a continuous overlap, even between frames."""
    target = balls[:,:,2]
    gap = swept_depth_gap(balls[:,0,:2]-balls[:,1,:2], 2*radius+.001)
    # The leading ball can pass behind the other string without the two
    # projected ball discs ever meeting. Keep such observations independent
    # of the swept collision interval, including both ends of a clear pass.
    order = np.zeros(len(balls))
    for i, marks in orders.items():
        order[i] = marks["Y1"]
    edges = np.flatnonzero(np.diff(np.r_[False,gap>0,False]))
    for start,stop in edges.reshape(-1,2):
        rows = slice(start,stop)
        observed = order[rows]
        if observed.min() < 0 < observed.max():
            raise ValueError(f"第 {start}–{stop-1} 帧双球连续重叠，depthOrder 不得中途反转")
        if observed.any():
            sign = 1 if observed.max()>0 else -1
        else:
            sign = 1 if target[rows,0].mean() >= target[rows,1].mean() else -1
        order[rows] = sign*np.maximum(gap[rows],np.abs(observed))
    rows = np.flatnonzero(order)
    front = (order[rows]<0).astype(int)
    back = 1-front
    half = np.abs(order[rows])/2
    # First reserve grid points inside the skeletal bounds. Otherwise
    # rounding a pair outwards can push the rear ball into the arm.
    center = np.clip(target[rows].mean(1),_depth_ceil(lower[rows,back])+half,
                     -_depth_ceil(-upper[rows,front])-half)
    near = _depth_ceil(center+half)
    far = -_depth_ceil(half-center)
    lower[rows,front] = np.maximum(lower[rows,front],near)
    upper[rows,back] = np.minimum(upper[rows,back],far)


def resolve_depth(frames, spec):
    """Apply per-ball visibility, then coupled constraints, returning bounds per ball."""
    division = spec["division"]
    freehand = DIVISIONS[division]["counterweight"]
    radius = ball_radius(division)
    poses = {k:np.array([f[k] for f in frames]) for k in ("body","L","R","balls")}
    balls = poses["balls"]
    paired = len(spec.tracks) == 2
    bounds = [capsule_bounds(dict(poses, balls=balls[:,k:k+1]), rope.behind, radius,
                             moving_depth=paired or freehand)
              for k,rope in enumerate(spec.ropes)]
    if freehand:
        # Intersect before choosing the sweep side. Smoothing afterwards
        # would erase measured extrema on the two independently moving ends.
        return [freehand_bounds(frames, division, list(_depth_limits(frames, spec)), body_bounds=bounds[0])]
    lower,upper = (np.column_stack(pair) for pair in zip(*bounds))
    if paired:
        _pair_bounds(balls, radius, spec.depth_order, lower, upper)
    else:
        _restrict_depth(lower[:,0], upper[:,0], _depth_limits(frames, spec))
    if (lower>upper).any():
        raise ValueError(f"遮挡标定与骨架冲突，请检查帧 {np.where(lower>upper)[0]}")
    for k in range(len(spec.tracks)):
        depth = _smooth_depth(balls[:,k,2], lower[:,k], upper[:,k])
        for f,z in zip(frames,depth):
            f["balls"][k][2] = round(float(z),5)
    return list(zip(lower.T, upper.T))


def _smooth_depth(target,lower,upper):
    z = np.clip(target,lower,upper)
    for _ in range(60):
        padded = np.pad(z,1,mode="edge")
        z = np.clip((target+6*(padded[:-2]+padded[2:]))/13,lower,upper)
    return z
