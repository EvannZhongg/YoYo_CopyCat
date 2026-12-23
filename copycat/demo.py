"""Original, slow teaching animation with explicit contact changes."""
import numpy as np
from copycat.motion import CORD_RADIUS, Motion
from copycat.rig.hand import REST, basis, forward_kinematics
from copycat.rig.skeleton import reconstruct_body, solve_arm
from copycat.physics.cord import anchor
from copycat.physics.collision import separate
from copycat.physics.axle import fixed_axes
from copycat.physics.surface import project

BUDGET = .865
CATCH_RADIUS = .055

def ramp(t,a,b):
    x = np.clip((t-a)/(b-a),0,1)
    return x*x*(3-2*x)

def hand(wrist, side, grip):
    palm = basis(np.array([[0.,1.,0.]]),np.array([[side*.72,.06,.69]]),side)
    angles = REST.copy()
    angles[1:,1:] += grip*np.deg2rad([[12,18],[17,21],[33,42],[30,40]])
    if side==-1:
        angles[1] = np.deg2rad([10,0,5])
    else:
        angles[2] = np.deg2rad([-7,6,18+grip*20])
    digits = forward_kinematics(palm,angles[None])[0]
    return np.vstack([wrist,digits.reshape(20,3)+wrist])


def swing(frame,prior):
    """Hold the swing angle. Fit the radius to every leg incident on the axle."""
    # The index intercepts the line from above. After the pickup its
    # contact normal rolls around the pad as the direction of pull changes.
    mounted = "L7" in frame["strings"][0]
    pickup = [dict(joint="L7",along=0.,side="down",layer=0)] if mounted and not prior else None
    path,state = project(frame,0,marks=pickup,prior=prior)
    t = frame["t"]
    points = np.array([anchor(frame,k) for k in path])
    edges = np.diff(points,axis=0)
    lengths = np.linalg.norm(edges,axis=1)
    if 2.2<=t<4.6 or lengths.sum()>BUDGET:
        # Keep the finite-radius finger wrap in the length equation. Moving
        # the axle changes up to three legs at once on a mounted string.
        direction = anchor(frame,"Y0")-anchor(frame,"L7" if mounted else "R10")
        direction[2] = 0.
        direction /= np.linalg.norm(direction)
        velocity = np.diff(np.array([k=="Y0" for k in path],float))[:,None]*direction
        for _ in range(6):
            residual = BUDGET-lengths.sum()
            if abs(residual)<1e-9:
                break
            rate = np.sum((edges/lengths[:,None])*velocity)
            step = residual/rate
            frame["balls"][0] = (anchor(frame,"Y0")+step*direction).tolist()
            edges += step*velocity
            lengths = np.linalg.norm(edges,axis=1)
    frame["strings"][0] = path
    frame["phase"] = ["throw" if t<=2.2 else "normal" if t<4.6 else "return"]
    frame["wound"] = [max(0.,round(float(BUDGET-lengths.sum()),7))]
    return state


def demonstration():
    frames = []
    for frame in range(361):
        t = frame/60
        cast = ramp(t,0,.8)
        extend = ramp(t,.55,2.3)-ramp(t,4.5,6)
        lower = ramp(t,1,2.5)-ramp(t,4,5.6)
        pull = ramp(t,4,4.75)-ramp(t,4.75,5.55)
        body = np.zeros((17,3))
        body[:5] = [0,.12,.085]
        body[5:] = [[.197,0,0],[-.197,0,0],[.35,-.21,.142],[-.365,-.19,.147],
                    [.235+.15*extend,-.16+.052*lower,.36],
                    [-.24-.154*extend,-.08+.09*extend+.05*pull,.34],
                    [.106,-.49,0],[-.106,-.49,0],[.17,-.92,.04],[-.17,-.92,.04],
                    [.2,-1.35,0],[-.2,-1.35,0]]
        left = hand(body[9],-1,.39+.25*lower)
        right = hand(body[10],1,.74-.52*extend)
        a,b = right[10], left[7]
        path = ["R10","Y0"]
        def arc(theta):
            return np.array([np.cos(theta),np.sin(theta),0])
        angle = np.arctan2(*(b-a)[:2][::-1])
        pickup = ramp(t,1.6,2.15)*(1-ramp(t,2.2,2.7))
        release = ramp(t,4.8,5.28)*(1-ramp(t,5.28,5.65))
        span = np.linalg.norm(b-a)
        radius = .255*(1-pickup)+(BUDGET-span)*pickup
        if t<2.2:
            phase = ramp(t,0,2.2)
            ball = a + (CATCH_RADIUS+cast*(span+radius-CATCH_RADIUS))*arc(-2.35*(1-phase)+angle*phase)
        elif t<3.1:
            path = ["R10","L7","Y0"]
            theta = angle + np.pi*ramp(t,2.2,3.1)
            ball = b + radius*arc(theta)
        elif t<4.6:
            path = ["R10","Y0","L7","Y0"]
            fall = ramp(t,3.1,3.66)-ramp(t,4.1,4.6)
            ball = b + radius*arc(angle+np.pi+1.18*fall)
        elif t<5.28:
            path = ["R10","L7","Y0"]
            ball = b + radius*arc(angle+np.pi*(1-ramp(t,4.6,5.28)))
        else:
            phase = ramp(t,5.28,6)
            ball = a + ((span+radius)*(1-phase)+CATCH_RADIUS*phase)*arc(angle-2.35*phase)
        # Approach and leave below the index and in front of the other
        # fingers. A straight sweep in the tie plane would cross the palm.
        ball[2] += (pickup+release)*(a[2]+.050-ball[2])
        ball[1] -= (pickup+release)*.015
        # At interception the groove must be at the depth of the incoming
        # span. The bearing sits above the strand, preserving the order of
        # the two exits at the finger through pickup and release.
        intercept = ramp(t,2.6,2.95)*(1-ramp(t,4.66,5.05))
        ball[2] += intercept*(a[2]-b[2])*radius/span
        ball[1] += intercept*CORD_RADIUS
        frames.append(dict(t=round(t,5),body=body.tolist(),L=left.tolist(),R=right.tolist(),
                           balls=[ball.tolist()],strings=[path],axes=fixed_axes("1A")))
    steps = [
        (0,"侧向出球","右手向身体外侧抛球，让球沿身体前方的竖直平面摆动。"),
        (1.1,"引球过身","顺着球的摆势展开双臂，左手食指伸向绳子。"),
        (2.2,"食指截绳","用左手食指挡住靠近球的绳段，让球绕过指尖。"),
        (3.1,"落球搭绳","让球槽对准双手间的绳段，轻轻收拢双手，接住落球。"),
        (4.6,"脱绳回收","双手轻拉使球弹起，反向绕过食指，回到右手。")]
    xy = np.array([f["body"] for f in frames])[:,:,:2]
    body = reconstruct_body(xy,np.ones(xy.shape[:2]),yaw=np.zeros(len(frames)))
    for key,wr in (("L",9),("R",10)):
        target = np.array([f[key][0] for f in frames])
        solve_arm(body,np.zeros((len(body),1,3)),0,target,key)
        for i,f in enumerate(frames):
            local = np.array(f[key])-target[i]
            f[key] = (local+body[i,wr]).tolist()
    for f,pose in zip(frames,body):
        f["body"] = pose.tolist()
    separate(frames,"1A")
    prior = {}
    for f in frames:
        prior = swing(f,prior)
    return Motion(version="yoyo/4",source="demo",name="侧挂搭绳",division="1A",
                  duration=6,fps=60,frames=frames,
                  steps=[dict(t=t,title=s,note=n) for t,s,n in steps])



