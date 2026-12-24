"""Compile a selected explanation and its shared evidence into a solver plan."""
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from copycat.analysis.calibration_spec import (
    CALIBRATED, CalibrationPlan, Evidence, FitPolicy, Geometry, GripSample, Index, Kinematics,
    Material, MaterialSettings, PhaseKey, Positive, Relations, RouteKey, Steps, VisitId,
    check_keys, grip_joints, visit_ref,
)
from copycat.analysis.draft import (
    Candidates, Ledger, TrackCorrection, checked_candidates, replace_samples, validate_ledger,
)
from copycat.analysis.timeline import Interval, Timeline, compile_timeline, timelines
from copycat.editing import Edit, SetObservations, apply_edits, checked_patch
from copycat.motion import DIVISIONS, Record
from copycat.physics.length import validate_options
from copycat.physics.axle import AxlePlan


class Stroke(Record):
    frame: Index
    line: VisitId


class Assignment(Stroke):
    cord: Index
    between: tuple[VisitId, VisitId] | None = None
    evidence: Evidence


class TrackOverride(Record):
    phases: list[PhaseKey] | None = Field(None, min_length=1)
    axle: AxlePlan | None = None


class Case(Relations):
    evidence: Evidence
    edits: list[Edit] = []
    assignments: list[Assignment] = []
    steps: Steps | None = None
    tracks: list[TrackOverride] | None = None


class TrackSource(Geometry):
    timeline: Timeline | None = None
    routes: list[RouteKey] | None = Field(None, min_length=1)
    ball: list[TrackCorrection] = []
    phases: list[PhaseKey] | None = Field(None, min_length=1)

    @model_validator(mode="after")
    def check_source(self):
        if (self.timeline is None) == (self.routes is None):
            raise ValueError("每绳须指定 timeline 或 routes 中的一项")
        return self


class Hypotheses(Kinematics):
    version: Literal["yoyo-calibration/2"]
    observationsSha256: str = Field(pattern="^[0-9a-f]{64}$")
    division: Literal[CALIBRATED]
    cases: dict[VisitId, Case] = Field(min_length=1)
    selected: VisitId | None = None
    takeCandidates: list[Literal["ball", "weight", "grips"]] = []
    weight: list[TrackCorrection] = []
    grips: list[GripSample] = []
    tracks: list[TrackSource] = Field(min_length=1)

    @model_validator(mode="after")
    def check_source(self):
        if self.selected and self.selected not in self.cases:
            raise ValueError("selected 引用了未知假设")
        n = DIVISIONS[self.division]["count"]
        if len(self.tracks)!=n or any(c.tracks is not None and len(c.tracks)!=n for c in self.cases.values()):
            raise ValueError("假设轨迹数量与组别不符")
        return self


class LineRule(Stroke, FitPolicy):
    pass


class Straight(Interval):
    between: tuple[VisitId, VisitId]
    evidence: Evidence
    hypothesis: VisitId | None = None


class TrackRules(Material):
    straightSpans: list[Straight] = []


class Constraints(MaterialSettings):
    tracks: list[TrackRules] = Field(min_length=1)
    limitPx: Positive | None = None
    limits: list[tuple[Index, Positive]] = []
    lines: list[LineRule] = []


class Project(Record):
    observations: Ledger
    hypotheses: Hypotheses
    constraints: Constraints
    candidates: Candidates | None = None


def _samples(data, key, observed, estimates):
    changes = data.pop(key, [])
    track = list(estimates) if estimates else [None]*len(observed)
    if changes:
        replace_samples(track, changes)
        for i,*_ in changes:
            if observed[i]:
                raise ValueError(f"第 {i} 帧 {key} 已有直接观测，不能再写假设轨迹")
    for i,value in enumerate(observed):
        if value:
            track[i] = value
        if track[i] is None:
            raise ValueError(f"第 {i} 帧缺少 {key}，遮挡时在假设中补零分位置")
    data[key] = track


def _spans(data, count, rules, name, cases):
    # Resolve each span on the final edited route, preserving repeated visits.
    segments = timelines(data["routes"], 0, count-1)
    pins = [None]*count
    for segment in segments:
        ids = [v["id"] for v in segment["visits"] if visit_ref(v["ref"]) != "arm"]
        for i in range(segment["start"], segment["end"]+1):
            pins[i] = ids

    def span(i, pair):
        ids = pins[i] or []
        index = ids.index(pair[0]) if pair[0] in ids else -1
        if index < 0 or ids[index:index+2] != list(pair):
            raise ValueError(f"假设 {name} 第 {i} 帧 {pair} 不是同向相邻物理支点，当前为 {ids}")
        return index

    for mark in rules.straightSpans:
        if mark.hypothesis and mark.hypothesis not in cases:
            raise ValueError(f"直股引用未知假设 {mark.hypothesis}")
        if mark.hypothesis and mark.hypothesis != name:
            continue
        if mark.end >= count:
            raise ValueError("直股区间越界")
        indices = {span(i, mark.between) for i in range(mark.start, mark.end+1)}
        if len(indices) != 1:
            raise ValueError("直股区间内股序变化，请分段")
        data.setdefault("straightSpans", []).append(dict(
            start=mark.start, end=mark.end, span=indices.pop(), evidence=mark.evidence))

    return span


