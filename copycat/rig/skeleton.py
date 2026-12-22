"""Metric reconstruction in the shoulder-centred coordinate system."""
import numpy as np

from copycat.motion import RIG
from copycat.physics.torso import arm_torso_gap, chest_frame, forearm_tangent

# Dimensions of the mannequin in web/scene.js, in metres.
TORSO, HIPS = .493, .212
THIGH, SHIN = .45, .44
ANKLE_Y = -1.405 + .053
ARM_SAMPLES = (.25,.5,.75)
FLANK_ANGLES = np.linspace(-1.1,1.1,11)


def filtered(a, passes=1):
    a = np.pad(a, [(passes,passes)]+[(0,0)]*(a.ndim-1), mode="edge")
    for _ in range(passes):
        a = .5*a[1:-1] + .25*(a[:-2]+a[2:])
    return a


def normalize(v, *, epsilon=1e-8):
    return v / np.maximum(epsilon, np.linalg.norm(v, axis=-1, keepdims=True))


def _track(xy, valid, rest):
    """Fill gaps in a joint observation before filtering it."""
    indices = np.flatnonzero(valid)
    if not len(indices):
        return np.broadcast_to(rest, xy.shape)
    return np.column_stack([np.interp(np.arange(len(xy)), indices, v[indices])
                            for v in xy.T])


def _face(body, xy, scores, shoulder_yaw):
    # A rigid head. Use the ears for roll and the observed offset of the
    # nose in the ear frame to infer bounded yaw and pitch.
    ears = xy[:,3]-xy[:,4]
    ok = (scores[:,3:5].min(1)>.32) & (ears[:,0]>.055)
    axis = normalize(filtered(_track(ears,ok,[1.,0.]),3))
    up = np.column_stack((-axis[:,1],axis[:,0]))
    center = filtered(_track(xy[:,3:5].mean(1),ok,[0.,.17]),3)
    center = np.clip(center,[-.1,.13],[.1,.21])
    offset = filtered(_track(xy[:,0]-xy[:,3:5].mean(1),ok & (scores[:,0]>.32),
                             [0.,-.028]),3)
    yaw = np.arcsin(np.clip((axis*offset).sum(1)/.105,-.92,.92))
    # Once the ear order reverses, the front-view arcsine has no
    # rear-facing solution. Follow the calibrated turn through profile.
    turn = np.clip((abs(shoulder_yaw)-np.pi/3)/(np.pi/6),0,1)
    yaw += turn*(shoulder_yaw-yaw)
    pitch = np.clip(-((offset*up).sum(1)+.028)/.105,-.48,.9)
    x = np.c_[axis*np.cos(yaw[:,None]),-np.sin(yaw)]
    upright = np.c_[up,np.zeros(len(xy))]
    z = np.cross(x,upright)
    y = upright*np.cos(pitch[:,None])+z*np.sin(pitch[:,None])
    z = np.cross(x,y)
    head = np.c_[center,.025+.04*np.sin(pitch)]
    body[:,0] = head-.028*y+.105*z
    body[:,1] = head+.006*y+.078*z+.032*x
    body[:,2] = head+.006*y+.078*z-.032*x
    body[:,3] = head+.088*x
    body[:,4] = head-.088*x


