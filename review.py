"""Same-camera review for a calibrated 1A or 5A clip using the source and replay only."""
import argparse
from pathlib import Path

from copycat.checks.review import compare


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path)
    parser.add_argument("motion",type=Path)
    parser.add_argument("--calibration", type=Path, help="指定与原片匹配的标定目录")
    parser.add_argument("--hypothesis", help="选用的假设名")
    parser.add_argument("--report",type=Path,help="逐帧线位检查和复核优先级 JSON")
    parser.add_argument("--substeps",type=int,default=8,help="每个帧间隔的等分数，默认 8，密集复核可用 32")
    parser.add_argument("--at",type=float,nargs="+",help="用播放器插值抽检指定秒数，需 Node")
    parser.add_argument("--crop",type=int,nargs=4,metavar=("X","Y","W","H"))
    parser.add_argument("--zoom",type=int,choices=(1,2,3,4),default=1)
    parser.add_argument("-o","--output",type=Path)
    compare(**vars(parser.parse_args()))
