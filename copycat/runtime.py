"""Installation-local state shared by the service and CLI."""
import json
import sys
import tempfile
import time
from pathlib import Path
from filelock import FileLock, Timeout

from copycat.motion import ROOT, MotionFile, weights

PACKAGE = json.loads((ROOT / "package.json").read_bytes())
VERSION = PACKAGE["version"]
FROZEN = getattr(sys, "frozen", False)
HOME = Path(sys.executable).resolve().parent if FROZEN else ROOT
STATE = HOME / ".yoyo"
EXAMPLES = ROOT / "resources/examples"
BOOTSTRAP = HOME / "agent/bootstrap.md"
CLI = f'"{Path(sys.executable).resolve().as_posix()}"' if FROZEN else f'node "{(ROOT / "yoyo.mjs").as_posix()}"'


def read(name):
    try:
        return json.loads((STATE / name).read_bytes())
    except FileNotFoundError:
        return {}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as stream:
        tmp = Path(stream.name)
        stream.write(text)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def store(name, data):
    STATE.mkdir(mode=0o700, exist_ok=True)
    write(STATE / name, json.dumps(data, ensure_ascii=False, indent=2))


def workspace():
    return Path(read("agent.json").get("workspace", HOME / "workspace" if FROZEN else ROOT))


def bootstrap():
    text = (ROOT / "agent/template.md").read_text("utf8")
    write(BOOTSTRAP, text.replace("{cli}", CLI).replace("{version}", VERSION)
          .replace("{workspace}", workspace().as_posix()).replace("{config}", STATE.as_posix()))


def ready():
    cfg = read("agent.json")
    if cfg.get("version") != VERSION or cfg.get("cli") != CLI:
        return False
    skill = Path(cfg["skill"])
    marker = skill.parent / ".copycat"
    return (skill.is_file() and Path(cfg["workspace"]).is_dir()
            and marker.is_file() and marker.read_text("utf8") == CLI)


def active_session():
    session = read("service.json")
    if session:
        try:
            with FileLock(STATE / "service.lock", timeout=0):
                return None
        except Timeout:
            return dict(session, url=f"http://127.0.0.1:{int(session['port'])}")


def stop():
    import httpx
    session = active_session()
    if not session:
        return {"running": False}
    try:
        response = httpx.post(session["url"] + "/api/stop", trust_env=False,
                              headers={"Authorization": "Bearer " + session["token"]})
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise ValueError("Could not stop YoYo CopyCat") from error
    for _ in range(100):
        if active_session() != session:
            return {"running": False}
        time.sleep(.1)
    return {"running": True, "stopping": True}


def status():
    session = active_session() or {}
    try:
        model = str(weights())
    except (OSError, ValueError) as error:
        model = str(error)
        valid = False
    else:
        valid = True
    return dict(version=VERSION, cli=CLI, config=str(STATE), workspace=str(workspace()),
                running=bool(session), url=session.get("url"), tray=session.get("tray", False),
                ready=ready(), model=model, modelValid=valid, skill=read("agent.json").get("skill"))


def configure(agent, folder=None, skills_dir=None):
    weights()
    work = (folder or workspace()).expanduser().resolve()
    if not FROZEN and work != ROOT:
        raise ValueError("Source builds use the project directory as workspace")
    base = {"codex": Path.home()/".agents/skills", "claude": Path.home()/".claude/skills",
            "local": HOME/"agent/skills"}[agent]
    dest = (skills_dir or base).expanduser().resolve() / "yoyo-analysis"
    if dest.exists() and (not (dest / ".copycat").is_file() or (dest / ".copycat").read_text("utf8") != CLI):
        raise ValueError(f"Unmanaged skill at {dest}. Use --agent local or --skills-dir.")
    for subdir in ("scratch", "replays"):
        (work / subdir).mkdir(parents=True, exist_ok=True)
    source = ROOT / "skills/yoyo-analysis"
    for path in sorted(source.rglob("*")):
        if path.suffix not in (".md", ".yaml"):
            continue
        text = path.read_text("utf8").replace("node yoyo.mjs", CLI)
        if path.name == "SKILL.md":
            text = text.replace("# 悠悠球招式分析", f"# 悠悠球招式分析\n\n工作目录为 `{work.as_posix()}`。"
                                f" CLI {VERSION}，参数数组中的程序路径去掉外层引号。"
                                f" 只读资源目录为 `{ROOT.as_posix()}`，工作台记录在 `{(HOME/'data').as_posix()}`。")
        write(dest / path.relative_to(source), text)
    write(dest / ".copycat", CLI)
    store("agent.json", dict(version=VERSION, cli=CLI, agent=agent, workspace=str(work),
                             skill=str(dest / "SKILL.md")))
    bootstrap()
    return status()


def publish(video, motion):
    import httpx
    session = active_session()
    if not session:
        raise ValueError("Start YoYo CopyCat before publishing")
    raw = motion.read_bytes()
    MotionFile.model_validate_json(raw).expanded
    url = session["url"]
    try:
        with video.open("rb") as stream:
            response = httpx.post(url + "/api/publish", trust_env=False, timeout=240,
                                  headers={"Authorization": "Bearer " + session["token"]},
                                  files={"motion": ("motion.json", raw), "video": ("input.video", stream)})
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise ValueError(f"Publish failed ({response.status_code}) {response.text[:500]}") from error
    except httpx.HTTPError as error:
        raise ValueError("Cannot reach the local workbench. Restart YoYo CopyCat.") from error
    row = response.json()
    return dict(**row, url=url + "/?clip=" + row["id"])
