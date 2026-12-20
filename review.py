"""Same-camera review for a calibrated 1A clip using the source and replay only."""
import argparse
import json
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from calibration import lookup
from cord import anchor
from linecheck import projection, weak_span, check_frames, compare_lines
from motion import Motion


def panel(image, title, color, lines, corner, zoom):
    tile = cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for line in lines:
        xy = (np.asarray(line)-corner+.5)*zoom-.5
        cv2.polylines(tile,[np.rint(xy*16).astype(np.int32)],False,color,zoom,cv2.LINE_AA,4)
    tile = cv2.copyMakeBorder(tile,44,0,0,0,cv2.BORDER_CONSTANT,value=(39,29,20))
    cv2.putText(tile,title,(15,29),cv2.FONT_HERSHEY_SIMPLEX,.61,color,1,cv2.LINE_AA)
    return tile


def player_checks(frames,spec,times):
    """Only blend strokes explicitly paired by the annotator."""
    if not times:
        return []
    marks = {i:(limit,lines,masks) for i,limit,lines,masks in spec.get("visible",[])}
    stamps = [f["t"] for f in frames]
    indices,queries = [],[]
    for t in times:
        if not stamps[0]<=t<=stamps[-1]:
            raise ValueError("抽检时刻超出关键帧范围")
        i = int(np.searchsorted(stamps,t,side="right"))-1
        j = i if stamps[i]==t else i+1
        indices.append((i,j))
        queries.append(dict(a=frames[i],b=frames[j],t=t))
    script = Path(__file__).parent/"skills/yoyo-analysis/scripts/sample.mjs"
    sampled = subprocess.run(["node",str(script)],input=json.dumps(queries),
                             capture_output=True,check=True,text=True)
    results = []
    for t,(i,j),item in zip(times,indices,json.loads(sampled.stdout),strict=True):
        u = item["u"]
        def blend(a,b):
            return (1-u)*np.asarray(a)+u*np.asarray(b)
        path = np.asarray(item["path"])
        ball = blend(spec["ball"][i][:2],spec["ball"][j][:2])
        xy = ball+(path[:,:2]-path[-1,:2])*[1,-1]*spec["pixelsPerMeter"]
        row = dict(t=t,between=[i,j],fraction=u,length=item["length"],
                   pixels=xy.round(3).tolist(),passed=None)
        paired = any(a<=i and j<=b for a,b in spec.get("paired",[]))
        if (i==j and i in marks) or paired:
            limit,lines,masks = marks[i]
            other,lines2,masks2 = marks[j]
            strokes = [blend(a,b) for a,b in zip(lines,lines2,strict=True)]
            errors,extra = compare_lines(xy,strokes,blend(masks,masks2))
            row.update(edges=errors,extra=extra,passed=max(*errors,extra)<=min(limit,other))
        results.append(row)
    return results


def compare(video, motion, output=None, report=None, crop=None, zoom=1, at=None):
    clip = Motion.model_validate_json(motion.read_bytes())
    side = clip.frames[0].strings[0][0][0]
    spec = lookup(video,clip.division,side)
    if not spec or len(spec["ball"])!=len(clip.frames):
        raise ValueError("须使用与标定同帧的 1A 数据")
    fps = spec["fps"]
    if not np.allclose([f.t for f in clip.frames],np.arange(len(clip.frames))/fps,atol=1e-6):
        raise ValueError("动作与标定时间轴不一致")
    if not (output or report):
        raise ValueError("请指定对照视频或报告路径")
    paths = [p.resolve() for p in (motion,video,output,report) if p]
    if len(set(paths))!=len(paths):
        raise ValueError("对照视频、报告和输入文件必须使用不同路径")
    frames = [f.model_dump() for f in clip.frames]
    checked = check_frames(frames,spec)
    if at and not report:
        raise ValueError("--at 需要 --report 保存实际插值线位")
    player = player_checks(frames,spec,at)
    checked_ids = {row["frame"] for row in checked}
    hints = []
    ppm = spec["pixelsPerMeter"]
    cap = cv2.VideoCapture(str(video))
    writer = None
    try:
        for i,frame in enumerate(clip.frames):
            ok,image = cap.read()
            if not ok or abs(cap.get(cv2.CAP_PROP_FPS)-fps)>1e-5:
                raise ValueError("须使用与原片等帧率的标定")
            h,w = image.shape[:2]
            scale = min(1.,1280/max(h,w))
            if scale<1:
                image = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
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
                weak = weak_span(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),xy,masks)
                hints.append(dict(frame=i,t=frame.t,weakRunPx=weak,checked=i in checked_ids,
                                  ballConfidence=frame.confidence[0] if frame.confidence else None))
            if not output:
                continue
            tiles = [panel(roi,f"Source   {i:03d}   {frame.t:05.2f} s",(255,255,255),[],(x,y),zoom)]
            tiles.append(panel(roi,"3D replay   /   front projection",(70,150,255),[xy],(x,y),zoom))
            result = np.hstack(tiles)
            if writer is None:
                writer = imageio_ffmpeg.write_frames(str(output),result.shape[1::-1],fps=fps,
                    pix_fmt_in="bgr24",codec="libx264",quality=9,macro_block_size=1,
                    output_params=["-movflags","+faststart"])
                writer.send(None)
            writer.send(result)
    finally:
        cap.release()
        if writer:
            writer.close()
    if report:
        hints.sort(key=lambda row:-row["weakRunPx"])
        failed = [r["frame"] for r in checked if not r["passed"]]
        result = dict(frames=len(frames),checked=len(checked),failed=failed,
                      visible=checked,player=player,reviewQueue=hints)
        report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print(f"线位复核 {len(checked)} / {len(frames)} 帧，超限 {failed}")
        print("按弱对比连续长度优先复核", [r["frame"] for r in hints[:10]])
        for row in player:
            print(row["t"],"秒",row["between"],{True:"通过",False:"超限",None:"未配对"}[row["passed"]])
    if not output:
        return
    check = cv2.VideoCapture(str(output))
    try:
        if int(check.get(cv2.CAP_PROP_FRAME_COUNT))!=len(clip.frames):
            raise ValueError("输出视频帧数不匹配")
    finally:
        check.release()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path)
    parser.add_argument("motion",type=Path)
    parser.add_argument("--report",type=Path,help="逐帧线位检查和复核优先级 JSON")
    parser.add_argument("--at",type=float,nargs="+",help="用播放器插值抽检指定秒数，需 Node")
    parser.add_argument("--crop",type=int,nargs=4,metavar=("X","Y","W","H"))
    parser.add_argument("--zoom",type=int,choices=(1,2,3,4),default=1)
    parser.add_argument("-o","--output",type=Path)
    compare(**vars(parser.parse_args()))
