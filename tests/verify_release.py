"""Exercise an offline installation in a new workspace, without using source imports."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import build_opener, ProxyHandler


def verify(installer, scratch):
    manifest = json.loads((installer.parent / "updates.json").read_bytes())
    version = manifest["version"]
    target = installer.name.removeprefix(f"YoYo-CopyCat-{version}-").split("-Setup")[0]
    with installer.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["platforms"][target]["sha256"]:
            raise ValueError("Installer checksum mismatch")
    with TemporaryDirectory(dir=scratch, prefix="verify-") as tmp:
        home = Path(tmp) / "YoYo 安装"
        subprocess.run([installer, "--directory", home], check=True)
        cli = home / ("yoyo" + installer.name.split("-Setup")[-1])

        def run(*args):
            return subprocess.check_output([cli, *args], cwd=tmp, encoding="utf8").strip()

        if run("--version") != version:
            raise ValueError("Version mismatch")
        run("models", "--check")
        cfg = json.loads(run("configure", "--agent", "local"))
        if not cfg["ready"] or not cfg["modelValid"] or not Path(cfg["skill"]).is_file():
            raise ValueError(cfg)
        work = Path(run("scratch"))
        if not work.is_relative_to(Path(cfg["workspace"]) / "scratch"):
            raise ValueError(work)
        service = subprocess.Popen([cli, "start", "--no-browser"], cwd=tmp)
        try:
            session = home / ".yoyo/service.json"
            for _ in range(300):
                if session.exists() or service.poll() is not None:
                    break
                time.sleep(.2)
            port = json.loads(session.read_bytes())["port"]
            opener = build_opener(ProxyHandler({}))

            def get(path):
                with opener.open(f"http://127.0.0.1:{port}/api/{path}", timeout=30) as response:
                    return json.load(response)

            rows = get("clips")
            if [r["division"] for r in rows] != list(get("models")["divisions"]):
                raise ValueError(rows)
            if not get("status")["ready"]:
                raise ValueError("Agent status did not propagate")
            row = rows[0]
            video = home / "data/assets" / row["assetId"] / "input.video"
            motion = home / "data" / row["id"] / "motion.json"
            run("observe", video, work / "frames", "--candidates", "-d", row["division"])
            run("analyze", video, "-d", row["division"], "--raw", "-o", work / "draft.json")
            print(run("validate", work / "draft.json"))
            print(run("validate", motion))
            run("diagnose", motion, "--at", "0", "--report", work / "geometry.json")
            run("review", video, motion, "--substeps", "2", "--at", "0", "--report", work / "review.json")
            result = json.loads(run("publish", "--video", video, "--motion", motion))
            if not result["video"] or result != dict(get("clips")[0], url=result["url"]):
                raise ValueError(result)
            print("Installation, model, Agent, analysis, review and publication passed")
        finally:
            service.terminate()
            service.wait(timeout=30)
        sentinel = work / "preserve.txt"
        sentinel.touch()
        subprocess.run([installer, "--directory", home], check=True)
        if not sentinel.exists() or not motion.exists() or not json.loads(run("status"))["ready"]:
            raise ValueError("Upgrade did not preserve state")
        print("Reinstall preserved data, workspace and configuration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("installer", type=Path)
    args = parser.parse_args()
    scratch = Path("scratch").resolve()
    scratch.mkdir(exist_ok=True)
    verify(args.installer.resolve(), scratch)
