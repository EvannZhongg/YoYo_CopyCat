"""Same-camera review for a calibrated single-cord clip using the source and replay only."""
import hashlib
import json
import re

import cv2
import imageio_ffmpeg
import numpy as np

from copycat.analysis.calibration import lookup
from copycat.analysis.cups import cup_pair, compare_cups
from copycat.analysis.calibration_spec import FINGERS, PINS
from copycat.physics.cord import anchor
from copycat.checks.linecheck import projection, weak_span, check_frames, compare_lines
from copycat.checks.straight import check_straight
from copycat.motion import DIVISIONS, MotionFile
from copycat.assets import digest
from copycat.physics.axle import audit_axes
from copycat.checks.diagnostics import diagnose, player_checks as geometry_checks
from copycat.analysis.sampling import frame_range, open_video


def panel(image, title, color, lines, corner, zoom):
    tile = cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for line in lines:
        xy = (np.asarray(line)-corner+.5)*zoom-.5
        cv2.polylines(tile,[np.rint(xy*16).astype(np.int32)],False,color,zoom,cv2.LINE_AA,4)
    tile = cv2.copyMakeBorder(tile,44,0,0,0,cv2.BORDER_CONSTANT,value=(39,29,20))
    cv2.putText(tile,title,(15,29),cv2.FONT_HERSHEY_SIMPLEX,.61,color,1,cv2.LINE_AA)
    return tile


def line_annotation(spec):
    """Only blend strokes explicitly paired by the annotator."""
    marks = {r["frame"]:(r["limit"],r["lines"],r["masks"]) for r in spec["observations"]
             if r["status"]=="visible"}

    def annotate(row, path):
        i,j = row["between"]
        u = row["fraction"]
        def blend(a,b):
            return (1-u)*np.asarray(a)+u*np.asarray(b)
        ball = blend(spec["ball"][i][:2],spec["ball"][j][:2])
        xy = ball+(path[:,:2]-path[-1,:2])*[1,-1]*spec["pixelsPerMeter"]
        row.update(pixels=xy.round(3).tolist(), passed=None)
        paired = any(a<=i and j<=b for a,b in spec.get("paired",[]))
        if (i==j and i in marks) or paired:
            limit,lines,masks = marks[i]
            other,lines2,masks2 = marks[j]
            strokes = [blend(a,b) for a,b in zip(lines,lines2,strict=True)]
            errors,extra = compare_lines(xy,strokes,blend(masks,masks2))
            row.update(edges=errors,extra=extra,passed=max(*errors,extra)<=min(limit,other))
            if any("span" in h for k in (i,j) for h in spec["observations"][k].get("lineHints",[])):
                # The player emits a resampled polyline, without material visit
                # indices. The full-path test alone cannot certify assignment.
                row.update(pathPassed=row["passed"], passed=None, reason="spanUnavailable")
    return annotate


def player_checks(frames, spec, times):
    return geometry_checks(frames, times, division=spec["division"], annotate=line_annotation(spec))


def line_coverage(rows):
    checked = sum(r["passed"] is not None for r in rows)
    failed = sum(r["passed"] is False for r in rows)
    counts = {status:sum(r["status"] == status for r in rows)
              for status in ("partial", "uncertain", "not_visible")}
    held_out = [(i,h) for i,row in enumerate(rows) for h in row.get("lineEvidence",[])
                if h["use"]=="review"]
    if held_out:
        counts["reviewOnly"] = dict(lines=len(held_out), frames=len({i for i,_ in held_out}),
            checked=sum(h["passed"] is not None for _,h in held_out),
            failed=sum(h["passed"] is False for _,h in held_out))
    status = ("failed" if failed else "passed" if checked == len(rows)
              else "partial" if checked else "unchecked")
    return dict(totalFrames=len(rows), fullyChecked=checked, failed=failed,
                fullyCheckedRatio=checked/len(rows), verificationStatus=status, **counts)


def audit_supports(frames, plan):
    """Catch stale solves even if two contact routes have the same image projection."""
    mismatches = []
    for i, (frame, route, supports) in enumerate(zip(frames, plan.routes, plan.supports, strict=True)):
        marks = iter(supports)
        expected = [route[0]]
        for key in route[1:]:
            if key in FINGERS:
                expected.append(next(marks))
            elif key=="Y0":
                expected.append(key)
        actual = [node if isinstance(node,str) else {k:node[k] for k in ("joint","along","side")}
                  for node in frame["strings"][0] if isinstance(node,(str,dict))]
        if actual != expected:
            mismatches.append(dict(frame=i, expected=expected, actual=actual))
    return dict(mismatchedFrames=[row["frame"] for row in mismatches], mismatches=mismatches)


