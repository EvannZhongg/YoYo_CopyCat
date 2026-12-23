"""Validated video annotations and per-exposure plans used by solvers."""
from collections.abc import Mapping
from math import isclose
from typing import Annotated, Literal

from pydantic import TypeAdapter, Field, StrictFloat, StrictInt, model_validator

from copycat.physics.armcord import WRAP_SEGMENTS, WRIST_SEGMENTS
from copycat.physics.cord import INTERLOCK_PROFILE
from copycat.physics.axle import AxlePlan
from copycat.motion import (DIVISIONS, FingerJoint, LengthMode, MotionName, Phase, Record, StepNote,
                            StepTitle, SupportLayer, SupportSide, contact_id, cross_mount_runs,
                            one_contact_change, support_parameters, support_stacks)

CALIBRATED = tuple(k for k,v in DIVISIONS.items() if v["calibrationMode"])
LAYERED = tuple(k for k in CALIBRATED if DIVISIONS[k]["calibrationMode"] == "layered")
PAIRED = tuple(k for k in CALIBRATED if DIVISIONS[k]["calibrationMode"] == "paired")

Index = Annotated[StrictInt, Field(ge=0)]
Number = StrictFloat
Positive = Annotated[Number, Field(gt=0)]
Side = Literal["R", "L"]
XY = tuple[Number, Number]
XYZ = tuple[Number, Number, Number]
TrackScore = Annotated[Number, Field(ge=0, le=1)]
TrackSample = tuple[Number, Number, TrackScore]
BallTrack = Annotated[list[TrackSample], Field(min_length=2, max_length=18001,
    description="逐帧 [x 像素, y 像素, 置信度]")]
GuideTrack = list[tuple[Index, Number, Number]]
GripSample = tuple[Index, Number, Number, Number, Number]
Evidence = Annotated[str, Field(pattern=r"\S")]
VisitId = Annotated[str, Field(pattern=r"^\S{1,64}$")]
FINGERS = {f"{side}{i}" for side in "LR" for i in range(1,21)}
PINS = FINGERS | {"Y0"}
RELEASE_ANCHORS = PINS | {"L0", "R0"}


class FitPolicy(Record):
    use: Literal["fit", "review"] = Field("fit", description="fit 参与拟合，review 仅在验收时比较")
    weight: Annotated[Number, Field(gt=0, le=1)] | None = None


class LineHint(FitPolicy):
    between: tuple[VisitId, VisitId] | None = None
    span: Index | None = Field(None, description="从绳头起零基物理股序，不确定时省略")
    evidence: Evidence | None = None


class Observation(Record):
    frame: Index
    status: Literal["visible", "partial", "uncertain", "not_visible"]
    lines: list[Annotated[list[XY], Field(min_length=2)]]
    lineHints: list[LineHint] | None = None
    limit: Positive | None = None
    masks: list[tuple[Number, Number, Positive]] | None = None

    @model_validator(mode="after")
    def check_hints(self):
        if self.lineHints is not None:
            if len(self.lineHints) != len(self.lines):
                raise ValueError(f"第 {self.frame} 帧 lineHints 必须与 lines 一一对应")
            for j,hint in enumerate(self.lineHints):
                if hint.use == "review" and hint.weight is not None:
                    raise ValueError(f"第 {self.frame} 帧标线 {j} 仅供复核，不能指定拟合权重")
                if hint.span is not None and not hint.evidence:
                    raise ValueError(f"第 {self.frame} 帧标线 {j} 指定股序需提供 evidence")
        return self


class ReleaseGuide(Record):
    type: Literal["releaseGuide"]
    anchor: str = Field(pattern=r"^([LR]([0-9]|1[0-9]|20)|Y0)$")


class FingerSupport(Record):
    type: Literal["support"]
    joint: FingerJoint
    along: Number = Field(ge=0, le=1, description="从 joint 到同指下一关节的比例，指尖只取 0")
    side: SupportSide = Field(description="绕行指面，原片坐标 +X 向右、+Y 向上、+Z 朝镜头。遮挡不清用 auto")
    layer: SupportLayer
    evidence: Evidence = Field(description="注明帧号、接触依据和无法判断的细节")

    @model_validator(mode="after")
    def check_tip(self):
        if int(self.joint[1:]) % 4 == 0 and self.along != 0:
            raise ValueError(f"指尖 {self.joint} 的 along 必须为 0")
        return self


