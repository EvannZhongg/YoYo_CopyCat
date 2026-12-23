import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
import secrets
import socket
import webbrowser
from threading import Thread
from filelock import FileLock, Timeout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated

from copycat import assets, runtime, tray, updates
import imageio_ffmpeg
from fastapi import Request, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from copycat.motion import CATALOG, ROOT, Division, LengthMode, MotionFile, MotionName, Record, motion_json

app = FastAPI(title="YoYo CopyCat",version=runtime.VERSION)
app.add_middleware(GZipMiddleware,minimum_size=2048,compresslevel=3)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver"])
DATA = runtime.HOME / "data"
DATA.mkdir(exist_ok=True)
queue = ThreadPoolExecutor(1)
jobs = {}
library_lock = Lock()


class RenameClip(Record):
    name: MotionName


def replace_json(file, data):
    temp = file.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                        encoding="utf8")
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)


def folder(key):
    if not re.fullmatch("[a-f0-9]{32}",key):
        raise HTTPException(404,"记录不存在")
    return DATA/key

def save(key, clip, *, asset_id=None, parent=None):
    path = folder(key)
    path.mkdir(exist_ok=True)
    (path/"motion.json").write_text(motion_json(clip),encoding="utf8")
    media = assets.directory(DATA, asset_id) if asset_id else None
    metadata = dict(id=key,name=clip.name,division=clip.division,duration=clip.duration,createdAt=time.time(),
                    source=clip.source,video=bool(media and (media/"preview.mp4").is_file()))
    if asset_id:
        metadata["assetId"] = asset_id
    if parent:
        metadata["parentId"] = parent
    replace_json(path/"meta.json", metadata)
    return metadata

def preview(path):
    for encoder in ("h264_nvenc","libx264"):
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-y","-protocol_whitelist","file",
               "-i",str(path/"input.video"),"-an","-vf","scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
               "-c:v",encoder,"-pix_fmt","yuv420p","-movflags","+faststart",str(path/"preview.mp4")]
        if subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=150).returncode==0:
            return
    (path/"preview.mp4").unlink(missing_ok=True)

def process(key, name, division, *, length_mode=None, cord_lengths=None):
    path = folder(key)
    try:
        from copycat.analysis.analyze import analyze
        def progress(value):
            jobs[key] = dict(progress=value)
        progress(1)
        clip = analyze(path/"input.video", division, name, progress,
                       length_mode=length_mode, cord_lengths=cord_lengths)
        progress(95)
        try:
            preview(path)
        except (OSError,subprocess.TimeoutExpired):
            logging.exception("Original preview unavailable")
            (path/"preview.mp4").unlink(missing_ok=True)
        # Publish the video and its first reference together with respect to deletion.
        with library_lock:
            asset_id = assets.register(path)
            save(key,clip,asset_id=asset_id)
        for name in ("input.video", "preview.mp4"):
            try:
                (path/name).unlink(missing_ok=True)
            except OSError:
                logging.warning("保留临时文件 %s", path/name)
        jobs.pop(key,None)
    except Exception as exc:
        logging.exception("Analysis failed")
        reason = str(exc) if type(exc) is ValueError else "解析失败，请检查视频格式和本地模型"
        jobs[key] = dict(error=reason)
        shutil.rmtree(path)

@app.get("/api/models")
def models():
    return CATALOG

@app.get("/api/schema")
def schema():
    return MotionFile.model_json_schema()

@app.get("/api/calibration-schema")
def calibration_schema():
    from copycat.analysis.project import Project
    return Project.model_json_schema()


@app.get("/api/clips")
def clips(division: Division | None = None):
    rows = []
    with library_lock:
        for path in DATA.glob("*/meta.json"):
            row = json.loads(path.read_bytes())
            if division is None or row["division"] == division:
                if "createdAt" not in row:
                    row["createdAt"] = path.stat().st_mtime
                rows.append(row)
    return sorted(rows, key=lambda row: row["createdAt"], reverse=True)


@app.patch("/api/clips/{key}")
def rename_clip(key: str, change: RenameClip):
    path = folder(key)
    meta, motion = path/"meta.json", path/"motion.json"
    with library_lock:
        if not meta.is_file() or not motion.is_file():
            raise HTTPException(404, "记录不存在")
        metadata = json.loads(meta.read_bytes())
        if metadata["name"] == change.name:
            return metadata
        metadata.setdefault("createdAt", meta.stat().st_mtime)
        metadata["name"] = change.name
        data = json.loads(motion.read_bytes())
        old_name, data["name"] = data["name"], change.name
        replace_json(motion, data)
        try:
            replace_json(meta, metadata)
        except OSError:
            data["name"] = old_name
            replace_json(motion, data)
            raise
        return metadata


