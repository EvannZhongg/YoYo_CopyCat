"""Command line tools for analysis, validation and non-destructive agent edits."""
import argparse
import hashlib
import json
import sys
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
    p = argparse.ArgumentParser(description="YoYo CopyCat · yoyo/3")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("models").add_argument("--check", action="store_true", help="仅校验权重")
    for name in ("demo", "schema", "calibration-schema", "patch-schema", "timeline-schema"):
        sub.add_parser(name)
    comparison = sub.add_parser("compare-reviews")
    comparison.add_argument("before", type=Path)
    comparison.add_argument("after", type=Path)
    comparison.add_argument("--frames", help="仅对比该区间的线位，几何与覆盖仍统计全片")
    comparison.add_argument("-o","--output", type=Path)
    for name in ("inspect-calibration", "compile-calibration"):
        cmd = sub.add_parser(name)
        cmd.add_argument("file", type=Path, help="observe 观测表" + ("或标定" if name=="inspect-calibration" else ""))
        cmd.add_argument("--candidates", type=Path)
        if name == "compile-calibration":
            cmd.add_argument("plan", type=Path)
        else:
            cmd.add_argument("--frames", help="零基闭区间，例如 70:83")
            cmd.add_argument("--fields", help="timeline,tracks,guides,observations,constraints")
            cmd.add_argument("--review", type=Path, help="同一标定的 review 报告")
        cmd.add_argument("-o", "--output", type=Path, required=name=="compile-calibration")
    for name in ("validate", "validate-calibration", "summarize", "inspect", "apply-patch",
                 "compact-calibration", "normalize-axes"):
        cmd = sub.add_parser(name)
        cmd.add_argument("file", type=Path)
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
                   help="1A、3A、5A 按画面或严格守恒。省略时沿用标定设置，无设置时按画面")
    a.add_argument("--cord-length", type=float, nargs="+", dest="cord_lengths", metavar="M",
                   help="整绳长度（米），覆盖标定或自动估计。3A 可给共用值或按右、左给两个值")
    marks = a.add_mutually_exclusive_group()
    marks.add_argument("--calibration", type=Path, help="指定人工复核的标定文件")
    marks.add_argument("--raw", action="store_true", help="忽略本地标定，运行自动估算")
    return p


def run(args):
    command = args.command
    if command == "schema":
        return emit(MotionFile.model_json_schema())
    if command == "models":
        print(weights(), "SHA-256 OK")
        if not args.check:
            emit(CATALOG)
        return
    if command == "demo":
        from copycat.demo import demonstration
        return emit(motion_json(demonstration()))
    if command == "calibration-schema":
        from copycat.analysis.calibration_spec import CALIBRATIONS
        return emit(CALIBRATIONS.json_schema())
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
        clip = analyze(args.video, args.division, args.video.stem,
                       calibration=args.calibration, automatic=not args.raw,
                       length_mode=args.length_mode, cord_lengths=args.cord_lengths)
        return emit(motion_json(clip), args.output)

    from copycat import editing
    raw = args.file.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if command in ("inspect-calibration","compile-calibration"):
        candidates = json.loads(args.candidates.read_bytes()) if args.candidates else None
        if command == "inspect-calibration":
            from copycat.analysis.window import inspect_calibration
            report = json.loads(args.review.read_bytes()) if args.review else None
            return emit(inspect_calibration(raw,args.frames,args.fields,candidates,report), args.output)
        from copycat.analysis.draft import compile_calibration
        return emit(compile_calibration(json.loads(raw), json.loads(args.plan.read_bytes()), candidates),
                    args.output)
    if command == "validate-calibration":
        from copycat.analysis.calibration_spec import CalibrationPlan
        plan = CalibrationPlan(json.loads(raw))
        if args.video:
            from copycat.analysis.sampling import open_video
            if plan["sha256"] != file_digest(args.video):
                raise ValueError("标定与视频内容不匹配")
            with open_video(args.video) as (sampling, _):
                plan.check_timeline(sampling)
        return emit(dict(valid=True, frameCount=len(plan.axes), baseSha256=digest,
                         videoChecked=bool(args.video)))
    if command == "apply-patch":
        updated = editing.patch_data(raw, json.loads(args.patch.read_bytes()))
        if args.preview:
            return emit(editing.patch_preview(raw, updated))
        return emit(updated, args.output)
    if command == "normalize-axes":
        return emit(editing.normalize_axes(raw), args.output)
    if command == "compact-calibration":
        return emit(editing.compact_calibration(json.loads(raw)), args.output)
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
        run(p.parse_args())
    except (OSError, ValueError) as error:
        p.error(str(error))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
