"""Single-view reconstruction. All lengths in metres, Y up, Z towards camera."""
import os
from dataclasses import dataclass
from itertools import islice
from copycat.analysis.sampling import SamplingPlan, new_exposure, open_video
from copycat.physics.collision import ball_radius, separate
from copycat.rig.hand import hand_pose
from copycat.rig.skeleton import estimate_pose, filtered
from copycat.physics.cord import constrain
from copycat.physics.length import path_length, validate_options
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np
import onnxruntime as ort
from copycat.motion import CATALOG, DIVISIONS, RIG, Motion, ball_profile, one_contact_change, weights
from copycat.physics.axle import fixed_axes

BATCH = 8
MIN_WEIGHT_SCORE = .56
MIN_POSE_SCORE = .32
norm = np.linalg.norm
cv2.setNumThreads(2)


@lru_cache(maxsize=2)
def engine(cpu=False):
    opt = ort.SessionOptions()
    opt.enable_mem_pattern = False
    opt.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opt.intra_op_num_threads = 4
    opt.log_severity_level = 3
    opt.add_free_dimension_override_by_name("batch", BATCH)
    available = ort.get_available_providers()
    providers = [] if cpu or os.getenv("YOYO_CPU") else [
        p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in available]
    return ort.InferenceSession(str(weights()), opt, providers=providers + ["CPUExecutionProvider"])


def poses(images, crop, cpu=False):
    meta = CATALOG["pose"]
    w, h = meta["input"]
    cx, cy, height = crop
    a = h / height
    offset = np.array([w/2 - cx*a, h/2 - cy*a])
    affine = np.array([[a, 0, offset[0]], [0, a, offset[1]]])
    data = np.stack([cv2.warpAffine(im, affine, (w,h)) for im in images])
    data = (data[..., ::-1] - np.float32(meta["mean"])) / np.float32(meta["std"])
    batch = np.empty((BATCH,3,h,w), np.float32)
    batch[:len(images)] = data.transpose(0,3,1,2)
    batch[len(images):] = batch[0]
    try:
        x,y = engine(cpu).run(None, {"input":batch})
    except Exception:
        if cpu:
            raise
        return poses(images, crop, True)
    xy = np.stack((x.argmax(2), y.argmax(2)),2) / meta["split"]
    return ((xy - offset) / a)[:len(images)], np.minimum(x.max(2),y.max(2))[:len(images)]