@app.delete("/api/clips/{key}")
def delete_clip(key: str):
    global published
    path = folder(key)
    with library_lock:
        if key in jobs:
            raise HTTPException(409, "请等待解析完成后再删除")
        meta = path / "meta.json"
        if not meta.is_file():
            raise HTTPException(404, "记录不存在")
        asset_id = json.loads(meta.read_bytes()).get("assetId")
        media = assets.directory(DATA, asset_id) if asset_id else None
        if media and any(json.loads(other.read_bytes()).get("assetId") == asset_id
                         for other in DATA.glob("*/meta.json") if other != meta):
            media = None
        # Move both out of the live namespace before reclaiming storage. A
        # locked preview on Windows must not leave a half-deleted recording.
        with TemporaryDirectory(dir=DATA, prefix=".delete-", ignore_cleanup_errors=True) as tmp:
            staged = Path(tmp) / "clip"
            try:
                path.rename(staged)
                if media and media.is_dir():
                    media.rename(Path(tmp) / "media")
            except OSError as exc:
                if staged.exists():
                    staged.rename(path)
                raise HTTPException(409, "文件被占用或无法移动，请稍后重试") from exc
        if published and published["id"] == key:
            published = None
    return {"id": key}


@app.post("/api/analyze",status_code=202)
def upload(
    video: UploadFile = File(),
    division: Division = Form(),
    length_mode: Annotated[LengthMode | None,
                           Form(description="按画面或严格守恒。省略时沿用标定设置")] = None,
    cord_lengths: Annotated[list[float] | None,
                            Form(description="整绳长度（米）。双绳组别可给共用值或按右、左重复传入")] = None,
):
    from copycat.physics.length import validate_options
    if not video.size or video.size>256*1024**2:
        raise HTTPException(413,"视频须在 256 MB 以内")
    try:
        validate_options(division, length_mode, cord_lengths)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    key = uuid.uuid4().hex
    path = folder(key)
    path.mkdir()
    with (path/"input.video").open("wb") as stream:
        shutil.copyfileobj(video.file,stream)
    jobs[key] = dict(progress=0)
    queue.submit(process, key, Path(video.filename or "练习").stem or "练习", division,
                 length_mode=length_mode, cord_lengths=cord_lengths)
    return dict(id=key)

@app.post("/api/clips")
def submit(clip:MotionFile,original:str|None=None):
    clip = clip.expanded
    key = uuid.uuid4().hex
    if not original:
        return save(key,clip)
    with library_lock:
        return save_revision(key, clip, original)


def save_revision(key, clip, original):
    path = folder(original)
    if not (path/"meta.json").is_file():
        raise HTTPException(404,"原记录不存在")
    metadata = json.loads((path/"meta.json").read_bytes())
    asset_id = metadata.get("assetId")
    if not asset_id or not (assets.directory(DATA, asset_id)/"preview.mp4").is_file():
        raise HTTPException(404,"预览不存在")
    if abs(metadata["duration"]-clip.duration)>1e-5:
        raise HTTPException(422,"原片和修订版时长不同")
    return save(key,clip,asset_id=asset_id,parent=original)


@app.get("/api/jobs/{key}")
def job(key:str):
    if key in jobs:
        return jobs[key]
    info = folder(key)/"meta.json"
    if not info.exists():
        raise HTTPException(404,"未找到任务")
    return dict(progress=100,clip=json.loads(info.read_text("utf8")))

@app.get("/api/clips/{key}")
def motion(key:str):
    file = folder(key)/"motion.json"
    if not file.exists():
        raise HTTPException(404,"未找到动作数据")
    return FileResponse(file,media_type="application/json",headers={"Cache-Control":"no-store"})

@app.get("/api/video/{key}")
def video(key:str):
    meta = folder(key)/"meta.json"
    asset_id = json.loads(meta.read_bytes()).get("assetId") if meta.is_file() else None
    if not asset_id:
        raise HTTPException(404,"未找到视频")
    file = assets.directory(DATA, asset_id)/"preview.mp4"
    if not file.exists():
        raise HTTPException(404,"未找到视频")
    return FileResponse(file,media_type="video/mp4")

token = secrets.token_urlsafe(32)
latest = None
published = None


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != f"http://{request.headers.get('host')}":
        return JSONResponse({"detail": "Invalid origin"}, 403)
    browser_stop = (request.url.path == "/api/stop" and origin and
                    request.headers.get("x-yoyo-action") == "stop")
    if request.url.path in ("/api/publish", "/api/stop") and not browser_stop and not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
        return JSONResponse({"detail": "Invalid session"}, 401)
    return await call_next(request)


@app.get("/api/status")
def status():
    prefs = runtime.read("preferences.json")
    return dict(version=runtime.VERSION, bootstrap=str(runtime.BOOTSTRAP), ready=runtime.ready(),
                welcome=not prefs.get("welcomed"), language=prefs.get("language", "zh"),
                update=latest and latest["version"], published=published,
                repository=runtime.PACKAGE["repository"], email=runtime.PACKAGE["author"]["email"])


