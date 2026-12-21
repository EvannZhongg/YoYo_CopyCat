import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated

from copycat import assets
import imageio_ffmpeg
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from copycat.demo import demonstration
from copycat.motion import CATALOG, ROOT, Division, LengthMode, MotionFile, MotionName, Record, motion_json

app = FastAPI(title="YoYo CopyCat",version="1.0")
app.add_middleware(GZipMiddleware,minimum_size=2048,compresslevel=3)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver"])
DATA = ROOT / "data"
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
    from copycat.analysis.calibration_spec import CALIBRATIONS
    return CALIBRATIONS.json_schema()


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
    if key == "demo":
        raise HTTPException(403, "内置示范无法重命名")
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
    if key == "demo":
        raise HTTPException(403, "内置示范无法删除")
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
    return {"id": key}


@app.post("/api/analyze",status_code=202)
def upload(
    video: UploadFile = File(),
    division: Division = Form(),
    length_mode: Annotated[LengthMode | None,
                           Form(description="按画面或严格守恒。省略时沿用标定设置")] = None,
    cord_lengths: Annotated[list[float] | None,
                            Form(description="整绳长度（米）。3A 可给共用值或按右、左重复传入")] = None,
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

@lru_cache(maxsize=1)
def demo_bytes():
    return motion_json(demonstration()).encode("utf8")

@app.get("/api/clips/demo")
def demo():
    # GZipMiddleware mutates response headers. Only the body may be shared.
    return Response(demo_bytes(),media_type="application/json")

@app.get("/api/clips/{key}")
def motion(key:str):
    file = folder(key)/"motion.json"
    if not file.exists():
        raise HTTPException(404,"未找到动作数据")
    return FileResponse(file,media_type="application/json")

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

if (ROOT/"dist").exists():
    app.mount("/",StaticFiles(directory=ROOT/"dist",html=True))

