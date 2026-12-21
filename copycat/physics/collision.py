"""Contact guards for the parametric rig. Shoulder midpoint is the origin."""
import numpy as np
from copycat.motion import CATALOG, DIVISIONS, RIG
from copycat.rig.skeleton import filtered


def ball_radius(division):
    spec = CATALOG["profiles"][DIVISIONS[division]["profile"]]
    return np.hypot(spec["width"],spec["diameter"])/2000


def freehand_bounds(frames):
    """Keep the swept 5A axle outside the moving counterweight's envelope.

    At closest approach a separating plane bounds both relative endpoints,
    hence every linear interpolation. On a collision use the nearest point
    in XY and keep both depths on the estimated side of the weight.
    """
    ball = np.array([f["balls"][0] for f in frames], float)
    weight = np.array([f["weight"] for f in frames], float)
    delta = ball-weight
    lower, upper = ball[:,2]-.08, ball[:,2]+.08
    radius = ball_radius("5A")+CATALOG["counterweight"]["diameterMm"]/2000+.0001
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
        if side>=0:
            lower[pair] = np.maximum(lower[pair],limit)
        else:
            upper[pair] = np.minimum(upper[pair],limit)
    if (lower>upper).any():
        raise ValueError(f"5A 配重与球体扫掠冲突，请复核前后层次，帧 {np.flatnonzero(lower>upper)}")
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
    delta = np.diff(xy,axis=0)
    u = np.clip(-(xy[:-1]*delta).sum(1)/np.maximum((delta*delta).sum(1),1e-16),0,1)
    nearest = xy[:-1]+delta*u[:,None]
    reach = RIG["headRadius"]+radius+.004
    dz = np.sqrt(np.maximum(0,reach**2-(nearest*nearest).sum(1)))
    bound = np.maximum(np.r_[0,dz],np.r_[dz,0])
    return np.where(bound>0,head[:,2]+bound,-np.inf)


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


def capsule_bounds(poses, behind, radius):
    """Evaluate eight samples per interval, in bounded blocks of frames."""
    n = len(behind)
    lower = np.maximum(.155,head_depth(poses["body"],poses["balls"][:,0],radius))
    upper = np.full(n,1.1)
    radii = np.r_[np.full(36,.013),np.full(7,.042),
                  np.linspace(.056,.035,21),np.linspace(.069,.052,21)]
    guard2 = (radius+radii+.004)**2
    body = poses["body"]
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = poses[side]
        mid = finger_midpoints(hand)
        # The capsule samples move linearly with the joints. Form them once
        # and interpolate relative to the measured ball in the image.
        pts = np.concatenate([hand,mid,np.linspace(hand[:,0],hand[:,9],7,axis=1),
                              np.linspace(body[:,el],body[:,wr],21,axis=1),
                              np.linspace(body[:,el-2],body[:,el],21,axis=1)],axis=1)
        pts[:,:,:2] -= poses["balls"][:,:,:2]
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
            lo = np.where((dz2>0)&~back,xyz[:,:,2]+dz,.155).max(1)
            hi = np.where((dz2>0)&back,xyz[:,:,2]-dz,1.1).min(1)
            # Constrain both endpoints of an interpolated sample.
            for index in (left,right):
                np.maximum.at(lower,index,lo)
                np.minimum.at(upper,index,hi)
    return lower, upper


def resolve_depth(frames, behind):
    """Project the depth prior onto visibility constraints at subframe times."""
    radius = ball_radius("1A")
    poses = {k:np.array([f[k] for f in frames]) for k in ("body","L","R","balls")}
    target = poses["balls"][:,0,2]
    lower,upper = capsule_bounds(poses,behind,radius)
    if (lower>upper).any():
        raise ValueError(f"遮挡标定与骨架冲突，请检查帧 {np.flatnonzero(lower>upper)}")
    z = _smooth_depth(target,lower,upper)
    for f,value in zip(frames,z):
        f["balls"][0][2] = round(float(value),5)
    return lower,upper


def _smooth_depth(target,lower,upper):
    z = np.clip(target,lower,upper)
    for _ in range(60):
        padded = np.pad(z,1,mode="edge")
        z = np.clip((target+6*(padded[:-2]+padded[2:]))/13,lower,upper)
    return z