RouteNode = Annotated[str, Field(pattern=r"^[^~\s]\S*$")] | Annotated[
    ReleaseGuide | FingerSupport, Field(discriminator="type")]


def visit_ref(node):
    """Named arm contacts participate in editing, not in physical span numbering."""
    if isinstance(node, str):
        return node if node in PINS or node in ("CW", "arm", "FREE") else None
    if isinstance(node, dict):
        return node.get("joint")
    return node.joint if isinstance(node, FingerSupport) else None


class RouteKey(Record):
    startFrame: Index
    ids: list[VisitId] | None = Field(None, description="按材料顺序标识端点、手指、球轴和 arm 的每次经过")
    nodes: list[RouteNode] = Field(min_length=2, max_length=64,
        description="按材料经过顺序标注。中间手指名简写为 along=0、side=auto、layer=0 的表面支点")

    @model_validator(mode="after")
    def check_ends(self):
        if not isinstance(self.nodes[0], str) or isinstance(self.nodes[-1], ReleaseGuide):
            raise ValueError("绳头必须是固定引用，释放点只能在绳路两端之间")
        if self.ids is not None and (len(set(self.ids)) != len(self.ids)
                                     or len(self.ids) != sum(visit_ref(n) is not None for n in self.nodes)):
            raise ValueError(f"第 {self.startFrame} 帧 ids 必须与各次经过一一对应且互异")
        return self


class DepthKey(Record):
    frame: Index
    shoulderYawDeg: Number
    rightZ: Number
    leftZ: Number
    ballZ: Number


class DepthOrder[Reference](Record):
    start: Index
    end: Index
    relativeTo: Reference = Field(description="Y0 的深度参照物，按标定模式选用握点、配重或 Y1")
    side: Literal["front", "back"] = Field(description="球心相对参照物的深度，front 朝镜头（+Z）")
    minGapMm: Positive = Field(1., description="两点沿 Z 轴的最小间距，单位毫米")
    evidence: Evidence


GripDepthOrder = DepthOrder[Literal["L", "R", "CW"]]


class StepKey(Record):
    startFrame: Index
    title: StepTitle
    note: StepNote


Steps = Annotated[list[StepKey], Field(min_length=1, max_length=200)]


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
    joint: FingerJoint
    side: Literal[-1, 1]
    evidence: Evidence


class ArmTransfer(Record):
    start: Index
    lift: Index
    contact: Index
    release: Index


class StraightSpan(Record):
    start: Index
    end: Index
    span: Index = Field(description="从绳头起，相邻实际支点间的零基股序号")
    evidence: Evidence


class VideoClock(Record):
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    fps: Positive = Field(le=240)


def grip_joints(division, hand=None):
    spec = DIVISIONS[division]
    tied = "RL" if spec["count"] == 2 else hand
    if spec["counterweight"]:
        tied = ""
    return [side + ("10" if side in tied else "7") for side in "RL"]


class NeckWrap(Record):
    type: Literal["neck"]
    entry: Side = Field(description="按材料顺序进入后颈的一侧，L/R 随肩部转动")
    earCenterMm: XYZ | None = Field(None,description="落颈时双耳中点相对肩中心的毫米坐标，按躯干向左、向上、向前")
    lift: list[tuple[Index, TrackScore]] = Field(min_length=1, description="[帧, 高度]，0 后颈、0.5 后脑、1 头顶")
    evidence: Evidence


class ElbowWrap(Record):
    type: Literal["elbow"]
    side: Side
    entry: Literal["front","back"] = Field(description="按材料顺序，先经过朝镜头侧或背镜头侧")
    evidence: Evidence


class ThighWrap(Record):
    type: Literal["thigh"]
    side: Side
    entry: Side = Field(description="沿材料方向，先从身体哪侧进入大腿下方")
    along: TrackScore = Field(description="由髋至膝的位置比例")
    evidence: Evidence


