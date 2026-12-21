"""Small, validated views and edits. All indices are zero-based and ranges inclusive."""
import hashlib
import json
import math
from typing import Literal

from pydantic import Field, StrictInt

from copycat.analysis.calibration_spec import CalibrationPlan, RouteKey, compact_routes
from copycat.motion import DIVISIONS, Frame, MotionFile, StoredFrame, Record, StepNote, StepTitle, reference


def summary(clip, *, geometry=False):
    frames = clip.frames
    result = clip.model_dump(exclude={"frames"})
    result["frameCount"] = len(frames)
    if frames[0].wound is not None:
        result["lengthMode"] = "adaptive" if frames[0].unresolved is not None else "fixed"
        result["cordLengthsM"] = [round(frames[0].cord_length(k),6) for k in range(len(frames[0].strings))]
        if frames[0].unresolved is not None:
            result["maxUnresolvedM"] = [max(row) for row in zip(*(f.unresolved for f in frames))]
    spec = DIVISIONS[clip.division]
    if spec["count"] == 1 and not spec["counterweight"]:
        result["throwHand"] = frames[0].strings[0][0][0]
    if all(f.axes == frames[0].axes for f in frames):
        result["fixedAxes"] = frames[0].axes
    segments = []
    issues = {"zeroConfidenceFrames": [], "missingConfidenceFrames": []}
    if spec["counterweight"]:
        issues["zeroWeightConfidenceFrames"] = [i for i,f in enumerate(frames) if f.weightConfidence == 0]
        issues["missingWeightConfidenceFrames"] = [i for i,f in enumerate(frames) if f.weightConfidence is None]
    for i, f in enumerate(frames):
        if f.confidence is None:
            issues["missingConfidenceFrames"].append(i)
        elif 0 in f.confidence:
            issues["zeroConfidenceFrames"].append(i)
        refs = [[ref for k in path if (ref := reference(k)) is not None] for path in f.strings]
        supports = [[{k: node[k] for k in ("joint", "along", "side")}
                     for node in path if isinstance(node, dict)] for path in f.strings]
        if (segments and refs == segments[-1]["orderedRefs"] and supports == segments[-1]["supports"]
                and f.phase == segments[-1]["phase"]):
            segments[-1]["endFrame"] = i
        else:
            segments.append(dict(startFrame=i, endFrame=i, orderedRefs=refs, supports=supports, phase=f.phase))
    result.update(segments=segments, issues=issues, validation={"structure":"passed",
                  "geometry":"unchecked", "sourceLines":"unchecked"})
    if geometry:
        from copycat.checks.diagnostics import diagnose
        report = diagnose(clip)
        issues.update(penetrationFrames=report["penetrationReview"],
                      fingerWarnings=report["fingerReview"], otherStrandWarnings=report["otherStrandReview"],
                      armCollisions=[r["frame"] for r in report["sourceFrames"] if r["armClearanceMm"] < 0])
        result["validation"]["geometry"] = "sourceFramesOnly"
    return result


def inspect_frames(clip, frames=None, time=None, fields=None):
    if frames and time:
        raise ValueError("帧号和秒数只能指定一种")
    keys = set(fields.split(",")) if fields else set(Frame.model_fields)
    unknown = keys - Frame.model_fields.keys() - {"fingers"}
    if unknown:
        raise ValueError(f"未知帧字段 {sorted(unknown)}")
    if "fingers" in keys:
        from copycat.physics.fingers import finger_report
    keys.add("t")
    lo, hi = 0, len(clip.frames)-1
    if frames or time:
        parts = (frames or time).split(":")
        if len(parts) != 2:
            raise ValueError("范围格式为 起点:终点，包含两端")
        lo, hi = map(float if time else int, parts)
        if not 0 <= lo <= hi <= (clip.duration if time else len(clip.frames)-1):
            raise ValueError("查询范围越界或倒置")
    rows = []
    for i, f in enumerate(clip.frames):
        if lo <= (f.t if time else i) <= hi:
            row = dict(frame=i, **f.model_dump(include=keys, exclude_none=True))
            if "fingers" in keys:
                row["fingers"] = finger_report(f.model_dump())
            rows.append(row)
    return rows


class UpdateStep(Record):
    op: Literal["updateStep"]
    index: StrictInt = Field(ge=0)
    title: StepTitle | None = None
    note: StepNote | None = None


class SetRoute(RouteKey):
    op: Literal["setRoute"]


class Patch(Record):
    version: Literal["yoyo-patch/1"]
    baseSha256: str = Field(pattern="^[0-9a-f]{64}$")
    operations: list[UpdateStep | SetRoute] = Field(min_length=1)


def patch_data(raw, changes):
    patch = Patch.model_validate(changes)
    if patch.baseSha256 != hashlib.sha256(raw).hexdigest():
        raise ValueError("补丁基准文件摘要不匹配")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("基准文件必须为 JSON 对象")
    motion = "version" in data
    if motion:
        MotionFile.model_validate(data)
    else:
        CalibrationPlan(data)
        routes = {row["startFrame"]: row for row in data["routes"]}
    for op in patch.operations:
        if isinstance(op, UpdateStep):
            if op.index >= len(data["steps"]) or (op.title is None and op.note is None):
                raise ValueError("步骤索引越界或缺少修改内容")
            step = data["steps"][op.index]
            for field in ("title","note"):
                value = getattr(op, field)
                if value is not None:
                    step[field] = value
        else:
            if motion:
                raise ValueError("setRoute 需要标定文件，请更新标定后重新求解")
            routes[op.startFrame] = op.model_dump(exclude={"op"})
    if motion:
        data["source"] = "agent"
        MotionFile.model_validate(data)
    else:
        if any(isinstance(op, SetRoute) for op in patch.operations):
            data["routes"] = [routes[i] for i in sorted(routes)]
        CalibrationPlan(data)
    return data


def normalize_axes(raw):
    """Repair rounding drift only. Do not guess orientation or repair large errors."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("动作必须为 JSON 对象")
    for i, item in enumerate(data.get("frames", [])):
        frame = StoredFrame.model_validate(item)
        for j, axis in enumerate(frame.axes or []):
            length = math.hypot(*axis)
            if abs(length-1) > .001:
                raise ValueError(f"第 {i} 帧球轴偏差过大，需人工核对方向")
            if abs(sum(x*x for x in axis)-1) > 1e-5:
                item["axes"][j] = [x/length for x in axis]
    MotionFile.model_validate(data)
    return data


def compact_calibration(data):
    plan = CalibrationPlan(data)
    keys = compact_routes(plan["routes"])
    keep = {i for i, _ in keys}
    result = dict(data, routes=[row for row in data["routes"] if row["startFrame"] in keep])
    if plan["phases"] == [[0, "normal", 0]]:
        result.pop("phases", None)
    compact = CalibrationPlan(result).rope
    if compact.routes != plan.rope.routes or compact.supports != plan.rope.supports:
        raise ValueError("精简后绳路或指面标注发生变化")
    return result
