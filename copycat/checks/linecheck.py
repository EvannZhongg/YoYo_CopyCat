"""Image-space checks for single-cord calibrations. All distances in pixels."""
import numpy as np

from copycat.physics.cord import anchor


def projection(frame, ball_xy, scale):
    path = np.array([anchor(frame,k) for k in frame["strings"][0]])
    return ball_xy + (path[:,:2]-path[-1,:2])*[scale,-scale]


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


def compare_lines(xy, strokes, occluded):
    # Each visible stroke gets its own test. A short missing side should
    # fail even when most of the much longer sides are correct.
    if not strokes:
        raise ValueError("缺少可见线段")
    errors = [float(distances(samples(line),[xy]).max()) for line in strokes]
    points = samples(xy)
    for x,y,radius in occluded:
        if radius<=0:
            raise ValueError("遮挡半径必须为正")
        points = points[np.linalg.norm(points-[x,y],axis=1)>radius]
    if not len(points):
        raise ValueError("全部回投被遮挡，无法核验")
    return errors, float(distances(points,strokes).max())


def validate_observations(spec, count):
    rows = spec["observations"]
    if len(rows)!=count:
        raise ValueError("须逐帧标定，观测数量与时间轴不符")
    for i,row in enumerate(rows):
        state = row["status"]
        if row["frame"]!=i or state not in ("visible","partial","uncertain","not_visible"):
            raise ValueError(f"第 {i} 帧观测缺失或状态无效")
        lines = row["lines"]
        if (state=="not_visible" and lines) or (state in ("visible","partial") and not lines):
            raise ValueError(f"第 {i} 帧可见状态和折线不符")
        for line in lines:
            points = np.asarray(line,float)
            if (points.ndim!=2 or points.shape[1]!=2 or len(points)<2 or
                    not np.isfinite(points).all() or np.any((points<0)|(points>1280))):
                raise ValueError(f"第 {i} 帧中心线坐标无效")
        if state=="visible":
            if not row.get("limit") or not np.isfinite(row["limit"]) or row["limit"] <= 0:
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


def check_frames(frames, spec):
    results = []
    for i,row in enumerate(spec["observations"]):
        strokes = row["lines"]
        item = dict(frame=i,t=frames[i]["t"],status=row["status"],passed=None)
        results.append(item)
        if not strokes:
            continue
        xy = projection(frames[i],np.array(spec["ball"][i][:2]),spec["pixelsPerMeter"])
        if row["status"]=="visible":
            errors,extra = compare_lines(xy,strokes,row["masks"])
            item.update(limit=row["limit"],extra=round(extra,3),
                        passed=max(*errors,extra)<=row["limit"])
        else:
            errors = [distances(samples(line),[xy]).max() for line in strokes]
        item["edges"] = [round(float(e),3) for e in errors]
    return results


def enforce(frames,spec):
    for row in check_frames(frames,spec):
        if row["passed"] is False:
            worst = int(np.argmax(row["edges"]))
            raise ValueError(f'第 {row["frame"]} 帧线位超限，线段 {worst+1} 偏离 '
                             f'{row["edges"][worst]} px，回投多余线段偏离 {row["extra"]} px')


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