def _legs(body, xy, scores, yaw):
    # Recordings often end at the knees. High detector confidence alone
    # cannot distinguish an ankle from the lower edge of the crop.
    hips = xy[:,11:13].mean(1)
    valid = (scores[:,11:13].min(1)>.32) & (hips[:,1]<-.25)
    hips = filtered(_track(hips,valid,[0.,-TORSO]))
    center = np.c_[normalize(hips)*TORSO,np.zeros(len(xy))]
    # Hips lag a small torso twist, but must follow a full turn.
    turn = np.clip((abs(yaw)-np.pi/3)/(np.pi/3),0,1)
    angle = (.5+.5*turn)*yaw
    half = np.c_[np.cos(angle),np.zeros(len(xy)),-np.sin(angle)]*(HIPS/2)
    for i,sign in enumerate((1,-1)):
        h,k,a = 11+i,13+i,15+i
        hip = center+sign*half
        body[:,h] = hip
        # Estimate the stance from the knee when the shin is truncated.
        knee = xy[:,k]-xy[:,h]
        shin = xy[:,a]-xy[:,k]
        visible = (valid & (scores[:,k]>.35) & (knee[:,1]<-.22))
        shift = _track(knee,visible,[.045*sign,-THIGH])[:,0]
        stance = np.clip(1.65*shift,-.15,.15)
        visibility = np.clip((-shin[:,1]-.22)/.15,0.,1.)
        visibility *= visible & (scores[:,a]>.35)
        observed = np.clip(xy[:,a,0]-xy[:,h,0],-.26,.26)
        dx = filtered(hip[:,0]+stance+visibility*(observed-stance),24)-hip[:,0]
        # Prevent crossed shins when one foot is lost during a torso turn.
        facing = np.cos(angle)
        dx = np.where(facing>=0,sign*np.maximum(sign*dx,-.035),
                      -sign*np.maximum(-sign*dx,-.035))
        dx *= 1-turn+turn*abs(facing)
        # The standing pose fixes the ground height. If the inferred
        # stride is unreachable, reduce its width before solving the knee.
        # Extreme torso lean can put the ground beyond the leg's reach.
        reach = THIGH+SHIN-.002
        dy = np.maximum(ANKLE_Y-hip[:,1],-reach)
        limit = np.sqrt(np.maximum(0.,reach**2-dy*dy))
        dx = np.clip(dx,-limit,limit)
        delta = np.c_[dx,dy,np.zeros(len(xy))]
        d = np.linalg.norm(delta,axis=1,keepdims=True)
        along = (d*d+THIGH**2-SHIN**2)/(2*d)
        knee = hip+along*delta/d
        # Bend perpendicular to the leg, even with the back to camera.
        forward = np.c_[np.sin(turn*angle),np.zeros(len(xy)),np.cos(turn*angle)]
        forward = normalize(forward-delta*(forward*delta).sum(1,keepdims=True)/(d*d))
        knee += forward*np.sqrt(np.maximum(0.,THIGH**2-along**2))
        body[:,k] = knee
        body[:,a] = hip+delta


def lift_leg(body, side, keys):
    """Blend a keyed leg into the standing rig in place, only between marks.

    Rows are frame, blend, heading (+Z toward +X), thigh and shin degrees.
    Both link angles start at vertical down, in the same sagittal plane.
    """
    if not len(keys):
        return
    frames,blend,heading,thigh,shin = np.asarray(keys,float).T
    weight = np.interp(np.arange(len(body)),frames,blend,left=0.,right=0.)
    active = np.flatnonzero(weight>0)
    if not len(active):
        return
    azimuth = np.interp(active,frames,np.unwrap(np.deg2rad(heading)))
    pitch = np.deg2rad(np.column_stack([np.interp(active,frames,angle)
                                       for angle in (thigh,shin)]))[:,:,None]
    forward = np.c_[np.sin(azimuth),np.zeros(len(active)),np.cos(azimuth)][:,None,:]
    target = forward*np.sin(pitch)
    target[:,:,1] = -np.cos(pitch[:,:,0])

    # Rotate each bone from its standing direction. Blending joint positions
    # directly would shorten both links while lifting and lowering the foot.
    hip = 11 if side=="L" else 12
    leg = body[active,hip:hip+5:2]
    links = np.diff(leg,axis=1)
    length = np.linalg.norm(links,axis=2,keepdims=True)
    rest = normalize(links)
    cosine = np.clip((rest*target).sum(2,keepdims=True),-1.,1.)
    tangent = rest-cosine*target
    opposite = (cosine[:,:,0]<0) & (np.linalg.norm(tangent,axis=2)<1e-8)
    if opposite.any():
        # An exact half-turn leaves the rotation plane ambiguous.
        right = np.c_[np.cos(azimuth),np.zeros(len(active)),-np.sin(azimuth)][:,None,:]
        tangent[opposite] = (np.cross(right,target)*np.where(pitch<0,-1.,1.))[opposite]
    angle = np.arccos(cosine)*(1-weight[active,None,None])
    direction = target*np.cos(angle)+normalize(tangent)*np.sin(angle)
    body[active,hip+2:hip+5:2] = leg[:,:1]+np.cumsum(direction*length,axis=1)


