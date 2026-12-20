"""One analysis raster and source-frame clock for inference, marking and review."""
from contextlib import contextmanager
from dataclasses import dataclass

import cv2


@dataclass(frozen=True)
class SamplingPlan:
    source_fps: float
    total: int
    stride: int

    @property
    def fps(self):
        return self.source_fps / self.stride

    @property
    def count(self):
        return (self.total + self.stride - 1) // self.stride

    def time(self, index):
        return round(index * self.stride / self.source_fps, 6)


def resize_frame(image):
    scale = 1280 / max(image.shape[:2])
    if scale < 1:
        return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def sampled_frames(cap, plan):
    for index in range(plan.total):
        if not cap.grab():
            raise ValueError(f"第 {index} 帧读取失败")
        if index % plan.stride:
            continue
        ok, image = cap.retrieve()
        if not ok:
            raise ValueError(f"第 {index} 帧解码失败")
        yield resize_frame(image)


@contextmanager
def open_video(path):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or not 1 <= fps <= 240 or total < 2 or total / fps > 120:
            raise ValueError("请选择 2 帧以上、120 秒以内的有效视频")
        plan = SamplingPlan(fps, total, max(1, round(fps/30)))
        if plan.count < 2:
            raise ValueError("至少需要两个采样帧")
        yield plan, sampled_frames(cap, plan)
    finally:
        cap.release()
