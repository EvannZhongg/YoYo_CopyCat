"""Exercise an offline installation in a new workspace, without using source imports."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import build_opener, ProxyHandler


def verify(installer, scratch, inno=False):
    manifest = json.loads((installer.parent / "updates.json").read_bytes())
    version = manifest["version"]
    target = installer.name.removeprefix(f"YoYo-CopyCat-{version}-").split("-Setup")[0]
    with installer.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["platforms"][target]["sha256"]:
            raise ValueError("Installer checksum mismatch")
    with TemporaryDirectory(dir=scratch, prefix="verify-") as tmp:
        home = Path(tmp) / "YoYo 安装"
        silent = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/VERIFY=1"]
        install = [installer, *(silent + [f"/DIR={home}"] if inno else ["--directory", home])]
        subprocess.run(install, check=True)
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
            status = json.loads(run("status"))
            if not status["running"] or (inno and not status["tray"]) or "token" in status:
                raise ValueError(status)
            if run("start", "--no-browser") != status["url"]:
                raise ValueError("Duplicate launch failed")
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
            print("Installation, single instance, model, Agent, analysis, review and publication passed")
            if json.loads(run("stop"))["running"] or service.wait(timeout=30) or session.exists():
                raise ValueError("Shutdown failed")
            if json.loads(run("stop"))["running"]:
                raise ValueError("Repeated shutdown failed")
        finally:
            if service.poll() is None:
                service.terminate()
                service.wait(timeout=30)
        sentinel = work / "preserve.txt"
        sentinel.touch()
        subprocess.run(install, check=True)
        if not sentinel.exists() or not motion.exists() or not json.loads(run("status"))["ready"]:
            raise ValueError("Upgrade did not preserve state")
        print("Reinstall preserved data, workspace and configuration")
        if inno:
            uninstaller, = home.glob("unins*" + cli.suffix)
            subprocess.run([uninstaller, *silent], check=True)
            if cli.exists() or not sentinel.exists() or not motion.exists() or not Path(cfg["skill"]).exists():
                raise ValueError("Uninstall failed to preserve user files")
            print("Uninstall removed program files and preserved user files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("installer", type=Path)
    parser.add_argument("--inno", action="store_true")
    args = parser.parse_args()
    scratch = Path("scratch").resolve()
    scratch.mkdir(exist_ok=True)
    verify(args.installer.resolve(), scratch, args.inno)
