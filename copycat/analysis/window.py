"""Small, read-only views of a calibration or a work-in-progress observation ledger."""
from collections import Counter
import hashlib
import json

from copycat.analysis.calibration_spec import CalibrationPlan
from copycat.analysis.sampling import frame_range
from copycat.analysis.timeline import timelines


def context(rows, lo, hi, key):
    """Include the two bracketing keys when an interpolated track crosses a boundary."""
    left = max((i for i,r in enumerate(rows) if r[key] <= lo), default=0)
    right = next((i for i,r in enumerate(rows) if r[key] >= hi), len(rows)-1)
    return rows[left:right+1]


def inspect_calibration(raw, frames=None, fields=None, candidates=None, report=None, *, project=None):
    data = raw if project else json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("须提供观测表或标定 JSON")
    draft = "division" not in data
    if draft:
        from copycat.analysis.draft import validate_ledger
        validate_ledger(data)
    else:
        plan = project or CalibrationPlan(data)
    count = len(data["observations"])
    digest = project.provenance["calibrationSha256"] if project else hashlib.sha256(raw).hexdigest()
    summary = dict(baseSha256=digest, sha256=data["sha256"], fps=data["fps"],
                   frameCount=count, draft=draft)
    if project:
        summary.update(project.provenance, cases=project.cases)
    lo,hi = frame_range(frames,count)
    section = slice(lo,hi+1)
    rows = data["observations"][section]
    summary.update(start=lo, end=hi, coverage=Counter(row["status"] for row in rows))
    if fields:
        selected = set(fields.split(","))
    elif frames:
        selected = {"observations"} if draft else {"timeline","tracks","constraints","observations"}
    else:
        selected = set()
    allowed = {"observations"} if draft else {"timeline","tracks","constraints","observations","guides"}
    if selected-allowed:
        raise ValueError(f"当前文件可查询 {','.join(sorted(allowed))}")
    if "observations" in selected:
        summary["observations"] = rows
        if project:
            summary["observations"] = project.readings[section]
            summary["lineRules"] = [
                dict(frame=r["frame"], line=name, **h)
                for r in rows if "lineHints" in r
                for name,h in zip(project.line_ids[r["frame"]],r["lineHints"], strict=True) if h
            ]
    if draft:
        summary["pending"] = [r["frame"] for r in rows if r["status"] == "pending"]
    else:
        segments = timelines(data["routes"], lo, hi)
        summary.update(division=data["division"], name=data["name"], cordLength=data["cordLength"],
                       lengthMode=plan["lengthMode"], pixelsPerMeter=data["pixelsPerMeter"],
                       segmentCount=len(segments), routeKeys=sum(
                           lo <= r["startFrame"] <= hi for r in data["routes"]))
        for key in ("ball","weight"):
            if key in data:
                summary[key+"Estimated"] = [i for i in range(lo,hi+1) if data[key][i][2] == 0]
        if "timeline" in selected:
            summary["timeline"] = segments
            summary["boundaries"] = [timelines(data["routes"], i, i)[0] for i in (lo-1,hi+1)
                                     if 0 <= i < count]
        if "tracks" in selected:
            for key in ("ball","weight"):
                if key in data:
                    summary[key] = [[i,*data[key][i]] for i in range(lo,hi+1)]
            summary["grips"] = context(data["grips"],lo,hi,0)
            summary["depth"] = context(data["depth"],lo,hi,"frame")
            if plan.get("legLifts"):
                summary["legLifts"] = {side:dict(mark, keys=context(mark["keys"],lo,hi,0))
                                       for side,mark in plan["legLifts"].items()}
        if "guides" in selected:
            active = {k for route in plan.rope.routes[section] for k in route}
            summary["guides"] = {k:context(v,lo,hi,0) for k,v in plan["guides"].items() if k in active}
            summary["bodyWraps"] = {k:v for k,v in plan["bodyWraps"].items() if k in active}
            summary["unusedGuides"] = {k:context(v,lo,hi,0) for k,v in plan["guides"].items()
                                       if k not in active and any(lo<=r[0]<=hi for r in v)}
        if "constraints" in selected:
            constraints = {}
            for key in ("traced","paired","behind","armSide"):
                constraints[key] = [r for r in data.get(key,[]) if r[0]<=hi and lo<=r[1]]
            for key in ("fingerReturns","straightSpans","armTransfers","depthOrder"):
                constraints[key] = [r for r in data.get(key,[]) if r["start"]<=hi and
                                    lo<=r["release" if key=="armTransfers" else "end"]]
            for key in ("elbows","handYaw"):
                constraints[key] = {s:context(v,lo,hi,0) for s,v in data.get(key,{}).items()}
            for key in ("armContact","guideDepthMm"):
                if data.get(key):
                    constraints[key] = context(data[key],lo,hi,0)
            constraints["fingerPoses"] = [dict(p,keys=context(p["keys"],lo,hi,0))
                                           for p in data.get("fingerPoses",[])
                                           if p["keys"][0][0]<=hi and lo<=p["keys"][-1][0]]
            constraints["curves"] = [name for name in plan["curves"]
                                      if any(name in route for route in plan.rope.routes[section])]
            constraints["phases"] = context(data.get("phases",[]),lo,hi,"endFrame")
            constraints["steps"] = context(data["steps"],lo,hi,"startFrame")
            constraints["axle"] = data["axle"]
            constraints["limits"] = [[r["frame"],r["limit"]] for r in rows if r.get("limit")]
            summary["constraints"] = {k:v for k,v in constraints.items() if v}
    if candidates is not None:
        from copycat.analysis.draft import checked_candidates
        clock = {k:data[k] for k in ("sha256","fps","observations")}
        c = checked_candidates(clock,candidates)
        summary["candidates"] = item = dict(source=c["source"], division=c["division"],
                                              gripJoints=c["gripJoints"], reviewQueue=[
            r for r in c["reviewQueue"] if lo<=r["frame"]<=hi])
        if frames:
            item["frames"] = [dict(frame=i,
                tracks=[dict(ball=t["ball"], sample=t["samples"][i]) for t in c["tracks"]],
                **{k:c[k][i] for k in ("weight","grips","gripConfidence","exposureFrames") if k in c})
                              for i in range(lo,hi+1)]
    if report is not None:
        if draft or not isinstance(report,dict) or report.get("calibrationSha256") != digest:
            raise ValueError("复核报告与标定摘要不匹配，请用当前文件重新 review")
        try:
            source = report["sourceFrames"]
            if len(source) != count or any(r["frame"] != i for i,r in enumerate(source)):
                raise ValueError("复核报告与标定的源帧顺序或数量不一致")
            summary["review"] = detail = dict(motionSha256=report["motionSha256"],
                weak=[r["frame"] for r in report["reviewQueue"] if lo<=r["frame"]<=hi][:10])
            for key, indices in (("failed",report["failed"]),("support",report["supportAudit"]["mismatchedFrames"]),
                                 ("axle", report["axles"][0]["mismatchedFrames"])):
                detail[key] = [i for i in indices if lo<=i<=hi]
            if frames:
                detail["frames"] = [{k:r[k] for k in ("frame","passed","edges","extra","lineEvidence",
                                    "unresolved","armClearanceMm") if k in r} for r in source[section]]
                detail["straight"] = [r for r in report["straight"]["review"] if lo<=r["frame"]<=hi]
        except (KeyError,TypeError) as exc:
            raise ValueError("复核报告不完整，请用当前文件重新 review") from exc
    return summary
