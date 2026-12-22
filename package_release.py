"""Build a native CLI and an offline installer on the target host."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

from copycat.assets import digest
from copycat.motion import ROOT, DIVISIONS, MotionFile, weights
from copycat.runtime import VERSION


def runtime_files():
    for name in ("LICENSE", "package.json", "models/manifest.json", "agent/template.md",
                 "web/sample.mjs", "web/contact.js", "web/cord.js", "web/groove.js", "dist/index.html"):
        yield ROOT / name
    for pattern in ("skills/yoyo-analysis/**/*.md", "skills/yoyo-analysis/agents/*.yaml",
                    "dist/assets/*"):
        yield from sorted(ROOT.glob(pattern))
    for division in DIVISIONS:
        motion = ROOT / f"resources/examples/{division}.json"
        video = motion.with_suffix(".mp4")
        if MotionFile.model_validate_json(motion.read_bytes()).division != division:
            raise ValueError(f"Wrong division in {motion}")
        yield motion
        yield video
        project = ROOT / "calibrations" / digest(video)
        for layer in ("observations", "hypotheses", "constraints", "candidates", "paired"):
            path = project / (layer + ".json")
            if path.is_file():
                yield path
    yield weights()


def package(output, target, node, suffix):
    from PyInstaller.__main__ import run
    name = f"YoYo-CopyCat-{VERSION}-{target}-Setup"
    output.mkdir(parents=True, exist_ok=True)
    setup = output / (name + suffix)
    if setup.exists():
        raise FileExistsError(setup)
    scratch = ROOT / "scratch"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="package-") as tmp:
        work = Path(tmp)
        (work / "target.txt").write_text(target, encoding="utf8")
        options = ["--workpath", str(work), "--specpath", str(work), "--log-level", "WARN", "--noupx"]
        data = [arg for file in runtime_files() for arg in
                ("--add-data", f"{file}:{file.parent.relative_to(ROOT).as_posix()}")]
        run([*options, "--distpath", str(work / "dist"), "--onedir", "--name", "yoyo",
             "--collect-all", "imageio_ffmpeg", "--collect-binaries", "onnxruntime",
             "--add-data", f"{work/'target.txt'}:.", "--add-data", f"{node}:runtime",
             *data, str(ROOT / "yoyo.py")])
        bundle = work / "dist/yoyo"
        payload = work / "payload.zip"
        with ZipFile(payload, "x", compression=ZIP_STORED) as archive:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(bundle))
        run([*options, "--distpath", str(output), "--onefile", "--windowed", "--name", name,
             "--add-data", f"{payload}:.", str(ROOT / "installer.py")])
    manifest = output / "updates.json"
    data = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    if data.get("version") != VERSION:
        data = dict(version=VERSION, platforms={})
    data["platforms"][target] = {"sha256": digest(setup)}
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    print(setup, manifest, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "release")
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--suffix", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    package(args.output.resolve(), args.target, args.node, args.suffix)