class LegLift(Record):
    keys: list[tuple[Index, TrackScore, Number, Number, Number]] = Field(
        min_length=2, description="[帧, 抬腿权重, 水平朝向角, 大腿前摆角, 小腿前摆角]，单位度")
    evidence: Evidence


class ArmPose(Record):
    handYaw: dict[Side, list[tuple[Index, Number]]] = {}
    elbows: dict[Side, list[tuple[Index, Number, Number, Number]]] = {}


class Occlusion(Record):
    behind: list[tuple[Index, Index, Literal["L", "R", "head"]]] = []


class Kinematics(ArmPose, Occlusion):
    name: MotionName
    axle: AxlePlan
    steps: Steps
    guides: dict[VisitId, GuideTrack] = {}
    bodyWraps: dict[VisitId, Annotated[NeckWrap | ElbowWrap | ThighWrap, Field(discriminator="type")]] = {}
    legLifts: dict[Side, LegLift] = {}
    curves: list[str] = []


class MaterialSettings(Record):
    pixelsPerMeter: Positive
    cordLength: Positive = Field(le=5, description="整根材料长度（米），包括卷绕量")
    lengthMode: LengthMode = "adaptive"
    paired: list[tuple[Index, Index]] = []


class CommonSpec(VideoClock, Kinematics, MaterialSettings):
    straightSpans: list[StraightSpan] = []
    depthOrder: list[GripDepthOrder] = []
    observations: list[Observation]
    ball: BallTrack
    grips: list[GripSample] = Field(
        min_length=1, description="[帧, 右 x, 右 y, 左 x, 左 y]，单位像素")
    phases: list[PhaseKey] = Field(default_factory=lambda: [PhaseKey(endFrame=0, phase="normal", woundM=0)], min_length=1)

    def solver_input(self):
        data = self.model_dump(mode="json", exclude_none=True)
        data["depth"] = [[r.frame, r.shoulderYawDeg, r.rightZ, r.leftZ, r.ballZ] for r in self.depth]
        return data


class TiedGeometry(Record):
    guideDepthMm: list[tuple[Index, dict[str, Number]]] = Field(
        default_factory=list, description="逐帧相对球心的深度差（毫米，正值朝镜头）。实测区间标内部折点，非实测区间仅可标自由绳尾 FREE")
    armContact: list[tuple[Index, Annotated[Number, Field(ge=0, le=1)], Number]] | None = None
    armTransfers: list[ArmTransfer] = []
    fingerReturns: list[FingerReturn] = []
    fingerPoses: list[FingerPose] = []


class TiedLimits(Record):
    traced: list[tuple[Index, Index, Positive]] = []
    armSide: list[tuple[Index, Index, XYZ, Number]] = []


class CalibrationSpec(CommonSpec, TiedGeometry, TiedLimits):
    division: Literal[tuple(k for k in LAYERED if not DIVISIONS[k]["counterweight"])]
    depth: list[DepthKey] = Field(min_length=1)
    routes: list[RouteKey] = Field(min_length=1, description="按原片标注，全片以同一个 R10 或 L10 起绳")

    def solver_input(self):
        data = super().solver_input()
        root = self.routes[0].nodes[0]
        if root not in ("R10", "L10"):
            raise ValueError("首帧绳路须从 R10 或 L10 开始")
        data["hand"] = root[0]
        return data


class FreehandDepth(DepthKey):
    weightZ: Number


class FreehandSpec(CommonSpec):
    division: Literal[tuple(k for k in LAYERED if DIVISIONS[k]["counterweight"])]
    depth: list[FreehandDepth] = Field(min_length=1)
    routes: list[RouteKey] = Field(min_length=1, description="从 CW 到 Y0，手指均为可释放支点")
    weight: list[TrackSample] = Field(
        min_length=2, max_length=18001, description="逐帧配重 [x 像素, y 像素, 置信度]，遮挡估计为 0")

    def solver_input(self):
        if len(self.weight) != len(self.ball):
            raise ValueError("5A 配重与球心必须逐帧对应")
        data = super().solver_input()
        for row, key in zip(data["depth"], self.depth):
            row.append(key.weightZ)
        return data


CALIBRATIONS = TypeAdapter(Annotated[CalibrationSpec | FreehandSpec, Field(discriminator="division")])