def _bind_lines(data, rows, case, rules, name, cases):
    count = len(rows)
    spans = [_spans(t,count,r,name,cases) for t,r in zip(data["tracks"],rules.tracks,strict=True)]
    hints = {}
    for group in (rules.lines, case.assignments):
        seen = set()
        for rule in group:
            i, line = rule.frame, rule.line
            if i >= count or line not in rows[i]["lines"] or (i,line) in seen:
                raise ValueError(f"第 {i} 帧标线 {line} 引用无效或重复")
            seen.add((i,line))
            hint = hints.setdefault(i, {}).setdefault(line, {})
            if isinstance(rule, Assignment):
                if rule.cord >= len(spans):
                    raise ValueError(f"第 {i} 帧标线 {line} 绳序越界")
                hint.update(cord=rule.cord,evidence=rule.evidence)
                if rule.between:
                    hint.update(span=spans[rule.cord](i,rule.between),between=list(rule.between))
            else:
                hint.update(rule.model_dump(exclude={"frame","line"}, exclude_none=True))

    limits = dict(rules.limits)
    if rules.limits:
        check_keys("limits", rules.limits, count)
    for a,b in rules.paired:
        if a < b < count and any(list(rows[i]["lines"]) != list(rows[a]["lines"]) for i in range(a+1,b+1)):
            raise ValueError(f"配对区间 {a}–{b} 的标线名或顺序不一致")
    data["observations"] = []
    for i, row in enumerate(rows):
        lines = row["lines"]
        target = dict(frame=i, status=row["status"], lines=list(lines.values()))
        if row.get("masks") is not None:
            target["masks"] = row["masks"]
        if row["status"] == "visible":
            target["limit"] = limits.get(i, rules.limitPx)
            if not target["limit"]:
                raise ValueError(f"第 {i} 帧 visible 缺少像素容差 limitPx 或 limits")
        elif i in limits:
            raise ValueError(f"第 {i} 帧非 visible，不能单独指定容差")
        if len(spans)>1 and any("cord" not in hints.get(i,{}).get(line,{}) for line in lines):
            raise ValueError(f"第 {i} 帧每条标线须用 assignments 指定 cord")
        if i in hints:
            target["lineHints"] = [hints[i].get(line,{}) for line in lines]
        data["observations"].append(target)


