"""Validated 1A authoring format and the per-exposure plan used by solvers."""
from collections.abc import Mapping
from math import isclose
from typing import Annotated, Literal

from pydantic import Field, StrictFloat, StrictInt

from copycat.physics.axle import AxlePlan
from copycat.motion import Record, one_contact_change

Index = Annotated[StrictInt, Field(ge=0)]
Number = StrictFloat
Positive = Annotated[Number, Field(gt=0)]
Side = Literal["R", "L"]
Phase = Literal["normal", "return", "throw"]
XY = tuple[Number, Number]
XYZ = tuple[Number, Number, Number]
Evidence = Annotated[str, Field(pattern=r"\S")]
HAND = {f"{side}{i}" for side in "LR" for i in range(21)}
PINS = HAND | {"Y0"}


class Observation(Record):
    frame: Index
    status: Literal["visible", "partial", "uncertain", "not_visible"]
    lines: list[Annotated[list[XY], Field(min_length=2)]]
    limit: Positive | None = None
    masks: list[tuple[Number, Number, Positive]] | None = None


class ReleaseGuide(Record):
    type: Literal["releaseGuide"]
    anchor: str = Field(pattern=r"^([LR]([0-9]|1[0-9]|20)|Y0)$")


class RouteKey(Record):
    startFrame: Index
    nodes: list[Annotated[str, Field(pattern=r"^[^~\s]\S*$")] | ReleaseGuide] = Field(min_length=2, max_length=64)


class DepthKey(Record):
    frame: Index
    shoulderYawDeg: Number
    rightZ: Number
    leftZ: Number
    ballZ: Number


class StepKey(Record):
    startFrame: Index
    title: str = Field(min_length=1, max_length=64)
    note: str = Field(min_length=1, max_length=300)


class PhaseKey(Record):
    endFrame: Index
    phase: Phase
    woundM: Number


class FingerPose(Record):
    digit: str
    evidence: Evidence
    keys: list[tuple[Index, XYZ, XYZ, XYZ, XYZ]]


class FingerReturn(Record):
    start: Index
    end: Index
    joint: str
    side: Literal[-1, 1]
    evidence: Evidence


class ArmTransfer(Record):
    start: Index
    lift: Index
    contact: Index
    release: Index


class CalibrationSpec(Record):
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    name: str = Field(min_length=1, max_length=120)
    division: Literal["1A"]
    hand: Side
    fps: Positive = Field(le=240)
    pixelsPerMeter: Positive
    cordLength: Positive
    axle: AxlePlan
    observations: list[Observation]
    ball: list[tuple[Number, Number, Annotated[Number, Field(ge=0, le=1)]]] = Field(
        min_length=2, max_length=18001, description="逐帧 [x 像素, y 像素, 置信度]")
    grips: list[tuple[Index, Number, Number, Number, Number]] = Field(
        min_length=1, description="[帧, 右 x, 右 y, 左 x, 左 y]，单位像素")
    depth: list[DepthKey] = Field(min_length=1)
    routes: list[RouteKey] = Field(min_length=1)
    steps: list[StepKey] = Field(min_length=1, max_length=200)
    phases: list[PhaseKey] = Field(default_factory=lambda: [PhaseKey(endFrame=0, phase="normal", woundM=0)], min_length=1)
    guides: dict[str, list[tuple[Index, Number, Number]]] = {}
    curves: list[str] = []
    traced: list[tuple[Index, Index, Positive]] = []
    paired: list[tuple[Index, Index]] = []
    guideDepthMm: list[tuple[Index, dict[str, Number]]] = []
    behind: list[tuple[Index, Index, Side]] = []
    armSide: list[tuple[Index, Index, XYZ, Number]] = []
    armContact: list[tuple[Index, Annotated[Number, Field(ge=0, le=1)], Number]] | None = None
    armTransfers: list[ArmTransfer] = []
    fingerReturns: list[FingerReturn] = []
    fingerPoses: list[FingerPose] = []
    handYaw: dict[Side, list[tuple[Index, Number]]] = {}
    elbows: dict[Side, list[tuple[Index, Number, Number, Number]]] = {}

    def solver_input(self):
        data = self.model_dump(mode="json", exclude_none=True)
        data["routes"] = [(r.startFrame, [node if isinstance(node, str) else "~"+node.anchor
                                          for node in r.nodes]) for r in self.routes]
        data["depth"] = [[r.frame, r.shoulderYawDeg, r.rightZ, r.leftZ, r.ballZ] for r in self.depth]
        data["phases"] = [[r.endFrame, r.phase, r.woundM] for r in self.phases]
        data["steps"] = [[r.startFrame, r.title, r.note] for r in self.steps]
        return data


def check_keys(name, rows, count, *, from_zero=False):
    if not rows or (from_zero and rows[0][0] != 0):
        raise ValueError(f"{name} 关键帧不能为空" + ("且必须从第 0 帧开始" if from_zero else ""))
    last = -1
    for row in rows:
        if not last < row[0] < count:
            raise ValueError(f"{name} 第 {row[0]} 帧重复、乱序或越界")
        last = row[0]


def compact_routes(keys):
    """Remove only consecutive identical routes, preserving every material visit."""
    result = []
    for i, nodes in keys:
        if not result or result[-1][1] != nodes:
            result.append((i, nodes))
    return result


