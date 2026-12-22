"""Build a portable runtime archive from an explicit list of project files."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from copycat.motion import ROOT, weights


def runtime_files(include_model):
    for name in ("README.md", "package.json", "requirements.txt", "yoyo.mjs", "yoyo.py",
                 "server.py", "review.py", "quality.py", "models/manifest.json",
                 "web/contact.js", "web/cord.js", "web/groove.js", "dist/index.html"):
        yield ROOT / name
    for pattern in ("copycat/**/*.py", "skills/yoyo-analysis/**/*.md",
                    "skills/yoyo-analysis/agents/*.yaml", "skills/yoyo-analysis/scripts/*.py",
                    "skills/yoyo-analysis/scripts/*.mjs", *(f"calibrations/*/{name}.json" for name in
                       ("observations","hypotheses","constraints","candidates","paired")),
                    "docs/*.md", "dist/assets/*"):
        yield from sorted(ROOT.glob(pattern))
    if include_model:
        yield weights()


def package(output, include_model=False):
    files = list(runtime_files(include_model))
    with output.open("xb") as stream:
        try:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
                for path in files:
                    archive.write(path, "YoYo-CopyCat/" + path.relative_to(ROOT).as_posix())
        except BaseException:
            stream.close()
            output.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, default=Path("YoYo-CopyCat.zip"))
    parser.add_argument("--with-model", action="store_true", help="校验并包含本地 ONNX 权重")
    args = parser.parse_args()
    try:
        package(args.output, args.with_model)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(args.output.resolve())
