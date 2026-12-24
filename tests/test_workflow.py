import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from copycat import assets
from copycat.analysis.calibration_spec import CalibrationPlan, CalibrationSpec, compact_routes
from copycat.checks.diagnostics import diagnose
from copycat.analysis.project import resolve, sources, write_project
from copycat.editing import apply_edits, Patch, inspect_frames, normalize_axes, patch_data, summary
from copycat.motion import Motion, MotionFile, encode_motion, motion_json
from copycat.checks.review import compare, line_coverage
from copycat.analysis.sampling import SamplingPlan, open_video, presentation_rate
from calibration_projects import layered_projects, single_plan, single_track
from motion_fixtures import opening_motion


def route(i, refs="R10 Y0"):
    return dict(startFrame=i, nodes=refs.split())


def marks():
    return dict(sha256="a"*64, division="1A", fps=30, name="sample",
                pixelsPerMeter=300, cordLength=1.1,
                axle=dict(axis=[0,0,1], evidence="sample", turns=[]),
                ball=[[100,200,1]]*3,
                observations=[dict(frame=i, status="uncertain", lines=[]) for i in range(3)],
                depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.1,leftZ=.2,ballZ=[.3])], grips=[[0,10,20,30,40]],
                steps=[dict(startFrame=0,title="start",note="watch")], routes=[route(0,"R10 Y0"),route(1,"R10 Y0")])


def apply(data, *ops):
    raw = json.dumps(data).encode()
    return patch_data(raw, dict(version="yoyo-patch/2",
                                baseSha256=hashlib.sha256(raw).hexdigest(), operations=ops))


