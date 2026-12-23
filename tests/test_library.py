import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

import server
from copycat.motion import MotionFile, ROOT


class Library(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((ROOT / "tests/fixtures/motion.json").read_bytes())
        cls.clip = MotionFile.model_validate(dict(data, frames=data["frames"][:3])).expanded

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(server, "DATA", Path(temp.name)))
        self.key = "a" * 32
        self.meta = server.save(self.key, self.clip, asset_id="b" * 64, parent="c" * 32)
        self.path = server.folder(self.key)

    def test_rename_preserves_order_video_and_tracks(self):
        server.save("d" * 32, self.clip)
        before = server.clips()
        self.assertEqual(server.clips("1A"), before)
        self.assertEqual(server.clips("5A"), [])
        original = json.loads(server.motion(self.key).path.read_bytes())
        name = '练习 <第二版> "🌟"'
        result = server.rename_clip(self.key, server.RenameClip(name="  " + name + "  "))
        self.assertEqual(result, self.meta | {"name": name})
        self.assertEqual(server.job(self.key)["clip"], result)
        self.assertEqual([r["id"] for r in before], [r["id"] for r in server.clips()])
        self.assertIn(result, server.clips("1A"))
        self.assertEqual(json.loads(server.motion(self.key).path.read_bytes()), original | {"name": name})

    def test_rename_input_and_invalid_ids(self):
        for value in ("", " \t ", "字" * 121, None, 123):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                server.RenameClip(name=value)
        with self.assertRaises(ValidationError):
            server.RenameClip(name="a", division="5A")
        change = server.RenameClip(name="字" * 120)
        for key, status in (("demo", 404), ("../", 404), ("b" * 32, 404)):
            with self.subTest(key=key), self.assertRaises(HTTPException) as exc:
                server.rename_clip(key, change)
            self.assertEqual(exc.exception.status_code, status)

    def test_metadata_failure_restores_motion(self):
        path = self.path / "motion.json"
        original = path.read_bytes()
        replace = server.replace_json

        def fail_meta(file, data):
            if file.name == "meta.json":
                raise OSError("metadata unavailable")
            replace(file, data)

        with patch.object(server, "replace_json", fail_meta), self.assertRaises(OSError):
            server.rename_clip(self.key, server.RenameClip(name="new"))
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(server.clips(), [self.meta])
        self.assertFalse(list(self.path.glob("*.tmp")))

    def test_delete_preserves_shared_video_until_last_revision(self):
        media = server.assets.directory(server.DATA, self.meta["assetId"])
        media.mkdir(parents=True)
        (media / "preview.mp4").write_bytes(b"preview")
        (media / "input.video").write_bytes(b"original")
        revision = "d" * 32
        server.save(revision, self.clip, asset_id=self.meta["assetId"], parent=self.key)
        server.delete_clip(self.key)
        self.assertFalse(self.path.exists())
        self.assertEqual([r["id"] for r in server.clips()], [revision])
        self.assertEqual(server.video(revision).path.read_bytes(), b"preview")
        self.assertEqual((media / "input.video").read_bytes(), b"original")
        server.delete_clip(revision)
        self.assertFalse(media.exists())
        self.assertEqual(server.clips(), [])

    def test_delete_import_and_protect_pending_jobs(self):
        key = "d" * 32
        server.save(key, self.clip)
        server.delete_clip(key)
        with patch.object(server, "jobs", {self.key: {"progress": 95}}):
            for invalid, code in (("demo", 404), ("../", 404), (key, 404), (self.key, 409)):
                with self.subTest(key=invalid), self.assertRaises(HTTPException) as error:
                    server.delete_clip(invalid)
                self.assertEqual(error.exception.status_code, code)
        self.assertEqual(server.clips(), [self.meta])

    def test_locked_video_rolls_back_deletion(self):
        media = server.assets.directory(server.DATA, self.meta["assetId"])
        media.mkdir(parents=True)
        rename = Path.rename

        def locked(path, target):
            if path == media:
                raise PermissionError("busy")
            return rename(path, target)

        with patch.object(Path, "rename", locked), self.assertRaises(HTTPException) as error:
            server.delete_clip(self.key)
        self.assertEqual(error.exception.status_code, 409)
        self.assertTrue(media.is_dir())
        self.assertTrue(server.motion(self.key).path.is_file())
        self.assertEqual(server.clips(), [self.meta])
