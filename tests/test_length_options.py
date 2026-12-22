"""Check that the CLI and upload worker preserve cord order and auto selection."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException, UploadFile

import server
import yoyo


class LengthOptions(unittest.TestCase):
    def test_analyze_cli(self):
        for flags, mode, lengths in [
            ([], None, None),
            (["--length-mode", "adaptive", "--cord-length", ".95"], "adaptive", [.95]),
            (["--length-mode", "fixed", "--cord-length", ".95", "1.02"], "fixed", [.95, 1.02]),
        ]:
            args = yoyo.parser().parse_args(["analyze", "pair.mp4", "-d", "3A", *flags])
            with self.subTest(flags=flags), patch("copycat.analysis.analyze.analyze") as analyze, \
                    patch.object(yoyo, "motion_json"), patch.object(yoyo, "emit"):
                yoyo.run(args)
                self.assertEqual(analyze.call_args.kwargs["length_mode"], mode)
                self.assertEqual(analyze.call_args.kwargs["cord_lengths"], lengths)

    def test_upload_worker(self):
        options = dict(length_mode="fixed", cord_lengths=[.95, 1.02])
        with TemporaryDirectory() as folder, patch.object(server, "DATA", Path(folder)), \
                patch.object(server, "jobs", {}), patch.object(server.queue, "submit") as submit, \
                patch("copycat.analysis.analyze.analyze") as analyze, \
                patch.object(server, "preview"), patch.object(server, "save"):
            for division in ("2A", "3A"):
                video = UploadFile(BytesIO(b"source"), size=6, filename="pair.mp4")
                key = server.upload(video, division, **options)["id"]
                worker, *args = submit.call_args.args
                worker(*args, **submit.call_args.kwargs)
                self.assertEqual(analyze.call_args.kwargs, options)
                self.assertNotIn(key, server.jobs)

    def test_invalid_options_do_not_create_jobs(self):
        with TemporaryDirectory() as folder, patch.object(server, "DATA", Path(folder)), \
                patch.object(server.queue, "submit") as submit:
            for division, lengths in [("2A", [1.]*3), ("4A", [1., 1.]), ("1A", [1., 1.]), ("5A", [0.])]:
                video = UploadFile(BytesIO(b"source"), size=6, filename="clip.mp4")
                with self.subTest(division=division), self.assertRaises(HTTPException) as error:
                    server.upload(video, division, "adaptive", lengths)
                self.assertEqual(error.exception.status_code, 422)
            self.assertFalse(list(Path(folder).iterdir()))
            submit.assert_not_called()
