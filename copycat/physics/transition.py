"""Free strand motion on either side of an annotated finger pickup or release."""
import numpy as np

from copycat.motion import contact_id, inserted_contacts, reference
from copycat.physics.cord import anchor, arc
from copycat.physics.dynamics import closest, guide_rim
from copycat.physics.fingers import visits
from copycat.physics.surface import section, support_radius


def _route(frame,index,marks=None):
    path = frame["strings"][index]
    pins = [j for j,k in enumerate(path) if reference(k)]
    supports = {} if marks is None else dict(zip(
        (j for j,_,_ in visits(path) if j), marks, strict=True))
    nodes = [supports.get(j,path[j]) for j in pins]
    return pins,nodes,list(map(contact_id,nodes))


def _gap(points,center,radius):
    _,_,near = closest(center[None],points[:-1],points[1:])
    return max(0.,np.linalg.norm(near[0]-center)-radius)


def _swept(frames,index,routes,free,held,pos,mark,radius):
    """Advect the unbound span without ever sampling the new wrap.

    Follow the two persistent ends and extrapolate only the interior
    motion relative to their chord. A real fast crossing needs no pull.
    """
    def span(i):
        pins = routes[i][0]
        path = frames[i]["strings"][index]
        return np.array([anchor(frames[i],k) for k in path[pins[pos-1]:pins[pos]+1]])

    p = span(free)
    s = arc(p)
    u = (s/max(s[-1],1e-10))[:,None]
    pins = routes[held][0]
    f = frames[held]
    ends = [anchor(f,f["strings"][index][pins[k]]) for k in (pos-1,pos+1)]
    move = (1-u)*(ends[0]-p[0])+u*(ends[1]-p[-1])
    prev = 2*free-held
    if 0<=prev<len(frames) and routes[prev][2]==routes[free][2]:
        q = span(prev)
        dist = arc(q)
        old = np.column_stack([np.interp(u[:,0]*dist[-1],dist,x) for x in q.T])
        drift = (p-old)-(1-u)*(p[0]-q[0])-u*(p[-1]-q[-1])
        dt = abs(f["t"]-frames[free]["t"])
        move += drift*np.exp(-5*dt)*dt/abs(frames[free]["t"]-frames[prev]["t"])
    joint = mark["joint"]
    a,b = (section(frames[i][joint[0]],joint,mark["along"])[0] for i in (free,held))
    return any(_gap(p+t*move,a+t*(b-a),radius)==0 for t in np.linspace(0.,1.,17))


