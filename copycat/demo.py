"""Original, slow teaching animation with explicit contact changes."""
import numpy as np
from copycat.motion import Motion
from copycat.rig.hand import REST, basis, forward_kinematics
from copycat.rig.skeleton import reconstruct_body, solve_arm
from copycat.physics.cord import anchor, arc as cord_arc
from copycat.physics.collision import separate
from copycat.physics.axle import fixed_axes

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
        radius = .255
        if t<2.2:
            phase = ramp(t,0,2.2)
            ball = a + (.024+cast*(np.linalg.norm(b-a)+radius-.024))*arc(-2.35*(1-phase)+angle*phase)
        elif t<3.1:
            path = ["R10","L7","Y0"]
            theta = angle + np.pi*ramp(t,2.2,3.1)
            ball = b + radius*arc(theta)
        elif t<4.6:
            path = ["R10","Y0","L7","Y0"]
            fall = ramp(t,3.1,3.66)-ramp(t,4.1,4.6)
            ball = b + radius*arc(angle+np.pi+1.18*fall)
            path[2:3] = [b+[.005,0,-.008],"L7",b+[.005,0,.008]]
        elif t<5.28:
            path = ["R10","L7","Y0"]
            ball = b + radius*arc(angle+np.pi*(1-ramp(t,4.6,5.28)))
        else:
            phase = ramp(t,5.28,6)
            ball = a + ((np.linalg.norm(b-a)+radius)*(1-phase)+.028*phase)*arc(angle-2.35*phase)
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
    # Hold the deployed length through the mount. As the strand doubles
    # back, its swing radius must decrease, not its distance to the camera.
    budget = .865
    for f in frames:
        t = f["t"]
        phase = "throw" if t<=2.2 else ("normal" if t<4.6 else "return")
        def measured():
            return cord_arc(np.array([anchor(f,k) for k in f["strings"][0]]))[-1]
        if 2.2<=t<4.6:
            pivot = anchor(f,"L7")[:2]
            delta = anchor(f,"Y0")[:2]-pivot
            lo,hi = 0.,2.
            for _ in range(24):
                scale = (lo+hi)/2
                f["balls"][0][:2] = (pivot+scale*delta).tolist()
                if measured()<budget:
                    lo = scale
                else:
                    hi = scale
        f["phase"] = [phase]
        f["wound"] = [max(0.,round(float(budget-measured()),6))]
    return Motion(version="yoyo/2",source="demo",name="侧挂搭绳",division="1A",
                  duration=6,fps=60,frames=frames,
                  steps=[dict(t=t,title=s,note=n) for t,s,n in steps])



