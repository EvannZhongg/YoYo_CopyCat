"""Compile a bounded, named sequence of material visits to calibration route keys."""
from copy import deepcopy
from typing import Annotated, Literal

from pydantic import Field, model_validator

from copycat.analysis.calibration_spec import (
    FINGERS, FingerSupport, Index, ReleaseGuide, VisitId, visit_ref,
)
from copycat.motion import Record, contact_id


class Interval(Record):
    start: Index
    end: Index

    @model_validator(mode="after")
    def ordered(self):
        if self.end < self.start:
            raise ValueError("区间终点不得早于起点")
        return self


class Visit(Record):
    id: VisitId
    ref: str | FingerSupport

    @model_validator(mode="after")
    def check_ref(self):
        if visit_ref(self.ref) is None:
            raise ValueError("经过点只接受端点、手指、球轴或 arm，自由点请写入 shape")
        return self


class Pickup(Visit):
    action: Literal["pickup"]
    frame: Index
    between: tuple[VisitId, VisitId]


class Release(Record):
    action: Literal["release"]
    frame: Index
    id: VisitId


class Slide(Visit):
    action: Literal["slide"]
    frame: Index


class Shape(Interval):
    between: tuple[VisitId, VisitId]
    via: list[str | ReleaseGuide] = Field(max_length=62)

    @model_validator(mode="after")
    def free_points(self):
        if any(visit_ref(n) is not None for n in self.via):
            raise ValueError("via 只能含导向点或 releaseGuide，搭线请用 pickup")
        return self


class Timeline(Interval):
    visits: list[Visit] = Field(min_length=2, max_length=64)
    events: list[Annotated[Pickup | Release | Slide, Field(discriminator="action")]] = []
    shape: list[Shape] = []


class SetTimeline(Timeline):
    op: Literal["setTimeline"]
    cord: Index


class SetSupport(Interval):
    op: Literal["setSupport"]
    cord: Index
    id: VisitId
    support: FingerSupport


class SetShape(Shape):
    op: Literal["setShape"]
    cord: Index


def _position(ids, key, frame):
    if key not in ids:
        raise ValueError(f"第 {frame} 帧不存在经过点 {key}")
    return ids.index(key)


def _gap(ids, pair, frame):
    left = _position(ids, pair[0], frame)
    if left+1 >= len(ids) or ids[left+1] != pair[1]:
        raise ValueError(f"第 {frame} 帧 {pair} 不是相邻且同向的经过点")
    return left


def _set_support(nodes, index, value, frame, *, slide):
    a, b = visit_ref(nodes[index]), visit_ref(value)
    if index == 0 or a not in FINGERS or b not in FINGERS or contact_id(a) != contact_id(b):
        raise ValueError(f"第 {frame} 帧只能在原支撑指上滑动，换指须分帧搭脱")
    # An edit may correct a whole visit's layer. A slide is a physical
    # event within a continuing visit and cannot change its identity.
    if slide and contact_id(nodes[index]) != contact_id(value):
        raise ValueError(f"第 {frame} 帧滑动不能换层，请分帧搭脱")
    nodes[index] = value


def compile_timeline(plan):
    """Keep contact events distinct from temporary guides, including repeated visits."""
    ids = [v.id for v in plan.visits]
    refs = [v["ref"] for v in plan.model_dump(mode="json")["visits"]]
    used = set(ids)
    if len(used) != len(ids):
        raise ValueError("初始经过点 id 重复")
    changes = {}
    previous = plan.start
    for event in plan.events:
        if not plan.start < event.frame <= plan.end or event.frame < previous:
            raise ValueError("事件必须晚于初始帧，按时间排序且位于区间内")
        changes.setdefault(event.frame, []).append(event)
        previous = event.frame
    starts, stops = {}, {}
    for item in plan.shape:
        if item.start < plan.start or item.end > plan.end:
            raise ValueError("绳形区间超出时间线")
        starts.setdefault(item.start, []).append(item)
        stops.setdefault(item.end+1, []).append(item.between)
    active = {}
    rows = []
    for frame in sorted({plan.start, *changes, *starts, *stops}):
        if frame > plan.end:
            break
        for key in stops.get(frame, []):
            del active[key]
        modified = set()
        changes_count = 0
        for event in changes.get(frame, []):
            if event.id in modified:
                raise ValueError(f"第 {frame} 帧事件冲突，每次经过只能更新一次")
            modified.add(event.id)
            if isinstance(event, Pickup):
                if event.id in used:
                    raise ValueError(f"第 {frame} 帧再次搭线需要新的 id")
                pos = _gap(ids, event.between, frame)+1
                ids.insert(pos, event.id)
                refs.insert(pos, event.model_dump(mode="json")["ref"])
                used.add(event.id)
                changes_count += event.ref != "arm"
            else:
                pos = _position(ids, event.id, frame)
                if isinstance(event, Release):
                    if pos in (0, len(ids)-1):
                        raise ValueError(f"第 {frame} 帧不能移除绳端")
                    changes_count += refs[pos] != "arm"
                    del ids[pos], refs[pos]
                else:
                    _set_support(refs, pos, event.model_dump(mode="json")["ref"], frame, slide=True)
        if changes_count > 1:
            raise ValueError(f"第 {frame} 帧每帧最多一次搭脱")
        for item in starts.get(frame, []):
            if item.between in active:
                raise ValueError(f"第 {frame} 帧同一股的 shape 区间重叠")
            active[item.between] = item.model_dump(mode="json")["via"]
        nodes = list(refs)
        gaps = {_gap(ids, key, frame): via for key, via in active.items()}
        for pos in sorted(gaps, reverse=True):
            nodes[pos+1:pos+1] = gaps[pos]
        rows.append(dict(startFrame=frame, nodes=nodes, ids=ids.copy()))
    return rows


