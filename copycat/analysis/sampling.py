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


def new_exposure(grey, previous):
    """Screen recordings can repeat a decoded image across multiple samples."""
    if previous is None:
        return True
    change = cv2.absdiff(grey, previous)
    return cv2.mean(change)[0] > .2 or cv2.minMaxLoc(cv2.blur(change, (9, 9)))[1] > 48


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


def frame_range(value, count):
    """Zero-based, inclusive sampling window for calibration views and review comparisons."""
    if value is None:
        return 0, count-1
    try:
        lo, hi = map(int, value.split(":"))
    except ValueError:
        raise ValueError("查询须为整数帧号闭区间，例如 70:83") from None
    if not 0 <= lo <= hi < count:
        raise ValueError("查询范围超出采样时间轴或起止颠倒")
    return lo,hi


def presentation_rate(path, fps, total):
    """Recover a uniform presentation clock when container duration includes padding."""
    if fps.is_integer():
        return fps
    probe = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not probe.grab():
            return fps
        origin = probe.get(cv2.CAP_PROP_POS_MSEC)
        if not probe.grab():
            return fps
        period = probe.get(cv2.CAP_PROP_POS_MSEC)-origin
        if not 1000/240 <= period <= 1000 or abs(1000/period-fps)<1e-6:
            return fps
        for i in range(2,total):
            if not probe.grab():
                return fps
            elapsed = probe.get(cv2.CAP_PROP_POS_MSEC)-origin
            # A variable cadence or missing timestamps cannot establish
            # a replacement uniform rate. Retain the container average.
            if abs(elapsed-i*period) > .001:
                return fps
        return round(1000/period, 9)
    finally:
        probe.release()


@contextmanager
def open_video(path):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or not 1 <= fps <= 240 or total < 2 or total > 240*120:
            raise ValueError("请选择 2 帧以上、120 秒以内的有效视频")
        fps = presentation_rate(path, fps, total)
        if total / fps > 120:
            raise ValueError("请选择 2 帧以上、120 秒以内的有效视频")
        plan = SamplingPlan(fps, total, max(1, round(fps/30)))
        if plan.count < 2:
            raise ValueError("至少需要两个采样帧")
        yield plan, sampled_frames(cap, plan)
    finally:
        cap.release()