def observation_digest(spec, *, assignments=True):
    """Bind the pixel reference and material assignments, independent of fitting choices."""
    rows = []
    for i,row in enumerate(spec["observations"]):
        spans = [h.get("span") for h in row.get("lineHints", [])]
        refs = None
        if assignments and any(span is not None for span in spans):
            refs = [[k for k in spec.rope.routes[i] if k in PINS or k == "CW"],
                    [h.get("between") for h in row["lineHints"]]]
        rows.append([row["frame"],spec["ball"][i][:2],row["status"],row["lines"],
                     row.get("limit"),row.get("masks"),spans if refs else None,refs])
    data = json.dumps([spec["pixelsPerMeter"],rows],separators=(",",":"),allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def compare_reports(first, second, frames=None):
    """Compare reviews of the same exposures. Never rank two different references."""
    def summary(r):
        sub, drawn = r["subframes"], r["ballSurface"]
        geometry = dict(sourcePenetrations=len(r["penetrationReview"]),
                        subframePenetrations=len(sub["penetrations"]),
                        drawnPenetrations=len(drawn["penetrations"]),
                        shellFailures=len(drawn["failedSeconds"]),
                        minArmClearanceMm=min(r["minArmClearanceMm"],sub["minArmClearanceMm"]),
                        minCordTorsoClearanceMm=min(r["minCordTorsoClearanceMm"],sub["minCordTorsoClearanceMm"]),
                        minCordNeckClearanceMm=min(r["minCordNeckClearanceMm"],sub["minCordNeckClearanceMm"]),
                        minCordHeadClearanceMm=min(r["minCordHeadClearanceMm"],sub["minCordHeadClearanceMm"]),
                        minBallHeadClearanceMm=r["minBallHeadClearanceMm"],
                        maxAbsDrawnLengthDeltaMm=drawn["maxAbsDrawnLengthDeltaMm"])
        if "weightTrack" in r:
            geometry["weightClearanceMm"] = {k:r["weightTrack"][k]["minClearanceMm"]
                                              for k in ("head","ball")}
        mismatches = r["supportAudit"]["mismatchedFrames"]
        rope = r["ropes"][0]
        return dict(hypothesis=r["hypothesis"], motionSha256=r["motionSha256"],
                    calibrationSha256=r["calibrationSha256"],
                    coverage=r["coverage"],failedFrames=r["failed"],substeps=r["substeps"],
                    supportMismatchCount=len(mismatches),supportMismatchSample=mismatches[:10],
                    lengthMode=rope["lengthMode"],unresolvedMm=rope["unresolvedMm"],geometry=geometry)

    def samples(r):
        # Explicit assignments include bent/short spans. Prefer their measured
        # full-span errors over the straight diagnostic's trimmed tangent runs.
        hits = {(v["frame"],v["line"],v["span"],v["from"],v["to"]):v["spanErrorPx"]
                 for v in r["straight"]["review"] if lo<=v["frame"]<=hi and v["reason"]=="matched"}
        for row in r["sourceFrames"][lo:hi+1]:
            for h in row.get("lineEvidence",[]):
                if h.get("spanErrorPx") is not None:
                    hits[row["frame"],h["line"],h["span"],None,None] = h["spanErrorPx"]
        return {k:v for k,v in hits.items()
                if k[3] is None or (*k[:3],None,None) not in hits}

    try:
        for r in (first, second):
            if not all(re.fullmatch("[0-9a-f]{64}",r[k]) for k in
                       ("motionSha256","calibrationSha256","videoSha256","observationsSha256","projectionSha256")):
                raise ValueError("报告摘要无效，请重新运行 review")
            if len(r["sourceFrames"]) != r["frames"] or any(
                    row["frame"]!=i for i,row in enumerate(r["sourceFrames"])):
                raise ValueError("报告的源帧顺序或数量错误")
        if any(first[k]!=second[k] for k in ("videoSha256","division","frames","fps")) or any(
                a["t"]!=b["t"] for a,b in zip(first["sourceFrames"],second["sourceFrames"])):
            raise ValueError("仅可比较同一原片、组别和采样时间轴的 review 报告")
        lo,hi = frame_range(frames,first["frames"])
        result = dict(videoSha256=first["videoSha256"],division=first["division"],
                      frames=first["frames"],fps=first["fps"],sameSubsteps=first["substeps"]==second["substeps"],
                      before=summary(first),after=summary(second))
        if first["projectionSha256"] != second["projectionSha256"]:
            result["lines"] = dict(status="observationsDiffer",
                note="观测或回投基准不同，无法比较线位误差。请用同一份参考标定重新 review 两版动作。")
            return result
        same_assignments = first["observationsSha256"] == second["observationsSha256"]
        if same_assignments:
            before,after = samples(first),samples(second)
        # A missed long stroke may not have a unique material match in either solve.
        # Compare all measured edges as well, using exactly the same reference rows.
        worst, differences = [], []
        for i in range(lo,hi+1):
            rows = first["sourceFrames"][i],second["sourceFrames"][i]
            if same_assignments:
                if any(h.get("reason")=="routeMismatch" for r in rows for h in r.get("lineEvidence",[])):
                    continue
                a,b = [r.get("edges",[]) for r in rows]
            else:
                # A different pickup redefines the material spans. Compare only
                # distance to the entire projected path, for both explanations.
                a,b = [[h["pathErrorPx"] for h in r["lineEvidence"]]
                       if r.get("lineEvidence") else r.get("edges",[]) for r in rows]
            if len(a) != len(b):
                raise ValueError(f"第 {i} 帧的参考线数量不匹配")
            if a:
                worst.append((max(a), max(b)))
            for j,(x,y) in enumerate(zip(a,b)):
                if y>x:
                    differences.append(dict(frame=i,line=j,beforePx=x,afterPx=y,deltaPx=round(y-x,3)))
        result["edgeWindow"] = window = dict(start=lo,end=hi,measuredFrames=len(worst),
            target="reference" if same_assignments else "wholePath",
            largestIncreases=sorted(differences,key=lambda r:-r["deltaPx"])[:10])
        if worst:
            x,y = np.mean(worst,axis=0)
            window["meanWorstEdgePx"] = dict(before=round(float(x),3),after=round(float(y),3),
                                             delta=round(float(y-x),3))
    except (KeyError,IndexError,TypeError,AttributeError) as exc:
        raise ValueError("需要两份完整的 review 报告，请使用当前版本重新生成") from exc
    if not same_assignments:
        result["lines"] = dict(status="assignmentsDiffer",
            note="股归属不同，仅比较整绳回投。整绳误差不能确认搭线。")
        return result
    keys = sorted(before.keys() & after.keys())
    stats = result["lines"] = dict(status="compared" if keys else "noCommonSpans",
        beforeCount=len(before),afterCount=len(after),matched=len(keys),
        note="结果反映标线拟合程度，参与求解的标线不构成独立验证。")
    if keys:
        a,b = ([d[k] for k in keys] for d in (before,after))
        for label,p in (("medianPx",50),("p95Px",95)):
            x,y = (float(np.percentile(v,p)) for v in (a,b))
            stats[label] = dict(before=round(x,3),after=round(y,3),delta=round(y-x,3))
        worse = [dict(frame=k[0],line=k[1],span=k[2],beforePx=x,afterPx=y,deltaPx=round(y-x,3))
                 for k,x,y in zip(keys,a,b) if round(y-x,3)>=2]
        stats.update(worseCount=len(worse),worse=sorted(worse,key=lambda row:-row["deltaPx"])[:10])
    return result


def compare(video, motion, output=None, report=None, crop=None, zoom=1, at=None, substeps=8, calibration=None, hypothesis=None):
    if not 2<=substeps<=128:
        raise ValueError("帧间等分数须在 2 到 128 之间")
    clip = MotionFile.model_validate_json(motion.read_bytes()).expanded
    if not DIVISIONS[clip.division]["calibration"]:
        raise ValueError("原片线位验收仅适用于单绳标定，双绳请使用 diagnose --substeps 和 --at")
    side = clip.frames[0].strings[0][0][0]
    spec = lookup(video,clip.division,calibration,hypothesis=hypothesis)
    if not spec or len(spec["ball"])!=len(clip.frames):
        raise ValueError("须使用与标定同帧的 1A 或 5A 数据")
    if "hand" in spec and side != spec["hand"]:
        raise ValueError("动作与标定的系绳端不一致，请按原片方向复核")
    fps = spec["fps"]
    if not np.allclose([f.t for f in clip.frames],np.arange(len(clip.frames))/fps,atol=1e-6):
        raise ValueError("动作与标定时间轴不一致")
    if not (output or report):
        raise ValueError("请指定对照视频或报告路径")
    paths = [p.resolve() for p in (motion,video,output,report,calibration) if p]
    if any(p and p.exists() for p in (output, report)):
        raise ValueError("输出目标已存在，请选择新路径")
    if len(set(paths))!=len(paths):
        raise ValueError("对照视频、报告和输入文件必须使用不同路径")
    frames = [f.model_dump() for f in clip.frames]
    checked = check_frames(frames,spec)
    if at and not report:
        raise ValueError("--at 需要 --report 保存实际插值线位")
    checked_ids = {row["frame"] for row in checked if row["passed"] is not None}
    hints = []
    pairs = []
    ppm = spec["pixelsPerMeter"]
    writer = None
    with open_video(video) as (plan, images):
        spec.check_timeline(plan)
        try:
            for i,(frame,image) in enumerate(zip(clip.frames,images,strict=True)):
                x,y,w,h = crop or (0,0,image.shape[1],image.shape[0])
                if min(x,y)<0 or min(w,h)<=0 or y+h>image.shape[0] or x+w>image.shape[1]:
                    raise ValueError("裁剪区域超出画面")
                roi = image[y:y+h,x:x+w]
                ball = np.asarray(spec["ball"][i][:2])
                xy = projection(frames[i],ball,ppm)
                if report:
                    pairs.append(cup_pair(image, spec["ball"][i], clip.division, ppm))
                    masks = [[*ball,12]]
                    for hand in ("L","R"):
                        center = anchor(frames[i],hand+("10" if hand==side else "7"))
                        pos = ball+(center[:2]-frame.balls[0][:2])*[ppm,-ppm]
                        masks.append([*pos,23])
                    if frame.weight is not None:
                        pos = ball+(np.asarray(frame.weight[:2])-frame.balls[0][:2])*[ppm,-ppm]
                        masks.append([*pos,10])
                    weak = weak_span(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),xy,masks)
                    hints.append(dict(frame=i,t=frame.t,weakRunPx=weak,checked=i in checked_ids,
                                      ballConfidence=frame.confidence[0] if frame.confidence else None))
                if not output:
                    continue
                marks = spec["observations"][i]
                tiles = [panel(roi,f"Source   {i:03d}   {frame.t:05.2f} s",(255,255,255),[],(x,y),zoom),
                         panel(roi,"Observed   /   "+marks["status"],(255,225,80),marks["lines"],(x,y),zoom)]
                tiles.append(panel(roi,"3D replay   /   front projection",(70,150,255),[xy],(x,y),zoom))
                result = np.hstack(tiles)
                if writer is None:
                    writer = imageio_ffmpeg.write_frames(str(output),result.shape[1::-1],fps=fps,
                        pix_fmt_in="bgr24",codec="libx264",quality=9,macro_block_size=1,
                        output_params=["-movflags","+faststart"])
                    writer.send(None)
                writer.send(result)
        finally:
            if writer:
                writer.close()
    if report:
        hints.sort(key=lambda row:-row["weakRunPx"])
        failed = [r["frame"] for r in checked if r["passed"] is False]
        errors = [max(r["edges"]) for r in checked if "edges" in r]
        result = diagnose(clip, substeps, at, frames=frames, annotate=line_annotation(spec))
        result.update(spec.provenance)
        for row, names in zip(checked, spec.line_ids, strict=True):
            row["lineIds"] = names
            for hint in row.get("lineEvidence", []):
                hint["lineId"] = names[hint["line"]]
        result["motionSha256"] = digest(motion)
        result["videoSha256"] = spec["sha256"]
        result["observationsSha256"] = observation_digest(spec)
        result["projectionSha256"] = observation_digest(spec, assignments=False)
        for row, observation in zip(result["sourceFrames"], checked, strict=True):
            row.update(observation)
        result.update(checked=len(checked_ids), failed=failed, coverage=line_coverage(checked),
                      straight=check_straight(frames,spec),
                      supportAudit=audit_supports(frames,spec.rope),
                      axle=audit_axes(frames, spec.axle, spec.axes), reviewQueue=hints,
                      meanWorstEdgePx=round(float(np.mean(errors)),3) if errors else None)
        cups = compare_cups(pairs, [frame.axes[0] for frame in clip.frames])
        result["axle"]["cupProjection"] = cups
        print(f'双杯投影候选 {cups["measured"]} 帧，需复核 {len(cups["reviewFrames"])} 帧')
        report.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
        print(f"已标线 {len(errors)} 帧，双向复核 {len(checked_ids)} / {len(frames)} 帧，超限 {failed}")
        if result["supportAudit"]["mismatchedFrames"]:
            print("支点与标定不符，请检查是否已重算", result["supportAudit"]["mismatchedFrames"])
        straight = result["straight"]
        if straight["matched"]:
            print(f'直股匹配 {straight["matched"]} 处，最大偏弦 {straight["maxDeviationPx"]} px')
        print("按弱对比连续长度优先复核", [r["frame"] for r in hints[:10]])
        for row in result.get("player", []):
            print(row["t"],"秒",row["between"],{True:"通过",False:"超限",None:"未判定"}[row["passed"]])
    if not output:
        return
    check = cv2.VideoCapture(str(output))
    try:
        if int(check.get(cv2.CAP_PROP_FRAME_COUNT))!=len(clip.frames):
            raise ValueError("输出视频帧数不匹配")
    finally:
        check.release()