def arm_scale(xy, scores, yaw):
    """One shoulder and arm scale for the take, never a per-frame stretch.

    A calibrated ball can have a different image scale from the torso.
    Require both short projected upper arms and a narrow shoulder girdle
    before reducing the nominal reach. Keep a margin for foreshortening.
    """
    valid = (scores[:,5:9].min(1)>.45) & (np.cos(yaw)>.5)
    if valid.sum()<12:
        return 1.
    upper = np.linalg.norm(xy[valid,5:7]-xy[valid,7:9],axis=2)
    width = np.linalg.norm(xy[valid,5]-xy[valid,6],axis=1)/np.cos(yaw[valid])
    evidence = max(np.percentile(upper,99)/RIG["upperArm"],
                   np.percentile(width,90)/RIG["shoulders"])
    return float(np.clip(evidence/.95,.90,1.))


def estimate_yaw(xy, scores):
    """Use shoulder foreshortening for magnitude and the face for turn side."""
    shoulders = xy[:,5]-xy[:,6]
    reliable = scores[:,5:7].min(1)>.45
    span = filtered(_track(shoulders,reliable,[RIG["shoulders"],0.]),4)
    # Suppress small width variations from shrugs, clothing and detector noise.
    facing = np.clip(span[:,0]/(.84*RIG["shoulders"]),-1.,1.)
    nose = xy[:,0]-xy[:,5:7].mean(1)
    visible = reliable & (scores[:,0]>.45) & (nose[:,1]>.04)
    lateral = filtered(_track(nose,visible,[0.,.15]),6)[:,0]
    # Choose one side per excursion at the clearest profile. Glancing the
    # other way or losing the face mid-turn must not flip the whole rig.
    yaw = np.zeros(len(xy))
    edges = np.flatnonzero(np.diff(np.r_[False,facing<1,False]))
    for start,stop in edges.reshape(-1,2):
        section = slice(start,stop)
        known = visible[section] & (abs(lateral[section])>.035)
        if not known.any():
            continue
        best = np.where(known,abs(facing[section]),np.inf).argmin()
        yaw[section] = np.sign(lateral[start+best])*np.arccos(facing[section])
    return filtered(yaw,8)


def reconstruct_body(xy, scores, *, yaw=None, scale=1.):
    """Lift shoulder-relative metric image points to the viewer's rig.

    With a calibrated yaw, solve_arm receives fingertip constraints later.
    Otherwise estimate each wrist's depth from the projected limb lengths
    and solve both arms against the same torso and temporal constraints.
    """
    xy = np.asarray(xy)[:,:17]
    scores = np.asarray(scores)
    if yaw is None:
        return estimate_pose(xy,scores,{},scale=scale)[0]
    return _torso(xy,scores,yaw,scale)