def check_keys(name, rows, count, *, from_zero=False):
    if not rows or (from_zero and rows[0][0] != 0):
        raise ValueError(f"{name} 关键帧不能为空" + ("且必须从第 0 帧开始" if from_zero else ""))
    last = -1
    for row in rows:
        if not last < row[0] < count:
            raise ValueError(f"{name} 第 {row[0]} 帧重复、乱序或越界")
        last = row[0]


def check_guide_name(name):
    if (not name or name.startswith("~") or name in RELEASE_ANCHORS | {"Y1", "CW", "arm"}
            or any(c.isspace() for c in name)):
        raise ValueError(f"导向点名称无效或与保留节点冲突 {name}")


def route_pins(route):
    return [i for i, key in enumerate(route) if key in PINS or key in ("CW", "FREE")]


def compact_routes(keys):
    """Remove only consecutive identical routes, preserving every material visit."""
    result = []
    for key in keys:
        if not result or result[-1][1:] != key[1:]:
            result.append(key)
    return result


def split_route(nodes):
    """Separate topology from per-visit geometry. Do not merge repeated supports."""
    route, supports = [], []
    for i, node in enumerate(nodes):
        if isinstance(node, str):
            route.append(node)
            if i and node in FINGERS:
                supports.append(dict(joint=node, along=0., side="auto", layer=0))
        elif node["type"] == "releaseGuide":
            route.append("~"+node["anchor"])
        else:
            route.append(node["joint"])
            supports.append(support_parameters(node))
    return route, supports


