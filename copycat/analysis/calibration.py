"""Content-bound annotations. Pixel coordinates use the analysis raster."""
from copycat.assets import digest as file_digest
import hashlib
import json
from pathlib import Path

import numpy as np

from copycat.motion import DIVISIONS, ROOT
from copycat.rig.hand import hand_pose, separate_wrapped_hands
from copycat.rig.skeleton import arm_scale, filtered, lift_leg, normalize, reconstruct_body, solve_arm
from copycat.analysis.project import resolve, sources
from copycat.analysis.calibration_spec import PairedPlan
from copycat.physics.cord import anchor, constrain, interlock
from copycat.physics.armcord import elbow_arc, nape_arc, thigh_arc, wrist_arc
from copycat.physics.torso import chest_frame
from copycat.physics.reach import ArmAnchor, catch_volume, fit_depth
from copycat.checks.linecheck import enforce


def load_paired(path, hypothesis=None, *, auto_division=None, **options):
    if hypothesis:
        raise ValueError("双绳标定不含分支，请直接指定标定目录")
    raw = (path/"paired.json").read_bytes()
    data = json.loads(raw)
    # Reject another division's recording before applying the requested
    # cord lengths to its winding schedule. Explicit overrides must match.
    if auto_division and isinstance(data,dict) and data.get("division") != auto_division:
        return None
    plan = PairedPlan(data, **options)
    digest = hashlib.sha256(raw).hexdigest()
    plan.provenance = dict(calibrationSha256=digest, sourceSha256={"paired":digest})
    return plan


def lookup(file, division, override=None, *, hypothesis=None, length_mode=None, cord_lengths=None):
    mode = DIVISIONS[division]["calibrationMode"]
    if override is None and not hypothesis and not (ROOT/"calibrations").is_dir():
        return None
    digest = file_digest(file)
    path = Path(override) if override else ROOT/"calibrations"/digest
    if not override and not hypothesis and not path.exists():
        return None
    if mode == "paired":
        if not (path/"paired.json").is_file() and not (override or hypothesis):
            return None
        plan = load_paired(path, hypothesis, auto_division=None if override else division,
                           length_mode=length_mode, cord_lengths=cord_lengths)
        if plan and (plan["sha256"] != digest or plan["division"] != division):
            raise ValueError("双绳标定与视频或组别不匹配")
        return plan
    if not (override or hypothesis) and not (path/"observations.json").is_file() and (path/"paired.json").is_file():
        return None
    files = sources(path)
    observations = json.loads(files["observations"])
    if not isinstance(observations,dict) or observations.get("sha256") != digest:
        raise ValueError("标定与视频内容不匹配")
    hypotheses = json.loads(files["hypotheses"])
    if not isinstance(hypotheses, dict):
        raise ValueError("假设须为 JSON 对象")
    if hypotheses.get("division") != division:
        if override or hypothesis:
            raise ValueError("标定与组别不匹配")
        return None
    return resolve(files, hypothesis, length_mode=length_mode, cord_lengths=cord_lengths)[1]


def interpolate(rows, indices):
    a = np.asarray(rows, float)
    if not np.isfinite(a).all() or np.any(np.diff(a[:,0]) <= 0):
        raise ValueError("标定关键帧应按帧号递增")
    return np.stack([np.interp(indices, a[:,0], column) for column in a[:,1:].T], axis=-1)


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
            # The outgoing strand is already straightening as the ball
            # emerges from behind the wrist. Ease off the arm progressively.
            u = ((i-contact)/(release-contact))**3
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
            # A bight can insert many samples before any visit to the sleeve.
            result.append(ArmAnchor(path[i]) if key == "arm" else path[i])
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


def projected_depth(f, index=0):
    """Free loops are measured in the image only. Interpolate depth along
    their projected arc between supports, never extrapolate towards camera."""
    path = f["strings"][index]
    pins = [j for j,k in enumerate(path) if isinstance(k,(str,tuple))]
    for a,b in zip(pins,pins[1:]):
        if b==a+1:
            continue
        p = np.array([anchor(f,k) for k in path[a:b+1]])
        s = np.cumsum(np.linalg.norm(np.diff(p[:,:2],axis=0),axis=1))
        for j,u in enumerate(s[:-1]/max(s[-1],1e-9),a+1):
            path[j][2] = round(float((1-u)*p[0,2]+u*p[-1,2]),6)