def _torso(xy,scores,yaw,scale):
    body = np.zeros((len(xy),17,3))
    # Calibrated turns can pass 360 degrees. Face and hip blending depend
    # on the current viewing angle, independent of earlier revolutions.
    yaw = np.arctan2(np.sin(yaw),np.cos(yaw))
    shoulders = xy[:,5]-xy[:,6]
    # Unwrap the shoulder order on the rear side of a turn. A near-profile
    # observation carries almost no information about shoulder elevation.
    shoulders = shoulders*np.where(np.cos(yaw[:,None])<0,-1.,1.)
    valid = (scores[:,5:7].min(1)>.32) & (shoulders[:,0]>.055)
    axis = normalize(filtered(_track(shoulders,valid,[1.,0.])))
    half = np.c_[axis*np.cos(yaw[:,None]),-np.sin(yaw)]*RIG['shoulders']*scale/2
    body[:,5],body[:,6] = half,-half
    _face(body,xy,scores,yaw)
    _legs(body,xy,scores,yaw)
    for el,sign in ((7,1),(8,-1)):
        elbow = _track(xy[:,el],scores[:,el]>.32,[sign*.26,-.23])
        body[:,el,:2] = filtered(elbow)
    return body


def estimate_pose(xy,scores,hands,*,scale=1.):
    """Lift both wrists and fit the observed hands before attaching the cord."""
    yaw = estimate_yaw(xy,scores)
    body = _torso(xy,scores,yaw,scale)
    solved = {}
    for i,side in enumerate(("L","R")):
        el,wr = 7+i,9+i
        sign = 1-2*i
        shoulder,elbow = body[:,5+i],body[:,el,:2]
        wrist = _track(xy[:,wr],scores[:,wr]>.32,[sign*.16,-.17])
        upper = np.sum((elbow-shoulder[:,:2])**2,axis=1)
        lower = np.sum((wrist-elbow)**2,axis=1)
        depth = (np.sqrt(np.maximum(.095**2,(RIG['upperArm']*scale)**2-upper))+
                 np.sqrt(np.maximum(.085**2,(RIG['forearm']*scale)**2-lower)))
        z = shoulder[:,2]+np.cos(yaw)*np.clip(depth,.235,.46)
        target = np.c_[wrist,filtered(z,4)]
        hand = hands[side] if side in hands else np.zeros((len(xy),1,3))
        solved[side] = solve_arm(body,hand,0,target,side,scale=scale)
    return body,solved


def _limit_cosine(direction, axis, lower, upper):
    """Closest unit direction inside a spherical band about an axis."""
    cosine = np.sum(direction*axis,axis=1,keepdims=True)
    new = np.clip(np.clip(cosine,lower,upper),-1.,1.)
    radial = direction-axis*cosine
    degenerate = np.linalg.norm(radial,axis=1)<1e-7
    v = axis[degenerate]
    radial[degenerate] = np.cross(v,np.eye(3)[np.argmin(abs(v),axis=1)])
    adjusted = axis*new+normalize(radial)*np.sqrt(np.maximum(0.,1.-new*new))
    return np.where(abs(cosine-new)>1e-8,adjusted,direction)


def _fit_palm(hand, index, target, shoulder, across, forward, near, far, down):
    """Pivot rigidly at the measured grip before giving up its position.

    The wrist lies on a sphere around that point. Project onto the tangent
    plane of the expanded torso, then the annulus reachable by the arm.
    This also handles a fully outstretched arm without stretching a digit.
    """
    grip = hand[:,index]
    radius = np.linalg.norm(grip,axis=1,keepdims=True)
    direction = normalize(grip)
    wrist = target-grip
    x = (wrist*across).sum(1,keepdims=True)
    z = (wrist*forward).sum(1,keepdims=True)
    # A grip behind the back must use the rear tangent of the torso.
    # Clamping its depth to the front flips the wrist as x crosses zero.
    rear = (target*forward).sum(1,keepdims=True) < 0
    depth = np.where(rear,np.minimum(-.01,z),np.maximum(.01,z))
    normal = normalize(across*x/.264**2+forward*depth/.19**2)
    support = np.hypot(.264*(normal*across).sum(1,keepdims=True),
                       .19*(normal*forward).sum(1,keepdims=True))
    bound = ((target*normal).sum(1,keepdims=True)-support)/np.maximum(radius,1e-8)
    # A wrist raised above the shoulder clears the upper edge of the
    # torso. Fade its tangent-plane constraint instead of forcing the
    # hand to flip sides when the performer rotates beneath the cord.
    above = np.clip((-(target*down).sum(1,keepdims=True)-.04)/.12,0,1)
    bound = (1-above)*np.clip(bound,-1.,1.)+above
    fitted = _limit_cosine(direction,normal,-1.,bound)

    # Law of cosines for the shoulder-wrist-grip triangle.
    arm = target-shoulder
    d = np.linalg.norm(arm,axis=1,keepdims=True)
    base = d*d+radius*radius
    denom = np.maximum(1e-8,2*d*radius)
    fitted = _limit_cosine(fitted,normalize(arm),(base-far**2)/denom,
                           (base-near**2)/denom)

    return _rotate_hand(hand,direction,fitted)