def compile_calibration(ledger, hypotheses, constraints, candidates=None, *, hypothesis=None,
                        length_mode=None, cord_lengths=None):
    source = Hypotheses.model_validate(hypotheses)
    rules = Constraints.model_validate(constraints)
    take = source.takeCandidates
    if len(set(take)) != len(take):
        raise ValueError("takeCandidates 不能重复")
    if bool(take) != (candidates is not None):
        if candidates is not None:
            raise ValueError("提供 candidates 时须在 takeCandidates 中选中至少一项轨迹")
        raise ValueError("takeCandidates 选中的轨迹需要同时提供 candidates.json")
    if candidates is None:
        validate_ledger(ledger)
    else:
        checked_candidates(ledger, candidates)
        if source.division != candidates["division"]:
            raise ValueError("候选与假设的组别不符")
        if any(key!="ball" and key not in candidates for key in take):
            raise ValueError("候选缺少选中的轨迹")
    rows = ledger["observations"]
    count = len(rows)
    for row in rows:
        if row["status"] == "pending":
            raise ValueError(f"第 {row['frame']} 帧仍为 pending，请先完成观测")
    name = hypothesis or source.selected
    if not name and len(source.cases) == 1:
        name = next(iter(source.cases))
    if name not in source.cases:
        raise ValueError(f"请用 --hypothesis 指定假设，可选 {list(source.cases)}")
    case = source.cases[name]
    size = len(source.tracks)
    if len(rules.tracks)!=size:
        raise ValueError("约束轨迹数量与组别不符")
    validate_options(source.division,length_mode,cord_lengths)
    for row in rows:
        if row.get("balls") is not None and len(row["balls"])!=size:
            raise ValueError(f"第 {row['frame']} 帧球数与组别不符")
    data = source.model_dump(mode="json", exclude_none=True, exclude_unset=True,
        exclude={"version","observationsSha256","cases","selected","tracks","takeCandidates"})
    data.update(sha256=ledger["sha256"], fps=ledger["fps"], tracks=[])
    data.update(rules.model_dump(mode="json", exclude_none=True, exclude_unset=True,
        exclude={"limitPx","limits","lines","tracks"}))
    data.update(case.model_dump(mode="json", exclude_none=True,
        exclude={"evidence","edits","assignments","tracks"}))
    if length_mode:
        data["lengthMode"] = length_mode
    if "grips" in take:
        grips = list(candidates["grips"])
        if data.get("grips"):
            check_keys("grips",data["grips"],count)
            for mark in data["grips"]:
                grips[mark[0]] = mark
        data["grips"] = grips
    protected = []
    if DIVISIONS[source.division]["counterweight"]:
        protected.append((data,"weight",[row.get("weight") for row in rows]))
        _samples(*protected[-1], candidates["weight"] if "weight" in take else None)
    elif "weight" in data or any(row.get("weight") for row in rows):
        raise ValueError("该组别没有配重")
    for k,(src,rule) in enumerate(zip(source.tracks,rules.tracks,strict=True)):
        track = src.model_dump(mode="json",exclude_none=True,exclude_unset=True,exclude={"timeline"})
        track.update(rule.model_dump(mode="json",exclude_unset=True,exclude={"straightSpans"}))
        if case.tracks:
            track.update(case.tracks[k].model_dump(mode="json",exclude_none=True))
        # Pass original directions to AxlePlan exactly once.
        overrides = hypotheses["cases"][name]["tracks"][k] if case.tracks else {}
        track["axle"] = overrides.get("axle") or hypotheses["tracks"][k]["axle"]
        if cord_lengths:
            track["cordLength"] = cord_lengths[k % len(cord_lengths)]
        if src.timeline:
            if src.timeline.start != 0 or src.timeline.end != count-1:
                raise ValueError(f"时间线必须覆盖全部观测帧 0–{count-1}")
            track["routes"] = compile_timeline(src.timeline)
        check_keys("routes", [(r["startFrame"],) for r in track["routes"]], count, from_zero=True)
        protected.append((track,"ball",[r["balls"][k] if r.get("balls") else None for r in rows]))
        _samples(*protected[-1], candidates["tracks"][k]["samples"] if "ball" in take else None)
        data["tracks"].append(track)
    apply_edits(data, case.edits)
    for target,key,observed in protected:
        for i,sample in enumerate(observed):
            if sample and target[key][i]!=sample:
                raise ValueError(f"第 {i} 帧 {key} 已有直接观测，请先复核观测")
    _bind_lines(data, rows, case, rules, name, source.cases)
    plan = CalibrationPlan(data)
    if "grips" in take and list(candidates["gripJoints"]) != grip_joints(source.division, plan.get("hand")):
        raise ValueError("首条路线的系绳指与候选握点不符，请独立标注 grips")
    return name, data, plan


def sources(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError("标定须为含 observations.json、hypotheses.json 和 constraints.json 的目录")
    files = {key:(folder/(key+".json")).read_bytes()
             for key in ("observations", "hypotheses", "constraints")}
    candidates = folder/"candidates.json"
    if candidates.is_file():
        files["candidates"] = candidates.read_bytes()
    return files


def resolve(files, hypothesis=None, **options):
    docs = {k:json.loads(raw) for k,raw in files.items()}
    if not all(isinstance(doc, dict) for doc in docs.values()):
        raise ValueError("各层文件必须是 JSON 对象")
    source = docs["hypotheses"]
    under = bool(source.get("takeCandidates"))
    hashes = {k:hashlib.sha256(raw).hexdigest() for k,raw in files.items()
              if k != "candidates" or under}
    if source.get("observationsSha256") != hashes["observations"]:
        raise ValueError("假设与观测表摘要不匹配，请复核引用后更新 observationsSha256")
    if "candidates" in docs and not under:
        checked_candidates(docs["observations"], docs["candidates"])
    name, data, plan = compile_calibration(docs["observations"], source, docs["constraints"],
                                          docs.get("candidates") if under else None,
                                          hypothesis=hypothesis, **options)
    identity = json.dumps([hashes, name], sort_keys=True).encode()
    plan.provenance = dict(hypothesis=name, sourceSha256=hashes,
                           calibrationSha256=hashlib.sha256(identity).hexdigest())
    plan.cases = {key:value["evidence"] for key,value in source["cases"].items()}
    plan.candidates = docs.get("candidates") if under else None
    plan.readings = docs["observations"]["observations"]
    plan.line_ids = [list(row["lines"]) for row in plan.readings]
    return data, plan


def write_project(folder, files):
    folder.mkdir(exist_ok=False)
    for key, raw in files.items():
        with (folder/(key+".json")).open("xb") as stream:
            stream.write(raw)


def revise(files, changes, hypothesis):
    original, plan = resolve(files, hypothesis)
    patch = checked_patch(plan.provenance["calibrationSha256"], changes)
    if any(isinstance(op, SetObservations) for op in patch.operations):
        raise ValueError("观测修订须单独更新 observations.json 并复核所有假设")
    source = json.loads(files["hypotheses"])
    name = plan.provenance["hypothesis"]
    source["cases"][name].setdefault("edits", []).extend(changes["operations"])
    updated = dict(files, hypotheses=json.dumps(source, ensure_ascii=False, indent=2).encode())
    revised, _ = resolve(updated, name)
    return updated, original, revised
