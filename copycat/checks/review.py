"""Same-camera review for a calibrated single-cord clip using the source and replay only."""
import json

import cv2
import imageio_ffmpeg
import numpy as np

from copycat.analysis.calibration import lookup
from copycat.analysis.calibration_spec import FINGERS
from copycat.physics.cord import anchor
from copycat.checks.linecheck import projection, weak_span, check_frames, compare_lines
from copycat.checks.straight import check_straight
from copycat.motion import MotionFile
from copycat.physics.axle import audit_axes
from copycat.checks.diagnostics import diagnose, player_checks as geometry_checks
from copycat.analysis.sampling import open_video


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
    return annotate


def player_checks(frames, spec, times):
    return geometry_checks(frames, times, annotate=line_annotation(spec))


def line_coverage(rows):
    checked = sum(r["passed"] is not None for r in rows)
    failed = sum(r["passed"] is False for r in rows)
    counts = {status:sum(r["status"] == status for r in rows)
              for status in ("partial", "uncertain", "not_visible")}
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


def compare(video, motion, output=None, report=None, crop=None, zoom=1, at=None, substeps=8, calibration=None):
    if not 2<=substeps<=128:
        raise ValueError("帧间等分数须在 2 到 128 之间")
    clip = MotionFile.model_validate_json(motion.read_bytes()).expanded
    side = clip.frames[0].strings[0][0][0]
    spec = lookup(video,clip.division,calibration)
    if not spec or len(spec["ball"])!=len(clip.frames):
        raise ValueError("须使用与标定同帧的 1A 或 5A 数据")
    if clip.division == "1A" and side != spec["hand"]:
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
        for row, observation in zip(result["sourceFrames"], checked, strict=True):
            row.update(observation)
        result.update(checked=len(checked_ids), failed=failed, coverage=line_coverage(checked),
                      straight=check_straight(frames,spec),
                      supportAudit=audit_supports(frames,spec.rope),
                      axle=audit_axes(frames, spec.axle, spec.axes), reviewQueue=hints,
                      meanWorstEdgePx=round(float(np.mean(errors)),3) if errors else None)
        report.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
        print(f"已标线 {len(errors)} 帧，双向复核 {len(checked_ids)} / {len(frames)} 帧，超限 {failed}")
        if result["supportAudit"]["mismatchedFrames"]:
            print("支点与标定不符，请检查是否已重算", result["supportAudit"]["mismatchedFrames"])
        straight = result["straight"]
        if straight["matched"]:
            print(f'直股匹配 {straight["matched"]} 处，最大偏弦 {straight["maxDeviationPx"]} px')
        print("按弱对比连续长度优先复核", [r["frame"] for r in hints[:10]])
        for row in result.get("player", []):
            print(row["t"],"秒",row["between"],{True:"通过",False:"超限",None:"未配对"}[row["passed"]])
    if not output:
        return
    check = cv2.VideoCapture(str(output))
    try:
        if int(check.get(cv2.CAP_PROP_FRAME_COUNT))!=len(clip.frames):
            raise ValueError("输出视频帧数不匹配")
    finally:
        check.release()
