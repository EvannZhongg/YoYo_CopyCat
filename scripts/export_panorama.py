"""Encode a source replay as a mono, full-sphere MP4."""

import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from copycat.motion import MotionFile, ROOT


def add_arguments(parser):
    parser.add_argument("motion", type=Path, help="yoyo/4 动作 JSON")
    parser.add_argument("-o", "--output", type=Path, required=True, help="新建 MP4 文件")
    parser.add_argument("--width", type=int, default=3840, help="全景宽度，须为 4 的倍数，默认 3840")
    parser.add_argument("--fps", type=int, default=30, help="输出帧率，默认 30")
    parser.add_argument("--start", type=float, default=0, help="起始秒数，默认 0")
    parser.add_argument("--end", type=float, help="结束秒数，默认到回放结尾")
    camera = parser.add_mutually_exclusive_group()
    camera.add_argument("--viewpoint", type=float, nargs=3, metavar=("X", "Y", "Z"), help="固定机位坐标（米）")
    camera.add_argument("--first-person", action="store_true", help="机位跟随双眼，画面默认下倾 45°")
    parser.add_argument("--yaw", type=float, default=0, help="向右旋转全景中心的角度")
    parser.add_argument("--pitch", type=float, help="画面中心相对水平线的角度，负值向下")
    parser.add_argument("--browser", choices=("chrome", "msedge"), help="默认优先使用 Chrome，其次 Edge")


def _box(kind, *payload):
    return struct.pack(">I4s", 8 + sum(map(len, payload)), kind) + b"".join(payload)


def _append_box(parent, path, extra):
    """Expand only the ancestors of the new box in the generated video track."""
    if not path:
        return _box(parent[4:8], parent[8:], extra)
    # stsd has version/flags and an entry count. avc1 has a visual sample entry header.
    offset = 8 + {b"stsd": 8, b"avc1": 78}.get(parent[4:8], 0)
    while offset + 8 <= len(parent):
        size, kind = struct.unpack_from(">I4s", parent, offset)
        if not 8 <= size <= len(parent) - offset:
            break
        end = offset + size
        if kind == path[0]:
            child = _append_box(parent[offset:end], path[1:], extra)
            return _box(parent[4:8], parent[8:offset], child, parent[end:])
        offset = end
    raise ValueError(f"全景 MP4 缺少预期的 {path[0].decode()} 结构")


def _tag_spherical(path):
    # Spatial Media V1 is written by the original Metadata Injector. The V2
    # boxes make the same projection available as stream side data in FFmpeg.
    xml = b"""<rdf:SphericalVideo xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    xmlns:GSpherical="http://ns.google.com/videos/1.0/spherical/">
    <GSpherical:Spherical>true</GSpherical:Spherical>
    <GSpherical:Stitched>true</GSpherical:Stitched>
    <GSpherical:StitchingSoftware>YoYo CopyCat</GSpherical:StitchingSoftware>
    <GSpherical:ProjectionType>equirectangular</GSpherical:ProjectionType>
    <GSpherical:StereoMode>mono</GSpherical:StereoMode>
    </rdf:SphericalVideo>"""
    v1 = _box(b"uuid", bytes.fromhex("ffcc8263f8554a938814587a02521fdd"), xml)
    v2 = _box(b"st3d", bytes(5)) + _box(
        b"sv3d", _box(b"svhd", bytes(4), b"YoYo CopyCat\0"),
        _box(b"proj", _box(b"prhd", bytes(16)), _box(b"equi", bytes(20))))
    track = (b"trak",)
    video = track + (b"mdia", b"minf", b"stbl", b"stsd", b"avc1")
    with path.open("r+b") as stream:
        limit = stream.seek(0, os.SEEK_END)
        offset = 0
        while offset + 8 <= limit:
            stream.seek(offset)
            size, kind = struct.unpack(">I4s", stream.read(8))
            header = 8
            if size == 1:
                if offset + 16 > limit:
                    break
                size, = struct.unpack(">Q", stream.read(8))
                header = 16
            if not header <= size <= limit - offset:
                break
            # FFmpeg writes moov last in a regular MP4. Growing it here
            # keeps the media offsets in stco/co64 valid.
            if kind == b"moov" and offset + size == limit and header == 8:
                stream.seek(offset)
                moov = _append_box(stream.read(size), video, v2)
                stream.seek(offset)
                stream.write(_append_box(moov, track, v1))
                return
            offset += size
    raise ValueError("全景 MP4 缺少末尾的 moov，无法写入球面元数据")


def _encode(node, payload, fps, destination):
    import imageio_ffmpeg

    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "image2pipe",
               "-framerate", str(fps), "-c:v", "png", "-i", "pipe:0", "-an",
               "-vf", "scale=out_color_matrix=bt709,setsar=1", "-c:v", "libx264",
               "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", str(destination)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            with subprocess.Popen([node, str(ROOT / "scripts/render-panorama.mjs")],
                                  stdin=subprocess.PIPE, stdout=encoder.stdin) as renderer:
                encoder.stdin.close()
                try:
                    renderer.communicate(payload)
                finally:
                    if renderer.poll() is None:
                        renderer.kill()
            if renderer.returncode:
                raise ValueError("全景帧渲染失败，请查看浏览器错误")
            if encoder.wait():
                raise ValueError("FFmpeg 全景视频编码失败")
        finally:
            if encoder.poll() is None:
                encoder.kill()


def export(args):
    node = os.environ.get("YOYO_PANORAMA_NODE")
    if not node:
        raise ValueError("请使用 node yoyo.mjs panorama")
    if args.output.suffix.lower() != ".mp4" or args.output.exists():
        raise ValueError("输出须为尚未存在的 .mp4 路径")
    if not args.output.parent.is_dir():
        raise ValueError(f"输出目录不存在：{args.output.parent}")
    if args.width < 4 or args.width % 4:
        raise ValueError("--width 须为 4 的正整数倍")
    if args.fps < 1:
        raise ValueError("--fps 须为正整数")
    if not all(map(math.isfinite, [*(args.viewpoint or ()), args.yaw])):
        raise ValueError("--viewpoint 和 --yaw 须为有限数值")
    if args.pitch is not None and not -90 <= args.pitch <= 90:
        raise ValueError("--pitch 须在 −90° 到 90° 之间")
    raw = args.motion.read_bytes()
    motion = MotionFile.model_validate_json(raw)
    end = motion.duration if args.end is None else args.end
    if not 0 <= args.start < end <= motion.duration:
        raise ValueError("导出区间须满足 0 ≤ start < end ≤ 动作时长")
    frame_count = max(1, math.ceil((end - args.start) * args.fps - 1e-9))
    payload = json.dumps(dict(motion=json.loads(raw), width=args.width, fps=args.fps,
                              start=args.start, frameCount=frame_count, position=args.viewpoint,
                              yaw=args.yaw, pitch=args.pitch, firstPerson=args.first_person,
                              browser=args.browser)).encode("utf8")
    with tempfile.NamedTemporaryFile(dir=ROOT / "scratch", prefix="panorama-", suffix=".mp4",
                                     delete_on_close=False) as temporary:
        temporary.close()
        encoded = Path(temporary.name)
        _encode(node, payload, args.fps, encoded)
        _tag_spherical(encoded)
        with encoded.open("rb") as source:
            output = args.output.open("xb")
            try:
                with output:
                    shutil.copyfileobj(source, output)
            except BaseException:
                args.output.unlink(missing_ok=True)
                raise
    print(f"已导出 {args.width}×{args.width // 2} / {args.fps} fps / {frame_count} 帧：{args.output}")