class RopePlan:
    def __init__(self, spec, count, roots, index, *, free_end):
        from copycat.physics.cord import phase_schedule

        for name, rows in spec["guides"].items():
            check_guide_name(name)
            check_keys(f"guides.{name}", rows, count)
        self.behind = [set() for _ in range(count)]
        for start,end,side in spec.get("behind", []):
            if not start <= end < count:
                raise ValueError(f"behind 区间 {start}–{end} 越界或倒置")
            for row in self.behind[start:end+1]:
                row.add(side)
        axle = f"Y{index}"
        pins = FINGERS | {f"Y{k}" for k in range(len(roots))}
        known = pins | spec["guides"].keys() | spec.get("bodyWraps", {}).keys()
        if "armContact" in spec:
            known.add("arm")
        if "observations" in spec:
            known.update("~"+key for key in RELEASE_ANCHORS)
        prior = None
        check_keys("routes", spec["routes"], count, from_zero=True)
        keys = compact_routes(spec["routes"])
        self.routes = []
        self.supports = []
        self.support_ids = []
        previous = {}
        for (start, nodes, ids), (stop, _, _) in zip(keys, keys[1:]+[(count, None, None)]):
            route, supports = split_route(nodes)
            try:
                support_stacks(supports)
            except ValueError as exc:
                raise ValueError(f"第 {start} 帧第 {index+1} 绳 {exc}") from exc
            end = route[-1]
            valid_end = (end in FINGERS or end == "FREE" and end in spec["guides"]) if free_end else end == axle
            if nodes[0] != roots[index] or not valid_end:
                raise ValueError(f"第 {start} 帧第 {index+1} 绳的端点错误")
            for key in route[1:-1]:
                if key not in known or key == "FREE":
                    raise ValueError(f"第 {start} 帧引用未知节点 {key}")
            visits = slice(1, None if free_end else -1)
            contacts = [node for node,key in zip(nodes[visits],route[visits]) if key in pins]
            if prior is not None and not one_contact_change(prior, contacts):
                raise ValueError(f"第 {start} 帧第 {index+1} 绳接触顺序跳变")
            prior = contacts
            names = None
            current = {}
            if ids:
                refs = [node for node in nodes if visit_ref(node) is not None]
                # The permanent axle/tie and a later visit to the same object
                # cannot exchange identities, even when their labels coincide.
                current = {name: (contact_id(ref), i==0, not free_end and i==len(ids)-1)
                           for i,(name,ref) in enumerate(zip(ids,refs,strict=True))}
                before = [(k,v) for k,v in previous.items() if k in current]
                after = [(k,v) for k,v in current.items() if k in previous]
                if before != after:
                    raise ValueError(f"第 {start} 帧持续经过的 id 换指、换层、换端或顺序改变")
                names = [name for name,ref in zip(ids[1:],refs[1:]) if visit_ref(ref) in FINGERS]
            previous = current
            self.routes.extend([route] * (stop-start))
            self.supports.extend([supports] * (stop-start))
            self.support_ids.extend([names] * (stop-start))
        self.tags, self.wound = phase_schedule(range(count), 0, spec["cordLength"], spec)
        self.budgets = spec["cordLength"] - self.wound
        self.traced = {}
        for start, end, pixels in spec.get("traced", []):
            if not start <= end < count:
                raise ValueError("无效的实测绳路范围或像素容差")
            for i in range(start, end+1):
                if i in self.traced:
                    raise ValueError(f"第 {i} 帧实测绳路重叠")
                self.traced[i] = pixels / spec["pixelsPerMeter"]
        offsets = spec.get("guideDepthMm", [])
        if offsets:
            check_keys("guideDepthMm", offsets, count)
        self.offsets = dict(offsets)
        for i, row in self.offsets.items():
            if not row.keys() <= (set(spec["guides"]) & set(self.routes[i])):
                raise ValueError(f"第 {i} 帧 guideDepthMm 引用了不在本帧的导向点")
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
            if (not 0 <= start <= end < count or joint not in FINGERS
                    or event["side"] not in (-1, 1) or not event["evidence"].strip()):
                raise ValueError("请指定有效的绕指回股区间、关节和画面依据")
            for i in range(start, end+1):
                route = self.routes[i]
                if i in self.traced or i in self.returns or i in self.transfers:
                    raise ValueError("绕指回股不能覆盖实测绳路、绕臂或其他回股区间")
                if ("arm" in route or len(route)<4 or route[-2] not in (joint, "~"+joint)
                        or route[-3]!=axle or route[-1]!=axle):
                    raise ValueError(f"第 {i} 帧的绳路与绕指回股标定不符")
                self.returns[i] = joint, event["side"]
        self.straight = {}
        for mark in spec.get("straightSpans", []):
            a, b, span = mark["start"], mark["end"], mark["span"]
            if not a <= b < count:
                raise ValueError("直绳区间越界或倒置")
            for i in range(a, b+1):
                route = self.routes[i]
                pins = route_pins(route)
                if (i in self.traced or i in self.transfers or i in self.returns
                        or route != self.routes[a] or span+1 >= len(pins)
                        or pins[span+1] != pins[span]+1 or route[pins[span]] == route[pins[span+1]]
                        or span in self.straight.get(i, set())):
                    raise ValueError(f"第 {i} 帧直绳股与路线、导向点或特殊约束冲突")
                self.straight.setdefault(i, set()).add(span)


class BoundPlan(Mapping):
    def __init__(self, model, data):
        self.data = data
        self.tracks = data.get("tracks", [data])
        self.axles = [t.axle for t in model.tracks] if "tracks" in data else [model.axle]
        n = len(self.tracks[0]["ball"])
        if any(len(track["ball"]) != n for track in self.tracks):
            raise ValueError("各球的观测帧数不一致")
        self.axes = list(zip(*(axle.track(n) for axle in self.axles), strict=True))
        data["steps"] = [[r.startFrame, r.title, r.note] for r in model.steps]
        for key in ("grips", "depth", "steps"):
            check_keys(key, data[key], n, from_zero=key=="steps")
        for key in ("elbows", "handYaw"):
            for name, track in data[key].items():
                check_keys(f"{key}.{name}", track, n)
        joints = grip_joints(model.division, data.get("hand"))
        self.grip_indices = {joint[0]:int(joint[1:]) for joint in joints}
        self.priors = {"R": [], "L": []}
        self.bind_depth_order(model.depthOrder, n)
        roots = joints
        if DIVISIONS[model.division]["counterweight"]:
            roots = ["CW"]
        elif "hand" in data:
            roots = [data["hand"]+"10"]
        self.ropes = []
        for k,track in enumerate(self.tracks):
            track["phases"] = [(r["endFrame"], r["phase"], r["woundM"]) for r in track["phases"]]
            track["routes"] = [(r["startFrame"], r["nodes"], r.get("ids")) for r in track["routes"]]
            self.ropes.append(RopePlan(track, n, roots, k, free_end=DIVISIONS[model.division]["freeEnd"]))

    def bind_depth_order(self, marks, n):
        self.depth_order = {}
        for mark in marks:
            key = mark.relativeTo
            if key == "CW" and not DIVISIONS[self["division"]]["counterweight"]:
                raise ValueError("depthOrder 的 CW 只能用于有配重的组别")
            if not mark.start <= mark.end < n:
                raise ValueError(f"depthOrder 区间 {mark.start}–{mark.end} 越界或倒置")
            gap = mark.minGapMm / 1000
            for i in range(mark.start, mark.end+1):
                orders = self.depth_order.setdefault(i, {})
                if key in orders:
                    raise ValueError(f"第 {i} 帧 depthOrder 对 {key} 的标注重叠")
                orders[key] = gap if mark.side == "front" else -gap

    def check_timeline(self, plan):
        if plan.count != len(self.axes) or not isclose(self["fps"], plan.fps, abs_tol=1e-6):
            raise ValueError("标定帧数或采样帧率与原片不匹配")

    def __getitem__(self, key):
        return self.data[key]

    def __iter__(self):
        return iter(self.data)

    def __len__(self):
        return len(self.data)