class RopePlan:
    def __init__(self, spec, count):
        from copycat.physics.cord import phase_schedule

        check_keys("routes", spec["routes"], count, from_zero=True)
        keys = compact_routes(spec["routes"])
        self.routes = []
        for (start, nodes), (stop, _) in zip(keys, keys[1:]+[(count, None)]):
            self.routes.extend([nodes] * (stop-start))
        self.tags, self.wound = phase_schedule(range(count), 0, spec["cordLength"], spec)
        self.budgets = spec["cordLength"] - self.wound
        self.traced = {}
        for start, end, pixels in spec.get("traced", []):
            if not 0 <= start <= end < count or pixels <= 0:
                raise ValueError("无效的实测绳路范围或像素容差")
            for i in range(start, end+1):
                if i in self.traced:
                    raise ValueError(f"第 {i} 帧实测绳路重叠")
                self.traced[i] = pixels / spec["pixelsPerMeter"]
        self.offsets = dict(spec.get("guideDepthMm", []))
        if not self.offsets.keys() <= self.traced.keys():
            raise ValueError("球槽导向点深度需在实测绳路范围内")
        self.transfers = set()
        for e in spec.get("armTransfers", []):
            if not 0 <= e["start"] < e["lift"] < e["contact"] < e["release"] < count:
                raise ValueError("绕臂标定应依次为开始、提绳、触轴、脱臂")
            for i in range(e["start"], e["release"]+1):
                other = "L" if spec["hand"] == "R" else "R"
                mid = "arm" if i < e["contact"] else "Y0"
                if (i in self.transfers or i in self.traced or
                        self.routes[i] != [spec["hand"]+"10", mid, other+"7", "Y0"]):
                    raise ValueError(f"第 {i} 帧绳路与绕臂标定冲突")
                self.transfers.add(i)
        self.returns = {}
        for event in spec.get("fingerReturns", []):
            start, end, joint = event["start"], event["end"], event["joint"]
            if (not 0 <= start <= end < count or joint not in HAND or joint[1:] == "0"
                    or event["side"] not in (-1, 1) or not event["evidence"].strip()):
                raise ValueError("请指定有效的绕指回股区间、关节和画面依据")
            for i in range(start, end+1):
                route = self.routes[i]
                if i in self.traced or i in self.returns or i in self.transfers:
                    raise ValueError("绕指回股不能覆盖实测绳路、绕臂或其他回股区间")
                if ("arm" in route or len(route)<4 or route[-2] not in (joint, "~"+joint)
                        or route[-3]!="Y0" or route[-1]!="Y0"):
                    raise ValueError(f"第 {i} 帧的绳路与绕指回股标定不符")
                self.returns[i] = joint, event["side"]


class CalibrationPlan(Mapping):
    """Expose normalized input to existing numeric kernels and cache derived tracks."""
    def __init__(self, raw):
        from copycat.physics.fingers import finger_directions
        from copycat.checks.linecheck import validate_observations

        model = CalibrationSpec.model_validate(raw)
        s = self.data = model.solver_input()
        n = len(s["ball"])
        validate_observations(s, n)
        self.axle = model.axle
        self.axes = model.axle.track(n)
        for key in ("grips", "depth", "steps", "phases", "armContact", "guideDepthMm"):
            if key in s and (key != "guideDepthMm" or s[key]):
                check_keys(key, s[key], n, from_zero=key in ("steps", "phases"))
        for key in ("guides", "elbows", "handYaw"):
            for name, track in s[key].items():
                check_keys(f"{key}.{name}", track, n)
        for key in ("behind", "armSide"):
            for a,b,*_ in s[key]:
                if not a <= b < n:
                    raise ValueError(f"{key} 区间 {a}–{b} 越界或倒置")
        for (_, _, prior), (i, phase, wound) in zip(s["phases"], s["phases"][1:]):
            if ((phase == "normal" and wound != prior) or (phase == "throw" and wound > prior)
                    or (phase == "return" and wound < prior)):
                raise ValueError(f"第 {i} 帧卷绕量与 {phase} 状态冲突")
        self.rope = RopePlan(s, n)
        guides = set(s["guides"])
        for name in guides:
            if (not name or name.startswith("~") or name in PINS | {"Y1", "CW", "arm"}
                    or any(c.isspace() for c in name)):
                raise ValueError(f"导向点名称无效或与保留节点冲突 {name}")
        if not set(s["curves"]) <= guides:
            raise ValueError("curves 引用了未定义的导向点")
        prior = None
        for i, route in enumerate(self.rope.routes):
            if not 2 <= len(route) <= 64 or route[0] != model.hand+"10" or route[-1] != "Y0":
                raise ValueError(f"第 {i} 帧绳路长度或端点错误")
            for key in route:
                if (key not in PINS and key not in guides and not (key == "arm" and "armContact" in s)
                        and not (key.startswith("~") and key[1:] in PINS)):
                    raise ValueError(f"第 {i} 帧引用未知节点 {key}")
                if i in self.rope.traced and (key in s["curves"] or key == "arm" or key.startswith("~")):
                    raise ValueError(f"第 {i} 帧实测绳路含自动曲线、绕臂或释放点")
            if not self.rope.offsets.get(i, {}).keys() <= (guides & set(route)):
                raise ValueError(f"第 {i} 帧 guideDepthMm 引用了不在本帧的导向点")
            pins = [key for key in route[1:-1] if key in PINS]
            if prior is not None and not one_contact_change(prior, pins):
                raise ValueError(f"第 {i} 帧接触顺序跳变")
            prior = pins
        paths = [[[k for k in route if k in PINS]] for route in self.rope.routes]
        self.priors = {"L": [], "R": []}
        for i, k, direction in finger_directions(paths, s["fingerPoses"]):
            self.priors["L" if k<5 else "R"].append((i, k%5, direction))

    def check_timeline(self, plan):
        if plan.count != len(self.axes) or not isclose(self["fps"], plan.fps, abs_tol=1e-6):
            raise ValueError("标定帧数或采样帧率与原片不匹配")

    def __getitem__(self, key):
        return self.data[key]

    def __iter__(self):
        return iter(self.data)

    def __len__(self):
        return len(self.data)