class CalibrationWorkflow(unittest.TestCase):
    def test_neck_wrap_is_an_ordered_guide_not_a_new_attachment(self):
        wrap = dict(type="neck",entry="R",lift=[[0,1],[2,0]],evidence="绳圈从头顶落到颈侧")
        data = marks() | dict(bodyWraps={"loop":wrap},routes=[route(0,"R10 loop Y0")])
        plan = single_plan(data)
        self.assertEqual(plan.ropes[0].supports,[[],[],[]])
        for change in [dict(guides={"loop":[[0,10,20]]}),dict(traced=[[0,1,3]]),
                       dict(bodyWraps={"loop":wrap | dict(lift=[[3,0]])}),
                       dict(bodyWraps={"loop":wrap | dict(lift=[[0,1.1]])}),
                       dict(bodyWraps={"loop":wrap | dict(evidence=" ")})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                single_plan(data | change)

    def test_freehand_requires_independent_weight_and_ordered_release(self):
        s = marks()
        s.update(division="5A", weight=[[25,120,1],[32,136,0],[50,145,.8]],
                 depth=[dict(s["depth"][0],weightZ=.32)],
                 routes=[route(0,"CW R7 Y0"), route(1,"CW Y0"), route(2,"CW L7 Y0")])
        plan = single_plan(s)
        self.assertNotIn("hand",plan)
        self.assertEqual(plan.ropes[0].routes[1],["CW","Y0"])
        self.assertEqual(plan["depth"][0][-1],.32)
        for update in [dict(weight=s["weight"][:2]),dict(depth=marks()["depth"]),
                       dict(routes=[route(0,"CW R7 CW Y0")]),dict(routes=[route(0)]),
                       dict(routes=[route(0,"CW R7 Y0"),route(1,"CW L7 Y0")]),
                       dict(division="1A"),dict(armTransfers=[])]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                single_plan(s | update)

    def test_tie_is_derived_from_the_route(self):
        self.assertNotIn("hand", CalibrationSpec.model_json_schema()["properties"])
        for side in "LR":
            plan = single_plan(marks() | dict(routes=[route(0, side+"10 Y0")]))
            self.assertEqual(plan["hand"], side)
        for rows in ([route(0,"R7 Y0")], [route(0), route(1,"L10 Y0")]):
            with self.assertRaises(ValueError):
                single_plan(marks() | dict(routes=rows))

    def test_schema_and_named_fields(self):
        self.assertIn("tracks", CalibrationSpec.model_json_schema()["required"])
        s = marks()
        s.update(depth=[dict(frame=0, shoulderYawDeg=0, rightZ=.1, leftZ=.2, ballZ=[.3])],
                 phases=[dict(endFrame=0, phase="normal", woundM=0)],
                 routes=[dict(startFrame=0, nodes=["R10", "Y0"]),
                         dict(startFrame=2, nodes=["R10", dict(type="releaseGuide", anchor="L7"), "Y0"])])
        plan = single_plan(s)
        self.assertEqual(plan["depth"], [[0,0,.1,.2,.3]])
        self.assertEqual(plan.ropes[0].routes[2], ["R10","~L7","Y0"])
        self.assertEqual(plan.ropes[0].budgets.tolist(), [1.1]*3)
        plan.check_timeline(SamplingPlan(60,6,2))
        with self.assertRaises(ValueError):
            plan.check_timeline(SamplingPlan(60,8,2))

    def test_bad_data_is_rejected_before_inference(self):
        for update in [dict(typo=True), dict(grips=[]), dict(routes=[route(1,"R10 Y0")]),
                       dict(routes=[route(0,"R10 Y0"),route(0,"R10 L7 Y0")]),
                       dict(routes=[route(0,"R10 missing Y0")]),
                       dict(routes=[route(0,"R10 Y0"),route(2,"R10 L7 R7 Y0")]),
                       dict(routes=[dict(startFrame=0, nodes=["R10 L7","Y0"])]),
                       dict(traced=[[2,3,1]]), dict(phases=[dict(endFrame=0,phase="normal",woundM=0),dict(endFrame=2,phase="throw",woundM=.2)]),
                       dict(steps=[dict(startFrame=3,title="a",note="b")]), dict(behind=[[2,1,"R"]]),
                       dict(guideDepthMm=[[1,{"g":3}]]), dict(guides={"Y0":[[0,0,0]]})]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                single_plan(marks() | update)
        s = marks()
        s["observations"][0].update(status="visible", lines=[[[0,0],[1,1]]], limit=1)
        with self.assertRaisesRegex(ValueError, "masks"):
            single_plan(s)

    def test_compaction_and_route_patch(self):
        for project in layered_projects():
            s, plan = resolve(sources(project))
            for track in s["tracks"]:
                k = s["tracks"].index(track)
                keys = compact_routes(plan.tracks[k]["routes"])
                track["routes"] = [dict(startFrame=i,nodes=nodes,ids=ids) for i,nodes,ids in keys]
            self.assertEqual([r.routes for r in plan.ropes],[r.routes for r in CalibrationPlan(s).ropes])
        self.assertEqual(len(compact_routes(single_plan(marks()).tracks[0]["routes"])),1)
        patched = apply_edits(single_track(marks()), Patch(version="yoyo-patch/2",baseSha256="0"*64,
                              operations=[dict(op="setRoute",cord=0, startFrame=2, nodes=["R10","L7","Y0"]),
                        dict(op="updateStep", index=0, title="changed")]).operations)
        self.assertEqual(patched["steps"][0]["title"], "changed")
        self.assertEqual(CalibrationPlan(patched).ropes[0].routes[2], ["R10","L7","Y0"])

    def test_partial_is_not_passed(self):
        rows = [dict(status="visible", passed=True),dict(status="partial", passed=None)]
        coverage = line_coverage(rows)
        self.assertEqual(coverage["fullyCheckedRatio"], .5)
        self.assertEqual(coverage["verificationStatus"], "partial")
        rows[0]["passed"] = False
        self.assertEqual(line_coverage(rows)["verificationStatus"], "failed")


class MotionWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = opening_motion().model_dump(mode="json", exclude_none=True)

    def test_weight_sweep_and_persistence(self):
        data = copy.deepcopy(self.data)
        data["division"] = "5A"
        for i,f in enumerate(data["frames"]):
            f.update(weight=[(-1)**i*.2,0,.4], weightConfidence=1 if i else 0,
                     balls=[[0,0,.4]], strings=[["CW","Y0"]], wound=[0],phase=["normal"])
        motion = Motion.model_validate(data)
        restored = MotionFile.model_validate_json(motion_json(motion)).expanded
        self.assertEqual(restored, motion)
        self.assertEqual(summary(restored)["issues"]["zeroWeightConfidenceFrames"],[0])
        report = diagnose(restored)
        self.assertEqual(report["weightTrack"]["ball"]["reviewIntervals"],[0,1])
        self.assertEqual(report["weightTrack"]["ball"]["fraction"],.5)
        data["frames"][1]["strings"] = [["CW","CW","Y0"]]
        with self.assertRaisesRegex(ValueError,"配重"):
            Motion.model_validate(data)

    def test_partial_phase_still_checks_every_transition(self):
        for division in ("2A","4A","5A"):
            data = copy.deepcopy(self.data)
            data["division"] = division
            for f in data["frames"]:
                f.pop("phase")
                f.pop("wound")
                if division == "2A":
                    f["axes"] *= 2
                    f["balls"] *= 2
                    f["strings"] = [["R10","Y0"],["L10","Y1"]]
                elif division == "4A":
                    f["strings"] = [["R10",[.4,.1,.3]]]
                else:
                    f.update(weight=[0,0,.1], strings=[["CW","Y0"]])
            count = len(f["balls"])
            data["frames"][1]["strings"][0][1:1] = ["Y0","Y0"]
            data["frames"][1]["phase"] = ["normal"]*count
            with self.subTest(division=division), self.assertRaisesRegex(ValueError, "接触顺序"):
                Motion.model_validate(data)
            data["frames"][1].pop("phase")
            data["frames"][1]["wound"] = [0]*count
            with self.assertRaisesRegex(ValueError, "整段"):
                Motion.model_validate(data)

    def test_views_and_normalization(self):
        clip = Motion.model_validate(self.data)
        out = summary(clip, geometry=True)
        self.assertNotIn("frames", out)
        self.assertEqual(out["frameCount"], 3)
        self.assertEqual(out["issues"]["missingConfidenceFrames"], [0,1,2])
        self.assertEqual(len(inspect_frames(clip, frames="0:1")), 2)
        self.assertEqual(set(inspect_frames(clip, time="0:0", fields="axes")[0]), {"frame","axes","t"})
        for bad in (dict(time="-1:0"), dict(frames="2:1"), dict(fields="bad")):
            with self.assertRaises(ValueError):
                inspect_frames(clip, **bad)
        data = encode_motion(clip)
        data["frames"][0]["axes"] = [[0,0,1.00001]]
        self.assertEqual(normalize_axes(json.dumps(data))["frames"][0]["axes"], [[0,0,1]])
        data["frames"][0]["axes"] = [[0,0,0]]
        with self.assertRaises(ValueError):
            normalize_axes(json.dumps(data))

    def test_hash_bound_edit_preserves_all_frames(self):
        op = dict(op="updateStep", index=0, note="changed")
        stored = encode_motion(Motion.model_validate(self.data))
        edited = apply(stored, op)
        self.assertEqual(edited["frames"], stored["frames"])
        self.assertEqual(edited["steps"][0]["note"], "changed")
        with self.assertRaisesRegex(ValueError, "摘要"):
            patch_data(b"{}", dict(version="yoyo-patch/2",baseSha256="0"*64,operations=[op]))
        with self.assertRaises(ValueError):
            apply(stored, dict(op="setRoute",cord=0,startFrame=0,nodes=["R10","Y0"]))

    def test_presentation_clock_ignores_container_padding_only_for_uniform_pts(self):
        for pts, expected in [([5+i*1000/30 for i in range(6)],30.),
                              ([0,1000/30,70,100,133,166],29.81),([0]*6,29.81)]:
            with patch("copycat.analysis.sampling.cv2.VideoCapture") as video:
                probe = video.return_value
                probe.get.side_effect = pts
                self.assertEqual(presentation_rate("test.mp4",29.81,6),expected)
                probe.release.assert_called_once()

    def test_real_sampling_and_calibration_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root/"high.avi"
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 60, (64,64))
            try:
                for i in range(6):
                    writer.write(np.full((64,64,3), 20*i, np.uint8))
            finally:
                writer.release()
            with open_video(video) as (plan, frames):
                self.assertEqual(plan.fps, 30)
                np.testing.assert_allclose([im.mean() for im in frames], [0,40,80], atol=2)
            spec, motion, report = (root/name for name in ("spec.json","motion.json","report.json"))
            source = marks()
            ledger = dict(sha256=assets.digest(video),fps=source.pop("fps"),observations=[
                dict(row,lines={},balls=[ball]) for row,ball in zip(source.pop("observations"),source.pop("ball"))])
            source.pop("sha256")
            rules = dict(pixelsPerMeter=source.pop("pixelsPerMeter"),tracks=[dict(cordLength=source.pop("cordLength"))])
            source = single_track(source)
            source["version"] = "yoyo-calibration/2"
            raw = json.dumps(ledger).encode()
            source.update(observationsSha256=hashlib.sha256(raw).hexdigest(),cases=dict(test=dict(evidence="test")))
            write_project(spec, dict(observations=raw, hypotheses=json.dumps(source).encode(),
                                     constraints=json.dumps(rules).encode()))
            data = copy.deepcopy(self.data)
            data.update(duration=.1, fps=30)
            for i, f in enumerate(data["frames"]):
                f["t"] = plan.time(i)
            motion.write_text(motion_json(Motion.model_validate(data)), encoding="utf8")
            compare(video, motion, report=report, calibration=spec, substeps=2, at=[.01])
            result = json.loads(report.read_bytes())
            geometry = diagnose(Motion.model_validate(data), at=[.01])
            self.assertEqual(result["coverage"]["verificationStatus"], "unchecked")
            self.assertEqual(result["axles"][0]["cupProjection"], dict(measured=0, samples=[], reviewFrames=[]))
            self.assertEqual(result["ropes"], geometry["ropes"])
            for key, value in geometry["player"][0].items():
                self.assertEqual(result["player"][0][key], value)
            self.assertIsNone(result["player"][0]["passed"])

    def test_shared_assets_and_revisions(self):
        import server
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "DATA", Path(folder)):
            first = "a"*32
            path = server.folder(first)
            path.mkdir()
            (path/"preview.mp4").write_bytes(b"video")
            (path/"input.video").write_bytes(b"source")
            clip = Motion.model_validate(self.data)
            server.save(first, clip, asset_id=assets.register(path))
            clip = MotionFile.model_validate(encode_motion(clip))
            child = server.submit(clip, first)
            again = server.submit(clip, child["id"])
            self.assertEqual(child["assetId"], again["assetId"])
            self.assertEqual(again["parentId"], child["id"])
            self.assertEqual(server.video(again["id"]).path.read_bytes(), b"video")
            self.assertFalse((server.folder(child["id"])/"preview.mp4").exists())
            self.assertEqual(len(server.clips()), 3)

    def test_compact_roundtrip_with_sparse_fields_and_explicit_time(self):
        data = encode_motion(Motion.model_validate(self.data))
        frames = data["frames"]
        self.assertEqual(len(frames[0]["L"]),20)
        self.assertNotIn("axes",frames[1])
        frames[1]["t"] = .02
        frames[1]["axes"] = [[1,0,0]]
        frames[0]["confidence"] = [0]
        clip = MotionFile.model_validate(data).expanded
        self.assertEqual(clip.frames[2].axes, [(1,0,0)])
        self.assertEqual(clip.frames[1].t, .02)
        self.assertIsNone(clip.frames[1].confidence)
        self.assertEqual(MotionFile.model_validate(encode_motion(clip)).expanded, clip)
        frames[0].pop("axes")
        with self.assertRaisesRegex(ValueError,"首帧"):
            MotionFile.model_validate(data)
        with self.assertRaises(ValueError):
            MotionFile.model_validate(self.data)
