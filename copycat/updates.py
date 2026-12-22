"""Check a standalone GitHub release manifest once per desktop session."""
import hashlib
import json
import logging
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen

from copycat import runtime

RELEASES = runtime.PACKAGE["repository"] + "/releases"


def select(manifest, target):
    version = manifest["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        return
    if tuple(map(int, version.split("."))) <= tuple(map(int, runtime.VERSION.split("."))):
        return
    asset = manifest["platforms"].get(target)
    if asset and re.fullmatch("[a-f0-9]{64}", asset["sha256"]):
        return dict(version=version, sha256=asset["sha256"], target=target)


def check(*, manual=False):
    if not runtime.FROZEN:
        return
    try:
        target = (runtime.ROOT / "target.txt").read_text("utf8")
        with urlopen(RELEASES + "/latest/download/updates.json", timeout=6) as response:
            return select(json.loads(response.read(65536)), target)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        if manual:
            raise ValueError("Update check failed") from None
        logging.info("No update information available")


def install(item):
    import sys
    name = f"YoYo-CopyCat-{item['version']}-{item['target']}-Setup{Path(sys.executable).suffix}"
    url = f"{RELEASES}/download/v{item['version']}/{name}"
    with urlopen(url, timeout=45) as response:
        folder = Path(tempfile.mkdtemp(dir=runtime.STATE, prefix="upgrade-"))
        installer = folder / name
        digest = hashlib.sha256()
        try:
            with installer.open("xb") as out:
                while chunk := response.read(1024**2):
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != item["sha256"]:
                raise ValueError("Incorrect installer checksum")
            installer.chmod(0o700)
            subprocess.Popen([installer, f"/DIR={runtime.HOME}"], cwd=folder)
        except Exception:
            installer.unlink(missing_ok=True)
            folder.rmdir()
            raise
