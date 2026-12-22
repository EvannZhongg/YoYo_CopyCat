"""Conservative clearance checks for the current division’s rendered cord in metres."""
import numpy as np

from copycat.motion import CORD_RADIUS, GEOMETRY, ball_profile
from copycat.physics.armcord import LOWER_BODY, LOWER_PARTS, TORSO, body_gaps, lower_body_gaps
from copycat.physics.torso import chest_frame
from copycat.physics.cord import arc
from copycat.physics.fingers import (clearance_mm as mm, hand_shell_penetrations, penetrations,
                                     sampled_penetrations)

AXLE = GEOMETRY["axleRadiusMm"]/1000
STEP = .0002


def clearance(points,center,axis,profile):
    """Lower bounds on clearance for the full tube, including segment interiors."""
    # Use the same inner wall as web/scene.js, filling the cup to its trim ring.
    R, W, gap = (profile[key]/2000 for key in ("diameter","width","gap"))
    wall = np.array([[.003,gap],[R*GEOMETRY["throatRatio"],gap],
                     [R*profile["wallMidRatio"],W*GEOMETRY["wallMidWidthRatio"]],
                     [R*.91,W*.55],[R*.99,W*.7],[R,W*.89],[R,W+.0011],[.003,W+.0011]])
    p = np.asarray(points)-center
    axis = np.asarray(axis)/np.linalg.norm(axis)
    v = np.diff(p,axis=0)
    a = p[:-1]
    length2 = np.sum(v*v,axis=1)
    closest = np.clip(-np.sum(a*v,axis=1)/np.maximum(length2,1e-20),0,1)
    distance2 = np.sum((a+closest[:,None]*v)**2,axis=1)
    # Sample just the local portion of each edge. The signed distance
    # can fall by at most half a sample step between samples.
    bound = np.hypot(R,W+.0011)+CORD_RADIUS+.002
    keep = distance2<=bound**2
    if not keep.any():
        return .002,.002
    a,v = a[keep],v[keep]
    spread = np.sqrt((bound**2-distance2[keep])/np.maximum(length2[keep],1e-20))
    lo = np.maximum(0,closest[keep]-spread)
    hi = np.minimum(1,closest[keep]+spread)
    count = np.maximum(1,np.ceil((hi-lo)*np.sqrt(length2[keep])/STEP).astype(int))
    j = np.repeat(np.arange(len(count)),count+1)
    u = (np.arange(len(j))-np.repeat(np.cumsum(count+1)-(count+1),count+1))/count[j]
    q = a[j]+v[j]*(lo[j]+u*(hi[j]-lo[j]))[:,None]
    z = abs(q@axis)
    radius = np.sqrt(np.maximum(0,np.sum(q*q,axis=1)-z*z))
    xy = np.column_stack((radius,z))
    edge = np.roll(wall,-1,axis=0)-wall
    delta = xy[:,None]-wall
    t = np.clip(np.einsum('ijk,jk->ij',delta,edge)/np.sum(edge*edge,axis=1),0,1)
    gap = np.linalg.norm(delta-t[:,:,None]*edge,axis=2).min(1)
    inner = np.interp(radius,wall[:6,0],wall[:6,1])
    inside = (radius>=.003)&(radius<=R)&(z>=inner)&(z<=W+.0011)
    shell = min(.002,np.where(inside,-gap,gap).min()-CORD_RADIUS-STEP/2)
    # Project analytically onto the bearing's radial plane for the
    # portion inside its axial range, including the terminal tangent.
    az,vz = a@axis,v@axis
    radial = a-az[:,None]*axis
    slope = v-vz[:,None]*axis
    inv = np.divide(1.,vz,out=np.zeros_like(vz),where=abs(vz)>1e-12)
    left,right = (-W-CORD_RADIUS-az)*inv,(W+CORD_RADIUS-az)*inv
    lower = np.where(inv==0,0,np.maximum(0,np.minimum(left,right)))
    upper = np.where(inv==0,1,np.minimum(1,np.maximum(left,right)))
    valid = (lower<=upper)&((inv!=0)|(abs(az)<=W+CORD_RADIUS))
    t = np.clip(-np.sum(radial*slope,axis=1)/np.maximum(np.sum(slope*slope,axis=1),1e-20),lower,upper)
    bearing = np.linalg.norm((radial+slope*t[:,None])[valid],axis=1).min(initial=.01)-AXLE-CORD_RADIUS
    return float(shell),float(bearing)


