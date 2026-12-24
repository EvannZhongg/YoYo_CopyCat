"""Run one unittest group with a traceback if it exceeds its time limit."""
import argparse
import faulthandler
from pathlib import Path
import sys
import unittest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, required=True)
    parser.add_argument("--durations", action="store_true")
    parser.add_argument("-p", "--pattern")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()

    folder = Path(__file__).resolve().parent
    sys.path.insert(0, str(folder.parent))
    faulthandler.dump_traceback_later(args.timeout, exit=True)
    try:
        loader = unittest.TestLoader()
        if args.pattern is not None:
            suite = loader.discover(str(folder), args.pattern)
        else:
            suite = loader.loadTestsFromNames([Path(file).stem for file in args.files])
        if not suite.countTestCases():
            print("没有匹配的 Python 测试", file=sys.stderr)
            return 1
        runner = unittest.TextTestRunner(verbosity=2, durations=5 if args.durations else None)
        return int(not runner.run(suite).wasSuccessful())
    finally:
        faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    sys.exit(main())
