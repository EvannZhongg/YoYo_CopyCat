"""Single-view reconstruction. All lengths in metres, Y up, Z towards camera."""
import os
from collision import arm, separate
from cord import constrain
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np
import onnxruntime as ort
from motion import CATALOG, RIG, Motion, weights

BATCH = 8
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
    x,y = np.maximum(0, hands.min(0)-span*2.7).astype(int)
    r,b = np.minimum([w,h], hands.max(0)+span*2.7).astype(int)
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
    hue,s,v = cv2.split(hsv)
    blue,green,_ = cv2.split(roi)
    neon = (hue>=20)&(hue<=96)&(cv2.subtract(green,blue)>13)&(v>58)
    thin = cv2.morphologyEx(grey,cv2.MORPH_TOPHAT,kernel)>28
    cord = (neon | thin) & (diff>10)
    support = cv2.dilate(cord.astype("uint8") + 3*neon.astype("uint8"),kernel)
    bright = ((s<57)&(grey>136)).astype("float32")
    color = ((s>135)&(v>135)&((hue>14)&(hue<170))).astype("float32")
    moving = np.clip(gain.astype("float32")/85,0,1)
    evidence = (bright+.55*color)*(.16+.79*moving+.3*(diff>45))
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
    # Sample the candidate rays in one vectorised pass per frame.
    ids = np.argsort(scoremap[ys,xs])[-22:]
    centers = np.column_stack((xs[ids],ys[ids]))
    distances = norm(hands[None]-centers[:,None],axis=2)/dia
    mins = distances.min(axis=1)
    valid = (mins<=14)&(mins>=.35)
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
        if moving[sl].mean()<.024:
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


def tracks(records, points, spans, count, throw="R"):
    # Dynamic programming keeps a weak detection if its neighbours agree.
    # Suppress the first track when solving for a second moving object.
    all_tracks = []
    for index in range(count):
        beams = []
        for t, (options,p,s) in enumerate(zip(records,points,spans)):
            right = index==0 if count>1 else throw=="R"
            hand = p[121 if right else 100]
            opts = [(q,a) for q,a in options if q>.28 and
                    (not all_tracks or norm(a-all_tracks[0][0][t])>.145*s)]
            opts.append((0.,hand+[0,s*.78]))
            row = []
            for score,xy in opts:
                merit = score if score else .36
                if count>1:
                    merit -= .12*min(norm(xy-hand)/s,2)
                best, parent = (0.,0)
                if t:
                    best,parent = max((cost-(min(.26,norm(xy-pos)/s*.24)
                                       if score and q else (.17 if q or score else .04)),j)
                                      for j,(cost,_,q,pos) in enumerate(beams[-1]))
                row.append((best+merit,parent,score,xy))
            beams.append(row)
        a = max(range(len(beams[-1])), key=lambda i:beams[-1][i][0])
        track,confidence = [],[]
        for row in reversed(beams):
            _,a,q,pos = row[a]
            track.append(pos)
            confidence.append(min(q,1))
        track,confidence = np.array(track[::-1]),np.array(confidence[::-1])
        discard_detours(track,confidence,spans)
        valid = np.flatnonzero(confidence)
        if valid.size:
            unknown = np.flatnonzero(confidence==0)
            positions = valid.searchsorted(unknown)
            near = np.minimum(abs(unknown-valid[positions-1]),
                              abs(unknown-valid[positions.clip(max=len(valid)-1)]))
            for dim in range(2):
                estimate = np.interp(unknown,valid,track[valid,dim])
                track[unknown,dim] += (estimate-track[unknown,dim])*np.clip(1-(near-5)/8,0,1)
        all_tracks.append((track,confidence))
    return all_tracks


def unit(v):
    return v / np.maximum(1e-6,norm(v,axis=-1,keepdims=True))


def hand_pose(raw, side, confidence):
    """Retarget wrist-relative poses for an entire sequence in one batch."""
    def lift_xy(v,z):
        return np.concatenate([v,np.full((*v.shape[:-1],1),z)],axis=-1)

    local = raw-raw[:,:1]
    forward = lift_xy(local[:,9],.049)
    forward[confidence<.22] = [side*.6,-.2,.65]
    forward = unit(forward)
    across = lift_xy(local[:,5]-local[:,17],0)
    across[norm(across,axis=1)<.015] = [0,1,side*.1]
    across = unit(across-forward*(across*forward).sum(1,keepdims=True))

    fingers = local[:,1:].reshape(-1,5,4,2)
    offsets = across[:,None]*((2-np.arange(5))*.021)[None,:,None]
    roots = unit(forward[:,None]+offsets/.065+.45*unit(lift_xy(fingers[:,:,0],.04)))
    roots *= np.array([.043]+[RIG["palm"]]*4)[None,:,None]
    lengths = np.array(RIG["fingers"])[None,:,:,None]
    delta = np.diff(fingers,axis=2)
    curl = np.maximum(0,1-norm(delta,axis=-1,keepdims=True)/lengths)
    curl *= np.arange(1,4)[None,None,:,None]*.48
    prior = unit((forward[:,None]+offsets*6)[:,:,None]-curl*[0,1,0])
    blend = np.clip(confidence*1.1,0,.75)[:,None,None,None]
    bones = lengths*unit(prior*(1-blend)+unit(lift_xy(delta,.006))*blend)
    result = np.cumsum(np.concatenate([roots[:,:,None],bones],axis=2),axis=2)
    return np.concatenate([np.zeros((len(raw),1,3)),result.reshape(-1,20,3)],axis=1)


