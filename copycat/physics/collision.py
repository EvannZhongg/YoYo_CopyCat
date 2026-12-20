"""Contact guards for the parametric rig. Shoulder midpoint is the origin."""
import numpy as np
from copycat.motion import CATALOG, RIG


def ball_radius(division):
    spec = CATALOG["profiles"][CATALOG["divisions"][division]["profile"]]
    return np.hypot(spec["width"],spec["diameter"])/2000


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


def clearance(frame, radius, index):
    """Bound the ball by its circumscribed sphere against hand/arm capsules."""
    ball = np.array(frame["balls"][index])
    body = np.array(frame["body"])
    guard = .155
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = np.asarray(frame[side])
        # Sample cylinders as overlapping spheres, padding for sample spacing.
        palm = np.linspace(hand[0],hand[9],6)
        arm_pts = np.linspace(body[el],body[wr],16)
        pts = np.vstack([hand, finger_midpoints(hand), palm, arm_pts])
        buffer = np.r_[np.full(36,.013),np.full(6,.042),np.linspace(.056,.035,16)]
        inside = (radius+buffer+.003)**2-((pts[:,:2]-ball[:2])**2).sum(axis=1)
        mask = inside>0
        if mask.any():
            guard=max(guard,float(np.max(pts[mask,2]+np.sqrt(inside[mask]))))
    return max(guard,ball[2])


def separate(frames,division):
    body = np.array([f["body"] for f in frames])

    def apply(points, radius, depth):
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
        apply([f["balls"][i] for f in frames],radius,[clearance(f,radius,i) for f in frames])
    if division=="5A":
        points = [f["weight"] for f in frames]
        apply(points,CATALOG["counterweight"]["diameterMm"]/2000,[p[2] for p in points])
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
    z = np.clip(target,lower,upper)
    for _ in range(60):
        padded = np.pad(z,1,mode="edge")
        z = np.clip((target+6*(padded[:-2]+padded[2:]))/13,lower,upper)
    for f,value in zip(frames,z):
        f["balls"][0][2] = round(float(value),5)
    return lower,upper