class CalibrationPlan(BoundPlan):
    """Expose normalized input to existing numeric kernels and cache derived tracks."""
    def __init__(self, raw):
        from copycat.physics.fingers import finger_directions
        from copycat.checks.linecheck import fit_observation, validate_observations

        model = CALIBRATIONS.validate_python(raw)
        s = model.solver_input()
        super().__init__(model, s)
        n = len(self.axes)
        validate_observations(s, n)
        self.fit_observations = [fit_observation(row) for row in s["observations"]]
        if "armContact" in s:
            check_keys("armContact", s["armContact"], n)
        for a,b,*_ in s.get("armSide", []):
            if not a <= b < n:
                raise ValueError(f"armSide 区间 {a}–{b} 越界或倒置")
        self.rope, = self.ropes
        for side, lift in s["legLifts"].items():
            check_keys(f"legLifts.{side}", lift["keys"], n)
        for i, offsets in self.rope.offsets.items():
            if i in self.rope.traced:
                if "FREE" in offsets:
                    raise ValueError(f"第 {i} 帧实测绳路不能调整固定绳尾深度")
            elif set(offsets) != {"FREE"}:
                raise ValueError("除自由绳尾 FREE 外，球槽导向点深度需在实测绳路范围内")
        guides = set(s["guides"])
        wraps = set(s["bodyWraps"])
        if "FREE" in wraps or "FREE" in s["curves"] or (
                "FREE" in guides and not DIVISIONS[model.division]["freeEnd"]):
            raise ValueError("FREE 仅用于离绳路线末端的像素导向点")
        if wraps & guides:
            raise ValueError("身体绕行与像素导向点不能同名")
        for name,wrap in s["bodyWraps"].items():
            if wrap["type"]=="neck":
                check_keys(f"bodyWraps.{name}.lift",wrap["lift"],n)
        for name in wraps:
            check_guide_name(name)
        if not set(s["curves"]) <= guides:
            raise ValueError("curves 引用了未定义的导向点")
        for i, route in enumerate(self.rope.routes):
            if wraps.intersection(route):
                if sum("earCenterMm" in s["bodyWraps"][k] for k in wraps.intersection(route))>1:
                    raise ValueError(f"第 {i} 帧只能有一个双耳中点估计")
                if i in self.rope.traced or set(route) & set(s["curves"]):
                    raise ValueError(f"第 {i} 帧身体绕行不能与实测绳路或自动曲线混用")
                if len(route)+WRAP_SEGMENTS*sum(k in wraps for k in route)>64:
                    raise ValueError(f"第 {i} 帧身体绕行展开后超过 64 个节点")
            for key in route[1:-1]:
                if i in self.rope.traced and (key in s["curves"] or key == "arm" or key.startswith("~")):
                    raise ValueError(f"第 {i} 帧实测绳路含自动曲线、绕臂或释放点")
            pins = [key for key in route[1:-1] if key in PINS]
            for j,hint in enumerate(s["observations"][i].get("lineHints", [])):
                if hint.get("span", 0) > len(pins):
                    raise ValueError(f"第 {i} 帧标线 {j} 的 span 超出本帧绳股范围")
        paths = [[[k for k in route if k in PINS]] for route in self.rope.routes]
        for i, k, direction in finger_directions(paths, s.get("fingerPoses", [])):
            self.priors["L" if k<5 else "R"].append((i, k%5, direction))


