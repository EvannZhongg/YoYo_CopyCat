"""Small, validated views and edits. All indices are zero-based and ranges inclusive."""
import hashlib
import json
import math
from typing import Annotated, Literal

from pydantic import Field, StrictInt

from copycat.analysis.calibration_spec import (
    DepthKey, GripSample, Index, Number, RouteKey,
)
from copycat.analysis.draft import Reading, TrackCorrection, replace_samples, validate_ledger
from copycat.analysis.timeline import SetShape, SetSupport, SetTimeline, edit_routes
from copycat.motion import (DIVISIONS, Frame, MotionFile, StoredFrame, Record, StepNote, StepTitle,
                            reference, support_parameters)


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
        supports = [[support_parameters(node) for node in path if isinstance(node, dict)] for path in f.strings]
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
                      strandOverlapFrames=report["strandReview"],
                      fingerWarnings=report["fingerReview"], otherStrandWarnings=report["otherStrandReview"],
                      handShellCollisions=report["handShellReview"],
                        armTorsoCollisions=report["armTorsoReview"],
                        handPairCollisions=report["handPairReview"],
                      lowerBodyCollisions=report["lowerBodyReview"],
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
    cord: Index


class SetObservations(Record):
    op: Literal["setObservations"]
    rows: list[Reading] = Field(min_length=1)


class SetTracks(Record):
    op: Literal["setTracks"]
    cord: Index
    ball: list[TrackCorrection] = []
    weight: list[TrackCorrection] = []
    grips: list[GripSample] = []
    depth: list[DepthKey] = []
    guides: dict[str, list[tuple[Index, Number, Number]]] = {}


Edit = Annotated[
    UpdateStep | SetRoute | SetTimeline | SetSupport | SetShape | SetTracks,
    Field(discriminator="op")
]


Operation = Annotated[
    Edit | SetObservations,
    Field(discriminator="op")
]


class Patch(Record):
    version: Literal["yoyo-patch/2"]
    baseSha256: str = Field(pattern="^[0-9a-f]{64}$")
    operations: list[Operation] = Field(min_length=1)


def _keys(old, rows, field):
    def frame(row):
        return row["frame"] if field == "depth" else row[0]
    if not rows or any(frame(a) >= frame(b) for a,b in zip(rows, rows[1:])):
        raise ValueError(f"{field} 修改行不能为空且帧号须严格递增")
    values = {frame(r): r for r in [*old, *rows]}
    return [values[k] for k in sorted(values)]


def _tracks(shared, track, op):
    updates = op.model_dump(mode="json", exclude={"op","cord"}, exclude_unset=True)
    if not any(updates.values()):
        raise ValueError("缺少轨迹修改内容")
    for field, rows in updates.items():
        data = track if field in ("ball","guides") else shared
        if field in ("ball", "weight"):
            if field not in data:
                raise ValueError(f"标定没有 {field} 轨迹")
            replace_samples(data[field], rows)
        elif field == "guides":
            guides = data.setdefault("guides", {})
            for name, points in rows.items():
                guides[name] = _keys(guides.get(name, []), points, f"guides.{name}")
        else:
            data[field] = _keys(data[field], rows, field)


def apply_edits(shared, edits):
    for op in edits:
        data = shared
        if not isinstance(op, UpdateStep):
            if op.cord >= len(shared["tracks"]):
                raise ValueError("补丁绳序越界")
            data = shared["tracks"][op.cord]
        if isinstance(op, UpdateStep):
            if op.index >= len(data["steps"]) or (op.title is None and op.note is None):
                raise ValueError("步骤索引越界或缺少修改内容")
            for field in ("title","note"):
                value = getattr(op, field)
                if value is not None:
                    data["steps"][op.index][field] = value
        elif isinstance(op, SetTracks):
            _tracks(shared, data, op)
        elif isinstance(op, SetRoute):
            routes = {row["startFrame"]: row for row in data["routes"]}
            routes[op.startFrame] = op.model_dump(mode="json", exclude={"op","cord"}, exclude_none=True)
            data["routes"] = [routes[i] for i in sorted(routes)]
        else:
            data["routes"] = edit_routes(data["routes"], op, len(data["ball"]))
    return shared


def checked_patch(digest, changes):
    patch = Patch.model_validate(changes)
    if patch.baseSha256 != digest:
        raise ValueError("补丁基准文件摘要不匹配")
    return patch


def patch_data(raw, changes):
    patch = checked_patch(hashlib.sha256(raw).hexdigest(), changes)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("基准文件必须为 JSON 对象")
    if "version" in data:
        MotionFile.model_validate(data)
        if not all(isinstance(op, UpdateStep) for op in patch.operations):
            raise ValueError("几何修改需要更新假设后重新求解")
        apply_edits(data, patch.operations)
        data["source"] = "agent"
        MotionFile.model_validate(data)
    else:
        validate_ledger(data)
        for op in patch.operations:
            if not isinstance(op, SetObservations):
                raise ValueError("观测表只支持 setObservations")
            previous = -1
            for row in op.rows:
                if not previous < row.frame < len(data["observations"]):
                    raise ValueError("观测帧号越界、重复或乱序")
                data["observations"][row.frame] = row.model_dump(mode="json", exclude_none=True)
                previous = row.frame
        validate_ledger(data)
    return data


def patch_preview(raw, updated):
    """Summarize exact stored differences. Neighboring interpolants may also change."""
    original = json.loads(raw)
    result = {}
    for key in sorted(original.keys() | updated.keys()):
        old, new = original.get(key), updated.get(key)
        if old == new:
            continue
        if key == "tracks":
            result[key] = {i:patch_preview(json.dumps(a).encode(),b)["changedKeys"]
                           for i,(a,b) in enumerate(zip(old,new,strict=True)) if a!=b}
        elif key in ("grips", "depth", "routes"):
            def by_frame(rows):
                return {(r[0] if key == "grips" else r["frame" if key == "depth" else "startFrame"]): r
                        for r in rows}
            a,b = by_frame(old),by_frame(new)
            result[key] = [i for i in sorted(a.keys() | b.keys()) if a.get(i) != b.get(i)]
        elif isinstance(old,list) and isinstance(new,list) and len(old) == len(new):
            result[key] = [i for i,(a,b) in enumerate(zip(old,new)) if a != b]
        elif key == "guides":
            result[key] = sorted(name for name in new if (old or {}).get(name) != new[name])
        else:
            result[key] = new
    return dict(baseSha256=hashlib.sha256(raw).hexdigest(), changedKeys=result)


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
