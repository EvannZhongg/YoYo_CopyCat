"""Conservative clearance checks for the current division’s rendered cord in metres."""
import numpy as np

from copycat.motion import CORD_RADIUS, GEOMETRY, ball_profile
from copycat.physics.armcord import TORSO, body_gaps
from copycat.physics.fingers import sampled_penetrations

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


def inspect_surface(a,b,result,profile):
    if len(result["surface"])<2:
        # During a close catch, the entire path can be hidden inside the cup.
        return None,None
    u = result["u"]
    def blend(key):
        return (1-u)*np.array(a[key][0])+u*np.array(b[key][0])
    return clearance(result["surface"],blend("balls"),blend("axes"),profile)


def audit_ball(frames,division,steps=8):
    """Check every recorded pose and the interior samples of each interval."""
    from copycat.playback import sample
    profile = ball_profile(division)
    minimum = np.full(2,np.inf)
    torso_min = neck_min = np.inf
    torso_hits = []
    failed,missing = [],[]
    deepest = {}
    differences = []
    count = 0
    span = max(1,512//steps)
    for first in range(0,len(frames),span):
        # Start before the active mount so a batch boundary cannot reset
        # the signed turn accumulated around the bearing.
        start = first
        while start and frames[start]["strings"][0].count("Y0")==2:
            start -= 1
        block = frames[start:first+span+1]
        queries = [(i,i+1,a["t"]+(b["t"]-a["t"])*h/steps)
                   for i in range(first-start,len(block)-1)
                   for a,b in [block[i:i+2]] for h in range(steps)]
        if first+span>=len(frames):
            queries.append((len(block)-1,len(block)-1,block[-1]["t"]))
        for (i,j,t),result in zip(queries,sample(block,queries,division=division,surface=True),strict=True):
            gaps = inspect_surface(block[i],block[j],result,profile)
            # The bearing and rim can change a span beside the hand. Check the
            # exact path drawn by the viewer too, including source timestamps.
            u = result["u"]
            for hit in sampled_penetrations(block[i],block[j],u,result["surface"]):
                key = start+i,hit["digit"]
                if key not in deepest or hit["clearanceMm"] < deepest[key]["clearanceMm"]:
                    deepest[key] = dict(between=[start+i,start+j],fraction=u,t=t,**hit)
            points = np.asarray(result["surface"]).reshape(-1,3)
            if len(points)>=2:
                body = (1-u)*np.asarray(block[i]["body"])+u*np.asarray(block[j]["body"])
                body_gap = body_gaps(body,points)[0]
                neck_min = min(neck_min,body_gap[-2].min())
                gap = body_gap[TORSO].min()
                torso_min = min(torso_min,gap)
                if gap<0:
                    torso_hits.append(round(t,6))
            drawn = np.linalg.norm(np.diff(points,axis=0),axis=1).sum()
            differences.append((float(drawn-result["length"])*1000,t))
            if gaps[0] is None:
                missing.append(round(t,6))
            else:
                minimum = np.minimum(minimum,gaps)
                if min(gaps) < -1e-9:
                    failed.append(round(t,6))
            count += 1
    worst,when = max(differences,key=lambda row:abs(row[0]))
    return dict(samples=count,failedSeconds=failed,diameterMm=CORD_RADIUS*2000,
                minSurfaceTorsoClearanceMm=round(float(torso_min)*1000,3) if np.isfinite(torso_min) else None,
                torsoFailedSeconds=torso_hits,
                minSurfaceNeckClearanceMm=round(float(neck_min)*1000,3) if np.isfinite(neck_min) else None,
                penetrations=list(deepest.values()),missingSurfaceSeconds=missing,
                maxAbsDrawnLengthDeltaMm=round(abs(worst),3),worstDeltaAt=round(when,6),
                medianAbsDrawnLengthDeltaMm=round(float(np.median(np.abs([d for d,_ in differences]))),3),
                minShellClearanceMm=round(minimum[0]*1000,3) if np.isfinite(minimum[0]) else None,
                minBearingClearanceMm=round(minimum[1]*1000,3) if np.isfinite(minimum[1]) else None)

