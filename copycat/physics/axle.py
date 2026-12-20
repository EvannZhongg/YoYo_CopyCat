"""Axle direction is an observation independent of the instantaneous cord."""
import numpy as np
from pydantic import Field, field_validator

from copycat.motion import CATALOG, Record


class Direction(Record):
    axis: tuple[float, float, float]
    evidence: str = Field(min_length=1)

    @field_validator("axis")
    @classmethod
    def normalized(cls, v):
        length = np.linalg.norm(v)
        if not np.isfinite(length) or length < 1e-8:
            raise ValueError("球轴方向必须为非零有限向量")
        return tuple(np.asarray(v)/length)

    @field_validator("evidence")
    @classmethod
    def reason(cls, value):
        if not value.strip():
            raise ValueError("请注明球轴方向的画面依据")
        return value.strip()


class Turn(Direction):
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)


class AxlePlan(Direction):
    turns: list[Turn]

    def track(self, count):
        """Hold outside declared intervals. The two ends of an axle are equivalent."""
        current = np.asarray(self.axis)
        result = np.tile(current, (count, 1))
        previous = 0
        for turn in self.turns:
            if not previous <= turn.start < turn.end < count:
                raise ValueError("球轴转向区间必须递增、无重叠且位于片内")
            target = np.asarray(turn.axis)
            if current @ target < 0:
                target = -target
            angle = np.arccos(np.clip(current @ target, 0, 1))
            if angle > 1e-8:
                phase = np.linspace(0, angle, turn.end-turn.start+1)[:,None]
                result[turn.start:turn.end+1] = (
                    np.sin(angle-phase)*current + np.sin(phase)*target
                )/np.sin(angle)
            result[turn.end:] = target
            previous, current = turn.end, target
        return result.round(8).tolist()


def fixed_axes(division):
    # Front camera. The looping plane is sagittal, the other defaults frontal.
    axis = [1.,0.,0.] if division == "2A" else [0.,0.,1.]
    return [axis.copy() for _ in range(CATALOG["divisions"][division]["count"])]


def audit_axes(frames, plan, track=None):
    actual = np.array([f["axes"][0] for f in frames])
    expected = np.asarray(plan.track(len(frames)) if track is None else track)
    changes = np.linalg.norm(np.diff(actual,axis=0),axis=1)
    return dict(plan=plan.model_dump(), fixed=bool(np.all(changes < 1e-7)),
                maxStepDegrees=round(float(np.degrees(2*np.arcsin(min(1.,changes.max()/2)))),6),
                mismatchedFrames=np.flatnonzero(np.linalg.norm(actual-expected,axis=1)>1e-6).tolist())
