"""Shared contract for local inference, external agents and the viewer."""
import json
from math import dist, floor, isfinite
import hashlib
import zipfile
from pathlib import Path
from typing import Annotated, Literal
from typing_extensions import TypedDict
from functools import cached_property
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
CATALOG = json.loads((MODELS / "manifest.json").read_text("utf8"))
DIVISIONS = CATALOG["divisions"]
RIG = CATALOG["rig"]
GEOMETRY = CATALOG["geometry"]
CORD_RADIUS = CATALOG["cordDiameterMm"]/2000


def weights():
    spec = CATALOG["pose"]
    path = MODELS / spec["file"]
    if not path.exists():
        if not (MODELS / spec["archive"]).is_file():
            raise ValueError("缺少推理模型，请将 end2end.onnx 或 rtmw.zip 放入 models 目录")
        with zipfile.ZipFile(MODELS / spec["archive"]) as archive:
            data = archive.read(spec["file"])
        if hashlib.sha256(data).hexdigest() != spec["sha256"]:
            raise ValueError("模型压缩包校验失败")
        path.write_bytes(data)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != spec["sha256"]:
            raise ValueError("模型校验失败，请检查 models/manifest.json")
    return path


Division = Literal["1A", "2A", "3A", "4A", "5A"]


def ball_profile(division: Division):
    return CATALOG["profiles"][DIVISIONS[division]["profile"]]


def resolve_node(body_left, body_right, balls, weight, key):
    """Resolve one protocol node for both model instances and solver arrays."""
    if isinstance(key, dict):
        return key["point"]
    if not isinstance(key, str):
        return key
    if key == "CW":
        return weight
    index = int(key[1:])
    if key[0] == "Y":
        return balls[index]
    if key[0] not in ("L", "R"):
        raise ValueError(f"未知节点 {key}")
    return (body_left if key[0] == "L" else body_right)[index]


def reference(node):
    """Material route label, independent of the solved contact position."""
    if isinstance(node, dict):
        return node["joint"]
    return node if isinstance(node, str) else None


def contact_id(node):
    """Sliding past a knuckle keeps the digit and radial layer unchanged."""
    key = reference(node)
    if key[0] in "LR" and key[1:].isdigit():
        return key[0], (int(key[1:])-1)//4, node["layer"] if isinstance(node,dict) else 0
    return key


def inserted_contacts(before,after):
    """Possible indices of one new visit, in ordered contact-id sequences."""
    if len(after)!=len(before)+1:
        return []
    return [i for i in range(len(after)) if after[:i]+after[i+1:]==before]


def one_contact_change(a,b):
    """One pickup or one release, preserving the order of all other contacts."""
    a,b = list(map(contact_id,a)),list(map(contact_id,b))
    if a==b:
        return True
    if len(a)>len(b):
        a,b = b,a
    return bool(inserted_contacts(a,b))


def cross_mount_runs(paths):
    """Partition the paired clock by which cords visit the opposite bearing."""
    runs = []
    for i, pair in enumerate(paths):
        cords = [k for k, path in enumerate(pair) if f"Y{1-k}" in path[1:-1]]
        if runs and cords == runs[-1]["cords"]:
            runs[-1]["endFrame"] = i
        else:
            runs.append(dict(startFrame=i, endFrame=i, cords=cords))
    return runs


Coord = Annotated[float, Field(ge=-5, le=5)]
Point = tuple[Coord, Coord, Coord]
Hand = Annotated[list[Point], Field(min_length=21, max_length=21)]
Anchor = Annotated[str, Field(pattern=r"^([LR]10|Y[01]|CW)$")]
FingerJoint = Annotated[str, Field(pattern=r"^[LR]([1-9]|1[0-9]|20)$")]
SupportSide = Literal["auto", "left", "right", "up", "down", "front", "back"]
SupportLayer = Annotated[int, Field(ge=0, strict=True, description="0 直接贴指，每增加一层沿同一法线外移一个绳径")]


