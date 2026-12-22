"""Validated video annotations and per-exposure plans used by solvers."""
from collections.abc import Mapping
from math import isclose
from typing import Annotated, Literal

from pydantic import TypeAdapter, Field, StrictFloat, StrictInt, model_validator

from copycat.physics.armcord import WRAP_SEGMENTS
from copycat.physics.axle import AxlePlan
from copycat.motion import (DIVISIONS, Division, FingerJoint, LengthMode, MotionName, Phase, Record, StepNote,
                            StepTitle, SupportSide, contact_id, one_contact_change)

Index = Annotated[StrictInt, Field(ge=0)]
Number = StrictFloat
Positive = Annotated[Number, Field(gt=0)]
Side = Literal["R", "L"]
XY = tuple[Number, Number]
XYZ = tuple[Number, Number, Number]
TrackScore = Annotated[Number, Field(ge=0, le=1)]
TrackSample = tuple[Number, Number, TrackScore]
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
        return node if node in PINS or node in ("CW", "arm") else None
    if isinstance(node, dict):
        return node.get("joint")
    return node.joint if isinstance(node, FingerSupport) else None


class RouteKey(Record):
    startFrame: Index
    ids: list[VisitId] | None = Field(None, description="按材料顺序标识端点、手指、球轴和 arm 的每次经过")
    nodes: list[RouteNode] = Field(min_length=2, max_length=64,
        description="按材料经过顺序标注。中间手指名简写为 along=0、side=auto 的表面支点")

    @model_validator(mode="after")
    def check_ends(self):
        if not isinstance(self.nodes[0], str) or not isinstance(self.nodes[-1], str):
            raise ValueError("支点和释放点只能出现在绳路两端之间")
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


class DepthOrder(Record):
    start: Index
    end: Index
    relativeTo: Literal["L", "R", "CW"] = Field(description="参照物为左、右握点或配重中心")
    side: Literal["front", "back"] = Field(description="球心相对参照物的深度，front 朝镜头（+Z）")
    minGapMm: Positive = Field(1., description="两点沿 Z 轴的最小间距，单位毫米")
    evidence: Evidence


class PairDepthOrder(DepthOrder):
    relativeTo: Literal["Y1"] = Field(description="以左手球 Y1 为参照，约束右手球 Y0 的前后位置")


class StepKey(Record):
    startFrame: Index
    title: StepTitle
    note: StepNote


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


def grip_joints(hand):
    return [side + ("10" if side == hand else "7") for side in "RL"]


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


class Kinematics(Record):
    name: MotionName
    axle: AxlePlan
    steps: list[StepKey] = Field(min_length=1, max_length=200)
    guides: dict[str, list[tuple[Index, Number, Number]]] = {}
    bodyWraps: dict[VisitId, Annotated[NeckWrap | ElbowWrap, Field(discriminator="type")]] = {}
    curves: list[str] = []
    handYaw: dict[Side, list[tuple[Index, Number]]] = {}
    elbows: dict[Side, list[tuple[Index, Number, Number, Number]]] = {}


class MaterialSettings(Record):
    pixelsPerMeter: Positive
    cordLength: Positive = Field(le=5, description="整根材料长度（米），包括卷绕量")
    lengthMode: LengthMode = "adaptive"
    paired: list[tuple[Index, Index]] = []


class CommonSpec(VideoClock, Kinematics, MaterialSettings):
    straightSpans: list[StraightSpan] = []
    depthOrder: list[DepthOrder] = []
    observations: list[Observation]
    ball: list[TrackSample] = Field(
        min_length=2, max_length=18001, description="逐帧 [x 像素, y 像素, 置信度]")
    grips: list[GripSample] = Field(
        min_length=1, description="[帧, 右 x, 右 y, 左 x, 左 y]，单位像素")
    phases: list[PhaseKey] = Field(default_factory=lambda: [PhaseKey(endFrame=0, phase="normal", woundM=0)], min_length=1)

    def solver_input(self):
        data = self.model_dump(mode="json", exclude_none=True)
        # Retain the full directives until compaction, including evidence-only edits.
        data["routes"] = [(r["startFrame"], r["nodes"], r.get("ids")) for r in data["routes"]]
        data["depth"] = [[r.frame, r.shoulderYawDeg, r.rightZ, r.leftZ, r.ballZ] for r in self.depth]
        data["phases"] = [[r.endFrame, r.phase, r.woundM] for r in self.phases]
        data["steps"] = [[r.startFrame, r.title, r.note] for r in self.steps]
        return data


