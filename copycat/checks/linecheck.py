"""Image-space checks for calibrated material paths. All distances in pixels."""
import numpy as np

from copycat.motion import reference
from copycat.physics.cord import anchor


def project_points(points, center, ball_xy, scale):
    """Register all points to the observed ball, independently of the cord's ends."""
    return ball_xy + (np.asarray(points)[...,:2]-center[:2])*[scale,-scale]


def projection(frame, ball_xy, scale, cord=0):
    path = np.array([anchor(frame,k) for k in frame["strings"][cord]])
    return project_points(path,frame["balls"][cord],ball_xy,scale)


def path_pins(path):
    """A released tip is a material endpoint but has no contact reference."""
    return {j:key or "FREE" for j,node in enumerate(path)
            if (key := reference(node)) is not None or j==len(path)-1}


def samples(line):
    """Sample every edge at <= 1 px intervals, including short edges."""
    line = np.asarray(line,float)
    if line.ndim!=2 or line.shape[1]!=2 or len(line)<2 or not np.isfinite(line).all():
        raise ValueError("可见线段至少需要两个二维像素坐标")
    return np.concatenate([np.linspace(a,b,max(2,int(np.ceil(np.linalg.norm(b-a)))+1))
                           for a,b in zip(line,line[1:])])


def distances(points, lines):
    """Nearest point on any segment. Never join gaps between observations."""
    a = np.concatenate([line[:-1] for line in lines])
    v = np.concatenate([np.diff(line,axis=0) for line in lines])
    delta = points[:,None]-a
    u = np.clip((delta*v).sum(2)/np.maximum(1e-12,(v*v).sum(1)),0,1)
    return np.sqrt(((delta-u[:,:,None]*v)**2).sum(2).min(1))


def fit_observation(row):
    """A held-out stroke must not attract the solution or leave a false gap."""
    hints = row.get("lineHints")
    if not hints or all(h["use"] == "fit" for h in hints):
        return row
    keep = [j for j,h in enumerate(hints) if h["use"] == "fit"]
    # In a mixed visible row the remaining strokes still have a forward
    # tolerance. Only the original, complete observation permits a reverse test.
    return dict(row, status=row["status"] if keep else "not_visible", masks=None,
                lines=[row["lines"][j] for j in keep], lineHints=[hints[j] for j in keep])


def line_targets(path, xy, row):
    """One target per stroke, including the full contact arcs on either side."""
    hints = row.get("lineHints")
    if not hints:
        return [xy] * len(row["lines"])
    pins = list(path_pins(path))
    return [xy if "span" not in hint else xy[pins[hint["span"]]:pins[hint["span"]+1]+1]
            for hint in hints]


def compare_lines(xy, strokes, occluded, targets=None):
    # Each visible stroke gets its own test. A short missing side should
    # fail even when most of the much longer sides are correct.
    if not strokes:
        raise ValueError("缺少可见线段")
    if targets is None:
        targets = [xy]*len(strokes)
    errors = [float(distances(samples(line),[target]).max())
              for line,target in zip(strokes,targets,strict=True)]
    if occluded is None:
        return errors, None
    points = samples(xy)
    for x,y,radius in occluded:
        if radius<=0:
            raise ValueError("遮挡半径必须为正")
        points = points[np.linalg.norm(points-[x,y],axis=1)>radius]
    if not len(points):
        raise ValueError("全部回投被遮挡，无法核验")
    return errors, float(distances(points,strokes).max())


def validate_observations(spec, count, *, draft=False):
    rows = spec["observations"]
    if len(rows)!=count:
        raise ValueError("须逐帧标定，观测数量与时间轴不符")
    for i,row in enumerate(rows):
        state = row["status"]
        if draft and state == "pending" and row["frame"] == i:
            continue
        if row["frame"]!=i or state not in ("visible","partial","uncertain","not_visible"):
            raise ValueError(f"第 {i} 帧观测缺失或状态无效")
        lines = row["lines"]
        if (state=="not_visible" and lines) or (state in ("visible","partial") and not lines):
            raise ValueError(f"第 {i} 帧可见状态和折线不符")
        for line in (lines.values() if draft else lines):
            points = np.asarray(line,float)
            if (points.ndim!=2 or points.shape[1]!=2 or len(points)<2 or
                    not np.isfinite(points).all() or np.any((points<0)|(points>1280))):
                raise ValueError(f"第 {i} 帧中心线坐标无效")
        if state=="visible":
            if not draft and (not row.get("limit") or not np.isfinite(row["limit"]) or row["limit"] <= 0):
                raise ValueError("可见线段误差上限无效")
            if row.get("masks") is None:
                raise ValueError(f"第 {i} 帧 visible 观测缺少 masks")
            for x,y,r in row["masks"]:
                if not np.isfinite([x,y,r]).all() or r<=0:
                    raise ValueError("遮挡圆无效")
    for a,b in spec.get("paired",[]):
        if not 0<=a<b<count or any(row["status"]!="visible" for row in rows[a:b+1]):
            raise ValueError("配对范围须逐帧可见")
        def shape(row):
            return [len(line) for line in row["lines"]],len(row["masks"])
        if any(shape(row)!=shape(rows[a]) for row in rows[a+1:b+1]):
            raise ValueError("配对线段或遮挡数量不一致")