def lift(points, scores, tracks_, spans, times, division, throw, rays):
    frames = []
    active = [False]*len(tracks_)
    mounted = [False]*len(tracks_)
    count = CATALOG["divisions"][division]["count"]
    origin_xy = points[:,[5,6]].mean(1)
    projected_pose = (points-origin_xy[:,None])*[1,-1]*RIG["shoulders"]/np.asarray(spans)[:,None,None]
    local_hands = {}
    for key,side,base in (("L",-1,91),("R",1,112)):
        confidence = np.asarray(scores)[:,base:base+21].mean(1)
        local_hands[key] = hand_pose(projected_pose[:,base:base+21],side,confidence)
    for t,(xy,origin,span) in enumerate(zip(projected_pose,origin_xy,spans)):
        body = np.column_stack((xy[:17],np.zeros(17)))
        body[:5,2] = .063
        hands = {}
        for key,sh,el,wr in (("L",5,7,9),("R",6,8,10)):
            arm(body,xy,sh,el,wr)
            hands[key] = local_hands[key][t]+body[wr]
        balls,strings,quality = [],[],[]
        weight = None
        for i,(track,q) in enumerate(tracks_[:count]):
            a = ("R" if not i else "L") if count>1 else throw
            b = "L" if a=="R" else "R"
            start,other = hands[a][10],hands[b][7]
            projected = (track[t]-origin)*[1,-1]*RIG["shoulders"]/span
            ball = np.r_[projected, start[2]+.035]
            if norm(ball-start)>1.06 and division not in ("4A","5A"):
                ball = start+unit(ball-start)*1.06
            distance = norm(ball-other)
            via = norm(start-other)+distance
            left,right,bridge = rays[t].get(tuple(track[t]),(0.,0.,0.))
            direct,indirect = (right,left) if a=="R" else (left,right)
            if division in ("1A","3A","5A"):
                near = distance<(.46 if active[i] else .28)
                active[i] = via<1.1 and (near or indirect>.65) and indirect+.38>direct*.5
                # A visible V with both strands leading into the axle suggests a mount.
                mounted[i] = (min(indirect,direct)>(.31 if mounted[i] else .65)
                              and bridge<min(indirect,direct)+.35
                              and norm(start-ball)+distance*2<1.12)
            path = [a+"10"]
            if division=="5A":
                weight = start+[0,-.038,.012]
                counter,certainty = tracks_[1]
                if certainty[t]>.56:
                    projected = (counter[t]-origin)*[1,-1]*RIG["shoulders"]/span
                    weight = np.r_[projected,start[2]]
                path = ["CW",a+"9"] if norm(weight-start)<.35 else ["CW"]
            if mounted[i]:
                path.extend([f"Y{i}",b+"7"])
                if division=="5A":
                    ball[2] = (start[2]+other[2])*.5+.008
            elif active[i]:
                path.append(b+"7")
                if division=="5A":
                    ball[2] = other[2]+.016
            if division=="4A":
                # A free end can be held with the opposite hand or released.
                if via<1.14 and ball[1] < min(start[1],other[1]) and min(direct,indirect)>.2:
                    path.append("Y0")
                path.append(b+"7" if bridge>.22 or "Y0" in path else (start+[.04,-.63,0]).round(5).tolist())
            else:
                path.append(f"Y{i}")
            balls.append(ball)
            strings.append(path)
            quality.append(round(float(q[t]),3))
        def rounded(v):
            return np.round(v,5).tolist()
        frames.append(dict(t=times[t],body=rounded(body),L=rounded(hands["L"]),R=rounded(hands["R"]),
                           balls=rounded(balls),strings=strings,confidence=quality,
                           weight=rounded(weight) if weight is not None else None))
    if division=="1A":
        # Smooth a common working plane across contact changes. Hand depth
        # is a prior, not an instantaneous measurement of the axle depth.
        from calibration import filtered
        plane = filtered(np.array([.5*(f["L"][7][2]+f["R"][10][2]) for f in frames]),4)
        for f,z in zip(frames,plane):
            f["balls"][0][2] = float(.35*f["balls"][0][2]+.65*z)
    separate(frames,division)
    constrain(frames,division)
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
        if j>=len(frames):
            break
        if min(abs(j-c) for c in cuts+[len(frames)]) >= sep:
            cuts.append(int(j))
    cuts.sort()
    steps = []
    for i,j in enumerate(cuts):
        stop = (cuts+[len(frames)])[i+1]
        delta = balls[stop-1,0]-balls[j,0]
        title = ("向上提球" if delta[1]>0 else "向下落球") if abs(delta[1])>abs(delta[0]) else ("向右移球" if delta[0]>0 else "向左移球")
        if norm(delta)<.055:
            title = "近手控球" if norm(balls[j,0]-frames[j]["R"][10])<.21 else "稳定球位"
        routes = [f["strings"][0] for f in frames[j:stop]]
        note = f"正面看，球心横移约 {abs(delta[0])*100:.0f} 厘米，升降约 {abs(delta[1])*100:.0f} 厘米。"
        if sum(route.count("Y0")>1 for route in routes)>len(routes)*.32:
            title = "疑似搭绳"
            note = "放慢播放，观察非出球手食指和球槽的相对位置。"
        if np.mean([min(f["confidence"]) for f in frames[j:stop]])<.35:
            note = "这段球位识别较弱，请对照原片核实。"
        steps.append(dict(t=frames[j]["t"],title=title,note=note))
    return steps


