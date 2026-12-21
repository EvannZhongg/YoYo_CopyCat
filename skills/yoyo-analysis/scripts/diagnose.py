"""检查 yoyo/3 回放几何，无需原片或标定。帧间采样仅支持 1A 和 5A，需要 Node。"""
import argparse
import json
from pathlib import Path
import sys

project = Path(__file__).resolve().parents[3]
if not (project / "yoyo.py").is_file():
    project = Path.cwd()  # A separately installed skill can run from the project root.
if not (project / "yoyo.py").is_file():
    raise SystemExit("请在含 yoyo.py 的 YoYo CopyCat 项目根目录运行")
sys.path.insert(0, str(project))
from copycat.checks.diagnostics import diagnose
from copycat.motion import MotionFile


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("motion", type=Path)
    parser.add_argument("--report", type=Path, required=True, help="新建 JSON 报告路径")
    parser.add_argument("--substeps", type=int, help="每个帧间隔的等分数，2 至 128")
    parser.add_argument("--at", type=float, nargs="+", help="用播放器抽检的秒数")
    args = parser.parse_args()
    if args.report.exists():
        parser.error(f"报告路径已存在，请更换路径 {args.report}")
    try:
        clip = MotionFile.model_validate_json(args.motion.read_bytes()).expanded
        result = diagnose(clip, args.substeps, args.at)
        payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        with args.report.open("x", encoding="utf8") as out:
            out.write(payload)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"{clip.division} {len(clip.frames)} 帧，已写入几何检查结果 {args.report}")
    print(f"绳指穿透涉及 {len(result['penetrationReview'])} 个源帧")
    if args.substeps:
        print(f"插值绳路 {len(result['subframes']['penetrations'])} 条穿透记录，"
              f"含球槽的绘制路径 {len(result['ballSurface']['penetrations'])} 条（含源帧）")