def reconstruct_pair(body, hands, times, spec, project, positions):
    from copycat.physics.collision import check_depth_order, resolve_depth

    guides,wraps = [],[]
    indices = np.arange(len(times))
    for track in spec["tracks"]:
        guides.append({name:project(interpolate(rows, indices))
                       for name,rows in track["guides"].items()})
        wraps.append({name:(row["side"],interpolate(row["keys"],indices))
                      for name,row in track["bodyWraps"].items()})
    frames = []
    for i,t in enumerate(times):
        paths = [[[*guides[k][node][i], 0.] if node in guides[k] else node
                  for node in rope.routes[i]] for k,rope in enumerate(spec.ropes)]
        frames.append(dict(t=t, body=body[i].round(5).tolist(), strings=paths,
                           L=hands["L"][i].round(5).tolist(), R=hands["R"][i].round(5).tolist(),
                           balls=[p[i].round(5).tolist() for p in positions], axes=spec.axes[i],
                           confidence=[track["ball"][i][2] for track in spec["tracks"]]))
    resolve_depth(frames, spec)
    for i,(f,marks) in enumerate(zip(frames,spec.interlocks,strict=True)):
        for k,rope in enumerate(spec.ropes):
            offsets = rope.offsets.get(i)
            if offsets:
                for j,node in enumerate(rope.routes[i]):
                    if node in offsets:
                        x,y,_ = f["strings"][k][j]
                        f["strings"][k][j] = (x,y,f["balls"][k][2]+offsets[node]/1000)
            if wraps[k]:
                path = f["strings"][k]
                for j in reversed(range(len(path))):
                    node = rope.routes[i][j]
                    if node in wraps[k]:
                        side,keys = wraps[k][node]
                        arc = wrist_arc(f["body"],side,*keys[i])
                        path[j:j+1] = [ArmAnchor(p) for p in arc.round(7)]
            projected_depth(f, k)
        if marks:
            interlock(f, marks)
    constrain(frames, spec["division"], length_mode=spec["lengthMode"], rope_plans=spec.ropes,
              cord_lengths=[track["cordLength"] for track in spec["tracks"]])
    check_depth_order(frames, spec)
    return frames


