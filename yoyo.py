"""CLI for any agent that can read a video and write JSON."""
import argparse
import json
import sys
from pathlib import Path
from motion import Motion, CATALOG, weights

def main():
    p = argparse.ArgumentParser(description="YoYo CopyCat · yoyo/1")
    sub = p.add_subparsers(dest="command",required=True)
    sub.add_parser("models")
    sub.add_parser("schema")
    sub.add_parser("demo")
    validate = sub.add_parser("validate")
    validate.add_argument("file",type=Path)
    a = sub.add_parser("analyze")
    a.add_argument("video",type=Path)
    a.add_argument("-d","--division",choices=CATALOG["divisions"],required=True)
    a.add_argument("--hand",choices=["L","R"],default="R")
    a.add_argument("-o","--output",type=Path)
    marks = a.add_mutually_exclusive_group()
    marks.add_argument("--calibration",type=Path,help="指定人工复核的标定文件")
    marks.add_argument("--raw",action="store_true",help="忽略本地标定，运行自动估算")
    args = p.parse_args()
    if args.command=="schema":
        print(json.dumps(Motion.model_json_schema(),indent=2))
    elif args.command=="models":
        print(weights(), "SHA-256 OK")
        print(json.dumps(CATALOG,ensure_ascii=False,indent=2))
    elif args.command=="validate":
        clip = Motion.model_validate_json(args.file.read_bytes())
        print(f"OK {clip.division} {len(clip.frames)} frames / {len(clip.steps)} steps")
    elif args.command=="demo":
        from demo import demonstration
        print(demonstration().model_dump_json(exclude_none=True))
    else:
        from analyze import analyze
        clip = analyze(args.video,args.division,args.video.stem,throw=args.hand,
                       calibration=args.calibration,automatic=not args.raw)
        result = clip.model_dump_json(exclude_none=True)
        if args.output:
            args.output.write_text(result,encoding="utf8")
        else:
            print(result)

if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