def transition_metrics(free,held,index,event):
    """Measure the free side of a resolved event, excluding all other visits."""
    pins,_,before = _route(free,index)
    targets,nodes,after = _route(held,index)
    changes = inserted_contacts(before,after)
    if len(changes)!=1 or not 0<changes[0]<len(pins):
        return
    pos, = changes
    mark = nodes[pos]
    joint = event["joint"]
    if reference(mark)!=joint:
        return
    center,_ = section(free[joint[0]],joint,event["along"])
    radius = support_radius((int(joint[1:])-1)//4,event["layer"])
    def points(frame,a,b):
        return np.array([anchor(frame,k) for k in frame["strings"][index][a:b+1]])
    old = points(free,pins[pos-1],pins[pos])
    new = points(held,targets[pos-1],targets[pos+1])
    sign = 1 if event["action"]=="pickup" else -1
    event["freeGapMm"] = round(float(_gap(old,center,radius))*1000,3)
    event["spanDeltaMm"] = round(float(arc(new)[-1]-arc(old)[-1])*sign*1000,3)
    if free.get("unresolved") is not None and held.get("unresolved") is not None:
        delta = held["unresolved"][index]-free["unresolved"][index]
        event["unresolvedDeltaMm"] = round(delta*sign*1000,3)


def _bends(points,center,groove,frame,index,path):
    """Round the travelling bight. Its crest is free, never a new pin."""
    start,end = points[[0,-1]]
    u = np.linspace(0.,1.,len(points))[:,None]
    # A quadratic transition between the two straight legs avoids an
    # unsupported cusp even when the bearing and the hand almost coincide.
    d = abs(2*u-1)
    weight = 1-np.where(d<.4,.2+d*d/.8,d)
    chord = start+u*(end-start)
    loop = chord+weight*(center-(start+end)/2)/weight.max()
    free = np.ones(len(path),bool)
    free[[0,-1]] = False
    axis = frame["axes"][index]
    for gain in (.25,.5,.75,.9):
        trial = points+gain*(loop-points)
        guide_rim(trial,path,free,axis,np.inf,index,groove=groove,adaptive=True)
        for j,k in ((1,0),(-2,-1)):
            if path[k]==f"Y{index}":
                trial[j,2] = groove.throat_depth(trial[j:j+1],frame["balls"][index],axis)[0]
        yield trial


def _choices(f,index,spec,i,budget,span,mark,radius,groove):
    from copycat.checks.linecheck import compare_lines, line_targets, project_points
    row = spec.fit_observations[i]
    path = f["strings"][index]
    xyz = np.array([anchor(f,k) for k in path])
    center,_ = section(f[mark["joint"][0]],mark["joint"],mark["along"])
    base = xyz[span]
    rest = budget-arc(xyz)[-1]
    length = arc(base)[-1]
    scale = spec["pixelsPerMeter"]
    def score(points):
        xy = project_points(points,f["balls"][index],spec["ball"][i][:2],scale)
        visible = row["status"]=="visible"
        try:
            errors,extra = compare_lines(xy,row["lines"],row.get("masks") if visible else None,
                                         line_targets(path,xy,row))
        except ValueError:
            # A proposed curve may lie entirely inside the occlusion masks.
            return np.inf
        if visible and max(*errors,extra or 0.)>row["limit"]:
            return np.inf
        hints = row.get("lineHints")
        if hints:
            errors = [e*h.get("weight",1.) for e,h in zip(errors,hints)]
        return max(*errors,extra or 0.)/scale
    yield None,np.array([_gap(base,center,radius),rest]),0.
    if not row["lines"] or len(base)<4 or rest<=0:
        return
    error = score(xyz)
    if not np.isfinite(error):
        return
    for p in _bends(base,center,groove,f,index,path[span]):
        slack = rest+length-arc(p)[-1]
        if slack<.00001 or slack>=rest:
            continue
        trial = xyz.copy()
        trial[span] = p
        delta = max(0.,score(trial)-error)
        if delta>.012:
            continue
        # Charge both displacement and loss of image evidence. A change
        # in the reserve alone cannot justify a new unsupported loop.
        cost = 24*delta**2+.12*np.mean(np.sum((p-base)**2,axis=1))
        yield p,np.array([_gap(p,center,radius),slack]),cost


def fit_transitions(frames,index,budgets,spec,records,groove):
    """Shortest path over the original and rounded free-span candidates.

    Reverse time for release. Use the deployed budget of each exposure so
    ordinary winding does not count as transport of unobserved material.
    """
    routes = [_route(f,index,spec.rope.supports[i]) for i,f in enumerate(frames)]
    def reserve(i):
        p = [anchor(frames[i],k) for k in frames[i]["strings"][index]]
        return budgets[i]-arc(p)[-1]

    for a in range(len(frames)-1):
        free,held = sorted((a,a+1),key=lambda i:len(routes[i][0]))
        pins,_,before = routes[free]
        _,nodes,after = routes[held]
        changes = inserted_contacts(before,after)
        if len(changes)!=1:
            continue
        pos = changes[0]
        mark = nodes[pos]
        if not isinstance(mark,dict) or not 0<pos<len(pins):
            continue
        joint = mark["joint"]
        radius = support_radius((int(joint[1:])-1)//4,mark["layer"])
        # Only extend a span if the event consumes unexplained length.
        held_rest = reserve(held)
        if free not in records or reserve(free)-held_rest<2*radius:
            continue
        if _swept(frames,index,routes,free,held,pos,mark,radius):
            continue
        step = free-held
        states = [(0.,np.array([0.,held_rest]),[])]
        # Keep the fifth exposure fixed to price the seam, including
        # when a locked or traced exposure ends the window earlier.
        for offset in range(5):
            i = free+offset*step
            if not 0<=i<len(frames) or routes[i][2]!=before:
                break
            left,right = routes[i][0][pos-1:pos+1]
            fixed = offset==4 or i not in records or not records[i][1][left+1:right].all()
            span = slice(left,right+1)
            dt = abs(frames[i]["t"]-frames[i-step]["t"])
            options = []
            for p,value,cost in _choices(frames[i],index,spec,i,budgets[i],span,mark,radius,groove):
                # Integrate squared rates on the actual exposure clock.
                def total(s):
                    return s[0]+np.sum((s[1]-value)**2)/dt
                prev = min(states,key=total)
                edits = prev[2] if p is None else prev[2]+[(i,span,p)]
                options.append((total(prev)+cost/dt,value,edits))
                if fixed or (i==free and p is None and value[0]<radius):
                    break
            states = options
            if len(states)==1:
                break
        for i,span,p in min(states,key=lambda s:s[0])[2]:
            frames[i]["strings"][index][span.start+1:span.stop-1] = p[1:-1].round(7).tolist()
