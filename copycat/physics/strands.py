"""Joint contact projection for disjoint material paths on one exposure."""
import numpy as np

from copycat.motion import CORD_RADIUS
from copycat.physics.collision import ball_radius
from copycat.physics.cord import FoldPoint, anchor, arc
from copycat.physics.factors import FactorGraph
from copycat.physics.fingers import segment_pairs

DIAMETER = 2*CORD_RADIUS
TOLERANCE = 1e-6


def contacts(paths):
    """Closest points on non-neighbouring segments, including parallel overlap.

    Exclude the local tube by material distance, independent of tessellation.
    A repeated axle or a measured junction can have coincident endpoints.
    Do not suppress a second crossing elsewhere on those paths.
    """
    paths = [np.asarray(p,float) for p in paths]
    for k,p in enumerate(paths):
        for l in range(k,len(paths)):
            q = paths[l]
            a,b = p[:-1],p[1:]
            c,d = q[:-1],q[1:]
            possible = ((np.minimum(a,b)[:,None]-np.maximum(c,d)<DIAMETER) &
                        (np.minimum(c,d)-np.maximum(a,b)[:,None]<DIAMETER)).all(2)
            if k==l:
                s = arc(p)
                possible &= s[:-1][None,:]-s[1:,None] > DIAMETER
            i,j = np.nonzero(possible)
            if not len(i):
                continue
            # Use the same finite-segment projection as the finger solver.
            left,right = segment_pairs(a,b,c,d)
            delta = left[i,j]-right[i,j]
            for x,y,gap,v in zip(i,j,np.linalg.norm(delta,axis=1),delta):
                if gap >= DIAMETER-TOLERANCE:
                    continue
                u,w = b[x]-a[x],d[y]-c[y]
                if u@u<1e-16 or w@w<1e-16:
                    continue
                t = (left[x,y]-a[x])@u/(u@u)
                r = (right[x,y]-c[y])@w/(w@w)
                if gap>1e-10:
                    normal = v/gap
                else:
                    normal = np.cross(u,w)
                    if normal@normal<1e-20:
                        normal = np.cross(u,np.eye(3)[np.argmin(abs(u))])
                    normal /= np.linalg.norm(normal)
                    if normal[np.argmax(abs(normal))]<0:
                        normal = -normal
                yield k,l,int(x),int(y),t,r,normal,DIAMETER-gap


def solve_strands(frame,budgets,adaptive,*,division=None,plans=(),frame_index=0,folds_only=False):
    """Solve contact reactions and one length multiplier per cord together.

    Tracking, bending and contact terms use the entire mesh. Never connect
    the tail of one cord to the root of the next with a fictitious edge.
    Keep hard pins and the already registered finger/arm surface intact.
    """
    paths = frame["strings"]
    points = [np.array([anchor(frame,x) for x in path],float) for path in paths]
    hits = list(contacts(points)) if not folds_only else []
    if not hits and not folds_only:
        return
    guard = ball_radius(division)+DIAMETER if division else 0.
    sections,labels,free = [],[],[]
    for k,(path,p,budget) in enumerate(zip(paths,points,budgets,strict=True)):
        start = len(labels)
        sections.append((slice(start,start+len(p)),budget,adaptive))
        protected = set()
        if plans:
            rope = plans[k]
            if frame_index in rope.traced or frame_index in rope.transfers:
                protected.update(range(len(p)))
            pins = [j for j,v in enumerate(path) if isinstance(v,(dict,str)) or j==len(path)-1]
            for span in rope.straight.get(frame_index,()):
                protected.update(range(pins[span],pins[span+1]+1))
        if not folds_only and all(side in frame for side in "LR"):
            from copycat.physics.surface import digits, clearance
            protected.update(np.flatnonzero(clearance(p,*digits(frame)).min(1)<.003))
        for j,node in enumerate(path):
            fold = isinstance(node,FoldPoint)
            labels.append(-1-node.group if fold else start+j)
            mobile = (isinstance(node,list) and j not in (0,len(path)-1) and j not in protected
                      and not folds_only and all(np.linalg.norm(p[j]-b)>guard for b in frame.get("balls",())))
            free.append((fold and (folds_only or j not in protected)) or mobile)
    initial = np.vstack(points)
    trial = initial.copy()
    best,score = initial,sum(h[-1]**2 for h in hits)
    for _ in range(18):
        graph = FactorGraph(trial,free,labels=labels)
        if not graph.nodes.shape[1]:
            return
        # After clearing the last contact, project the small second-order
        # length residual without pulling the strands back through each other.
        target = initial-trial if hits else np.zeros_like(trial)
        graph.add("tracking",graph.nodes,target)
        for section,_,_ in sections:
            graph.add("bend",np.diff(graph.nodes[section],n=2,axis=0),
                      np.diff(target[section],n=2,axis=0),3.)
        if hits:
            left,right,t,u,n,gap = zip(*[(sections[k][0].start+x,sections[l][0].start+y,t,u,n,g)
                                         for k,l,x,y,t,u,n,g in hits])
            graph.contacts("strand",np.asarray(left),np.asarray(t),np.asarray(n),
                           np.asarray(gap)+2e-6,weight=1e6,opposite=(np.asarray(right),np.asarray(u)))
        try:
            step = graph.solve(sections)
        except np.linalg.LinAlgError as exc:
            # Two taut paths can impose dependent constraints on a single
            # junction. Retain a valid hard-length solution if one exists.
            if folds_only:
                raise ValueError("穿套点无法同时满足各绳可用长度，请复核穿套位置和卷绕量") from exc
            break
        peak = np.linalg.norm(step,axis=1).max()
        if peak < 1e-9:
            break
        trial += step/max(1.,peak/(.01 if folds_only else .002))
        current = [trial[s] for s,_,_ in sections]
        feasible = True
        for p,limit in zip(current,budgets,strict=True):
            if limit is None:
                continue
            error = arc(p)[-1]-limit
            if (error if adaptive else abs(error))>1e-7:
                feasible = False
        hits = [] if folds_only else list(contacts(current))
        loss = sum(h[-1]**2 for h in hits)
        if feasible and (folds_only or loss<score):
            if not folds_only and not _clear(frame,current,points):
                break
            best,score = trial.copy(),loss
            if not hits:
                break
    for path,(section,_,_) in zip(paths,sections,strict=True):
        for j,(before,after) in enumerate(zip(initial[section],best[section],strict=True)):
            if not np.array_equal(before,after):
                node = path[j]
                value = after.round(9)
                path[j] = FoldPoint(value,node.group) if isinstance(node,FoldPoint) else value.tolist()


def _clear(frame,paths,original):
    from copycat.physics.armcord import body_gaps
    from copycat.physics.surface import digits, finger_distances, RADII
    if "body" not in frame:
        return True
    bones = digits(frame)
    for route,p,q in zip(frame["strings"],paths,original,strict=True):
        if np.array_equal(p,q):
            continue
        tie = {"L10":2,"R10":7}.get(route[0]) if isinstance(route[0],str) else None
        if finger_distances(p,bones,RADII,tie)[0].min() < -1e-7:
            return False
        if body_gaps(np.asarray(frame["body"]),p)[0].min() < -1e-7:
            return False
    return True