class SurfaceSupport(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid")
    joint: FingerJoint
    along: Annotated[float, Field(ge=0, le=1, strict=True)]
    side: SupportSide
    layer: SupportLayer
    point: Point


def support_parameters(node):
    """The author and the solved motion share these per-visit parameters."""
    return {k:node[k] for k in ("joint","along","side","layer")}


def support_stacks(supports):
    """Group indices in radial order, independent of traversal order.

    Plain visits can use different normals at the same station. An explicit
    outer layer needs a unique backing strand at each smaller radius.
    """
    groups = {}
    for i, node in enumerate(supports):
        key = node["joint"], node["along"], node["side"]
        groups.setdefault(key, []).append(i)
    stacks = []
    for (joint, along, side), group in groups.items():
        if not any(supports[i]["layer"] for i in group):
            continue
        group.sort(key=lambda i:supports[i]["layer"])
        if any(supports[i]["layer"] != layer for layer,i in enumerate(group)):
            raise ValueError(f"{joint} along={along} side={side} 叠层 layer 须从 0 连续且不重复")
        stacks.append(group)
    return stacks


# The extra space is for the exterior arcs inserted between authored nodes.
Cord = Annotated[list[Anchor | SurfaceSupport | Point], Field(min_length=2, max_length=256)]
Score = Annotated[float, Field(ge=0, le=1)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


MotionName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
StepTitle = Annotated[str, Field(min_length=1, max_length=64)]
StepNote = Annotated[str, Field(min_length=1, max_length=300)]
Phase = Literal["normal", "throw", "return"]
LengthMode = Literal["adaptive", "fixed"]


class Step(Record):
    t: float = Field(ge=0)
    title: StepTitle
    note: StepNote


class FrameData(Record):
    body: list[Point] = Field(min_length=17, max_length=17)
    balls: list[Point] = Field(min_length=1, max_length=2)
    strings: list[Cord] = Field(min_length=1, max_length=2)
    weight: Point | None = None
    weightConfidence: Score | None = None
    confidence: list[Score] | None = None
    phase: list[Phase] | None = Field(None, description="按绳序，省略沿用上一帧，首次声明前视作 normal")
    wound: list[Annotated[float, Field(ge=0,le=5)]] | None = Field(None, description="轴上卷绕米数。如使用，首帧必填，省略沿用上一帧")
    unresolved: list[Annotated[float, Field(ge=0, le=5)]] | None = Field(
        None, description="按画面求解时，每根绳放出预算中未被三维折线解释的米数。逐帧给出，不继承")


class Frame(FrameData):
    t: float = Field(ge=0)
    L: Hand
    R: Hand
    axes: list[Point] = Field(min_length=1, max_length=2)

    def cord_length(self,i):
        path = [resolve_node(self.L, self.R, self.balls, self.weight, k)
                for k in self.strings[i]]
        return (sum(map(dist,path,path[1:])) + (self.wound[i] if self.wound else 0.)
                + (self.unresolved[i] if self.unresolved else 0.))


class MotionHeader(Record):
    version: Literal["yoyo/4"]
    name: MotionName
    division: Division
    fps: float = Field(gt=0, le=240)
    duration: float = Field(gt=0, le=600)
    source: Literal["agent", "estimate", "demo"]
    steps: list[Step] = Field(min_length=1, max_length=200)


class Motion(MotionHeader):
    """Expanded numeric tracks used only by solvers and diagnostics."""
    frames: list[Frame] = Field(min_length=2, max_length=18001)

    @model_validator(mode="after")
    def rules(self):
        d = self.division
        spec = DIVISIONS[d]
        count = spec["count"]
        freehand = spec["counterweight"]
        for seq in (self.frames, self.steps):
            if seq[0].t != 0 or any(a.t >= b.t for a, b in zip(seq, seq[1:])):
                raise ValueError("时间戳须从 0 开始并严格递增")
        if self.steps[-1].t >= self.duration or self.frames[-1].t > self.duration:
            raise ValueError("时间戳超出范围")
        lengths = [None]*count
        previous = [None]*count
        normal_length = [None]*count
        prior = [None]*count
        constrained = (spec["lengthSolver"] and not freehand and not spec["freeEnd"]) or any(
            f.phase is not None for f in self.frames)
        has_wound = self.frames[0].wound is not None
        adaptive = self.frames[0].unresolved is not None
        if adaptive and (not spec["lengthSolver"] or not has_wound or not constrained):
            raise ValueError("按画面求解需要支持整绳约束的组别、卷绕量和收放状态")
        for j,f in enumerate(self.frames):
            if (f.unresolved is not None) != adaptive or (adaptive and len(f.unresolved) != count):
                raise ValueError(f"第 {j} 帧须逐绳、整段提供 unresolved 或整段省略")
            if (f.wound is not None) != has_wound:
                raise ValueError(f"第 {j} 帧卷绕量需要整段提供或整段省略")
            if len(f.balls) != count or len(f.strings) != count:
                raise ValueError(f"{d} 需要 {count} 球、{count} 根绳")
            if (f.weight is not None) != freehand or (not freehand and f.weightConfidence is not None):
                raise ValueError("仅 5A 必须提供配重")
            if len(f.axes) != count or any(abs(sum(x*x for x in a)-1)>1e-5 for a in f.axes):
                raise ValueError(f"第 {j} 帧每个球须有一个单位球轴向量")
            if j and any(sum(x*y for x,y in zip(a,b)) < -1e-8
                         for a,b in zip(self.frames[j-1].axes,f.axes)):
                raise ValueError("相邻球轴方向翻转，请统一轴端或补充中间帧")
            if f.confidence is not None and len(f.confidence) != count:
                raise ValueError("追踪置信度数量不符")
            if f.wound is not None and len(f.wound)!=count:
                raise ValueError("卷绕长度数量不符")
            if f.phase is not None and len(f.phase)!=count:
                raise ValueError("每根绳应有独立的收放状态")
            if f.L[0] != f.body[9] or f.R[0] != f.body[10]:
                raise ValueError("手腕必须与身体相连")
            for i, path in enumerate(f.strings):
                if ("CW" in path and not freehand) or ("Y1" in path and count == 1):
                    raise ValueError("绳子引用了不存在的物体")
                start = path[0]
                if freehand:
                    if start != "CW" or "CW" in path[1:]:
                        raise ValueError("5A 配重只能作为绳路的唯一起点")
                elif start not in ("R10", "L10") or (count == 2 and start != ("R10", "L10")[i]):
                    raise ValueError("绳头必须系在对应手的中指")
                if spec["freeEnd"]:
                    if path[-1] == "Y0":
                        raise ValueError("4A 球只能作为可选的中间接触点")
                elif path[-1] != f"Y{i}":
                    raise ValueError("绳尾必须连接对应球轴")
                if start!=self.frames[0].strings[i][0]:
                    raise ValueError("同一根绳不能切换系绳手")
                if any(isinstance(node,str) and node[0] in "LR" for node in path[1:]):
                    raise ValueError("仅系绳端能直接引用关节，其余手指接触须指定表面支点")
                supports = [node for node in path if isinstance(node,dict)]
                if supports:
                    from copycat.physics.surface import validate_support
                    stacks = support_stacks(supports)
                    normals = [validate_support(getattr(f,n["joint"][0]),n,j) for n in supports]
                    for base, *outer in stacks:
                        for layer,k in enumerate(outer,1):
                            expected = supports[base]["point"] + normals[base]*(layer*2*CORD_RADIUS)
                            if dist(expected,supports[k]["point"])>1e-6:
                                raise ValueError(f"第 {j} 帧第 {i+1} 根绳叠层支点须沿同一法线相隔一个绳径")
                # The sequence of material visits is defined even for a
                # free tip or counterweight with no winding schedule.
                visits = path[1:] if spec["freeEnd"] else path[1:-1]
                contacts = [k for k in visits if reference(k)]
                if previous[i] is not None and not one_contact_change(previous[i],contacts):
                    raise ValueError(f"{f.t:.4f} 秒接触顺序跳变，请补充搭绳或脱绳中间帧")
                previous[i] = contacts
                if constrained:
                    total = f.cord_length(i)
                    free = total-(f.wound[i] if f.wound else 0.)
                    if f.wound is not None and lengths[i] is None:
                        lengths[i] = total
                    if free <= (f.unresolved[i] if adaptive else 0.) or (
                            lengths[i] is not None and abs(total-lengths[i])>.001):
                        raise ValueError(f"{f.t:.4f} 秒第 {i+1} 根绳总长不守恒，请核对接触顺序和卷绕长度")
                    phase = f.phase[i] if f.phase else "normal"
                    if prior[i] is not None:
                        if phase=="normal" and abs(free-normal_length[i])>.001:
                            raise ValueError(f"{f.t:.4f} 秒常态必须保持放出绳长")
                        if phase=="throw" and free<prior[i]-.00001:
                            raise ValueError("发球只能放绳")
                        if phase=="return" and free>prior[i]+.00001:
                            raise ValueError("回收只能收绳")
                    if prior[i] is None or phase!="normal":
                        normal_length[i] = free
                    prior[i] = free
        return self


Digits = Annotated[list[Point], Field(min_length=20, max_length=20)]


class StoredFrame(FrameData):
    """L/R store joints 1–20. Axes, phase and wound persist until their next key."""
    L: Digits
    R: Digits
    t: float | None = Field(None, ge=0, description="秒。省略时按帧号除以 fps，四舍五入到微秒")
    axes: list[Point] | None = Field(None, min_length=1, max_length=2,
                                    description="首帧必填，之后省略沿用上一帧")


def nominal_time(i, fps):
    micros = i / fps * 1_000_000
    if not isfinite(micros):
        raise ValueError("帧率过小，无法计算时间戳")
    return floor(micros + .5) / 1_000_000


class MotionFile(MotionHeader):
    """yoyo/4 disk and HTTP representation. Expand before all geometry operations."""
    frames: list[StoredFrame] = Field(min_length=2, max_length=18001)

    @cached_property
    def expanded(self):
        frames = []
        axes = wound = None
        phase = (["normal"]*len(self.frames[0].strings)
                 if any(f.phase is not None for f in self.frames) else None)
        for i, f in enumerate(self.frames):
            if f.axes is not None:
                axes = f.axes
            if axes is None:
                raise ValueError("首帧缺少球轴 axes")
            if f.phase is not None:
                phase = f.phase
            if f.wound is not None:
                wound = f.wound
            frames.append(Frame(t=f.t if f.t is not None else nominal_time(i,self.fps),
                                body=f.body, L=[f.body[9], *f.L], R=[f.body[10], *f.R],
                                weight=f.weight, weightConfidence=f.weightConfidence, balls=f.balls, strings=f.strings,
                                axes=axes, confidence=f.confidence, phase=phase, wound=wound,
                                unresolved=f.unresolved))
        return Motion(**self.model_dump(exclude={"frames"}), frames=frames)

    @model_validator(mode="after")
    def validate_tracks(self):
        # FastAPI and the CLI use the very same cross-frame checks.
        _ = self.expanded
        return self


def encode_motion(clip):
    """Encode validated solver output without rounding any measured value."""
    result = clip.model_dump(mode="json", exclude_none=True)
    last = {}
    has_phase = any(f.phase is not None for f in clip.frames)
    for i, frame in enumerate(result["frames"]):
        for side in ("L", "R"):
            frame[side] = frame[side][1:]
        if frame["t"] == nominal_time(i,clip.fps):
            del frame["t"]
        if has_phase:
            frame.setdefault("phase", ["normal"]*len(frame["strings"]))
        for key in ("axes", "phase", "wound"):
            if key in frame:
                if last.get(key) == frame[key]:
                    del frame[key]
                else:
                    last[key] = frame[key]
    return result


def motion_json(clip):
    return json.dumps(encode_motion(clip), ensure_ascii=False, separators=(",",":"), allow_nan=False)