def candidates(img, prev, p, span, diameter):
    # Find moving compact objects near hands. Thin, coloured string pixels
    # along a hand-to-object ray supply independent support for the detection.
    hands = p[[100,121]]
    h,w = img.shape[:2]
    reach = span*2.7
    x,y = np.maximum(0, hands.min(0)-reach).astype(int)
    r,b = np.minimum([w,h], hands.max(0)+reach).astype(int)
    if x+8 >= r or y+8 >= b:
        return [], {}
    k = min(1., 130/span)
    roi = cv2.resize(img[y:b,x:r],None,fx=k,fy=k)
    hands = (hands-[x,y])*k
    dia = max(5,span*k*diameter/RIG["shoulders"])
    hsv = cv2.cvtColor(roi,cv2.COLOR_BGR2HSV)
    grey = cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY)
    previous = cv2.resize(prev[y:b,x:r],(grey.shape[1],grey.shape[0]))
    # Local change beyond the range of plausible small camera translations.
    kernel = np.ones((5,5),np.uint8)
    gain = cv2.subtract(grey,cv2.dilate(previous,np.ones((9,9),np.uint8)))
    diff = cv2.absdiff(grey,previous)
    still = not diff.any()
    hue,s,v = cv2.split(hsv)
    blue,green,red = cv2.split(roi)
    neon = (hue>=20)&(hue<=96)&(cv2.subtract(green,blue)>13)&(v>58)
    thin = cv2.morphologyEx(grey,cv2.MORPH_TOPHAT,kernel)>28
    cord = (neon | thin) & (diff>10)
    support = cv2.dilate(cord.astype("uint8") + 3*neon.astype("uint8"),kernel)
    neutral = s<57
    bright = (neutral&(grey>136)).astype("float32")
    # Include mid-saturation metallic cups between neutral highlights
    # and vivid colours. Retain the hue filter for skin tones.
    # Red straddles the HSV seam. Keep saturated cool reds, while excluding
    # warm skin and weak red casts from the moving hands and face.
    redness = cv2.subtract(red,green)
    crimson = (((hue>=170)|(hue<=5)) & (redness>60) & (cv2.subtract(green,blue)<12)
               & ((redness>100)|(cv2.subtract(blue,green)>5)))
    # Reject large red logos and small lettering before scoring their motion.
    _,labels,stats,_ = cv2.connectedComponentsWithStats(crimson.astype("uint8"))
    widths,heights,areas = stats[:,2:].T
    compact = ((areas >= .09*dia**2) & (areas <= 1.6*dia**2)
               & (np.minimum(widths,heights) >= .3*dia)
               & (np.maximum(widths,heights) <= 2.5*dia))
    crimson &= compact[labels]
    # A cup is isolated in a larger neighbourhood. A face or a sign often
    # contains several small red regions on a reddish or white background.
    wide = int(2.5*dia)|1
    context = cv2.boxFilter(((redness>45)|(grey>190)).astype("float32"),-1,(wide,wide))
    crimson &= context<.32
    color = ((~neutral&(v>135)&(hue>14)&(hue<170))|crimson).astype("float32")
    moving = np.clip(gain.astype("float32")/85,0,1)
    evidence = (bright+.55*color)*(.16+.79*moving+.3*(diff>45))
    # A dark red cup can move rapidly with very little luminance gain.
    # Give compact patches their own contrast cue, including on frame zero.
    core = cv2.erode(crimson.astype("float32"),np.ones((3,3),np.uint8))
    evidence += core
    window = max(5,int(dia*1.15)|1)
    scoremap = cv2.boxFilter(evidence,-1,(window,window))
    peak = cv2.dilate(scoremap,np.ones((window,window),np.uint8))
    ys,xs = np.where((scoremap>=peak)&(scoremap>.025))
    found, rays = [], {}
    def evidence_on_ray(start, end):
        pts = (start+(end-start)*np.linspace(.12,.88,24)[...,None]).astype(int)
        vals = support[pts[...,1].clip(0,support.shape[0]-1),pts[...,0].clip(0,support.shape[1]-1)]
        return vals.mean()
    bridge = evidence_on_ray(*hands)
    # A hand-to-hand strand remains observable while the ball is out of shot.
    rays[None] = (0.,0.,bridge)
    # Sample the candidate rays in one vectorised pass per frame.
    ids = np.argsort(scoremap[ys,xs])[-22:]
    centers = np.column_stack((xs[ids],ys[ids]))
    distances = norm(hands[None]-centers[:,None],axis=2)/dia
    mins = distances.min(axis=1)
    # The search radius depends on arm span, not on the yo-yo diameter.
    valid = (mins*dia<=reach*k)&(mins>=.35)
    starts = centers[valid,None,None,:]
    pts = (starts + (hands[None,:,None,:]-starts)*np.linspace(.12,.88,20)[None,None,:,None]).astype(int)
    samples = support[pts[...,1].clip(0,support.shape[0]-1),pts[...,0].clip(0,support.shape[1]-1)]
    for center,dist,vals in zip(centers[valid],distances[valid],samples):
        u,vv = center
        line = vals.mean(1).max()
        sl = np.s_[max(0,vv-window//2):vv+window//2+1,max(0,u-window//2):u+window//2+1]
        signal = scoremap[vv,u]
        quality = .53*min(1,signal/.27)+.23*min(1,moving[sl].mean()/.29)+.35*min(1,line/2.2)
        quality *= .47+.53*min(1, (bright[sl].mean()+color[sl].mean())/.22)
        quality -= .11*max(0,dist.min()-6)/6
        saturation = min(1.,core[sl].mean()/.2)
        quality += .42*saturation
        if moving[sl].mean()<.024 and not (still and saturation>=.5):
            quality *= .55
        xy = center/k+[x,y]
        found.append((float(quality),xy))
        rays[tuple(xy)] = np.r_[vals.mean(1),bridge]
    # Prefer distinct detections, even when the two rims form separate blobs.
    unique = []
    for score, pos in sorted(found,key=lambda e:-e[0]):
        if all(norm(other-pos) > .16*span for _,other in unique):
            unique.append((score,pos))
        if len(unique)>=8:
            break
    return unique, rays


def discard_detours(track, confidence, spans):
    """Reject short excursions to logos on an otherwise coherent trajectory.

    Require both boundary velocities to contradict the interpolation. This
    preserves real swing reversals with a sustained incoming/outgoing arc.
    """
    valid = np.flatnonzero(confidence)
    for width in range(1,5):
        for k in range(1,len(valid)-width-2):
            prev,a = valid[k-1:k+1]
            b,nxt = valid[k+width+1:k+width+3]
            if b-a>6 or not confidence[[prev,a,b,nxt]].all():
                continue
            middle = valid[k+1:k+width+1]
            v = (track[b]-track[a])/(b-a)
            residual = track[middle]-track[a]-(middle-a)[:,None]*v
            scale = spans[a]
            excursion = min(norm(residual[0]),norm(residual[-1]))/scale
            if excursion<.31:
                continue
            before = (track[a]-track[prev])/(a-prev)
            after = (track[nxt]-track[b])/(nxt-b)
            tolerance = .40 if excursion>.7 else .20
            if max(norm(before-v),norm(after-v))<tolerance*scale:
                confidence[middle] = 0


def opening_hand(track, confidence, points, spans, rays, *, free_end=False):
    """Estimate the initial grip in the decoded pose, without flipping pixels.

    Vote over distinct early exposures. Later mounts can bring the ball
    closer to the support hand. Never vote with an imputed ball position.
    """
    vote = 0.
    held = []
    for rank,t in enumerate(np.flatnonzero(confidence >= .4)[:12]):
        distances = norm(points[t,[100,121]]-track[t],axis=1)/spans[t]
        if free_end and rank<2:
            # After release either hand can be nearest the flying ball.
            # Prefer an unambiguous initial grasp on two distinct exposures.
            palm = RIG["palm"]/RIG["shoulders"]
            if min(distances)<palm and abs(distances[0]-distances[1])>palm:
                held.append("LR"[distances.argmin()])
                if len(held)==2 and held[0]==held[1]:
                    return held[0]
        near = np.exp(-distances*2)
        left,right,_ = rays[t].get(tuple(track[t]),(0.,0.,0.))
        line = np.clip(left-right,-1,1)
        vote += confidence[t]*(near[0]-near[1]+.25*line)/(1+rank)
    if abs(vote)<1e-6:
        # Without a usable object track, prefer the raised hand at the start.
        vote = np.median(points[:5,121,1]-points[:5,100,1])
    return "L" if vote>0 else "R"


def tracks(records, points, spans, division, rays):
    """Decode both hands together, keeping a separate missing state per ball."""
    all_tracks = []
    spec = DIVISIONS[division]
    dual = spec["count"] == 2
    grip = None
    # Prefer a missed observation to an abrupt swap between moving balls.
    cap,speed = (.7,.4) if dual else (.26,.24)
    for _ in range(1 + int(spec["counterweight"])):
        beams = []
        for t,(options,p,s) in enumerate(zip(records,points,spans)):
            # The freehand weight is sought after the ball. In a dual
            # routine neither hand gets first pick of the observations.
            separation = .145*s
            opts = [(q,a) for q,a in options if q>.28 and
                    (not all_tracks or norm(a-all_tracks[0][0][t])>separation)]
            opts.append((0.,np.zeros(2)))
            score,xy = map(np.asarray,zip(*opts))
            if dual:
                distinct = norm(xy[:,None]-xy,axis=2)>separation
                distinct[-1,:] = distinct[:,-1] = True
                states = np.column_stack(np.where(distinct))
            else:
                states = np.arange(len(opts))[:,None]
            q,pos = score[states],xy[states]
            merit = np.where(q>0,q,.36)
            if dual:
                distance = norm(pos-p[[121,100]],axis=2)/s
                # A visible ray to the tied hand supports a long span.
                # Its score is in L,R order, the two balls in R,L order.
                cues = [rays[t].get(tuple(a),(0.,0.,0.)) for a in xy[:-1]]
                bias = np.array([r-l for l,r,_ in cues]+[0.])
                support = np.clip(bias[states],-1,1)*[1,-1]
                reach = np.minimum(distance,2)*(1-support)
                merit -= .08*np.where(q>0,reach,.78)
            best = merit.sum(1)
            parent = None
            if t:
                prev_q,prev_pos,_ = beams[-1]
                move = norm(prev_pos[:,None]-pos,axis=3)/s
                transition = np.where(prev_q[:,None]*q>0,np.minimum(cap,speed*move),
                                      np.where(prev_q[:,None]+q>0,.17,.04))
                trial = costs[:,None]-transition.sum(2)
                best += trial.max(0)
                parent = trial.argmax(0)
            costs = best
            beams.append((q,pos,parent))

        a = costs.argmax()
        paths = []
        for q,pos,parent in reversed(beams):
            paths.append((q[a],pos[a]))
            if parent is not None:
                a = parent[a]
        scores,coordinates = map(np.array,zip(*reversed(paths)))
        for index in range(spec["count"]):
            track = coordinates[:,index]
            confidence = np.minimum(scores[:,index],1.)
            discard_detours(track,confidence,spans)
            if not dual and not all_tracks:
                grip = opening_hand(track,confidence,points,spans,rays,free_end=spec["freeEnd"])
            side = ("L" if index else "R") if dual else grip
            missing = confidence==0
            hand = points[:,121 if side=="R" else 100]
            track[missing] = hand[missing]+spans[missing,None]*[0,.78]
            valid = np.flatnonzero(confidence)
            if valid.size:
                unknown = np.flatnonzero(missing)
                positions = valid.searchsorted(unknown)
                near = np.minimum(abs(unknown-valid[positions-1]),
                                  abs(unknown-valid[positions.clip(max=len(valid)-1)]))
                for dim in range(2):
                    estimate = np.interp(unknown,valid,track[valid,dim])
                    track[unknown,dim] += (estimate-track[unknown,dim])*np.clip(1-(near-5)/8,0,1)
                if dual or spec["freeEnd"]:
                    # A still ball can be invisible to the motion detector
                    # until the throw. Keep an adjacent boundary observation
                    # relative to its hand, leaving missing scores at zero.
                    for j,blank in ((valid[0],slice(None,valid[0])),
                                    (valid[-1],slice(valid[-1]+1,None))):
                        offset = track[j]-hand[j]
                        if norm(offset)<.4*spans[j]:
                            track[blank] = hand[blank]+offset
            all_tracks.append((track,confidence))
    return all_tracks,grip


def counterweight_track(observed, confidence, fallback, times):
    """Bridge short gaps. Ease back to the grip prior over a long occlusion.

    Preserve measured positions and leave the confidence of every estimate
    at zero. Work in the same moving shoulder frame as the ball track.
    """
    valid = np.flatnonzero(np.asarray(confidence) > MIN_WEIGHT_SCORE)
    if not len(valid):
        return fallback
    t = np.asarray(times)
    tv = t[valid]
    right = tv.searchsorted(t)
    gap = np.minimum(abs(t-tv[np.maximum(right-1,0)]),abs(t-tv[np.minimum(right,len(tv)-1)]))
    u = np.clip((gap-.08)/.20,0,1)[:,None]
    prediction = np.column_stack([np.interp(t,tv,axis) for axis in observed[valid].T])
    return prediction + (fallback-prediction)*u*u*(3-2*u)


def offstring_contacts(frames, division, track, rays, exposures, cord_lengths):
    """Distinguish holding the tip from catching the ball on the open strand."""
    tie,tip = frames[0]["strings"][0]
    reach = cord_lengths[0] if cord_lengths else 1.14
    radius = ball_radius(division)
    feasible, held, mounted = [], [], []
    for i,f in enumerate(frames):
        left,right,bridge = rays[i].get(tuple(track[i]), rays[i].get(None,(0.,0.,0.)))
        hands = np.array([f[tie[0]][10],f[tip[0]][7]])
        ball = f["balls"][0]
        # A nearby cup can obscure an entire ray. A held ball or a single
        # crossing of the bridge is insufficient evidence of a loaded V.
        caught = (f["confidence"][0]>=.5 and min(left,right)>.2
                  and ball[1]<hands[:,1].min() and norm(hands[:,:2]-ball[:2],axis=1).min()>radius
                  and path_length(f,[tie,"Y0",tip])<=reach)
        feasible.append(path_length(f,[tie,tip])<=reach)
        held.append(bridge>.22 or caught)
        mounted.append(caught)

    # Repeated decodes of one exposure cannot confirm a pickup.
    source = np.arange(len(frames)) if exposures is None else exposures
    first, inverse = np.unique(source,return_inverse=True)
    def sustained(evidence):
        observed = np.logical_and.reduceat(evidence,first)
        return (observed & (np.r_[False,observed[:-1]] | np.r_[observed[1:],False]))[inverse]

    grips = []
    holding = False
    for possible,seen in zip(feasible,sustained(held)):
        # Losing a thin strand during flight does not demonstrate a release.
        holding = possible and (seen or holding)
        grips.append([tip] if holding else [])
    offset = np.array([.04 if tie[0]=="R" else -.04,-.63,0.])
    offset *= min(1.,.95*reach/norm(offset))
    catch = ["Y0",tip]
    for i,(f,grip,seen) in enumerate(zip(frames,grips,sustained(mounted))):
        # Leave a held-tip sample between a dangling tip and an axle visit.
        if seen and all(one_contact_change(g,catch) for g in grips[max(0,i-1):i+2]):
            f["strings"][0] = [tie,*catch]
        elif not grip:
            f["strings"][0] = [tie,(f[tie[0]][10]+offset).round(5).tolist()]


def lift(points, scores, tracks_, spans, times, division, throw, rays, *,
         length_mode=None, cord_lengths=None, exposures=None):
    frames = []
    spec = DIVISIONS[division]
    count = spec["count"]
    # In a loop the returning ball repeatedly passes a hand in projection.
    # A crossing or a bright second string is not evidence of a finger mount.
    infer_mounts = not spec["freeEnd"] and not spec.get("looping")
    freehand = spec["counterweight"]
    active = [False]*count
    mounted = [False]*count
    origin_xy = points[:,[5,6]].mean(1)
    projected_pose = (points-origin_xy[:,None])*[1,-1]*RIG["shoulders"]/np.asarray(spans)[:,None,None]
    scores = np.asarray(scores)
    local_hands = {}
    for key,side,base in (("L",-1,91),("R",1,112)):
        confidence = scores[:,base:base+21]
        local_hands[key] = hand_pose(projected_pose[:,base:base+21],side,confidence)
    bodies,solved = estimate_pose(projected_pose,scores,local_hands)
    if freehand:
        counter,certainty = tracks_[1]
        hand = solved[throw][:,10]
        xy = (counter-origin_xy)*[1,-1]*RIG["shoulders"]/np.asarray(spans)[:,None]
        weights = counterweight_track(np.c_[xy,hand[:,2]], certainty, hand+[0,-.038,.012],times)
    for t,(origin,span) in enumerate(zip(origin_xy,spans)):
        body = bodies[t]
        hands = {key:solved[key][t] for key in ("L","R")}
        balls,strings,quality = [],[],[]
        weight = None
        for i,(track,q) in enumerate(tracks_[:count]):
            a = ("R" if not i else "L") if count>1 else throw
            b = "L" if a=="R" else "R"
            start,other = hands[a][10],hands[b][7]
            projected = (track[t]-origin)*[1,-1]*RIG["shoulders"]/span
            ball = np.r_[projected, start[2]+.035]
            if infer_mounts:
                # Decode reach after the depth and (5A) counterweight tracks
                # are available. Don't clip a measured ball to a nominal cord.
                distance = norm(ball-other)
                left,right,bridge = rays[t].get(tuple(track[t]),(0.,0.,0.))
                direct,indirect = (right,left) if a=="R" else (left,right)
                near = distance<(.46 if active[i] else .28)
                active[i] = (near or indirect>.65) and indirect+.38>direct*.5
                # A visible V with both strands leading into the axle suggests a mount.
                mounted[i] = (min(indirect,direct)>(.31 if mounted[i] else .65)
                              and bridge<min(indirect,direct)+.35)
            path = [a+"10"]
            if freehand:
                weight = weights[t]
                path = ["CW",a+"9"] if norm(weight-start)<.35 else ["CW"]
            if mounted[i]:
                path.extend([f"Y{i}",b+"7"])
                if freehand:
                    ball[2] = (start[2]+other[2])*.5+.008
            elif active[i]:
                path.append(b+"7")
                if freehand:
                    ball[2] = other[2]+.016
            path.append(b+"7" if spec["freeEnd"] else f"Y{i}")
            balls.append(ball)
            strings.append(path)
            quality.append(round(float(q[t]),3))
        def rounded(v):
            return np.round(v,5).tolist()
        frames.append(dict(t=times[t],body=rounded(body),L=rounded(hands["L"]),R=rounded(hands["R"]),
                           balls=rounded(balls),axes=fixed_axes(division),strings=strings,confidence=quality,
                           weight=rounded(weight) if weight is not None else None,
                           weightConfidence=(round(float(certainty[t]),3) if certainty[t]>MIN_WEIGHT_SCORE else 0.)
                           if freehand else None))
    if count==1 and not freehand and not spec["freeEnd"]:
        # Smooth a common working plane across contact changes. Hand depth
        # is a prior, not an instantaneous measurement of the axle depth.
        support = "L" if throw=="R" else "R"
        plane = filtered(np.array([.5*(f[support][7][2]+f[throw][10][2]) for f in frames]),4)
        for f,z in zip(frames,plane):
            f["balls"][0][2] = float(.35*f["balls"][0][2]+.65*z)
    separate(frames,division)
    if spec["freeEnd"]:
        offstring_contacts(frames,division,tracks_[0][0],rays,exposures,cord_lengths)
    constrain(frames,division,length_mode=length_mode,cord_lengths=cord_lengths)
    return frames


def chapters(frames, fps):
    balls = np.array([f["balls"] for f in frames])
    speed = norm(np.diff(balls,axis=0),axis=2).max(1)
    sep = max(4,round(fps*.55))
    cuts = [0]
    # Prefer sustained motion changes and spread cuts across the entire clip.
    window = min(len(speed),max(1,round(fps*.13)))
    speed = np.convolve(speed,np.ones(window)/window,mode="same")
    target = min(12,max(2,round(len(frames)/fps/1.25)))
    for i in range(1,target):
        j = round(len(frames)*i/target)
        radius = max(1,int(len(frames)/target*.32))
        j = j-radius+int(np.argmax(speed[j-radius:j+radius]))
        if min(abs(j-c) for c in cuts+[len(frames)]) >= sep:
            cuts.append(int(j))
    cuts.sort()
    steps = []
    for j,stop in zip(cuts,cuts[1:]+[len(frames)]):
        delta = balls[stop-1,0]-balls[j,0]
        title = ("向上提球" if delta[1]>0 else "向下落球") if abs(delta[1])>abs(delta[0]) else ("向右移球" if delta[0]>0 else "向左移球")
        if norm(delta)<.055:
            close = min(norm(balls[j,0]-frames[j][side][10]) for side in "LR")<.21
            title = "近手控球" if close else "稳定球位"
        routes = [f["strings"][0] for f in frames[j:stop]]
        note = f"正面看，球心横移约 {abs(delta[0])*100:.0f} 厘米，升降约 {abs(delta[1])*100:.0f} 厘米。"
        if sum("Y0" in route[1:-1] for route in routes)>len(routes)*.32:
            title = "疑似搭绳"
            note = "放慢播放，观察托绳手食指和球槽的相对位置。"
        if np.mean([min(f["confidence"]) for f in frames[j:stop]])<.35:
            note = "这段球位识别较弱，请对照原片核实。"
        steps.append(dict(t=frames[j]["t"],title=title,note=note))
    return steps


def filter_points(points, scores):
    """Repair unreliable samples before they touch neighbours or the shoulder origin."""
    pts = np.array(points, dtype=float, copy=True)
    valid = (np.asarray(scores)>MIN_POSE_SCORE) & np.isfinite(pts).all(2)
    for j in np.flatnonzero(~valid.all(0)):
        good = np.flatnonzero(valid[:,j])
        if len(good):
            for axis in pts[:,j].T:
                axis[:] = np.interp(np.arange(len(pts)),good,axis[good])
        elif j in (5,6):
            raise ValueError("无法确定双肩位置，请使用双肩清晰入画的视频")
        else:
            pts[:,j] = 0.
    pts[1:-1] = .2*pts[:-2]+.6*pts[1:-1]+.2*pts[2:]
    return pts


@dataclass
class PixelTracks:
    plan: SamplingPlan
    points: np.ndarray
    scores: np.ndarray
    times: list
    spans: np.ndarray
    paths: list
    grip: str | None
    rays: list
    exposures: list


def extract_pixels(file, division, report=lambda n:None, *, spec_marks=None, save_frame=None):
    """Share the decoder and pre-lift tracks between analysis and candidate export."""
    diameter = ball_profile(division)["diameter"]/1000
    points,scores,times,records,spans = [],[],[],[],[]
    unique,source_frame = [],[]
    prev = crop = None
    # Decode at most one batch ahead. Only the worker touches the capture
    # until it joins, and the next pose crop still depends on the last one.
    with open_video(file) as (plan, samples):
        if spec_marks is not None:
            spec_marks.check_timeline(plan)

        def decode():
            return list(islice(samples, BATCH))

        with ThreadPoolExecutor(max_workers=1) as decoder:
            pending = decoder.submit(decode)
            for first in range(0, plan.count, BATCH):
                images = pending.result()
                if not images:
                    break
                if first + BATCH < plan.count:
                    pending = decoder.submit(decode)
                times.extend(plan.time(first+j) for j in range(len(images)))
                h,w = images[0].shape[:2]
                if crop is None:
                    crop = (w/2,h/2,h*1.03)
                    raw,conf = poses(images,crop)
                    if conf[:,5:11].mean()>.35:
                        center = raw[:,[5,6,11,12]].mean((0,1))
                        span = np.median(norm(raw[:,5]-raw[:,6],axis=1))
                        crop = (*center,np.clip(span*6,h*.4,h*1.23))
                raw,conf = poses(images,crop)
                for im,p,cf in zip(images,raw,conf):
                    if save_frame is not None:
                        save_frame(len(points), im)
                    span = max(20.,norm(p[5]-p[6]),norm(p[5]-p[11])*.69)
                    if spans:
                        if min(cf[5],cf[6],cf[11])<=MIN_POSE_SCORE:
                            span = spans[-1]
                        span = spans[-1]*.87+.13*span
                    if spec_marks is None:
                        grey = cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
                        # Screen recordings often duplicate frames. Interpolate missing
                        # detections in distinct exposures, then restore the timestamps.
                        if new_exposure(grey, prev):
                            unique.append(len(points))
                            records.append(candidates(im,prev if prev is not None else grey,p,span,diameter))
                        source_frame.append(len(records)-1)
                        prev = grey
                    points.append(p)
                    scores.append(cf)
                    spans.append(span)
                if conf[:,5:11].mean()>.4:
                    center = raw[:,[5,6,11,12]].mean((0,1))
                    crop = (*(.7*np.array(crop[:2])+.3*center),np.clip(spans[-1]*6,h*.4,h*1.3))
                report(min(89,int(90*(first+len(images))/plan.count)))
    scores = np.asarray(scores)
    if len(points)<2 or np.mean(scores[:,5:11])<MIN_POSE_SCORE:
        raise ValueError("没有识别到清晰的上半身，请使用人物居中、双手可见的视频")
    pts = filter_points(points,scores)
    spans = np.asarray(spans)
    paths,grip,rays,exposures = [],None,[],[]
    if spec_marks is None:
        options,cues = zip(*records)
        sparse,grip = tracks(options,pts[unique],spans[unique],division,cues)
        paths = [(x[source_frame],q[source_frame]) for x,q in sparse]
        rays = [cues[i] for i in source_frame]
        exposures = [unique[i] for i in source_frame]
    return PixelTracks(plan,pts,scores,times,spans,paths,grip,rays,exposures)


def annotation_candidates(data, division):
    """Pixel-space estimates for human/agent review, before applying any 3D assumptions."""
    from copycat.analysis.calibration_spec import CALIBRATED, grip_joints

    spec = DIVISIONS[division]
    if division not in CALIBRATED:
        raise ValueError("该组别不支持标定候选")
    joints = grip_joints(division, data.grip)
    indices = [base+int(ref[1:]) for base,ref in zip((112,91),joints)]
    # Repeated exposures keep their own clock but share one set of observations.
    src = data.exposures
    hands = data.points[:,indices][src]
    scores = data.scores[:,indices][src]
    scores = np.where(scores>MIN_POSE_SCORE, np.minimum(scores,1.), 0.)
    draft = dict(source="estimate", division=division, exposureFrames=src,
                 gripJoints=joints,
                 grips=[[i,*p.flatten().round(2).tolist()] for i,p in enumerate(hands)],
                 gripConfidence=scores.astype(float).round(3).tolist())

    def samples(xy, confidence):
        return np.column_stack((xy.round(2),confidence.round(3))).tolist()

    tracks_ = {f"Y{k}":data.paths[k] for k in range(spec["count"])}
    draft["tracks"] = [dict(ball=k, samples=samples(*path)) for k,path in enumerate(tracks_.values())]
    if spec["counterweight"]:
        weight,q = data.paths[1]
        origin = data.points[:,[5,6]].mean(1)
        scale = data.spans[:,None]
        hand = hands[:,0 if data.grip=="R" else 1]
        local = counterweight_track((weight-origin)/scale,q,(hand-origin)/scale,data.times)
        tracks_["weight"] = ((origin+local*scale)[src],np.where(q>MIN_WEIGHT_SCORE,q,0.))
        draft["weight"] = samples(*tracks_["weight"])

    queue = []
    for i,first in enumerate(src):
        if i != first:
            continue
        reasons = []
        for key,(xy,confidence) in tracks_.items():
            if confidence[i]<.6:
                reasons.append(key+"Low")
            if i and norm(xy[i]-xy[i-1])>.5*data.spans[i]:
                reasons.append(key+"Jump")
        for side,score in zip("RL",scores[i]):
            if score<.5:
                reasons.append(side+"GripLow")
        if reasons:
            queue.append(dict(frame=i, reasons=reasons))
    draft["reviewQueue"] = sorted(queue, key=lambda row:-len(row["reasons"]))
    return draft


def analyze(file, division="1A", name="招式练习", report=lambda n:None, *,
            calibration=None, hypothesis=None, automatic=True, length_mode=None, cord_lengths=None):
    from copycat.analysis.calibration import lookup, reconstructed
    validate_options(division, length_mode, cord_lengths)
    spec_marks = lookup(file, division, calibration, hypothesis=hypothesis, length_mode=length_mode,
                        cord_lengths=cord_lengths) if automatic or calibration else None
    data = extract_pixels(file,division,report,spec_marks=spec_marks)
    plan = data.plan
    report(92)
    if spec_marks is not None:
        frames,steps = reconstructed(data.points,data.scores,data.times,spec_marks)
        return Motion(version="yoyo/3",source="agent",division=division,name=spec_marks["name"],
                      frames=frames,duration=plan.time(len(data.times)),fps=plan.fps,
                      steps=steps)
    frames = lift(data.points,data.scores,data.paths,data.spans,data.times,division,data.grip,data.rays,
                  length_mode=length_mode,cord_lengths=cord_lengths,exposures=data.exposures)
    return Motion(version="yoyo/3",source="estimate",division=division,name=name[:120],
                  frames=frames,duration=plan.time(len(data.times)),fps=plan.fps,
                  steps=chapters(frames,plan.fps))



