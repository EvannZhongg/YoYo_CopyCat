"""Validate incomplete observation ledgers and compile reviewed tracks into a calibration."""
from math import isclose
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from copycat.analysis.calibration_spec import (
    CalibrationPlan, Evidence, GripSample, Index, Number, Observation, TrackSample,
    TrackScore, VideoClock, check_keys, grip_joints,
)
from copycat.analysis.timeline import Timeline, compile_timeline
from copycat.checks.linecheck import validate_observations
from copycat.motion import DIVISIONS, Division, FingerJoint, Record


class Pending(Record):
    frame: Index
    status: Literal["pending"]
    lines: list = Field(max_length=0)


class Ledger(VideoClock):
    observations: list[Annotated[Observation | Pending, Field(discriminator="status")]] = Field(
        min_length=2, max_length=18001)


class ReviewItem(Record):
    frame: Index
    reasons: list[Evidence] = Field(min_length=1)


class Candidates(VideoClock):
    source: Literal["estimate"]
    division: Division
    exposureFrames: list[Index]
    gripJoints: tuple[FingerJoint, FingerJoint]
    grips: list[GripSample]
    gripConfidence: list[tuple[TrackScore, TrackScore]]
    ball: list[TrackSample]
    weight: list[TrackSample] | None = None
    reviewQueue: list[ReviewItem]


TrackCorrection = tuple[Index, Number, Number, TrackScore]
_CORRECTIONS = TypeAdapter(list[TrackCorrection])
_GRIPS = TypeAdapter(list[GripSample])
_TAKE = TypeAdapter(list[Literal["ball", "weight", "grips"]])


def validate_ledger(data):
    ledger = Ledger.model_validate(data)
    validate_observations(data, len(ledger.observations), draft=True)
    return data


def checked_candidates(ledger, candidates):
    validate_ledger(ledger)
    data = Candidates.model_validate(candidates)
    count = len(ledger["observations"])
    if data.sha256 != ledger["sha256"] or not isclose(data.fps, ledger["fps"], abs_tol=1e-6):
        raise ValueError("候选与观测表的原片摘要或采样帧率不符")
    division = DIVISIONS[data.division]
    freehand = division["counterweight"]
    if not division["calibration"] or freehand != ("weight" in candidates) or (freehand and data.weight is None):
        raise ValueError("候选组别不支持标定或配重字段不符")
    hands = [None] if freehand else ["R", "L"]
    if list(data.gripJoints) not in [grip_joints(hand) for hand in hands]:
        raise ValueError("候选 gripJoints 与组别不符，握点须按 R、L 排列")
    for key in ("ball", "weight", "grips", "gripConfidence", "exposureFrames"):
        values = getattr(data, key)
        if values is not None and len(values) != count:
            raise ValueError(f"候选 {key} 数量与观测表不符")
    for i, first in enumerate(data.exposureFrames):
        if data.grips[i][0] != i or (first != i and (i == 0 or first != data.exposureFrames[i-1])):
            raise ValueError(f"候选第 {i} 帧握点帧号或重复曝光索引无效")
        if first != i and (data.grips[i][1:] != data.grips[first][1:]
                           or data.gripConfidence[i] != data.gripConfidence[first]
                           or data.ball[i] != data.ball[first]
                           or (freehand and data.weight[i] != data.weight[first])):
            raise ValueError(f"第 {i} 帧与重复曝光候选不符，请将修正写入计划")
    seen = set()
    for item in data.reviewQueue:
        i = item.frame
        if i >= count or data.exposureFrames[i] != i or i in seen:
            raise ValueError(f"候选复核队列第 {i} 帧越界或重复")
        seen.add(i)
    return candidates


def replace_samples(track, rows):
    marks = _CORRECTIONS.validate_python(rows)
    check_keys("轨迹修订", marks, len(track))
    for i, x, y, score in marks:
        track[i] = [x, y, score]


def compile_calibration(ledger, plan, candidates=None):
    """Only selected tracks may come from an estimate. Preserve all supplied confidence scores."""
    if not isinstance(plan, dict) or {"sha256", "fps", "observations"} & plan.keys():
        raise ValueError("计划须为 JSON 对象，sha256、fps 和 observations 仅从观测表读取")
    data = dict(plan)
    take = _TAKE.validate_python(data.pop("takeCandidates", []))
    if len(set(take)) != len(take) or bool(take) != (candidates is not None):
        raise ValueError("使用候选时须同时传入 --candidates 和不重复的 takeCandidates 轨迹名")
    if candidates is None:
        validate_ledger(ledger)
    else:
        checked_candidates(ledger, candidates)
        if data.get("division") != candidates["division"]:
            raise ValueError("候选与计划的组别不符")
    data.update(ledger)
    count = len(data["observations"])
    pending = [row["frame"] for row in data["observations"] if row["status"] == "pending"]
    if pending:
        raise ValueError(f"仍有 {len(pending)} 帧 pending，请先完成观测，首个待审帧为 {pending[0]}")
    if "timeline" in data:
        if "routes" in data:
            raise ValueError("计划中 timeline 和 routes 只能选一项")
        timeline = Timeline.model_validate(data.pop("timeline"))
        if timeline.start != 0 or timeline.end != count-1:
            raise ValueError(f"时间线必须覆盖全部观测帧 0–{count-1}")
        data["routes"] = compile_timeline(timeline)
    for key in take:
        if candidates.get(key) is None:
            raise ValueError(f"候选缺少 {key} 轨迹")
        track = [list(row) for row in candidates[key]]
        if key in data:
            if key == "grips":
                edits = _GRIPS.validate_python(data[key])
                check_keys(key, edits, count)
                for row in edits:
                    track[row[0]] = list(row)
            else:
                replace_samples(track, data[key])
        data[key] = track
    resolved = CalibrationPlan(data)
    if "grips" in take and list(candidates["gripJoints"]) != grip_joints(resolved.get("hand")):
        raise ValueError("首条路线的系绳指与候选握点不符，请按原片独立标注 grips")
    return data
