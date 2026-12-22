"""Fit articulated palms and coordinate their motion at wrist wraps, in metres."""
import numpy as np

from copycat.motion import RIG
from copycat.rig.skeleton import filtered, normalize


# Local axes run toward the index, along the metacarpals and into the palm.
# The four knuckles form a shallow arch. The thumb starts at the CMC.
BASE = np.array([[.032,.026,.012],[.028,.084,.003],[.006,RIG["palm"],0],
                 [-.015,.085,.002],[-.035,.074,.007]])
LENGTHS = np.asarray(RIG["fingers"])
# Abduction, MCP flexion and PIP flexion. The distal joint follows the PIP.
REST = np.deg2rad([[43,22,20],[7,8,16],[0,12,21],[-4,17,30],[-10,21,35]])
LOW = np.deg2rad([[16,-12,0],[-3,-15,0],[-5,-12,0],[-12,-10,0],[-25,-10,0]])
HIGH = np.deg2rad([[78,68,60],[25,82,100],[6,85,105],[4,85,105],[0,85,105]])


def separate_wrapped_hands(wrapped,leading,tie,active):
    """Resolve a crossing before fitting either cord, keeping both wrists fixed.

    The wrapping strand pins the leading finger and the other wrist. Roll
    about the wrist-to-tie axis and turn the wrapped palm about its wrist.
    A single correction per pass avoids switching sides during playback.
    """
    from copycat.physics.armcord import hand_pair_gap

    def sample(hand,t):
        i = int(t)
        return hand[i]+(t-i)*(hand[min(i+1,len(hand)-1)]-hand[i])

    def gap(a,b,t):
        return hand_pair_gap(sample(a,t),sample(b,t))

    # Include both endpoints: a fast pass may only intersect between frames.
    times = np.arange(8*(len(wrapped)-1)+1)/8
    hits = [t for t in times if gap(wrapped,leading,t)<0]
    if not hits:
        return
    # Prefer small rotations. Roll preserves both screen-space grip targets.
    angles = sorted((x*x+y*y+.5*z*z,x,y,z)
                    for x in range(-30,31,10) for y in range(-30,31,10)
                    if x*x+y*y<=30**2 for z in range(-45,46,15))
    for run in np.split(hits,np.flatnonzero(np.diff(hits)>1)+1):
        start = max(0,int(np.floor(run[0]+.25)))
        end = min(len(wrapped)-1,int(np.ceil(run[-1]-.25)))
        if not active[start:end+1].any():
            continue
        sl = slice(max(0,start-3),min(len(wrapped),end+4))
        i = np.arange(sl.start,sl.stop)
        weight = np.clip(np.minimum(i-start+3,end+3-i)/3,0,1)
        a,b = wrapped[sl],leading[sl]
        local = a-a[:,:1]
        axis = normalize(b[:,tie]-b[:,0])[:,None]
        tangent = np.cross(axis,b-b[:,:1])
        radial = np.cross(axis,tangent)
        # Reject candidates at the crossing first, then check the eased
        # approach and departure at twice the detection rate.
        checks = np.arange(16*(len(i)-1)+1)/16
        checks = checks[np.argsort(abs(checks+sl.start-run.mean()))]
        for _,pitch,yaw,roll in angles:
            x,y,z = np.radians(np.array([pitch,yaw,roll])[:,None]*weight)
            px,py,pz = local.transpose(2,1,0)
            depth = py*np.sin(x)+pz*np.cos(x)
            turned = np.stack((px*np.cos(y)+depth*np.sin(y),
                               py*np.cos(x)-pz*np.sin(x),
                               depth*np.cos(y)-px*np.sin(y)),axis=0).T+a[:,:1]
            rolled = b+np.sin(z)[:,None,None]*tangent+(1-np.cos(z))[:,None,None]*radial
            if all(gap(turned,rolled,t)>=.002 for t in checks):
                wrapped[sl],leading[sl] = turned,rolled
                break


def basis(across, forward, side):
    """Orthonormalize without switching handedness on an edge-on palm."""
    f = normalize(forward)
    a = across - (across*f).sum(1,keepdims=True)*f
    bad = np.linalg.norm(a,axis=1)<1e-5
    a[bad] = np.cross(f[bad],np.eye(3)[np.argmin(abs(f[bad]),axis=1)])
    a = normalize(a)
    return np.stack((a,f,side*np.cross(a,f)),axis=1)


