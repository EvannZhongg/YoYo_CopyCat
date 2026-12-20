"""Content-addressed sources and previews."""
import hashlib
import re
import shutil
import uuid


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def directory(root, asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-f0-9]{64}", asset_id):
        raise ValueError("视频资源 ID 无效")
    return root / "assets" / asset_id


def register(path):
    """Publish each immutable file atomically, even on filesystems without hard links."""
    source = path / "input.video"
    preview = path / "preview.mp4"
    asset_id = digest(source)
    target = directory(path.parent, asset_id)
    target.mkdir(parents=True, exist_ok=True)
    for file in (source, preview):
        dest = target / file.name
        if not file.is_file() or dest.exists():
            continue
        try:
            dest.hardlink_to(file)
        except FileExistsError:
            continue
        except OSError:
            tmp = target / (uuid.uuid4().hex + ".tmp")
            try:
                shutil.copyfile(file, tmp)
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
    return asset_id