def _rotate_hand(hand, direction, fitted):
    """Shortest rotation of the entire palm, including unpinned fingers."""
    sine_axis = np.cross(direction,fitted)
    cosine = np.sum(direction*fitted,axis=1,keepdims=True)
    axis = normalize(sine_axis)
    flipped = (cosine[:,0]<0) & (np.linalg.norm(axis,axis=1)<1e-6)
    v = direction[flipped]
    axis[flipped] = normalize(np.cross(v,np.eye(3)[np.argmin(abs(v),axis=1)]))
    normal = np.cross(axis[:,None],hand)
    return (hand + np.cross(sine_axis[:,None],hand) +
            (1-cosine[:,None])*np.cross(axis[:,None],normal))


def palm_axis(hand):
    """Wrist to the centre of the four non-thumb knuckles."""
    return normalize(hand[:,[5,9,13,17]].mean(1)-hand[:,0])


def solve_arm(body, hand, index, target, side, elbow_marks=None, *, scale=1.):
    """Meet the fingertip target with a rigid hand and a two-link arm.

    The elbow lies on a circle. Minimize projection error and frame-to-frame
    motion jointly, avoiding flips between the two monocular solutions.
    """
    sh,el,wr = (5,7,9) if side=="L" else (6,8,10)
    shoulder = body[:,sh]
    a,b = RIG["upperArm"]*scale,RIG["forearm"]*scale
    near,far = max(.14,abs(a-b)+.001),a+b-.001
    down = normalize(body[:,11]+body[:,12])
    across = normalize(body[:,5]-body[:,6])
    forward = normalize(np.cross(down,across))
    for attempt in range(2):
        if index:
            hand = _fit_palm(hand,index,target,shoulder,across,forward,near,far,down)
        delta = target-hand[:,index]-shoulder
        u = normalize(delta)
        u[np.linalg.norm(delta,axis=1)<1e-8] = [0.,0.,1.]
        d = np.clip(np.linalg.norm(delta,axis=1,keepdims=True),near,far)
        wrist = shoulder+u*d
        h = (d*d+a*a-b*b)/(2*d)
        center = shoulder+h*u
        radius = np.sqrt(np.maximum(0,a*a-h*h))
        palm = palm_axis(hand) if hand.shape[1]==21 else None
        elbow = _elbow_path(body,side,elbow_marks,wrist,palm,center,u,radius,forward)
        if palm is None or attempt:
            break
        # Near extension there may be no suitable elbow on the circle.
        # Rotate the rigid hand about its pin and recompute reach once.
        forearm = normalize(wrist-elbow)
        fitted = _limit_cosine(palm,forearm,np.cos(np.deg2rad(76)),1.)
        if np.array_equal(palm,fitted):
            break
        hand = _rotate_hand(hand,palm,fitted)
        if not index:  # Rotation about the wrist leaves the arm unchanged.
            break
    body[:,el],body[:,wr] = elbow,wrist
    # A fixed wrist can leave every point of the elbow circle inside the
    # torso. Reopen both joints only where that solve or its playback fails.
    hand = _clear_arm(body,side,hand,index,target,a,b)
    wrist = body[:,wr]
    return hand+wrist[:,None]


