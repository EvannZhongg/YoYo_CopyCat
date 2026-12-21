"""Validate incomplete observation ledgers and compile reviewed tracks into a calibration."""
from math import isclose
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from copycat.analysis.calibration_spec import (
    Evidence, GripSample, Index, Number, Positive, TrackSample, TrackScore, VideoClock,
    VisitId, XY, check_keys, grip_joints,
)
from copycat.checks.linecheck import validate_observations
from copycat.motion import DIVISIONS, Division, FingerJoint, Record


class Reading(Record):
    frame: Index
    status: Literal["pending", "visible", "partial", "uncertain", "not_visible"]
    lines: dict[VisitId, Annotated[list[XY], Field(min_length=2)]]
    masks: list[tuple[Number, Number, Positive]] | None = None
    ball: TrackSample | None = None
    weight: TrackSample | None = None
    note: Evidence | None = None


class Ledger(VideoClock):
    observations: list[Reading] = Field(min_length=2, max_length=18001)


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


def validate_ledger(data):
    ledger = Ledger.model_validate(data)
    for row in ledger.observations:
        if row.status == "pending" and row.lines:
            raise ValueError(f"第 {row.frame} 帧 pending 不能含描线")
        if any(track is not None and not track[2] for track in (row.ball, row.weight)):
            raise ValueError(f"第 {row.frame} 帧零分估计应写入假设")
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
            raise ValueError(f"第 {i} 帧与重复曝光候选不符，请将修正写入假设")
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
