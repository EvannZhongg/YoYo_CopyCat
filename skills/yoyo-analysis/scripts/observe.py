"""Extract the same 1A analysis raster and prepare a blank observation ledger."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2


def prepare(video, output):
    with video.open("rb") as f:
        digest = hashlib.file_digest(f,"sha256").hexdigest()
    cap = cv2.VideoCapture(str(video),cv2.CAP_FFMPEG)
    rows = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 1<=fps<=240:
            raise ValueError("无法读取视频或帧率无效")
        stride = max(1,round(fps/30))
        output.mkdir(parents=True,exist_ok=False)
        source = -1
        while cap.grab():
            source += 1
            if source%stride:
                continue
            ok,image = cap.retrieve()
            if not ok:
                raise ValueError(f"第 {source} 帧解码失败")
            h,w = image.shape[:2]
            scale = min(1.,1280/max(h,w))
            if scale<1:
                image = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            name = output/f"{len(rows):05d}.png"
            if not cv2.imwrite(str(name),image):
                raise OSError(name)
            rows.append(dict(frame=len(rows),status="pending",lines=[]))
    finally:
        cap.release()
    if len(rows)<2:
        raise ValueError("至少需要两个采样帧")
    spec = dict(sha256=digest,fps=fps/stride,observations=rows)
    (output/"observations.json").write_text(json.dumps(spec,indent=2),encoding="utf8")
    print(f"{len(rows)} frames, stride {stride}, {fps/stride:g} fps")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path)
    parser.add_argument("output",type=Path,help="新建目录，保留之前的标注")
    prepare(**vars(parser.parse_args()))