def _elbow_path(body,side,elbow_marks,wrist,palm,center,u,radius,forward):
    observed = body[:,7 if side=="L" else 8,:2]
    reference = np.where(abs(u[:,1:2])<.98,[0.,1.,0.],[1.,0.,0.])
    v = normalize(np.cross(u,reference))
    w = np.cross(u,v)
    theta = np.arange(96)[None,:,None]*(2*np.pi/96)
    circle = center[:,None]+radius[:,None]*(
        np.cos(theta)*v[:,None]+np.sin(theta)*w[:,None])
    diff = circle[:,:,:2]-observed[:,None]
    depth = (circle*forward[:,None]).sum(2)
    cost = (diff**2).sum(2)+.12*(depth-.145)**2
    if palm is not None:
        # A good elbow projection can still fold the wrist back on itself.
        # Penalise only the part outside a generous wrist cone.
        alignment = (normalize(wrist[:,None]-circle)*palm[:,None]).sum(2)
        cost += .24*np.maximum(0,np.cos(np.deg2rad(72))-alignment)**2
    if elbow_marks is not None:
        xy,weight = elbow_marks
        cost += weight*((circle[:,:,:2]-xy[:,None])**2).sum(2)
    # Bound temporary plane arrays irrespective of the recording length.
    gaps = np.empty_like(cost)
    for start in range(0,len(body),32):
        sl = slice(start,start+32)
        gaps[sl] = arm_torso_gap(body[sl],side,circle[sl],wrist[sl,None])
    cost += 25*np.minimum(0,gaps-.012)**2
    cost[(gaps<.002) & (gaps.max(1,keepdims=True)>=.002)] = np.inf
    selected = _joint_path(cost,circle)
    preferred = filtered(selected,2)-center
    radial = preferred-u*(u*preferred).sum(1,keepdims=True)
    direction = np.where(np.linalg.norm(radial,axis=1,keepdims=True)>1e-8,
                         normalize(radial),v)
    smooth = center+direction*radius
    safe = arm_torso_gap(body,side,smooth,wrist)>=.002
    return np.where(safe[:,None],smooth,selected)


def _joint_path(cost,poses,penalties=None):
    """Least-cost sequence of elbow positions or paired elbow/wrist positions."""
    parents = []
    merit = cost[0]
    for i in range(1,len(poses)):
        distance = poses[i,:,None]-poses[i-1,None,:]
        transitions = merit[None,:]+4*(distance**2).sum(2)
        if penalties and i-1 in penalties:
            transitions += penalties[i-1]
        parents.append(transitions.argmin(1))
        merit = cost[i]+transitions.min(1)
    best = [merit.argmin()]
    for row in reversed(parents):
        best.append(row[best[-1]])
    return poses[np.arange(len(poses)),best[::-1]]