@app.post("/api/preferences")
def preferences(language: str | None = None, welcomed: bool = False):
    with library_lock:
        prefs = runtime.read("preferences.json")
        if language in ("zh", "en"):
            prefs["language"] = language
        if welcomed:
            prefs["welcomed"] = True
        runtime.store("preferences.json", prefs)
    icon = getattr(app.state, "icon", None)
    if icon and language:
        icon.update_menu()
    return prefs


def save_pair(video_stream, raw, *, example=False):
    from copycat.analysis.sampling import open_video
    clip = MotionFile.model_validate_json(raw).expanded
    key = uuid.uuid4().hex
    with TemporaryDirectory(dir=DATA, prefix=".publish-") as tmp:
        path = Path(tmp)
        with (path / "input.video").open("wb") as stream:
            shutil.copyfileobj(video_stream, stream)
        with open_video(path / "input.video") as (plan, _):
            if abs(clip.duration - plan.time(plan.count)) > 1e-5:
                raise ValueError("Video and motion durations differ")
        if example:
            shutil.copyfile(path / "input.video", path / "preview.mp4")
        else:
            preview(path)
            if not (path / "preview.mp4").is_file():
                raise ValueError("Could not create video preview")
        with library_lock:
            asset_id = assets.register(path)
            return save(key, clip, asset_id=asset_id)


def seed_examples():
    if runtime.read("examples.json").get("installed"):
        return
    existing = {row.get("assetId") for row in clips()}
    for division in reversed(CATALOG["divisions"]):
        video_path = runtime.EXAMPLES / f"{division}.mp4"
        if assets.digest(video_path) not in existing:
            with video_path.open("rb") as stream:
                save_pair(stream, video_path.with_suffix(".json").read_bytes(), example=True)
    runtime.store("examples.json", {"installed": True})


@app.post("/api/publish", status_code=201)
def publish(video: UploadFile = File(), motion: UploadFile = File()):
    global published
    if not video.size or video.size > 256 * 1024**2 or not motion.size or motion.size > 128 * 1024**2:
        raise HTTPException(413, "Invalid upload size")
    try:
        row = save_pair(video.file, motion.file.read())
    except (ValueError, subprocess.TimeoutExpired) as error:
        raise HTTPException(422, str(error)[:500]) from error
    published = row
    return row


@app.post("/api/update")
def install_update(request: Request):
    if not latest or request.headers.get("x-yoyo-action") != "install" or any("progress" in job for job in list(jobs.values())):
        raise HTTPException(409, "Update unavailable or analysis in progress")
    try:
        updates.install(latest)
    except (OSError, ValueError) as error:
        raise HTTPException(502, "Update download failed") from error
    app.state.server.should_exit = True
    return {"started": True}


@app.post("/api/stop")
def stop():
    app.state.server.should_exit = True
    return {"stopping": True}


def start(port, open_browser, use_tray=False):
    import uvicorn
    runtime.STATE.mkdir(mode=0o700, exist_ok=True)
    lock = FileLock(runtime.STATE / "service.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        for _ in range(100):
            active = runtime.active_session()
            if active:
                break
            time.sleep(.1)
        if not active:
            raise ValueError("YoYo CopyCat is starting")
        url = active["url"]
        print(url)
        if open_browser:
            webbrowser.open(url)
        return
    session = runtime.STATE / "service.json"
    try:
        session.unlink(missing_ok=True)
        runtime.bootstrap()
        seed_examples()
        with socket.create_server(("127.0.0.1", port)) as sock:
            port = sock.getsockname()[1]
            url = f"http://127.0.0.1:{port}"
            config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False)
            server = app.state.server = uvicorn.Server(config)

            def check_updates():
                global latest
                latest = updates.check(manual=True)
                return latest

            icon = app.state.icon = tray.create(url, stop, check_updates) if use_tray else None

            def on_start():
                global latest
                while not server.started:
                    if server.should_exit:
                        return
                    time.sleep(.05)
                if server.should_exit:
                    return
                runtime.store("service.json", dict(port=port, token=token, tray=bool(icon and icon.visible)))
                print(url, flush=True)
                if open_browser:
                    webbrowser.open(url)
                if not latest:
                    latest = updates.check()

            def serve():
                Thread(target=on_start, daemon=True).start()
                try:
                    server.run(sockets=[sock])
                finally:
                    queue.shutdown(wait=True)

            tray.run(icon, serve, stop)
    finally:
        session.unlink(missing_ok=True)
        lock.release()


if (ROOT/"dist").exists():
    app.mount("/",StaticFiles(directory=ROOT/"dist",html=True))