def forward_kinematics(frame, angles):
    """All knuckles are rigidly linked. Each finger bends in one plane."""
    splay, flex, curl = np.moveaxis(angles,-1,0)
    bend = flex[:,:,None] + curl[:,:,None]*[0.,1.,1.65]
    along = (np.sin(splay)[:,:,None]*frame[:,None,0] +
             np.cos(splay)[:,:,None]*frame[:,None,1])
    links = LENGTHS[None,:,:,None]*(
        np.cos(bend)[:,:,:,None]*along[:,:,None] +
        np.sin(bend)[:,:,:,None]*frame[:,None,None,2])
    roots = BASE @ frame
    fingers = np.cumsum(np.concatenate([roots[:,:,None],links],axis=2),axis=2)
    return fingers,along


def jacobian(frame, fingers, along):
    """Derivatives w.r.t. world rotation and the 3 angles of each digit."""
    n = len(frame)
    jac = np.zeros((n,21,3,18))
    jac[:,1:,:,:3] = np.cross(np.eye(3),fingers.reshape(n,20,1,3)).swapaxes(-1,-2)
    delta = fingers-fingers[:,:,:1]
    flex_axis = np.cross(along,frame[:,None,2])[:,:,None]
    distal = fingers-fingers[:,:,1:2]
    distal[:,:,0] = 0
    distal[:,:,3] += .65*(fingers[:,:,3]-fingers[:,:,2])
    axes = np.cross(frame[:,1],frame[:,0])
    deriv = np.stack((np.cross(axes[:,None,None],delta),
                      np.cross(flex_axis,delta),np.cross(flex_axis,distal)),axis=-1)
    for j in range(5):
        jac[:,1+4*j:5+4*j,:,3+3*j:6+3*j] = deriv[:,j]
    return jac