def _arm_options(body,side,wrist,goal,reach,a,b):
    """Reverse the IK chain: place the elbow, then meet the fingertip.

    The wrist lies at the intersection of two spheres about the elbow and
    the grip. When disjoint, extend towards the grip without stretching.
    """
    sh = 5 if side=="L" else 6
    root = body[:,None,sh]
    # Equal-area directions in the moving chest frame.
    i = np.arange(256)
    y = (2*i+1)/len(i)-1
    angle = i*(np.pi*(3-np.sqrt(5)))
    r = np.sqrt(1-y*y)
    directions = np.c_[r*np.cos(angle),y,r*np.sin(angle)]
    _,basis = chest_frame(body)
    elbow = root+a*(directions@basis)
    elbow = np.concatenate((body[:,None,sh+2],elbow),axis=1)
    delta = goal[:,None]-elbow
    # Monocular depth is weaker evidence than the image. Offer a second
    # set with relaxed depth when the calibrated grip is out of reach.
    relaxed = delta.copy()
    relaxed[:,:,2] *= .25
    delta = np.concatenate((delta,relaxed),axis=1)
    elbow = np.tile(elbow,(1,2,1))
    d = np.linalg.norm(delta,axis=-1,keepdims=True)
    axis = normalize(delta)
    axis = np.where(d<1e-8,normalize(elbow-root),axis)
    h = np.clip((d*d+b*b-reach[:,None]**2)/np.maximum(2*d,1e-8),-b,b)
    radial = wrist[:,None]-elbow
    radial -= axis*(axis*radial).sum(-1,keepdims=True)
    singular = np.linalg.norm(radial,axis=-1)<1e-8
    v = axis[singular]
    radial[singular] = np.cross(v,np.eye(3)[np.argmin(abs(v),axis=1)])
    tips = elbow+h*axis+np.sqrt(np.maximum(0,b*b-h*h))*normalize(radial)
    normal,bound = forearm_tangent(body,elbow,tips,.006)
    adjusted = _limit_cosine(((tips-elbow)/b).reshape(-1,3),normal.reshape(-1,3),
                             (bound/b).reshape(-1,1),1.)
    tips = elbow+b*adjusted.reshape(elbow.shape)
    # Retain the original joint positions as one candidate.
    tips[:,0] = wrist
    # Retain a continuous route around the flank when targets switch
    # between the front and back of the body in consecutive frames.
    angle = FLANK_ANGLES
    out = .25 if side=="L" else -.25
    flank = root+a*normalize(np.c_[np.full_like(angle,out),-np.cos(angle),np.sin(angle)]@basis)
    low = flank+b*(np.c_[np.zeros_like(angle),-np.cos(angle),np.sin(angle)]@basis)
    return np.concatenate((elbow,flank),axis=1),np.concatenate((tips,low),axis=1)


