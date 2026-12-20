"""Image-constrained particle dynamics for an ordered, sliding 1A string.

Integrate in the camera plane (metres). Each particle's depth comes from the
support geometry. Never displace a named contact or use Z to correct length.
"""
import numpy as np

from cord import anchor, arc
from motion import CORD_RADIUS

# 7 mm finger capsule plus a small safety allowance and the physical cord.
FINGER_CLEARANCE = .00745+CORD_RADIUS


def closest(points, a, b):
    """Return segment indices, barycentric coordinates and closest points."""
    v = b-a
    rel = points[:,None]-a
    u = np.clip(np.einsum("nmd,md->nm",rel,v)/np.maximum(1e-12,(v*v).sum(1)),0,1)
    diff = rel-u[:,:,None]*v
    j = np.einsum("nmd,nmd->nm",diff,diff).argmin(1)
    t = u[np.arange(len(j)),j,None]
    return j,t,a[j]+v[j]*t


def digits(frame):
    """Three phalanx capsules per digit. Keep fingers and hands separate."""
    bones = np.array([frame[k][1:] for k in ("L","R")]).reshape(10,4,3)
    return bones[:,:-1].reshape(-1,3),bones[:,1:].reshape(-1,3)


def finger_push(points, a, b, radius=FINGER_CLEARANCE):
    # Unilateral contact. The string centre can slide tangentially. Named
    # references pass through a joint by convention and stay Dirichlet pins.
    _,_,near = closest(points,a,b)
    diff = points-near
    required = np.sqrt(np.maximum(0,radius**2-diff[:,2]**2))
    norm = np.linalg.norm(diff[:,:2],axis=1)
    direction = diff[:,:2]/np.maximum(1e-9,norm[:,None])
    direction[norm<1e-9] = [1,0]
    return direction*np.maximum(0,required-norm)[:,None]


def material(frame, fractions):
    xyz = np.array([anchor(frame,k) for k in frame["strings"][0]])
    s = arc(xyz)
    return np.stack([np.interp(fractions*s[-1],s,v) for v in xyz[:,:2].T],axis=1)


def predict(history, fractions, dt):
    """Damped Verlet step on equal material coordinates across remeshing."""
    last = history[-1]
    position = material(last,fractions)
    if len(history)>1:
        prev = history[-2]
        velocity = (position-material(prev,fractions))/(last["t"]-prev["t"])
        position += np.exp(-5*dt)*dt*velocity
    position[:,1] -= 9.81*dt*dt
    return position


def length_gradient(p):
    edges = np.diff(p,axis=0)
    lengths = np.linalg.norm(edges,axis=1)
    unit = edges[:,:2]/np.maximum(lengths[:,None],1e-10)
    return lengths.sum(), -np.diff(unit,axis=0,prepend=[[0.,0.]],append=[[0.,0.]])


def simulate(frames, i, strokes, scale, budget, locked):
    """Project inertia, measured ridges and contact onto a fixed arc length.

    A bending energy couples neighbours so an isolated measurement cannot
    move just one vertex. Use an implicit solve, with a Lagrange multiplier
    for total length. Material may slide through intermediate supports.
    """
    f = frames[i]
    path = f["strings"][0]
    free = np.array([not isinstance(k,str) and j not in locked for j,k in enumerate(path)])
    if not free.any():
        return
    p = np.array([anchor(f,k) for k in path],float)
    rest = p.copy()
    s = arc(p)
    if i:
        dt = f["t"]-frames[i-1]["t"]
        target = predict(frames[max(0,i-2):i],s/s[-1],dt)
        move = target-p[:,:2]
        # Limit the influence of a previous exposure during fast remounts.
        movement = move/np.maximum(1,np.linalg.norm(move,axis=1,keepdims=True)/.045)
        p[free,:2] += .12*movement[free]
    prior = p[:,:2].copy()
    bones = digits(f)
    if strokes:
        lines = [np.asarray(line)/[scale,-scale]+p[-1,:2] for line in strokes]
        a,b = (np.concatenate([line[part] for line in lines])
               for part in (slice(None,-1),slice(1,None)))
        observed = np.concatenate([np.linspace(x,y,2+int(np.linalg.norm(x-y)*scale/5))
                                   for x,y in zip(a,b)])
    n = len(p)
    eye = np.eye(n)
    # Second differences only within spans, never across an attachment.
    bend = np.diff(eye,n=2,axis=0)[free[1:-1]]
    elastic = 3*bend.T@bend
    base = .09*eye+elastic
    for iteration in range(16):
        xy = p[:,:2]
        system = base.copy()
        force = .09*(prior-xy)-elastic@(xy-rest[:,:2])
        if strokes:
            # Observation -> cord. Use both ends of the hit segment. No
            # constraint joins two separate strokes across an occlusion.
            j,u,hit = closest(observed,xy[:-1],xy[1:])
            weights = eye[j]*(1-u)+eye[j+1]*u
            force += weights.T@(observed-hit)
            system += weights.T@weights
            # The reverse pull fades outside the measured neighbourhood.
            _,_,near = closest(xy,a,b)
            strength = .65/(1+(np.linalg.norm(xy-near,axis=1)/.046)**4)
            force += (near-xy)*strength[:,None]
            system += np.diag(strength)
        push = finger_push(p,*bones)
        force += 4*push
        system += np.diag(4*np.any(push!=0,axis=1))
        length,gradient = length_gradient(p)
        g = gradient[free]
        sol = np.linalg.solve(system[free][:,free],np.hstack([force[free],g]))
        step,normal = sol[:,:2],sol[:,2:]
        step += normal*((budget-length-(step*g).sum())/max(1e-12,(normal*g).sum()))
        xy[free] += .75*step
    # Remove the residual of the linearized constraint, holding every pin.
    for _ in range(12):
        length,gradient = length_gradient(p)
        if abs(length-budget)<1e-7:
            f["strings"][0] = [point.round(7).tolist() if movable else key
                               for point,movable,key in zip(p,free,path)]
            return
        g = gradient[free]
        normal = np.linalg.solve(system[free][:,free],g)
        p[free,:2] += normal*((budget-length)/max(1e-12,(normal*g).sum()))
    raise ValueError(f"第 {i} 帧绳长投影未收敛，请检查观测与固定点")
