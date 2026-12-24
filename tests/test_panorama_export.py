from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import imageio_ffmpeg

from scripts.export_panorama import _tag_spherical


class PanoramaExport(unittest.TestCase):
    def test_spherical_metadata_keeps_encoded_frames_readable(self):
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        with TemporaryDirectory() as folder:
            movie = Path(folder) / "panorama.mp4"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x32:rate=10",
                            "-frames:v", "3", "-c:v", "libx264", str(movie)], check=True, timeout=30)
            decode = [ffmpeg, "-hide_banner", "-i", str(movie), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
            original = subprocess.run(decode, capture_output=True, check=True, timeout=30).stdout
            _tag_spherical(movie)
            result = subprocess.run(decode, capture_output=True, check=True, timeout=30)
            self.assertEqual(len(original), 64 * 32 * 3 * 3)
            self.assertEqual(result.stdout, original)
            self.assertRegex(result.stderr, rb"(?im)^\s+spherical(?: mapping)?:\s+equirectangular")
            self.assertIn(b"<GSpherical:StereoMode>mono</GSpherical:StereoMode>", movie.read_bytes())