def _layouts(routes, start, end):
    """Scope inferred ids to the original segment, independent of the query window."""
    previous = None
    for row, stop in zip(routes, routes[1:]+[dict(startFrame=end+1)]):
        frame = row["startFrame"]
        if frame > end:
            break
        positions = [i for i,n in enumerate(row["nodes"]) if visit_ref(n) is not None]
        refs = [row["nodes"][i] for i in positions]
        if len(refs)<2:
            raise ValueError(f"第 {frame} 帧绳路缺少有效端点")
        signature = [contact_id(n) for n in refs]
        ids = row.get("ids")
        if not ids:
            if signature != previous:
                scope = f"f{frame}_" if frame else ""
            # The same material end can alternate between a held tip and
            # a free point. These are different visits in an editable plan.
            end_id = f"{scope}tip" if visit_ref(refs[-1]) in FINGERS else "end"
            ids = ["start", *(f"{scope}v{i}" for i in range(1,len(refs)-1)), end_id]
        previous = None if row.get("ids") else signature
        if stop["startFrame"] > start:
            yield (dict(row,startFrame=max(start,frame)),min(end,stop["startFrame"]-1),
                   positions,ids,refs,signature)


def timelines(routes, start, end):
    """Project routes to editable segments. Never guess which repeated contact vanished."""
    result = []
    previous = None
    for row, last, pos, ids, refs, signature in _layouts(routes,start,end):
        first = row["startFrame"]
        if previous != (ids, signature):
            segment = dict(start=first, visits=[dict(id=k, ref=v) for k,v in zip(ids,refs)],
                           events=[], shape=[])
            result.append(segment)
            previous = ids, signature
            shapes = {}
        else:
            for key, old, ref in zip(ids, prior_refs, refs):
                if old != ref:
                    segment["events"].append(dict(action="slide", frame=first, id=key, ref=ref))
        prior_refs = refs
        segment["end"] = last
        for j, (a,b) in enumerate(zip(pos, pos[1:])):
            via = row["nodes"][a+1:b]
            if not via:
                continue
            if j in shapes and shapes[j]["end"] == first-1 and shapes[j]["via"] == via:
                shapes[j]["end"] = last
            else:
                shapes[j] = dict(start=first, end=last, between=ids[j:j+2], via=via)
                segment["shape"].append(shapes[j])
    return result


def edit_routes(routes, op, count):
    """Replace a closed interval, preserving the old state immediately after it."""
    if op.end >= count:
        raise ValueError("绳路编辑越界")
    if isinstance(op, SetTimeline):
        middle = compile_timeline(op)
    else:
        middle = []
        for row, _, pos, ids, refs, signature in _layouts(routes,op.start,op.end):
            row = deepcopy(row)
            frame, nodes = row["startFrame"], row["nodes"]
            if not middle:
                original = signature, ids
                named = bool(row.get("ids"))
            elif (not named or not row.get("ids")) and original != (signature, ids):
                raise ValueError(f"第 {frame} 帧经过点改变，请分段编辑或使用具名时间线")
            middle.append(row)
            if isinstance(op, SetSupport):
                i = _position(ids, op.id, frame)
                _set_support(refs, i, op.support.model_dump(mode="json"), frame, slide=False)
                nodes[pos[i]] = refs[i]
            else:
                i = _gap(ids, op.between, frame)
                nodes[pos[i]+1:pos[i+1]] = op.model_dump(mode="json")["via"]
    if op.end+1 < count:
        inherited = next(r for r in reversed(routes) if r["startFrame"] <= op.end+1)
        middle.append(dict(inherited, startFrame=op.end+1))
    return ([r for r in routes if r["startFrame"] < op.start] + middle
            + [r for r in routes if r["startFrame"] > op.end+1])