def reconstructed(points, scores, times, spec):
    from copycat.physics.collision import check_depth_order, resolve_depth

    indices = np.arange(len(times))
    if len(spec.axes) != len(times) or not np.allclose(times,indices/spec["fps"],atol=1e-6):
        raise ValueError("标定帧数或时间基准不匹配")
    scale = spec["pixelsPerMeter"]
    origin = filtered(points[:,[5,6]].mean(1),2)
    def project(pixels):
        return (pixels-origin)*[1,-1]/scale
    division = DIVISIONS[spec["division"]]
    freehand = division["counterweight"]
    paired = isinstance(spec, PairedPlan)
    steps = [dict(t=times[i],title=title,note=note) for i,title,note in spec["steps"]]
    depth = interpolate(spec["depth"], indices)
    yaw,rz,lz,bz = filtered(depth[:,:4],2).T
    if freehand:
        # A free weight can travel a quarter-turn between samples. Keep
        # measured extrema on both moving ends, smooth only the rig.
        bz,wz = depth[:,3:].T
    yaw = np.radians(yaw)
    xy = (points-origin[:,None])*[1,-1]/scale
    scores = np.asarray(scores)
    reach = arm_scale(xy,scores,yaw)
    body = reconstruct_body(xy,scores,yaw=yaw,scale=reach)
    for side, lift in spec.get("legLifts", {}).items():
        lift_leg(body, side, lift["keys"])
    grips = interpolate(spec["grips"], indices)
    positions = [np.c_[project(np.asarray(track["ball"])[:,:2]), depth[:,3+k] if paired else bz]
                 for k,track in enumerate(spec.tracks)]
    catches = {}
    if not freehand and not division["freeEnd"]:
        for pos,rope in zip(positions, spec.ropes, strict=True):
            side = rope.routes[0][0][0]
            catches[side] = pos[:,:2], rope.budgets
    hands = {}
    for key,side,base,pixels,z in (("R",1,112,grips[:,:2],rz),("L",-1,91,grips[:,2:],lz)):
        index = spec.grip_indices[key]
        target = np.c_[.8*project(pixels)+.2*filtered(project(pixels)),z]
        catch = catch_volume(target,*catches[key]) if key in catches else None
        hand = hand_pose(xy[:,base:base+21],side,scores[:,base:base+21],
                         grip=index,target=target,catch=catch,priors=spec.priors[key])
        if key in spec.get("handYaw",{}):
            theta = np.radians(interpolate(spec["handYaw"][key],indices))
            x,zlocal = hand[:,:,0].copy(),hand[:,:,2].copy()
            hand[:,:,0] = x*np.cos(theta)+zlocal*np.sin(theta)
            hand[:,:,2] = zlocal*np.cos(theta)-x*np.sin(theta)
        elbow_marks = None
        if key in spec.get("elbows",{}):
            marks = interpolate(spec["elbows"][key],indices)
            elbow_marks = project(marks[:,:2]),marks[:,2:]
        hands[key] = solve_arm(body,hand,index,target,key,elbow_marks,scale=reach)
    if paired:
        for rope,track in zip(spec.ropes,spec.tracks,strict=True):
            lead = rope.routes[0][0][0]
            other = "L" if lead=="R" else "R"
            wraps = {key for key,row in track["bodyWraps"].items() if row["side"]==other}
            if wraps:
                active = np.array([any(node in wraps for node in route) for route in rope.routes])
                separate_wrapped_hands(hands[other],hands[lead],spec.grip_indices[lead],active)
        return reconstruct_pair(body, hands, times, spec, project, positions), steps
    expanded_routes = []
    guides = {}
    wraps = spec["bodyWraps"]
    lifts = {name:interpolate(row["lift"],indices)[:,0] for name,row in wraps.items()
             if row["type"]=="neck"}
    # A bowed head may be foreshortened in the image. Only move it if a
    # calibrated ear centre was supplied, preserving rigid face orientation.
    for i,route in enumerate(spec.rope.routes):
        for name in lifts.keys() & set(route):
            if "earCenterMm" not in wraps[name]:
                continue
            basis = chest_frame(body[i])
            if basis is None:
                raise ValueError(f"第 {i} 帧无法从肩髋确定头部位置")
            base,torso = basis
            head = body[i,3:5].mean(0)
            target = base+(np.asarray(wraps[name]["earCenterMm"])/1000)@torso
            body[i,:5] += max(0.,1-2*lifts[name][i])*(target-head)
    for name,rows in spec.get("guides",{}).items():
        values = interpolate(rows,indices)
        guides[name] = np.c_[project(values),np.zeros(len(indices))]
    # Outer surface of the non-throwing upper arm.
    # Observed support may slide between the sleeve and the elbow.
    if "armContact" in spec:
        sh,el,sign = (5,7,1) if spec["hand"]=="R" else (6,8,-1)
        ratio,angle = np.split(interpolate(spec["armContact"],indices),2,axis=1)
        if np.any((ratio<0)|(ratio>1)):
            raise ValueError("臂上接触点必须位于肘和肩之间")
        theta = np.radians(angle)
        offset = np.column_stack([.027*sign*np.cos(theta),.062*np.sin(theta),.062*np.cos(theta)])
        guides["arm"] = ratio*body[:,sh]+(1-ratio)*body[:,el]+offset
    def rounded(v):
        return np.round(v,5).tolist()
    frames = []
    for i,t in enumerate(times):
        path, route = [], []
        for k in spec.rope.routes[i]:
            if k in wraps:
                wrap = wraps[k]
                if k in lifts:
                    arc = nape_arc(body[i],wrap["entry"],lifts[k][i])
                elif wrap["type"] == "thigh":
                    arc = thigh_arc(body[i],wrap["side"],wrap["entry"],wrap["along"])
                else:
                    arc = elbow_arc(body[i],wrap["side"],wrap["entry"])
                path.extend(ArmAnchor(p) for p in arc.round(6))
                route.extend([k]*len(arc))
            else:
                path.append(rounded(guides[k][i]) if k in guides else k)
                route.append(k)
        expanded_routes.append(route)
        frames.append(dict(t=t,body=rounded(body[i]),L=rounded(hands["L"][i]),
                           R=rounded(hands["R"][i]),balls=[rounded(positions[0][i])],
                           strings=[path],axes=spec.axes[i],confidence=[spec["ball"][i][2]]))
    if freehand:
        weights = np.asarray(spec["weight"])
        for f,w,q in zip(frames,np.c_[project(weights[:,:2]),wz],weights[:,2]):
            f["weight"] = rounded(w)
            f["weightConfidence"] = q
    bounds, = resolve_depth(frames, spec)
    for i,(f,route) in enumerate(zip(frames,expanded_routes,strict=True)):
        if route[-1] == "FREE":
            path = f["strings"][0]
            offset = spec.rope.offsets.get(i,{}).get("FREE")
            if offset is None:
                pin = next(k for k in reversed(path) if isinstance(k,(str,tuple)) and
                           not (isinstance(k,str) and k.startswith("~")))
                z = anchor(f,pin)[2]
            else:
                # The released tip can still be on the near side of a thigh
                # when its last support changes from the axle to the hand.
                z = f["balls"][0][2]+offset/1000
            path[-1] = (*path[-1][:2], z)
        release_guides(f,route)
        round_loops(f,route,spec.get("curves",[]))
        projected_depth(f)
    for event in spec.get("armTransfers",[]):
        arm_transfer(frames,spec["hand"],**event)
    fit_depth(frames,spec,bounds)
    constrain(frames,spec["division"],spec,refine_hands=True)
    check_depth_order(frames,spec)
    enforce(frames,spec)
    return frames,steps