class PairedRoute(Record):
    startFrame: Index
    nodes: list[FingerSupport | VisitId] = Field(min_length=2, max_length=64)
    evidence: Evidence


class WristWrap(Record):
    type: Literal["wrist"]
    side: Side
    keys: list[tuple[Index, TrackScore, Number, Number]] = Field(min_length=1,
        description="[帧, 从腕到肘的比例, 入绳角, 出绳角]。上方向叉乘肘至腕向量为零度，绕肘至腕轴按右手定则连续展开角度")
    evidence: Evidence

    @model_validator(mode="after")
    def check_sweep(self):
        direction = self.keys[0][3]-self.keys[0][2]
        for i,_,a,b in self.keys:
            if not 0 < abs(b-a) < 360 or direction*(b-a)<=0:
                raise ValueError(f"第 {i} 帧绕腕包角须同向且大于零、小于一圈")
        return self


class TiedTrack(Occlusion):
    ball: BallTrack
    axle: AxlePlan
    cordLength: Positive = Field(le=5)
    phases: list[PhaseKey] = Field(min_length=1)
    routes: list[PairedRoute] = Field(min_length=1)
    fingerReturns: list[FingerReturn] = Field(
        default_factory=list, description="本球轴经手指折返本球轴的双股区间，按本轨迹独立标记")
    guides: dict[VisitId, GuideTrack] = {}
    bodyWraps: dict[VisitId, WristWrap] = {}
    guideDepthMm: list[tuple[Index, dict[VisitId, Number]]] = Field(
        default_factory=list, description="每行给帧号和局部导向点相对本绳球心的深度差（毫米，正值朝镜头）。共享穿套点由两股共同求解")


class Interlock(Record):
    name: VisitId
    pixels: GuideTrack = Field(
        min_length=1, description="每行给帧号和两绳共同折返点的像素坐标。首末帧之间连续相扣，中间缺少观测或局部脱指时仍保持相扣")
    upperFront: Side = Field(description="上侧交点靠镜头的绳，按系绳手 R 或 L 标识")
    evidence: Evidence = Field(description="说明入套、保持及脱出的依据，注明遮挡期间的估计")


class CrossMount(Record):
    start: Index = Field(description="球间跨轴短股首次成立的帧，含本帧")
    end: Index = Field(description="仍有跨轴短股的末帧，含本帧")
    evidence: Evidence = Field(description="说明两球间短股的形成、保持、换股及脱出依据，注明遮挡和推断")


class PairedSpec(VideoClock, ArmPose):
    division: Literal[PAIRED]
    name: MotionName
    pixelsPerMeter: Positive
    lengthMode: LengthMode = "adaptive"
    grips: list[GripSample] = Field(min_length=1, description="帧号、R10 和 L10 的像素坐标")
    depth: list[tuple[Index, Number, Number, Number, Number, Number]] = Field(
        min_length=1, description="帧号、肩转角（度）、R10、L10、Y0、Y1 深度（米）")
    tracks: tuple[TiedTrack, TiedTrack] = Field(description="同一时钟，依次为 R10→Y0、L10→Y1")
    depthOrder: list[DepthOrder[Literal["Y1"]]] = Field(default_factory=list, description="双球投影未相交时也生效的前后顺序")
    interlocks: list[Interlock] = Field(default_factory=list, description="明确的绳间穿套，普通投影交叉不填")
    crossMounts: list[CrossMount] = Field(default_factory=list,
        description="连续跨轴区间。每帧至少一绳经过对方球轴，换股须有共同承接帧。区间外禁止跨轴")
    steps: Steps