def analyze(file, division="1A", name="招式练习", report=lambda n:None, throw="R",
            calibration=None, automatic=True):
    from calibration import lookup, reconstructed
    spec_marks = lookup(file, division, throw, calibration) if automatic or calibration else None
    cap = cv2.VideoCapture(str(file),cv2.CAP_FFMPEG)
    fps, total = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    if not cap.isOpened() or not 1<=fps<=240 or total<2 or total/fps>120:
        cap.release()
        raise ValueError("请选择 2 帧以上、120 秒以内的有效视频")
    stride = max(1,round(fps/30))
    spec = CATALOG["divisions"][division]
    diameter = CATALOG["profiles"][spec["profile"]]["diameter"]/1000
    points,scores,times,records,spans = [],[],[],[],[]
    unique,source_frame = [],[]
    prev = crop = None
    def decode():
        images = []
        for j in range(BATCH*stride):
            if not cap.grab():
                break
            if j%stride:
                continue
            ok,im = cap.retrieve()
            if not ok:
                break
            h,w = im.shape[:2]
            if max(h,w)>1280:
                scale = 1280/max(h,w)
                im = cv2.resize(im,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            images.append(im)
        return images

    # Decode at most one batch ahead. Only the worker touches the capture
    # until it joins, and the next pose crop still depends on the last one.
    try:
        with ThreadPoolExecutor(max_workers=1) as decoder:
            pending = decoder.submit(decode)
            for first in range(0,int(total),stride*BATCH):
                images = pending.result()
                if not images:
                    break
                if first+stride*BATCH < int(total):
                    pending = decoder.submit(decode)
                times.extend(round((first+j*stride)/fps,6) for j in range(len(images)))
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
                    span = max(20.,norm(p[5]-p[6]),norm(p[5]-p[11])*.69)
                    if spans:
                        span = spans[-1]*.87+.13*span
                    if spec_marks is None:
                        grey = cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
                        # Screen recordings often duplicate frames. Interpolate missing
                        # detections in distinct exposures, then restore the timestamps.
                        change = cv2.absdiff(grey,prev) if prev is not None else None
                        if (change is None or cv2.mean(change)[0]>.2 or
                                cv2.minMaxLoc(cv2.blur(change,(9,9)))[1]>48):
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
                report(min(89,int(90*(first+len(images)*stride)/total)))
    finally:
        cap.release()
    if len(points)<2 or np.mean(np.array(scores)[:,5:11])<.32:
        raise ValueError("没有识别到清晰的上半身，请使用人物居中、双手可见的视频")
    pts = np.array(points)
    pts[1:-1] = .2*pts[:-2]+.6*pts[1:-1]+.2*pts[2:]
    if spec_marks is not None:
        report(92)
        frames,steps = reconstructed(pts,scores,times,spec_marks,hand_pose)
        return Motion(version="yoyo/1",source="agent",division=division,name=spec_marks["name"],
                      frames=frames,duration=round(len(points)*stride/fps,6),fps=fps/stride,
                      steps=steps)
    options,rays = zip(*records)
    sparse = tracks(options,pts[unique],np.array(spans)[unique],
                    2 if division=="5A" else spec["count"],throw)
    paths = [(x[source_frame],q[source_frame]) for x,q in sparse]
    rays = [rays[i] for i in source_frame]
    report(92)
    frames = lift(pts,scores,paths,spans,times,division,throw,rays)
    return Motion(version="yoyo/1",source="estimate",division=division,name=name[:120],
                  frames=frames,duration=round(len(points)*stride/fps,6),fps=fps/stride,
                  steps=chapters(frames,fps/stride))



