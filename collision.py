"""Contact guards for the parametric rig. Shoulder midpoint is the origin."""
import numpy as np
from motion import RIG, CATALOG

def arm(body, xy, sh, el, wr):
    # Fix the shoulder to the shell. Leave enough room in front of the
    # abdomen even for a foreshortened elbow crossing the waist.
    sign = 1 if sh==5 else -1
    center = (body[11,:2]+body[12,:2])/2
    slope = np.clip(center[0]/max(.28,-center[1]),-.55,.55)
    across = np.array([1.,slope])/np.hypot(1,slope)
    body[sh,:2] = across*(sign*RIG["shoulders"]/2)
    desired = xy[el].copy()
    lateral = sign*desired@across
    desired += sign*across*max(0,.225-lateral)
    # Orthographic reconstruction has two depth solutions. For front-view
    # practice use the forward solution, limiting projected length first.
    for a,b,target,length,min_depth in (
        (sh,el,desired,RIG["upperArm"],.142),
        (el,wr,xy[wr],RIG["forearm"],.105),
    ):
        diff = target-body[a,:2]
        reach = np.sqrt(length**2-min_depth**2)
        diff *= min(1,reach/max(1e-8,np.linalg.norm(diff)))
        body[b] = body[a]+np.r_[diff,np.sqrt(length**2-diff@diff)]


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
        pts = np.vstack([hand, palm, arm_pts, (hand[1:]+hand[:-1])*.5])
        buffer = np.r_[np.full(21,.013),np.full(6,.042),np.linspace(.056,.035,16),np.full(20,.013)]
        inside = (radius+buffer+.003)**2-((pts[:,:2]-ball[:2])**2).sum(axis=1)
        mask = inside>0
        if mask.any():
            guard=max(guard,float(np.max(pts[mask,2]+np.sqrt(inside[mask]))))
    return max(guard,ball[2])


def separate(frames,division):
    spec = CATALOG["profiles"][CATALOG["divisions"][division]["profile"]]
    radius = np.hypot(spec["width"],spec["diameter"])/2000
    for i in range(len(frames[0]["balls"])):
        depth = np.array([clearance(f,radius,i) for f in frames])
        # Ease in/out on both sides of an occlusion, including frame zero.
        for seq in (range(1,len(depth)),range(len(depth)-2,-1,-1)):
            for j in seq:
                k = j-seq.step
                dt = abs(frames[j]["t"]-frames[k]["t"])
                depth[j] = max(depth[j],depth[k]-dt*1.25)
        for f,z in zip(frames,depth):
            f["balls"][i][2] = round(float(z),5)
    return frames


def capsule_bounds(poses, behind, radius):
    """Evaluate eight samples per interval, in bounded blocks of frames."""
    n = len(behind)
    lower,upper = np.full(n,.155),np.full(n,1.1)
    radii = np.r_[np.full(36,.013),np.full(7,.042),
                  np.linspace(.056,.035,21),np.linspace(.069,.052,21)]
    guard2 = (radius+radii+.004)**2
    body = poses["body"]
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = poses[side]
        fingers = hand[:,1:].reshape(n,5,4,3)
        mid = ((fingers[:,:,1:]+fingers[:,:,:-1])*.5).reshape(n,15,3)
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
    spec = CATALOG["profiles"][CATALOG["divisions"]["1A"]["profile"]]
    radius = np.hypot(spec["width"],spec["diameter"])/2000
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