def _clear_arm(body,side,hand,index,target,a,b):
    from copycat.physics.armcord import hand_lower_gaps, lower_body_gaps
    sh = 5 if side=="L" else 6
    elbow,wrist = body[:,sh+2],body[:,sh+4]
    bad = arm_torso_gap(body,side)<.001
    for u in ARM_SAMPLES:
        hit = arm_torso_gap((1-u)*body[:-1]+u*body[1:],side)<.001
        bad[:-1] |= hit
        bad[1:] |= hit
    if not bad.any():
        return hand
    # Keep the adjacent safe samples as fixed endpoints of each repair.
    active = np.flatnonzero(bad | np.r_[bad[1:],False] | np.r_[False,bad[:-1]])
    grip = hand[:,index]
    length = np.linalg.norm(grip,axis=1,keepdims=True)
    costs,poses = [],[]
    for first in range(0,len(active),8):
        ids = active[first:first+8]
        e,w = _arm_options(body[ids],side,wrist[ids],target[ids],length[ids],a,b)
        gap = arm_torso_gap(body[ids],side,e,w)
        pin = target[ids,None]-w
        axis = _grip_direction(pin,length[ids,None])
        error = pin-axis*length[ids,None]
        cost = ((error**2*[12,12,1.5]).sum(-1)+.6*((e-elbow[ids,None])**2).sum(-1)
                +.6*((w-wrist[ids,None])**2).sum(-1)+20*np.minimum(0,gap-.012)**2)
        # A lifted knee can occupy the entire route below the shoulder.
        # Test both the new forearm and the wrist-to-grip span.
        near = np.zeros_like(cost,dtype=bool)
        for j,i in enumerate(ids):
            points = np.stack((e[j],w[j],target[i]-error[j]),axis=1).reshape(-1,3)
            lower = lower_body_gaps(body[i],points,chest_frame(body[i]),radius=0.)[0].min(0)
            near[j] = lower[1::3]<.12
            cost[j] += 160*(np.minimum(0,lower[::3]-RIG["forearmRadii"][0])**2
                            +np.minimum(0,lower[1::3]-RIG["handShell"]["wristRadii"][0])**2)
        cost[gap<np.minimum(.003,gap.max(1,keepdims=True))] = np.inf
        # Keep alternatives around the shoulder, not just the closest
        # cluster on one side of the chest.
        best = np.argsort(cost,axis=1)[:,:20]
        extra = np.broadcast_to(np.arange(-len(FLANK_ANGLES),0),(len(ids),len(FLANK_ANGLES)))
        best = np.concatenate((best,extra),axis=1)
        rows = np.arange(len(ids))[:,None]
        # Resolve the spread of the actual fingers for shortlisted poses
        # near a knee or hip. A clear grip point alone can hide a palm hit.
        if hand.shape[1]==21:
            for j,i in enumerate(ids):
                pose = body[i].copy()
                for k in np.unique(best[j]):
                    if not near[j,k] or not np.isfinite(cost[j,k]):
                        continue
                    pose[sh+2],pose[sh+4] = e[j,k],w[j,k]
                    local = hand[i]
                    if index:
                        local = _rotate_hand(local[None],normalize(grip[i:i+1]),axis[j,k][None])[0]
                    space = hand_lower_gaps(pose,local+w[j,k],side=side).min()
                    cost[j,k] += 500*min(0,space-.006)**2
        costs.append(cost[rows,best])
        poses.append(np.concatenate((e[rows,best],w[rows,best]),axis=2))
    cost,options = np.concatenate(costs),np.concatenate(poses)
    fixed = np.c_[elbow,wrist]
    for run in np.split(np.arange(len(active)),np.flatnonzero(np.diff(active)>1)+1):
        start,stop = active[run[0]],active[run[-1]]+1
        lo,hi = max(0,start-1),min(len(body),stop+1)
        candidates = np.repeat(fixed[lo:hi,None],options.shape[1],axis=1)
        score = np.zeros(candidates.shape[:2])
        span = slice(start-lo,stop-lo)
        candidates[span],score[span] = options[run],cost[run]
        chosen = _safe_path(body[lo:hi],side,candidates,score)[span]
        elbow[start:stop],wrist[start:stop] = chosen[:,:3],chosen[:,3:]
    if index:
        hand[active] = _rotate_hand(hand[active],normalize(grip[active]),
                                    _grip_direction(target[active]-wrist[active],length[active]))
    return hand


def _grip_direction(delta,length):
    # Let depth absorb most of the residual when the target is out of reach.
    direction = normalize(delta)
    shifted = delta.copy()
    shifted[...,2] *= .25
    return np.where(np.linalg.norm(delta,axis=-1,keepdims=True)>length+.005,
                    normalize(shifted),direction)


def _safe_path(body,side,options,cost):
    """Check actual linear playback, including both fixed boundaries."""
    # Check all candidate pairs only for intervals where the best path
    # cuts through the torso. Each retry resolves at least one new interval.
    penalties = {}
    tested = np.zeros(len(body)-1,bool)
    def clearance(i,start,end):
        def at(u):
            pose = (1-u)*body[i]+u*body[i+1]
            arms = (1-u)*start+u*end
            return arm_torso_gap(pose,side,arms[...,:3],arms[...,3:])
        return np.minimum.reduce([at(u) for u in ARM_SAMPLES])

    while True:
        path = _joint_path(cost,options,penalties)
        check = np.flatnonzero(~tested)
        if not len(check):
            return path
        blocked = check[clearance(check,path[check],path[check+1])<.001]
        if not len(blocked):
            return path
        for i in blocked:
            before,after = np.broadcast_arrays(options[i,None,:,:],options[i+1,:,None,:])
            gaps = clearance(np.array([i]),before.reshape(1,-1,6),
                             after.reshape(1,-1,6)).reshape(before.shape[:2])
            penalties[i] = np.where(gaps<.001,100+1000*np.maximum(0,-gaps),0)
            tested[i] = True