class TiedGeometry(Record):
    guideDepthMm: list[tuple[Index, dict[str, Number]]] = []
    behind: list[tuple[Index, Index, Side]] = []
    armContact: list[tuple[Index, Annotated[Number, Field(ge=0, le=1)], Number]] | None = None
    armTransfers: list[ArmTransfer] = []
    fingerReturns: list[FingerReturn] = []
    fingerPoses: list[FingerPose] = []


class TiedLimits(Record):
    traced: list[tuple[Index, Index, Positive]] = []
    armSide: list[tuple[Index, Index, XYZ, Number]] = []


class CalibrationSpec(CommonSpec, TiedGeometry, TiedLimits):
    division: Literal["1A"]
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
    division: Literal["5A"]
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
                supports.append(dict(joint=node, along=0., side="auto"))
        elif node["type"] == "releaseGuide":
            route.append("~"+node["anchor"])
        else:
            route.append(node["joint"])
            supports.append({k:node[k] for k in ("joint", "along", "side")})
    return route, supports


class RopePlan:
    def __init__(self, spec, count):
        from copycat.physics.cord import phase_schedule

        check_keys("routes", spec["routes"], count, from_zero=True)
        keys = compact_routes(spec["routes"])
        self.routes = []
        self.supports = []
        self.support_ids = []
        previous = {}
        for (start, nodes, ids), (stop, _, _) in zip(keys, keys[1:]+[(count, None, None)]):
            route, supports = split_route(nodes)
            names = None
            current = {}
            if ids:
                refs = [ref for node in nodes if (ref := visit_ref(node)) is not None]
                # The permanent axle/tie and a later visit to the same object
                # cannot exchange identities, even when their labels coincide.
                current = {name: (contact_id(ref), i==0, i==len(ids)-1)
                           for i,(name,ref) in enumerate(zip(ids,refs,strict=True))}
                before = [(k,v) for k,v in previous.items() if k in current]
                after = [(k,v) for k,v in current.items() if k in previous]
                if before != after:
                    raise ValueError(f"第 {start} 帧持续经过的 id 换指、换端或顺序改变")
                names = [name for name,ref in zip(ids[1:],refs[1:]) if ref in FINGERS]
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
                        or route[-3]!="Y0" or route[-1]!="Y0"):
                    raise ValueError(f"第 {i} 帧的绳路与绕指回股标定不符")
                self.returns[i] = joint, event["side"]
        self.straight = {}
        for mark in spec.get("straightSpans", []):
            a, b, span = mark["start"], mark["end"], mark["span"]
            if not a <= b < count:
                raise ValueError("直绳区间越界或倒置")
            for i in range(a, b+1):
                route = self.routes[i]
                pins = [j for j,k in enumerate(route) if k in PINS | {"CW"}]
                if (i in self.traced or i in self.transfers or i in self.returns
                        or route != self.routes[a] or span+1 >= len(pins)
                        or pins[span+1] != pins[span]+1 or route[pins[span]] == route[pins[span+1]]
                        or span in self.straight.get(i, set())):
                    raise ValueError(f"第 {i} 帧直绳股与路线、导向点或特殊约束冲突")
                self.straight.setdefault(i, set()).add(span)


