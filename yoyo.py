"""Command line tools for analysis, validation and non-destructive agent edits."""
import argparse
import hashlib
import json
import sys
import tempfile
from copycat import runtime
from typing import get_args
from pathlib import Path
from copycat.assets import digest as file_digest

from copycat.motion import CATALOG, DIVISIONS, LengthMode, MotionFile, motion_json, weights


def emit(value, output=None):
    payload = value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if output is None:
        print(payload)
    else:
        with output.open("x", encoding="utf8") as stream:
            stream.write(payload)


def parser():
    p = argparse.ArgumentParser(description="YoYo CopyCat · yoyo/4")
    p.add_argument("--version", action="version", version=runtime.VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("--no-browser", action="store_true")
    start.add_argument("--tray", action=argparse.BooleanOptionalAction, default=runtime.FROZEN)
    start.add_argument("--port", type=int, default=0)
    sub.add_parser("scratch")
    sub.add_parser("status")
    sub.add_parser("stop")
    if not runtime.FROZEN:
        from scripts.export_panorama import add_arguments
        add_arguments(sub.add_parser("panorama", help="导出三维回放的 360° 全景视频"))
    setup = sub.add_parser("configure")
    setup.add_argument("--agent", choices=("codex", "claude", "local"), required=True)
    setup.add_argument("--workspace", type=Path)
    setup.add_argument("--skills-dir", type=Path)
    publish = sub.add_parser("publish")
    publish.add_argument("--video", type=Path, required=True)
    publish.add_argument("--motion", type=Path, required=True)
    observe = sub.add_parser("observe")
    observe.add_argument("video", type=Path)
    observe.add_argument("output", type=Path)
    observe.add_argument("--candidates", action="store_true")
    observe.add_argument("-d", "--division", choices=DIVISIONS)
    diagnose = sub.add_parser("diagnose")
    diagnose.add_argument("motion", type=Path)
    diagnose.add_argument("--report", type=Path, required=True)
    diagnose.add_argument("--substeps", type=int)
    diagnose.add_argument("--at", type=float, nargs="+")
    sub.add_parser("quality").add_argument("clips", type=Path, nargs="+")
    review = sub.add_parser("review")
    review.add_argument("video",type=Path)
    review.add_argument("motion",type=Path)
    review.add_argument("--calibration", type=Path, help="指定与原片匹配的标定目录")
    review.add_argument("--hypothesis", help="选用的假设名")
    review.add_argument("--report",type=Path,help="逐球轴向、几何和可用的线位检查 JSON")
    review.add_argument("--substeps",type=int,default=8,help="每个帧间隔的等分数，默认 8，密集复核可用 32")
    review.add_argument("--at",type=float,nargs="+",help="用播放器插值抽检指定秒数")
    review.add_argument("--crop",type=int,nargs=4,metavar=("X","Y","W","H"))
    review.add_argument("--zoom",type=int,choices=(1,2,3,4),default=1)
    review.add_argument("-o","--output",type=Path)
    sub.add_parser("models").add_argument("--check", action="store_true", help="仅校验权重")
    for name in ("demo", "schema", "patch-schema", "timeline-schema"):
        sub.add_parser(name)
    sub.add_parser("calibration-schema").add_argument(
        "--layer", choices=("observations", "hypotheses", "constraints", "candidates", "paired"))
    comparison = sub.add_parser("compare-reviews")
    comparison.add_argument("before", type=Path)
    comparison.add_argument("after", type=Path)
    comparison.add_argument("--frames", help="仅对比该区间的线位，几何与覆盖仍统计全片")
    comparison.add_argument("-o","--output", type=Path)
    for name in ("inspect-calibration", "compile-calibration"):
        cmd = sub.add_parser(name)
        cmd.add_argument("file", type=Path, help="observe 观测表" + ("或标定目录" if name=="inspect-calibration" else ""))
        cmd.add_argument("--candidates", type=Path)
        cmd.add_argument("--hypothesis")
        if name == "compile-calibration":
            cmd.add_argument("hypotheses", type=Path)
            cmd.add_argument("constraints", type=Path)
        else:
            cmd.add_argument("--frames", help="零基闭区间，例如 70:83")
            cmd.add_argument("--fields", help="timeline,tracks,guides,observations,constraints")
            cmd.add_argument("--review", type=Path, help="同一标定的 review 报告")
        cmd.add_argument("-o", "--output", type=Path, required=name=="compile-calibration")
    for name in ("validate", "validate-calibration", "summarize", "inspect", "apply-patch",
                 "normalize-axes"):
        cmd = sub.add_parser(name)
        cmd.add_argument("file", type=Path)
        if name in ("validate-calibration", "apply-patch"):
            cmd.add_argument("--hypothesis")
        if name == "validate-calibration":
            cmd.add_argument("--video", type=Path, help="额外核对原片摘要和采样时间轴")
        if name.startswith("validate"):
            continue
        if name == "apply-patch":
            cmd.add_argument("patch", type=Path)
            target = cmd.add_mutually_exclusive_group(required=True)
            target.add_argument("--preview", action="store_true", help="只校验并列出变更")
            target.add_argument("-o", "--output", type=Path)
            continue
        if name == "summarize":
            cmd.add_argument("--geometry", action="store_true", help="附加源帧手指和绳臂检查")
        if name == "inspect":
            group = cmd.add_mutually_exclusive_group()
            group.add_argument("--frames", help="起帧:止帧，零基，包含两端")
            group.add_argument("--time", help="起秒:止秒，包含两端")
            cmd.add_argument("--fields", help="帧字段列表，逗号分隔。fingers 显示指面支点与穿透")
        cmd.add_argument("-o", "--output", type=Path, required=name not in ("summarize", "inspect"))
    a = sub.add_parser("analyze", description="按原片方向生成回放。镜像显示可在练习台开启。")
    a.add_argument("video", type=Path)
    a.add_argument("-d", "--division", choices=DIVISIONS, required=True)
    a.add_argument("-o", "--output", type=Path)
    a.add_argument("--length-mode", choices=get_args(LengthMode),
                   help="按画面或严格守恒。省略时沿用标定设置，无设置时按画面")
    a.add_argument("--cord-length", type=float, nargs="+", dest="cord_lengths", metavar="M",
                   help="整绳长度（米），覆盖标定或自动估计。双绳组别可给共用值或按右、左给两个值")
    a.add_argument("--hypothesis", help="指定标定目录中的假设名")
    marks = a.add_mutually_exclusive_group()
    marks.add_argument("--calibration", type=Path, help="指定人工复核的标定目录")
    marks.add_argument("--raw", action="store_true", help="忽略本地标定，运行自动估算")
    return p


def run(args):
    command = args.command
    if command == "start":
        from server import start
        return start(args.port, not args.no_browser, args.tray)
    if command == "stop":
        return emit(runtime.stop())
    if command == "panorama":
        from scripts.export_panorama import export
        return export(args)
    if command == "scratch":
        path = runtime.workspace() / "scratch"
        path.mkdir(parents=True, exist_ok=True)
        return print(Path(tempfile.mkdtemp(dir=path, prefix="run-")).as_posix())
    if command == "configure":
        return emit(runtime.configure(args.agent, args.workspace, args.skills_dir))
    if command == "status":
        return emit(runtime.status())
    if command == "publish":
        return emit(runtime.publish(args.video, args.motion))
    if command == "observe":
        from copycat.analysis.observe import prepare
        if args.candidates != (args.division is not None):
            raise ValueError("--candidates 和 -d 必须同时使用")
        return prepare(args.video, args.output, division=args.division)
    if command == "diagnose":
        from copycat.checks.diagnostics import diagnose
        if args.report.exists():
            raise ValueError(f"报告路径已存在，请更换路径 {args.report}")
        clip = MotionFile.model_validate_json(args.motion.read_bytes()).expanded
        result = diagnose(clip, args.substeps, args.at)
        emit(result, args.report)
        print(f"{clip.division} {len(clip.frames)} 帧，已写入几何检查结果 {args.report}")
        print(f"绳指穿透涉及 {len(result['penetrationReview'])} 个源帧")
        if args.substeps:
            print(f"插值绳路 {len(result['subframes']['penetrations'])} 条穿透记录，"
                  f"含球槽的绘制路径 {len(result['ballSurface']['penetrations'])} 条（含源帧）")
        return
    if command == "quality":
        from copycat.checks.quality import metrics
        for file in args.clips:
            emit(metrics(MotionFile.model_validate_json(file.read_bytes()).expanded))
        return
    if command == "review":
        from copycat.checks.review import compare
        return compare(**{k: v for k, v in vars(args).items() if k != "command"})
    if command == "schema":
        return emit(MotionFile.model_json_schema())
    if command == "models":
        print(weights(), "SHA-256 OK")
        if not args.check:
            emit(CATALOG)
        return
    if command == "demo":
        return emit(next(iter(sorted(runtime.EXAMPLES.glob("*.json")))).read_text("utf8"))
    if command == "calibration-schema":
        if args.layer == "paired":
            from copycat.analysis.calibration_spec import PairedSpec
            return emit(PairedSpec.model_json_schema())
        from copycat.analysis.project import Project
        if args.layer:
            from pydantic import TypeAdapter
            return emit(TypeAdapter(Project.model_fields[args.layer].annotation).json_schema())
        return emit(Project.model_json_schema())
    if command == "patch-schema":
        from copycat.editing import Patch
        return emit(Patch.model_json_schema())
    if command == "timeline-schema":
        from copycat.analysis.timeline import Timeline
        return emit(Timeline.model_json_schema())
    if getattr(args, "output", None) and args.output.exists():
        raise ValueError(f"输出文件已存在，请使用新路径 {args.output}")
    if command == "compare-reviews":
        from copycat.checks.review import compare_reports
        return emit(compare_reports(json.loads(args.before.read_bytes()),
                                    json.loads(args.after.read_bytes()),args.frames),args.output)
    if command == "analyze":
        from copycat.analysis.analyze import analyze
        if args.raw and args.hypothesis:
            raise ValueError("--raw 不使用假设")
        clip = analyze(args.video, args.division, args.video.stem,
                       calibration=args.calibration, hypothesis=args.hypothesis, automatic=not args.raw,
                       length_mode=args.length_mode, cord_lengths=args.cord_lengths)
        return emit(motion_json(clip), args.output)

    from copycat import editing
    from copycat.analysis.project import resolve, revise, sources, write_project
    if command == "compile-calibration":
        files = dict(observations=args.file.read_bytes(), hypotheses=args.hypotheses.read_bytes(),
                     constraints=args.constraints.read_bytes())
        if args.candidates:
            files["candidates"] = args.candidates.read_bytes()
        _, plan = resolve(files, args.hypothesis)
        write_project(args.output, files)
        return emit(plan.provenance)
    if command == "validate-calibration":
        if (args.file/"paired.json").is_file():
            from copycat.analysis.calibration import load_paired
            plan = load_paired(args.file, args.hypothesis)
            details = dict(interlockGaps=plan.interlock_gaps(), crossMountRuns=plan.cross_mount_runs)
        else:
            _, plan = resolve(sources(args.file), args.hypothesis)
            details = {}
        if args.video:
            from copycat.analysis.sampling import open_video
            if plan["sha256"] != file_digest(args.video):
                raise ValueError("标定与视频内容不匹配")
            with open_video(args.video) as (sampling, _):
                plan.check_timeline(sampling)
        return emit(dict(valid=True, frameCount=len(plan.axes), videoChecked=bool(args.video),
                         division=plan["division"], sha256=plan["sha256"], fps=plan["fps"],
                         ballCount=len(plan.tracks), **plan.provenance, **details))
    if args.file.is_dir() and command in ("inspect-calibration", "apply-patch"):
        files = sources(args.file)
        if command == "apply-patch":
            changes = json.loads(args.patch.read_bytes())
            updated, old, new = revise(files, changes, args.hypothesis)
            if args.preview:
                preview = editing.patch_preview(json.dumps(old).encode(), new)
                preview["baseSha256"] = changes["baseSha256"]
                return emit(preview)
            return write_project(args.output, updated)
        if args.candidates:
            raise ValueError("标定目录自动读取已选候选")
        from copycat.analysis.window import inspect_calibration
        data, plan = resolve(files, args.hypothesis)
        report = json.loads(args.review.read_bytes()) if args.review else None
        return emit(inspect_calibration(data, args.frames, args.fields, report=report, project=plan),
                    args.output)

    raw = args.file.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if getattr(args, "hypothesis", None):
        raise ValueError("--hypothesis 需要标定目录")
    if command == "inspect-calibration":
        from copycat.analysis.window import inspect_calibration
        from copycat.analysis.draft import validate_ledger
        data = json.loads(raw)
        if not isinstance(data, dict) or "division" in data:
            raise ValueError("标定须使用含 observations.json、hypotheses.json 和 constraints.json 的目录")
        validate_ledger(data)
        candidates = json.loads(args.candidates.read_bytes()) if args.candidates else None
        report = json.loads(args.review.read_bytes()) if args.review else None
        return emit(inspect_calibration(raw,args.frames,args.fields,candidates,report), args.output)
    if command == "apply-patch":
        updated = editing.patch_data(raw, json.loads(args.patch.read_bytes()))
        if args.preview:
            return emit(editing.patch_preview(raw, updated))
        return emit(updated, args.output)
    if command == "normalize-axes":
        return emit(editing.normalize_axes(raw), args.output)
    clip = MotionFile.model_validate_json(raw).expanded
    if command == "validate":
        print(f"OK {clip.division} {len(clip.frames)} frames / {len(clip.steps)} steps")
    elif command == "summarize":
        return emit(dict(baseSha256=digest, **editing.summary(clip, geometry=args.geometry)), args.output)
    elif command == "inspect":
        return emit(editing.inspect_frames(clip, args.frames, args.time, args.fields), args.output)


def main():
    p = parser()
    try:
        run(p.parse_args(["start"] if runtime.FROZEN and len(sys.argv) == 1 else None))
    except (OSError, ValueError) as error:
        p.error(str(error))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