def check_frames(frames, spec, *, enforcing=False):
    from copycat.analysis.calibration_spec import route_pins

    results = []
    for i,original in enumerate(spec["observations"]):
        item = dict(frame=i,t=frames[i]["t"],status=original["status"],passed=None)
        results.append(item)
        visible = original["status"]=="visible"
        if not original["lines"] or (enforcing and not visible):
            continue
        edges, details, extras = {}, {}, []
        valid = True
        for rope in spec.ropes:
            row = rope.fit_observations[i] if enforcing else rope["observations"][i]
            if not row["lines"]:
                continue
            k = rope.index
            ids = rope.line_indices[i]
            if enforcing and original.get("lineHints"):
                ids = [j for j in ids if original["lineHints"][j]["use"]=="fit"]
            xy = projection(frames[i],np.array(rope["ball"][i][:2]),spec["pixelsPerMeter"],k)
            path = frames[i]["strings"][k]
            hints = row.get("lineHints", [])
            route = rope.routes[i]
            same = [route[j] for j in route_pins(route)] == list(path_pins(path).values())
            if not same and any("span" in h for h in hints):
                valid = False
            targets = line_targets(path,xy,row) if same else None
            errors,extra = compare_lines(xy,row["lines"],row["masks"] if visible else None,targets)
            if extra is not None:
                extras.append(extra)
            for j,(line,error) in enumerate(zip(ids,errors,strict=True)):
                edges[line] = round(error,3)
                if visible and error>row["limit"]:
                    valid = False
                if not hints or enforcing:
                    continue
                hint = hints[j]
                detail = dict(hint,line=line,pathErrorPx=edges[line],
                              passed=error<=row["limit"] if visible else None)
                if hint["use"]=="fit":
                    detail.setdefault("weight",1.)
                if "span" in hint:
                    if same:
                        detail["spanErrorPx"] = edges[line]
                        detail["pathErrorPx"] = round(float(distances(samples(row["lines"][j]),[xy]).max()),3)
                    else:
                        detail.update(spanErrorPx=None,passed=None,reason="routeMismatch")
                details[line] = detail
        if edges:
            item["edges"] = [edges[j] for j in sorted(edges)]
            if visible:
                extra = max(extras,default=None)
                item.update(limit=original["limit"],extra=None if extra is None else round(extra,3),
                            passed=valid and (extra or 0.)<=original["limit"])
        if details:
            item["lineEvidence"] = [details[j] for j in sorted(details)]
    return results


def enforce(frames,spec):
    for row in check_frames(frames,spec,enforcing=True):
        if row["passed"] is False:
            worst = int(np.argmax(row["edges"]))
            original = spec["observations"][row["frame"]]
            if original.get("lineHints"):
                line = [j for j,h in enumerate(original["lineHints"]) if h["use"]=="fit"][worst]
            else:
                line = worst
            reverse = "" if row["extra"] is None else f'，回投多余线段偏离 {row["extra"]} px'
            raise ValueError(f'第 {row["frame"]} 帧线位超限，标线 {line} 偏离 '
                             f'{row["edges"][worst]} px{reverse}')


def weak_span(image, xy, masks):
    """Longest projected run without a bright ridge. A review cue only.

    Search across the strand normal, comparing to both local flanks.
    Avoid counting grip/axle occlusions and bridge across polyline knots.
    """
    import cv2

    line = samples(xy)
    tangent = np.gradient(line,axis=0)
    normal = tangent[:,[1,0]]*[-1,1]
    normal /= np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-8)
    offsets = np.arange(-7,8)
    coords = line[:,None,:]+normal[:,None,:]*offsets[None,:,None]
    values = cv2.remap(image,coords.astype(np.float32),None,cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_REPLICATE).astype(float)
    signal = values[:,5:10]-np.maximum(values[:,:5],values[:,10:])
    weak = signal.max(axis=1)<10
    for x,y,r in masks:
        weak &= np.linalg.norm(line-[x,y],axis=1)>r
    length = np.r_[0,np.cumsum(np.linalg.norm(np.diff(line,axis=0),axis=1))]
    bounds = np.flatnonzero(np.diff(np.r_[False,weak,False]))
    if not len(bounds):
        return 0
    return round(float((length[bounds[1::2]-1]-length[bounds[::2]]).max()),1)

