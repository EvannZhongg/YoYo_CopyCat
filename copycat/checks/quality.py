"""Diagnostics at the original exposure times. Coordinates are in metres."""
import numpy as np

from copycat.physics.cord import anchor, arc
from copycat.motion import RIG, contact_id, reference
from copycat.rig.skeleton import normalize, palm_axis


def rope_metrics(frames, index=0, samples=129):
    """Compare equally timed clips on the exposed material common to each triplet."""
    paths = [f["strings"][index] for f in frames]
    contacts = [tuple(contact_id(key) for k in path if (key:=reference(k))) for path in paths]
    positions_3d = [np.array([anchor(f,k) for k in path]) for f,path in zip(frames,paths)]
    distances = [arc(p) for p in positions_3d]
    turns = []
    for path,p,s in zip(paths,positions_3d,distances):
        lengths = np.diff(s)
        directions = np.diff(p,axis=0)/np.maximum(lengths[:,None],1e-10)
        cosine = (directions[1:]*directions[:-1]).sum(1)
        visible = (lengths[1:]>1e-9)&(lengths[:-1]>1e-9)
        free = np.array([reference(k) is None for k in path[1:-1]],bool)
        turns.extend(np.degrees(np.arccos(np.clip(cosine[visible&free],-1,1))))
    all_steps,stable = [],[]
    for i in range(len(frames)-2):
        extent = min(s[-1] for s in distances[i:i+3])
        common = np.linspace(0,extent,samples)
        a,b,c = (np.stack([np.interp(common,distances[j],v)
                           for v in positions_3d[j].T],axis=1) for j in range(i,i+3))
        delta = float(np.linalg.norm(a-2*b+c,axis=1).mean()*1000)
        all_steps.append(delta)
        if contacts[i]==contacts[i+1]==contacts[i+2]:
            stable.append(delta)
    lengths = np.array([s[-1] for s in distances])
    unresolved = np.array([(f.get("unresolved") or [0.,0.])[index] for f in frames])
    adaptive = frames[0].get("unresolved") is not None
    return dict(lengthMode="adaptive" if adaptive else "fixed" if frames[0].get("wound") else "unspecified",
                pathRangeMm=(np.array([lengths.min(), lengths.max()])*1000).round(3).tolist(),
                unresolvedMm=dict(median=round(float(np.median(unresolved))*1000,3),
                                  max=round(float(unresolved.max())*1000,3),
                                  worstFrame=int(unresolved.argmax())) if adaptive else None,
                secondDifferenceMm=float(np.mean(all_steps)) if all_steps else None,
                stableSecondDifferenceMm=float(np.mean(stable)) if stable else None,
                stableTriplets=len(stable),
                turnsOver90=int(np.count_nonzero(np.array(turns)>90)),
                turnsOver140=int(np.count_nonzero(np.array(turns)>140)))


def rig_metrics(frames):
    body = np.array([f["body"] for f in frames])
    def statistics(values):
        return {label:round(float(v),3) for label,v in
                zip(("min","median","p95","max"),np.percentile(values,[0,50,95,100]))}

    def lengths(delta):
        return np.linalg.norm(delta,axis=-1)*1000

    result = dict(shinMm=statistics(lengths(body[:,13:15]-body[:,15:17])))
    for i,side in enumerate(("L","R")):
        h = np.array([f[side] for f in frames])
        elbow = body[:,7+i]
        wrist = body[:,9+i]
        forearm = normalize(wrist-elbow)
        axis = palm_axis(h)
        valid = (np.linalg.norm(axis,axis=1)>.99) & (np.linalg.norm(forearm,axis=1)>.99)
        bend = np.degrees(np.arccos(np.clip((forearm*axis).sum(1),-1.,1.)))
        bones = np.diff(h[:,1:].reshape(-1,5,4,3),axis=2)
        tips = h[:,4::4]-h[:,:1]
        result[side] = dict(
            wristBendDeg=statistics(bend[valid]) if valid.any() else None,
            wristReviewFrames=np.flatnonzero(valid & (bend>90)).tolist(),
            elbowStepMm=statistics(lengths(np.diff(elbow,axis=0))),
            wristStepMm=statistics(lengths(np.diff(wrist,axis=0))),
            knuckleSpacingMm=statistics(lengths(np.diff(h[:,5::4],axis=1))),
            fingerLengthErrorMm=statistics(abs(lengths(bones)-np.array(RIG["fingers"])*1000)),
            tipStepMm=statistics(lengths(np.diff(tips,axis=0))),
            tipSecondDifferenceMm=statistics(lengths(np.diff(tips,n=2,axis=0))) if len(tips)>2 else None)
    return result


def metrics(clip, frames=None):
    if frames is None:
        frames = clip.model_dump()["frames"]
    return dict(name=clip.name,frames=len(frames),fps=clip.fps,rig=rig_metrics(frames),
                ropes=[rope_metrics(frames,i) for i in range(len(frames[0]["strings"]))])