def hand_pose(raw, side, scores, *, grip=None, target=None, catch=None, priors=()):
    """Damped least squares with robust 2D data and temporal pose priors.

    A calibrated grip fixes translation, so compare landmarks in that
    grip's frame as well as relative to the wrist. Never smooth a pin
    independently of its hand. Depth remains a monocular estimate.
    """
    n = len(raw)
    raw = np.asarray(raw,float).copy()
    confidence = np.clip((np.asarray(scores)-.35)/.45,0,1)
    # Occluded or missing detections cannot seed the neighbouring frames.
    confidence = np.where(np.isfinite(raw).all(2),confidence,0.)
    for j in range(21):
        valid = np.flatnonzero(confidence[:,j]>0)
        if len(valid)<n:
            if len(valid):
                for d in range(2):
                    raw[:,j,d] = np.interp(np.arange(n),valid,raw[valid,j,d])
                # A brief occlusion still has two neighbouring observations.
                # Fade their influence with distance instead of snapping the
                # palm to the neutral pose as soon as a detector goes dark.
                at = np.arange(n)
                previous = np.maximum.accumulate(np.where(confidence[:,j]>0,at,-n))
                following = np.minimum.accumulate(np.where(confidence[:,j]>0,at,n*2)[::-1])[::-1]
                gap = np.minimum(at-previous,following-at)
                confidence[:,j] = np.interp(at,valid,confidence[valid,j])*np.exp(-gap/5)
            else:
                raw[:,j] = raw[:,0] if j else 0.
    local = raw-raw[:,:1]
    valid = confidence[:,[0,5,9,13,17]].mean(1,keepdims=True)
    # Prefer the visible, camera-facing depth solution for foreshortening.
    f = filtered(local[:,[5,9,13]].mean(1),2)
    a = filtered(.7*(local[:,5]-local[:,17])+.3*(local[:,1]-local[:,13]),3)
    f = np.c_[f,np.sqrt(np.maximum(.024**2,.086**2-(f*f).sum(1)))]
    f = valid*f + (1-valid)*[side*.041,-.012,.075]
    a = valid*np.c_[a,np.zeros(n)] + (1-valid)*[0,.06,0]
    a[np.linalg.norm(a,axis=1)<.006] = [0,.06,0]
    seed = frame = basis(a,f,side)
    angles = np.broadcast_to(REST,(n,5,3)).copy()
    prior = np.r_[[.031,.031,.026],np.tile([.038,.022,.018],5)]**2
    weights = confidence**2
    weights[:,0] *= 3
    calibrated = grip is not None
    if calibrated:
        observed = raw-target[:,None,:2]
    for _ in range(12):
        fingers,along = forward_kinematics(frame,angles)
        jac = jacobian(frame,fingers,along)
        p = np.zeros((n,21,3))
        p[:,1:] = fingers.reshape(n,20,3)
        # A bounded influence function prevents a stray fingertip from
        # rotating the entire palm. Accumulate the normal equations in batches.
        def terms(j,r,w):
            j = j.reshape(n,-1,18)
            jt = (j*w.repeat(r.shape[-1],axis=1)[:,:,None]).swapaxes(1,2)
            return jt@j, (jt@r.reshape(n,-1,1))[:,:,0]

        err = local-p[:,:,:2]
        w = weights/np.sqrt(1+(err**2).sum(2)/.026**2)
        lhs,rhs = terms(jac[:,:,:2],err,w)
        if calibrated:
            err = observed-(p-p[:,grip:grip+1])[:,:,:2]
            w = weights/np.sqrt(1+(err**2).sum(2)/.032**2)
            h,g = terms((jac-jac[:,grip:grip+1])[:,:,:2],err,1.65*w)
            lhs += h
            rhs += g
        # Direction marks inform the articulated solution. Overwriting
        # joints after fitting would also move the knuckle off the palm.
        for i,digit,directions in priors:
            j = 1+4*digit
            section = slice(j+1,j+4)
            measured = np.cumsum(directions[1:]*LENGTHS[digit,:,None],axis=0)
            jac_local = (jac[i,section]-jac[i,j]).reshape(-1,18)
            error = measured-(p[i,section]-p[i,j])
            lhs[i] += 3*jac_local.T@jac_local
            rhs[i] += 3*jac_local.T@error.ravel()
        if catch is not None:
            # A short remaining span puts an upper bound on how far
            # forward a caught ball can sit. Curl away from its volume
            # rather than pushing the ball through the string limit.
            center,active = catch
            delta = p-p[:,grip:grip+1]-center[:,None]
            nearest = delta.copy()
            # A returning ball may cross the fingers between exposures.
            # Minimize the relative distance analytically on both sides.
            for step in (-1,1):
                neighbor = np.clip(np.arange(n)+step,0,n-1)
                velocity = delta[neighbor]-delta
                u = -(velocity*delta).sum(2)/np.maximum(1e-10,(velocity**2).sum(2))
                sample = delta+np.clip(u,0,.5)[:,:,None]*velocity
                closer = active[neighbor,None] & ((sample**2).sum(2)<(nearest**2).sum(2))
                nearest[closer] = sample[closer]
            distance = np.linalg.norm(nearest,axis=2)
            grad = np.einsum("nijk,nij->nik",jac-jac[:,grip:grip+1],normalize(nearest))
            penetration = np.maximum(0,.068-distance)
            h,g = terms(grad[:,:,None],penetration[:,:,None],80*active[:,None]*(penetration>0))
            lhs += h
            rhs += g
            # During a sustained catch the thumb and first two fingertips
            # close towards the cup. A collision-only constraint leaves
            # them spread wide with the ball floating in front of the hand.
            # Ramp up after the fast approach and preserve the measured XY.
            hold = np.minimum.accumulate(active[::-1])[::-1].astype(float)
            hold = np.clip((np.cumsum(hold)-2)/4,0,1)
            tips = [4,8,12]
            offset = p[:,tips]-p[:,grip:grip+1]-center[:,None]*[1.,1.,.8]
            grad = np.einsum("nijk,nij->nik",jac[:,tips]-jac[:,grip:grip+1],normalize(offset))
            gap = np.linalg.norm(offset,axis=2)
            h,g = terms(grad[:,:,None],(.048-gap)[:,:,None],hold[:,None]*[12.,3.,3.])
            lhs += h
            rhs += g
        h,g = terms(jac,filtered(p,2)-p,np.full((n,21),1.35))
        lhs += h + np.diag(prior+.00035)
        rhs += g
        rhs[:,:3] += .5*np.cross(frame,seed).sum(1)*prior[:3]
        rhs[:,3:] += ((REST-angles)*prior[3:].reshape(5,3)).reshape(n,15)
        step = np.linalg.solve(lhs,rhs[:,:,None])[:,:,0].clip(-.19,.19)
        angles = np.clip(angles+step[:,3:].reshape(n,5,3),LOW,HIGH)
        angles = .6*angles+.4*filtered(angles)
        rotated = frame+np.cross(step[:,None,:3],frame)
        rotated = .65*rotated+.35*filtered(rotated)
        frame = basis(rotated[:,0],rotated[:,1],side)
    p[:,1:] = forward_kinematics(frame,angles)[0].reshape(n,20,3)
    return p
