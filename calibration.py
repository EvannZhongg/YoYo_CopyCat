"""Optional, content-bound 1A annotations. Pixel coordinates use the analysis raster."""
import hashlib
import json
from pathlib import Path

import numpy as np

from motion import ROOT, RIG
from cord import anchor, constrain
from linecheck import enforce, validate_observations


def lookup(file, division, throw, override=None):
    if override is None and (division != "1A" or not (ROOT/"calibrations").is_dir()):
        return None
    with open(file, "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    path = Path(override) if override else ROOT/"calibrations"/(digest+".json")
    if not override and not path.exists():
        return None
    spec = json.loads(path.read_text("utf8"))
    if spec["sha256"] != digest:
        raise ValueError("标定与视频内容不匹配")
    if division != "1A" or spec["division"] != division or spec["hand"] != throw:
        if override:
            raise ValueError("标定与组别或出球手不匹配")
        return None
    validate_observations(spec,len(spec["ball"]))
    return spec


def interpolate(rows, indices):
    a = np.asarray(rows, float)
    if not np.isfinite(a).all() or np.any(np.diff(a[:,0]) <= 0):
        raise ValueError("标定关键帧应按帧号递增")
    return np.stack([np.interp(indices, a[:,0], column) for column in a[:,1:].T], axis=-1)


def filtered(a, passes=1):
    a = np.pad(a, [(passes,passes)]+[(0,0)]*(a.ndim-1), mode="edge")
    for _ in range(passes):
        a = .5*a[1:-1] + .25*(a[:-2]+a[2:])
    return a


def normalize(v):
    return v / np.maximum(1e-8, np.linalg.norm(v, axis=-1, keepdims=True))


def solve_arm(body, hand, index, target, side, elbow_marks=None):
    """Meet the fingertip target with a rigid hand and a two-link arm.

    The elbow lies on a circle. Minimize projection error and frame-to-frame
    motion jointly, avoiding flips between the two monocular solutions.
    """
    sh,el,wr = (5,7,9) if side=="L" else (6,8,10)
    shoulder = body[:,sh]
    a,b = RIG["upperArm"],RIG["forearm"]
    delta = target-hand[:,index]-shoulder
    u = normalize(delta)
    d = np.clip(np.linalg.norm(delta,axis=1,keepdims=True),abs(a-b)+.001,a+b-.001)
    wrist = shoulder+u*d
    h = (d*d+a*a-b*b)/(2*d)
    center = shoulder+h*u
    reference = np.where(abs(u[:,1:2])<.98,[0.,1.,0.],[1.,0.,0.])
    v = normalize(np.cross(u,reference))
    w = np.cross(u,v)
    theta = np.arange(96)[None,:,None]*(2*np.pi/96)
    circle = center[:,None]+np.sqrt(np.maximum(0,a*a-h*h))[:,None]*(
        np.cos(theta)*v[:,None]+np.sin(theta)*w[:,None])
    diff = circle[:,:,:2]-body[:,None,el,:2]
    cost = (diff**2).sum(2)+.12*(circle[:,:,2]-.145)**2
    if elbow_marks is not None:
        xy,weight = elbow_marks
        cost += weight*((circle[:,:,:2]-xy[:,None])**2).sum(2)
    # Keep forearms outside the torso in its tilted local frame.
    down = normalize(body[:,11]+body[:,12])
    across = normalize(body[:,5]-body[:,6])
    forward = normalize(np.cross(down,across))
    for alpha in (0,.25,.5,.75):
        p = circle*(1-alpha)+wrist[:,None]*alpha
        x = (p*across[:,None]).sum(2)
        z = (p*forward[:,None]).sum(2)
        cost += 4*np.maximum(0,1-(x/.264)**2-(z/.19)**2)**2
        cost += 2*np.minimum(0,z+.015)**2
    parents = []
    merit = cost[0]
    for i in range(1,len(body)):
        distance = circle[i,:,None]-circle[i-1,None,:]
        transitions = merit[None,:]+4*(distance**2).sum(2)
        parents.append(transitions.argmin(1))
        merit = cost[i]+transitions.min(1)
    best = [merit.argmin()]
    for row in reversed(parents):
        best.append(row[best[-1]])
    preferred = filtered(circle[np.arange(len(body)),best[::-1]],2)-center
    direction = normalize(preferred-u*(u*preferred).sum(1,keepdims=True))
    body[:,el] = center+direction*np.sqrt(np.maximum(0,a*a-h*h))
    body[:,wr] = wrist
    return hand+wrist[:,None]


def arm_transfer(frames, hand, *, start, lift, contact, release):
    """Carry a strand around the forearm, onto the axle, then off the arm.

    The incoming strand and the one tied to the axle are distinct. Use the
    solved wrist-to-axle offset at interception to locate the hidden strand
    *before* contact. After interception it travels with the axle. Retire
    the elbow guides only once both lie on the straight outgoing strand.
    """
    if not 0 <= start < lift < contact < release < len(frames):
        raise ValueError("绕臂标定应依次为开始、提绳、触轴、脱臂")
    side,el,sign = ("L",7,1) if hand=="R" else ("R",8,-1)
    middle,finger = hand+"10",side+"7"
    hit = frames[contact]
    offset = anchor(hit,"Y0")-anchor(hit,side+"0")
    for i in range(start,release+1):
        f = frames[i]
        path = f["strings"][0]
        if (len(path)!=4 or path[0]!=middle or path[2:]!=[finger,"Y0"]
                or (i<contact and isinstance(path[1],str))
                or (i>=contact and path[1]!="Y0")):
            raise ValueError(f"第 {i} 帧绳路与绕臂标定不符")
        elbow = np.asarray(f["body"][el])
        wrist = anchor(f,side+"0")
        slide = np.clip((i-lift)/(release-lift-1),0.,1.)*(wrist-elbow)
        # Near and outer tangents of the tapered forearm, in metres.
        near = elbow+.23*slide+[.010*sign,-.015,.069]
        outer = elbow+.24*slide+[.067*sign,.026,.046]
        if i<contact:
            arm = anchor(f,path[1])
            span = anchor(f,finger)-arm
            u = min(1.,(i-start)/min(3,lift-start))
            near = (1-u)*arm+u*near
            outer = (1-u)*(arm+.2*span)+u*outer
            # The strand approaches from outside the forearm. It is behind
            # the wrist only when the wrist lifts for interception.
            lead = np.clip((contact-1-i)/2,0,1)
            wrist_guide = wrist+offset*np.clip((i-lift)/2,.15,1)+[.05*sign*lead,0,0]
            pickup = ((1-u)*(arm+.8*span)+u*wrist_guide).round(5).tolist()
        else:
            root = anchor(f,middle)
            span = anchor(f,"Y0")-root
            u = ((i-contact)/(release-contact))**6
            near = (1-u)*near+u*(root+.58*span)
            outer = (1-u)*outer+u*(root+.74*span)
            pickup = "Y0"
        path[1:2] = [near.round(5).tolist(),outer.round(5).tolist(),pickup]

    # The outgoing and returning strands run on opposite sides of the
    # finger. Keep them distinct when both lead to the same axle.
    for i in range(start,len(frames)):
        f = frames[i]
        path = f["strings"][0]
        if i>release and path!=[middle,"Y0",finger,"Y0"]:
            break
        tip = anchor(f,finger)
        axis = anchor(f,"Y0")-tip
        across = normalize(np.cross(axis,[0.,0.,1.]))
        radius = .009*min(1.,(i-start)/3)
        incoming = anchor(f,path[-3])-tip
        left = tip+.1*incoming+radius*across
        right = tip+.1*axis-radius*across
        path[-2:-1] = [left.round(5).tolist(),finger,right.round(5).tolist()]


def round_loops(frame,route,curves):
    """Sample a free bight through its annotated extremum, retaining hard contacts."""
    path = frame["strings"][0]
    result = []
    for i,key in enumerate(route):
        if key not in curves:
            result.append(path[i])
            continue
        a,tip,b = [anchor(frame,k) for k in path[i-1:i+2]]
        axis = tip-(a+b)/2
        # Spread the two strands even if their ends share a finger.
        tangent = b-a
        normal = normalize(np.cross(axis,[0,0,1]))
        if normal@tangent<0:
            normal = -normal
        spread = max(0.,min(.045,np.linalg.norm(axis[:2])*.24)-abs(normal@tangent)/2)
        for t in np.arange(1,12)/12:
            p = a*(1-t)+b*t + 4*t*(1-t)*axis - spread*np.sin(2*np.pi*t)*normal
            result.append(p.round(5).tolist())
    frame["strings"][0] = result


def release_guides(frame,route):
    """A ~ marker denotes free string between contacts, not a new attachment."""
    path = frame["strings"][0]
    points = [anchor(frame,k[1:] if isinstance(k,str) and k.startswith("~") else k)
              for k in path]
    for j,key in enumerate(route):
        if key.startswith("~"):
            left,right = points[j-1],points[j+1]
            # Relax the released bend towards its two neighbours. Keep some
            # inertia so the loop is still there when the support goes away.
            path[j] = tuple((.92*points[j]+.04*(left+right)).round(5))


def projected_depth(f,route):
    """Free loops are measured in the image only. Interpolate depth along
    their projected arc between supports, never extrapolate towards camera."""
    path = f["strings"][0]
    pins = [j for j,k in enumerate(path) if isinstance(k,(str,tuple))]
    if "arm" in route:
        pins.insert(1,route.index("arm"))
    for a,b in zip(pins,pins[1:]):
        if b==a+1:
            continue
        p = np.array([anchor(f,k) for k in path[a:b+1]])
        s = np.cumsum(np.linalg.norm(np.diff(p[:,:2],axis=0),axis=1))
        for j,u in enumerate(s[:-1]/max(s[-1],1e-9),a+1):
            path[j][2] = round(float((1-u)*p[0,2]+u*p[-1,2]),6)


def axle_planes(frames, prior, smooth=.18, weight=.035):
    """Fit the axle normal to all incoming and outgoing strands jointly.

    Penalize axial components of each unit tangent, with a temporal penalty
    and a front-facing prior. Eliminate the block tridiagonal system in
    linear time so a repeated axle visit does not override earlier contacts.
    """
    eye = np.eye(3)
    rhs = weight*prior
    inverse = []
    for i,f in enumerate(frames):
        path = f["strings"][0]
        radial = [anchor(f,path[j+d])-f["balls"][0]
                  for j,k in enumerate(path) if k=="Y0"
                  for d in (-1,1) if 0<=j+d<len(path)]
        tangent = normalize(np.array(radial))
        neighbors = int(i>0)+int(i+1<len(frames))
        block = tangent.T@tangent+(weight+smooth*neighbors)*eye
        if i:
            block -= smooth**2*inverse[-1]
            rhs[i] += smooth*inverse[-1]@rhs[i-1]
        inverse.append(np.linalg.inv(block))
    for i in reversed(range(len(frames))):
        if i+1<len(frames):
            rhs[i] += smooth*rhs[i+1]
        rhs[i] = inverse[i]@rhs[i]
    return normalize(rhs)


def reconstructed(points, scores, times, spec, hand_pose):
    from collision import resolve_depth
    from fingers import articulate

    indices = np.arange(len(times))
    if len(spec["ball"]) != len(times) or not np.allclose(times,indices/spec["fps"],atol=1e-6):
        raise ValueError("标定帧数或时间基准不匹配")
    scale = spec["pixelsPerMeter"]
    origin = filtered(points[:,[5,6]].mean(1),2)
    def project(pixels):
        return (pixels-origin)*[1,-1]/scale
    yaw,rz,lz,bz = filtered(interpolate(spec["depth"], indices),2).T
    yaw = np.radians(yaw)
    xy = (points-origin[:,None])*[1,-1]/scale
    body = np.zeros((len(times),17,3))
    body[:,:,:2] = filtered(xy[:,:17])
    body[:,:5,2] = .08
    # Use measured shoulder tilt and annotated torso rotation, never the
    # foreshortened apparent shoulder width as a per-frame metric scale.
    axis = normalize(body[:,5,:2]-body[:,6,:2])
    shoulder = np.c_[axis*np.cos(yaw[:,None]),-np.sin(yaw)]*RIG["shoulders"]/2
    body[:,5],body[:,6] = shoulder,-shoulder
    body[:,11,2],body[:,12,2] = shoulder[:,2]*.5,-shoulder[:,2]*.5
    grips = interpolate(spec["grips"], indices)
    hands = {}
    for key,side,base,pixels,z in (("R",1,112,grips[:,:2],rz),("L",-1,91,grips[:,2:],lz)):
        index = 10 if key==spec["hand"] else 7
        relative = xy[:,base:base+21]-xy[:,base:base+1]
        # Filter detector noise in wrist-local coordinates before enforcing lengths.
        local = filtered(relative,2)
        confidence = filtered(np.asarray(scores)[:,base:base+21].mean(1),2)
        hand = hand_pose(local,side,np.maximum(.23,confidence))
        if key in spec.get("handYaw",{}):
            theta = np.radians(interpolate(spec["handYaw"][key],indices))
            x,zlocal = hand[:,:,0].copy(),hand[:,:,2].copy()
            hand[:,:,0] = x*np.cos(theta)+zlocal*np.sin(theta)
            hand[:,:,2] = zlocal*np.cos(theta)-x*np.sin(theta)
        target = np.c_[.8*project(pixels)+.2*filtered(project(pixels)),z]
        elbow_marks = None
        if key in spec.get("elbows",{}):
            marks = interpolate(spec["elbows"][key],indices)
            elbow_marks = project(marks[:,:2]),marks[:,2:]
        hands[key] = solve_arm(body,hand,index,target,key,elbow_marks)
    observations = np.array(spec["ball"])
    balls = np.c_[project(observations[:,:2]),bz]
    guides = {}
    for name,rows in spec.get("guides",{}).items():
        values = interpolate(rows,indices)
        guides[name] = np.c_[project(values),np.zeros(len(indices))]
    # Outer surface of the non-throwing upper arm.
    sh,el,sign = (5,7,1) if spec["hand"]=="R" else (6,8,-1)
    # Observed support may slide between the sleeve and the elbow.
    if "armContact" in spec:
        ratio,angle = np.split(interpolate(spec["armContact"],indices),2,axis=1)
        if np.any((ratio<0)|(ratio>1)):
            raise ValueError("臂上接触点必须位于肘和肩之间")
        theta = np.radians(angle)
        offset = np.column_stack([.027*sign*np.cos(theta),.062*np.sin(theta),.062*np.cos(theta)])
        guides["arm"] = ratio*body[:,sh]+(1-ratio)*body[:,el]+offset
    behind = [set() for _ in times]
    for start,stop,key in spec.get("behind",[]):
        for row in behind[start:stop+1]:
            row.add(key)
    def rounded(v):
        return np.round(v,5).tolist()
    frames = []
    routes = dict(spec["routes"])
    for i,t in enumerate(times):
        if i in routes:
            route = routes[i].split()
        path = [rounded(guides[k][i]) if k in guides else k for k in route]
        frames.append(dict(t=t,body=rounded(body[i]),L=rounded(hands["L"][i]),
                           R=rounded(hands["R"][i]),balls=[rounded(balls[i])],
                           strings=[path],confidence=[observations[i,2]]))
    resolve_depth(frames,behind)
    for i,f in enumerate(frames):
        if i in routes:
            route = routes[i].split()
        release_guides(f,route)
        round_loops(f,route,spec.get("curves",[]))
        projected_depth(f,route)
    for event in spec.get("armTransfers",[]):
        arm_transfer(frames,spec["hand"],**event)
    constrain(frames,spec["division"],spec)
    articulate(frames)
    enforce(frames,spec)
    axes = []
    for f in frames:
        # The spinning axle changes slowly. Use a front-facing prior and
        # weak evidence from the terminal strand, even through a remount.
        p = anchor(f,f["strings"][0][-2])
        strand = normalize(p-f["balls"][0])
        axes.append(normalize([0.,0.,1.]-strand*strand[2]*.52))
    axes = axle_planes(frames,normalize(filtered(np.array(axes),6)))
    for f,axis in zip(frames,axes):
        f["axes"] = [rounded(axis)]
    steps = [dict(t=times[i],title=title,note=note) for i,title,note in spec["steps"]]
    return frames,steps