class BoundPlan(Mapping):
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
        s = self.data = model.solver_input()
        n = len(s["ball"])
        validate_observations(s, n)
        self.fit_observations = [fit_observation(row) for row in s["observations"]]
        self.axle = model.axle
        self.axes = model.axle.track(n)
        for key in ("grips", "depth", "steps", "armContact"):
            if key in s:
                check_keys(key, s[key], n, from_zero=key=="steps")
        for key in ("guides", "elbows", "handYaw"):
            for name, track in s[key].items():
                check_keys(f"{key}.{name}", track, n)
        for key in ("behind", "armSide"):
            for a,b,*_ in s.get(key, []):
                if not a <= b < n:
                    raise ValueError(f"{key} 区间 {a}–{b} 越界或倒置")
        self.rope = RopePlan(s, n)
        if not self.rope.offsets.keys() <= self.rope.traced.keys():
            raise ValueError("球槽导向点深度需在实测绳路范围内")
        guides = set(s["guides"])
        wraps = set(s["bodyWraps"])
        if wraps & guides:
            raise ValueError("身体绕行与像素导向点不能同名")
        for name,wrap in s["bodyWraps"].items():
            if wrap["type"]=="neck":
                check_keys(f"bodyWraps.{name}.lift",wrap["lift"],n)
        for name in guides | wraps:
            check_guide_name(name)
        if not set(s["curves"]) <= guides:
            raise ValueError("curves 引用了未定义的导向点")
        freehand = DIVISIONS[s["division"]]["counterweight"]
        self.grip_indices = {joint[0]: int(joint[1:]) for joint in grip_joints(s.get("hand"))}
        self.bind_depth_order(model.depthOrder, n)
        root = "CW" if freehand else s["hand"]+"10"
        prior = None
        for i, route in enumerate(self.rope.routes):
            if route[0] != root or route[-1] != "Y0":
                raise ValueError(f"第 {i} 帧绳路长度或端点错误")
            if wraps.intersection(route):
                if sum("earCenterMm" in s["bodyWraps"][k] for k in wraps.intersection(route))>1:
                    raise ValueError(f"第 {i} 帧只能有一个双耳中点估计")
                if i in self.rope.traced or set(route) & set(s["curves"]):
                    raise ValueError(f"第 {i} 帧身体绕行不能与实测绳路或自动曲线混用")
                if len(route)+WRAP_SEGMENTS*sum(k in wraps for k in route)>64:
                    raise ValueError(f"第 {i} 帧身体绕行展开后超过 64 个节点")
            for key in route[1:-1]:
                if (key not in PINS and key not in guides and key not in wraps and not (key == "arm" and "armContact" in s)
                        and not (key.startswith("~") and key[1:] in RELEASE_ANCHORS)):
                    raise ValueError(f"第 {i} 帧引用未知节点 {key}")
                if i in self.rope.traced and (key in s["curves"] or key == "arm" or key.startswith("~")):
                    raise ValueError(f"第 {i} 帧实测绳路含自动曲线、绕臂或释放点")
            pins = [key for key in route[1:-1] if key in PINS]
            for j,hint in enumerate(s["observations"][i].get("lineHints", [])):
                if hint.get("span", 0) > len(pins):
                    raise ValueError(f"第 {i} 帧标线 {j} 的 span 超出本帧绳股范围")
            if prior is not None and not one_contact_change(prior, pins):
                raise ValueError(f"第 {i} 帧接触顺序跳变")
            prior = pins
        paths = [[[k for k in route if k in PINS]] for route in self.rope.routes]
        self.priors = {"L": [], "R": []}
        for i, k, direction in finger_directions(paths, s.get("fingerPoses", [])):
            self.priors["L" if k<5 else "R"].append((i, k%5, direction))


class PairedRoute(Record):
    startFrame: Index
    nodes: list[FingerSupport | VisitId] = Field(min_length=2, max_length=64)
    evidence: Evidence


class TiedTrack(Record):
    ball: list[TrackSample] = Field(min_length=2, max_length=18001)
    axle: AxlePlan
    cordLength: Positive = Field(le=5)
    phases: list[PhaseKey] = Field(min_length=1)
    routes: list[PairedRoute] = Field(min_length=1)
    guides: dict[VisitId, list[tuple[Index, Number, Number]]] = {}
    guideDepthMm: list[tuple[Index, dict[VisitId, Number]]] = Field(
        default_factory=list, description="每行给帧号和局部导向点相对本绳球心的深度差（毫米，正值朝镜头）。共享穿套点由两股共同求解")
    behind: list[tuple[Index, Index, Literal["L", "R", "head"]]] = []


class Interlock(Record):
    name: VisitId
    pixels: list[tuple[Index, Number, Number]] = Field(
        min_length=1, description="每行给帧号和两绳共同折返点的像素坐标。首末帧之间连续相扣，中间缺少观测或局部脱指时仍保持相扣")
    upperFront: Side = Field(description="上侧交点靠镜头的绳，按系绳手 R 或 L 标识")
    evidence: Evidence = Field(description="说明入套、保持及脱出的依据，注明遮挡期间的估计")


