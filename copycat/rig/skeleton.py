"""Metric reconstruction in the shoulder-centred coordinate system."""
import numpy as np

from copycat.motion import RIG

# Dimensions of the mannequin in web/scene.js, in metres.
TORSO, HIPS = .493, .212
THIGH, SHIN = .45, .44
ANKLE_Y = -1.405 + .053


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
    rear = (target*forward).sum(1,keepdims=True) < -.12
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
        elbow = _elbow_path(body[:,el,:2],elbow_marks,wrist,palm,center,u,radius,
                            across,forward,down)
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
    body[:,el] = elbow
    body[:,wr] = wrist
    return hand+wrist[:,None]


def _elbow_path(observed,elbow_marks,wrist,palm,center,u,radius,across,forward,down):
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
    # Test both the shoulder girdle and the taper down to the pelvis.
    # A shrug tilts the shoulder axis independently of the waist.
    lateral = np.cross(forward,down)
    for alpha in (0,.25,.5,.75):
        p = circle*(1-alpha)+wrist[:,None]*alpha
        x = (p*across[:,None]).sum(2)
        z = (p*forward[:,None]).sum(2)
        height = (p*down[:,None]).sum(2)
        torso = np.clip((height+.15)/.08,0,1)
        cost += torso*4*np.maximum(0,1-(x/.264)**2-(z/.19)**2)**2
        cost += torso*2*np.minimum(0,z+.015)**2
        waist = np.interp(height,[.085,.154,.22,.29,.35,.405,.493],
                          [.193,.181,.158,.146,.143,.138,.164])
        padding = .065-.024*alpha
        x = (p*lateral[:,None]).sum(2)
        cost += torso*4*np.maximum(0,1-(x/(waist+padding))**2-(z/(waist*.595+padding))**2)**2
    parents = []
    merit = cost[0]
    for i in range(1,len(circle)):
        distance = circle[i,:,None]-circle[i-1,None,:]
        transitions = merit[None,:]+4*(distance**2).sum(2)
        parents.append(transitions.argmin(1))
        merit = cost[i]+transitions.min(1)
    best = [merit.argmin()]
    for row in reversed(parents):
        best.append(row[best[-1]])
    preferred = filtered(circle[np.arange(len(circle)),best[::-1]],2)-center
    radial = preferred-u*(u*preferred).sum(1,keepdims=True)
    direction = np.where(np.linalg.norm(radial,axis=1,keepdims=True)>1e-8,
                         normalize(radial),v)
    return center+direction*radius