class PairedPlan(BoundPlan):
    """One shared rig. Each material path has its own clocked events and bearing."""
    def __init__(self, raw, *, length_mode=None, cord_lengths=None):
        model = PairedSpec.model_validate(raw)
        n = len(model.tracks[0].ball)
        s = model.model_dump(mode="json")
        s["lengthMode"] = length_mode or model.lengthMode
        self.interlocks = [[] for _ in range(n)]
        for mark in s["interlocks"]:
            name = mark["name"]
            for track in s["tracks"]:
                if name in track["guides"]:
                    raise ValueError(f"绳间穿套点 {name} 重复或与局部导向点冲突")
                track["guides"][name] = mark["pixels"]
        if cord_lengths:
            for index, track in enumerate(s["tracks"]):
                track["cordLength"] = cord_lengths[index % len(cord_lengths)]
        super().__init__(model, s)
        shared = {mark.name for mark in model.interlocks}
        for rope, track in zip(self.ropes, model.tracks, strict=True):
            for name,wrap in track.bodyWraps.items():
                check_guide_name(name)
                check_keys(f"bodyWraps.{name}.keys",wrap.keys,n)
                if name in track.guides or name in shared:
                    raise ValueError(f"绕腕点 {name} 与导向点或穿套点同名")
            for i,route in enumerate(rope.routes):
                extra = WRIST_SEGMENTS*sum(k in track.bodyWraps for k in route)
                extra += (len(INTERLOCK_PROFILE)-1)*sum(k in shared for k in route)
                if len(route)+extra>64:
                    raise ValueError(f"第 {i} 帧绕腕或穿套展开后超过 64 个节点")
            for i,row in rope.offsets.items():
                if not row.keys() <= track.guides.keys():
                    raise ValueError(f"第 {i} 帧 guideDepthMm 不能单独指定共享穿套点的深度")
        routes = zip(*(rope.routes for rope in self.ropes), strict=True)
        self.cross_mount_runs = cross_mount_runs(routes)
        # The observed hold and each cord's route answer different questions.
        # At every transition one material visit must survive interpolation.
        held = [False]*n
        last = -2
        for mark in model.crossMounts:
            if not last+1 < mark.start <= mark.end < n:
                raise ValueError(f"第 {mark.start} 帧跨轴区间越界、乱序、重叠或未分开，连续跨轴应合为一段")
            held[mark.start:mark.end+1] = [True]*(mark.end-mark.start+1)
            last = mark.end
        previous = []
        for run in self.cross_mount_runs:
            start, cords = run["startFrame"], run["cords"]
            for i in range(start, run["endFrame"]+1):
                if held[i] and not cords:
                    raise ValueError(f"第 {i} 帧跨轴短股中断，核对两根绳的对方球轴支点或标明实际脱出区间")
                if cords and not held[i]:
                    raise ValueError(f"第 {i} 帧经过对方球轴，须在 crossMounts 标明跨轴区间及依据")
            if previous and cords and set(previous).isdisjoint(cords):
                raise ValueError(f"第 {start} 帧跨轴换股没有共同支点，须先接入再脱出或标明实际松脱")
            previous = cords
        for mark in s["interlocks"]:
            name, pixels = mark["name"], mark["pixels"]
            for i, routes in enumerate(zip(*(rope.routes for rope in self.ropes), strict=True)):
                active = pixels[0][0] <= i <= pixels[-1][0]
                if any(route.count(name) != int(active) for route in routes):
                    raise ValueError(f"第 {i} 帧穿套点 {name} 须在相扣区间各经过一次，区间外移除")
                if active:
                    stations = []
                    for route,track in zip(routes,model.tracks,strict=True):
                        j = route.index(name)
                        stations.append(j+WRIST_SEGMENTS*sum(k in track.bodyWraps for k in route[:j]))
                    self.interlocks[i].append((stations, mark["upperFront"]))

    def interlock_gaps(self):
        """Inclusive unbound intervals between holds for review, excluding lead-in and tail."""
        gaps = []
        last = None
        for i, active in enumerate(self.interlocks):
            if active:
                if last is not None and i > last + 1:
                    gaps.append(dict(startFrame=last+1, endFrame=i-1))
                last = i
        return gaps