class PairedSpec(VideoClock):
    division: Division
    name: MotionName
    pixelsPerMeter: Positive
    lengthMode: LengthMode = "adaptive"
    grips: list[GripSample] = Field(min_length=1, description="帧号、R10 和 L10 的像素坐标")
    depth: list[tuple[Index, Number, Number, Number, Number, Number]] = Field(
        min_length=1, description="帧号、肩转角（度）、R10、L10、Y0、Y1 深度（米）")
    tracks: tuple[TiedTrack, TiedTrack] = Field(description="同一时钟，依次为 R10→Y0、L10→Y1")
    depthOrder: list[PairDepthOrder] = Field(default_factory=list, description="双球投影未相交时也生效的前后顺序")
    interlocks: list[Interlock] = Field(default_factory=list, description="明确的绳间穿套，普通投影交叉不填")
    steps: list[StepKey] = Field(min_length=1, max_length=200)


class PairedPlan(BoundPlan):
    """One shared rig. Each material path has its own clocked events and bearing."""
    def __init__(self, raw, *, length_mode=None, cord_lengths=None):
        model = PairedSpec.model_validate(raw)
        if not DIVISIONS[model.division].get("pairedCalibration"):
            raise ValueError("组别不支持双绳标定")
        n = len(model.tracks[0].ball)
        s = self.data = model.model_dump(mode="json")
        s["lengthMode"] = length_mode or model.lengthMode
        s["steps"] = [[r.startFrame, r.title, r.note] for r in model.steps]
        for key in ("grips", "depth", "steps"):
            check_keys(key, s[key], n, from_zero=key=="steps")
        self.ropes = []
        self.axes = list(zip(*(track.axle.track(n) for track in model.tracks), strict=True))
        self.grip_indices = {"R": 10, "L": 10}
        self.bind_depth_order(model.depthOrder, n)
        self.priors = {"R": [], "L": []}
        self.interlocks = [[] for _ in range(n)]
        for mark in s["interlocks"]:
            name = mark["name"]
            for track in s["tracks"]:
                if name in track["guides"]:
                    raise ValueError(f"绳间穿套点 {name} 重复或与局部导向点冲突")
                track["guides"][name] = mark["pixels"]
        for index, track in enumerate(s["tracks"]):
            if len(track["ball"]) != n:
                raise ValueError("两颗球的观测帧数不一致")
            if cord_lengths:
                track["cordLength"] = cord_lengths[index % len(cord_lengths)]
            for name, rows in track["guides"].items():
                check_guide_name(name)
                check_keys(name, rows, n)
            for a,b,_ in track["behind"]:
                if not a <= b < n:
                    raise ValueError("双球遮挡区间越界或倒置")
            track["phases"] = [(r["endFrame"], r["phase"], r["woundM"]) for r in track["phases"]]
            track["routes"] = [(r["startFrame"], r["nodes"], None) for r in track["routes"]]
            for start, nodes, _ in track["routes"]:
                if nodes[0] != ("R10", "L10")[index] or nodes[-1] != f"Y{index}":
                    raise ValueError(f"第 {start} 帧第 {index+1} 绳的端点错误")
            rope = RopePlan(track, n)
            for i,row in rope.offsets.items():
                if not row.keys() <= model.tracks[index].guides.keys():
                    raise ValueError(f"第 {i} 帧 guideDepthMm 不能单独指定共享穿套点的深度")
            prior = None
            for i, route in enumerate(rope.routes):
                pins = [k for k in route[1:-1] if k not in track["guides"]]
                if not set(pins) <= PINS | {"Y1"}:
                    raise ValueError(f"第 {i} 帧绳路含未知节点")
                if prior is not None and not one_contact_change(prior, pins):
                    raise ValueError(f"第 {i} 帧第 {index+1} 绳接触顺序跳变")
                prior = pins
            self.ropes.append(rope)
        for mark in s["interlocks"]:
            name, pixels = mark["name"], mark["pixels"]
            for i, routes in enumerate(zip(*(rope.routes for rope in self.ropes), strict=True)):
                active = pixels[0][0] <= i <= pixels[-1][0]
                if any(route.count(name) != int(active) for route in routes):
                    raise ValueError(f"第 {i} 帧穿套点 {name} 须在相扣区间各经过一次，区间外移除")
                if active:
                    self.interlocks[i].append(([route.index(name) for route in routes], mark["upperFront"]))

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