def inspect_surface(a,b,result,profile,ball=0):
    if len(result["surface"])<2:
        # During a close catch, the entire path can be hidden inside the cup.
        return None,None
    u = result["u"]
    def blend(key):
        return (1-u)*np.array(a[key][ball])+u*np.array(b[key][ball])
    return clearance(result["surface"],blend("balls"),blend("axes"),profile)


def surface_samples(frames,division,steps,cord):
    """Keep the signed turn across a batch boundary, even on the other axle."""
    from copycat.playback import sample
    span = max(1,512//steps)
    for first in range(0,len(frames),span):
        start = first
        while start and any(isinstance(k,str) and k.startswith("Y")
                            for k in frames[start]["strings"][cord][1:-1]):
            start -= 1
        block = frames[start:first+span+1]
        queries = [(i,i+1,a["t"]+(b["t"]-a["t"])*h/steps)
                   for i in range(first-start,len(block)-1)
                   for a,b in [block[i:i+2]] for h in range(steps)]
        if first+span>=len(frames):
            queries.append((len(block)-1,len(block)-1,block[-1]["t"]))
        results = sample(block,queries,division=division,surface=True,cord=cord)
        for (i,j,t),result in zip(queries,results,strict=True):
            yield start+i,start+j,t,result


def sweep_review(before,after,path,cord):
    """Flag discontinuous side changes even when both rendered poses are clear.

    Match both polylines at the union of their fractional arc knots. The
    midpoint is a chord through time, not another call to the same detour
    solver that can instantaneously switch sides. Sliding and curved motion
    can cut corners, so report deep crossings for review, not as sampled hits.
    """
    prior,p = before
    other,q = after
    s,t = arc(p),arc(q)
    if min(s[-1],t[-1]) <= 1e-12:
        return []
    s /= s[-1]
    t /= t[-1]
    knots = np.union1d(s,t)
    mid = np.column_stack([.5*(np.interp(knots,s,x)+np.interp(knots,t,y))
                           for x,y in zip(p.T,q.T)])
    pose = {key:.5*(prior[key]+other[key]) for key in prior}
    # A support can stay on the same face while either leg jumps across
    # the terminal phalanx. Check the full polyline, including both legs.
    hits = hand_shell_penetrations(pose,mid,path,cord)
    hits.extend(penetrations(pose,mid,path,cord))
    body = pose["body"]
    gaps = lower_body_gaps(body,mid,chest_frame(body))[0]
    for part,row in zip(LOWER_PARTS,gaps,strict=True):
        j = int(row.argmin())
        if row[j]<0:
            hits.append(dict(part=part,cord=cord,segment=j,clearanceMm=mm(row[j])))
    return [hit for hit in hits if hit["clearanceMm"] < -2000*CORD_RADIUS]


def audit_ball(frames,division,steps=8,*,cross_mounts=()):
    """Check every cord against every ball at recorded and interpolated times."""
    profile = ball_profile(division)
    cords,balls = range(len(frames[0]["strings"])),range(len(frames[0]["balls"]))
    minimum = np.full((len(cords),len(balls),2),np.inf)
    torso_min = lower_min = neck_min = np.inf
    torso_hits,lower_hits,missing = set(),set(),set()
    failed = {(cord,ball):[] for cord in cords for ball in balls}
    mounted = [r["cords"] for r in cross_mounts for _ in range(r["startFrame"],r["endFrame"]+1)]
    holds = {}
    deepest,shell_hits,sweeps = {},{},{}
    differences = []
    for cord in cords:
        previous = None
        for i,j,t,result in surface_samples(frames,division,steps,cord):
            a,b = frames[i],frames[j]
            # The bearing and rim can change a span beside the hand. Check the
            # exact path drawn by the viewer too, including source timestamps.
            u = result["u"]
            for hit in sampled_penetrations(a,b,u,result["surface"],cord):
                key = cord,i,hit["digit"]
                if key not in deepest or hit["clearanceMm"] < deepest[key]["clearanceMm"]:
                    deepest[key] = dict(between=[i,j],fraction=u,t=t,**hit)
            points = np.asarray(result["surface"]).reshape(-1,3)
            drawn = np.linalg.norm(np.diff(points,axis=0),axis=1).sum()
            differences.append((float(drawn-result["length"])*1000,t,cord))
            if len(points)<2:
                previous = None
                missing.add(round(t,6))
                continue
            body = (1-u)*np.asarray(a["body"])+u*np.asarray(b["body"])
            hands = {s:(1-u)*np.asarray(a[s])+u*np.asarray(b[s]) for s in "LR"}
            pose = dict(hands,body=body)
            if previous is not None:
                start,at,prior = previous
                path = frames[start]["strings"][cord]
                for hit in sweep_review(prior,(pose,points),path,cord):
                    key = cord,start,hit.get("digit") or hit.get("part") or hit["side"]
                    if key not in sweeps or hit["clearanceMm"] < sweeps[key]["clearanceMm"]:
                        sweeps[key] = dict(between=[start,start+1],seconds=[round(at,6),round(t,6)],**hit)
            previous = i,t,(pose,points)
            for hit in hand_shell_penetrations(hands,points,a["strings"][cord],cord):
                key = cord,i,hit["side"]
                if key not in shell_hits or hit["clearanceMm"] < shell_hits[key]["clearanceMm"]:
                    shell_hits[key] = dict(between=[i,j],fraction=u,t=round(t,6),**hit)
            body_gap = body_gaps(body,points)[0]
            neck_min = min(neck_min,body_gap[-2].min())
            gap = body_gap[TORSO].min()
            torso_min = min(torso_min,gap)
            if gap<0:
                torso_hits.add(round(t,6))
            lower = body_gap[LOWER_BODY].min()
            lower_min = min(lower_min,lower)
            if lower<0:
                lower_hits.add(round(t,6))
            for ball in balls:
                gaps = inspect_surface(a,b,result,profile,ball)
                minimum[cord,ball] = np.minimum(minimum[cord,ball],gaps)
                if min(gaps) < -1e-9:
                    failed[cord,ball].append(round(t,6))
                # At pickup/release only the marked exposure is constrained.
                # A sustained visit should stay close even between exposures.
                if mounted and cord!=ball and cord in mounted[i] and (u==0 or cord in mounted[j]):
                    holds.setdefault((cord,ball),[]).append((gaps[1],t))

    pairs = [dict(cord=c,ball=b,failedSeconds=hits,
                  minShellClearanceMm=mm(minimum[c,b,0]),minBearingClearanceMm=mm(minimum[c,b,1]))
             for (c,b),hits in failed.items()]
    for pair in pairs:
        visits = holds.get((pair["cord"],pair["ball"]))
        if visits:
            gap, at = max(visits, key=lambda row:row[0])
            pair.update(crossMountSamples=len(visits), maxMountClearanceMm=mm(gap), worstMountAt=round(at,6))
    worst,when,cord = max(differences,key=lambda row:abs(row[0]))
    return dict(samples=len(differences),diameterMm=CORD_RADIUS*2000,pairs=pairs,
                failedSeconds=sorted({t for hits in failed.values() for t in hits}),
                minSurfaceLowerBodyClearanceMm=mm(lower_min),lowerBodyFailedSeconds=sorted(lower_hits),
                minSurfaceTorsoClearanceMm=mm(torso_min),torsoFailedSeconds=sorted(torso_hits),
                minSurfaceNeckClearanceMm=mm(neck_min),penetrations=list(deepest.values()),
                handShellPenetrations=list(shell_hits.values()),
                handSweepReview=[h for h in sweeps.values() if "side" in h],
                fingerSweepReview=[h for h in sweeps.values() if "digit" in h],
                lowerBodySweepReview=[h for h in sweeps.values() if "part" in h],
                missingSurfaceSeconds=sorted(missing),maxAbsDrawnLengthDeltaMm=round(abs(worst),3),
                worstDeltaAt=round(when,6),worstDeltaCord=cord,
                medianAbsDrawnLengthDeltaMm=round(float(np.median(np.abs([d for d,_,_ in differences]))),3),
                minShellClearanceMm=mm(minimum[:,:,0].min()),minBearingClearanceMm=mm(minimum[:,:,1].min()))

