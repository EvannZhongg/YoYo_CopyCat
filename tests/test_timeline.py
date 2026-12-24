import hashlib
import json
import unittest

from copycat.analysis.calibration_spec import CalibrationPlan, compact_routes
from copycat.analysis.timeline import Timeline, compile_timeline, timelines
from copycat.analysis.window import inspect_calibration
from copycat.analysis.project import resolve, sources
from copycat.editing import apply_edits, Patch, patch_data, patch_preview
from copycat.physics.surface import match_wraps
from calibration_projects import layered_projects, single_track


def marks(count=8):
    return single_track(dict(sha256="a"*64, division="1A", fps=30, name="sample",
                pixelsPerMeter=300, cordLength=1.1,
                axle=dict(axis=[0,0,1], evidence="sample", turns=[]),
                ball=[[100,200,1]]*count,
                observations=[dict(frame=i, status="uncertain", lines=[]) for i in range(count)],
                depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.1,leftZ=.2,ballZ=[.3])],
                grips=[[0,10,20,30,40]], steps=[dict(startFrame=0,title="start",note="watch")],
                routes=[dict(startFrame=0,nodes=["R10","Y0"])]))


def support(joint="L7", along=.5):
    return dict(type="support", joint=joint, along=along, side="front", layer=0, evidence="折返随指移动")


def apply(data, *ops):
    raw = json.dumps(data).encode()
    if "division" in data:
        patch = Patch(version="yoyo-patch/2",baseSha256=hashlib.sha256(raw).hexdigest(),operations=ops)
        result = apply_edits(json.loads(raw),patch.operations)
        CalibrationPlan(result)
        return result
    return patch_data(raw,dict(version="yoyo-patch/2",baseSha256=hashlib.sha256(raw).hexdigest(),
                               operations=ops))


def timeline():
    return dict(op="setTimeline",cord=0,start=1,end=6,visits=[dict(id="a",ref="R10"),dict(id="b",ref="Y0")],
                events=[dict(frame=2,action="pickup",between=["a","b"],id="left",ref="L6"),
                        dict(frame=3,action="slide",id="left",ref=support()),
                        dict(frame=3,action="pickup",between=["a","left"],id="mount",ref="Y0"),
                        dict(frame=4,action="release",id="mount"),
                        dict(frame=5,action="release",id="left")],
                shape=[dict(start=5,end=5,between=["a","b"],via=[dict(type="releaseGuide",anchor="L7")])])


class TimelineEdits(unittest.TestCase):
    def test_correcting_a_layer_across_a_whole_visit_is_not_a_slide(self):
        plan = marks()
        plan["tracks"][0]["routes"] = [dict(startFrame=0, nodes=["R10",support(),"Y0",support(),"Y0"],
                               ids=["tie","outer","mount","inner","end"])]
        edit = dict(op="setSupport",cord=0,start=0,end=7,id="outer",support=dict(support(),layer=1))
        corrected = apply(plan,edit)
        self.assertEqual([s["layer"] for s in CalibrationPlan(corrected).ropes[0].supports[0]], [1,0])
        with self.assertRaisesRegex(ValueError, "接触顺序"):
            apply(plan,dict(edit,start=1))
        view, = timelines(plan["tracks"][0]["routes"],0,7)
        view["events"] = [dict(frame=1,action="slide",id="outer",ref=edit["support"])]
        with self.assertRaisesRegex(ValueError, "滑动不能换层"):
            compile_timeline(Timeline.model_validate(view))

    def test_repeat_visits_cannot_silently_swap_or_inherit_the_released_side(self):
        s = marks()
        first = dict(startFrame=0,nodes=["R10","L7","Y0","L7","Y0"],ids=["tie","a","m","b","end"])
        s["tracks"][0]["routes"] = [first,dict(first,startFrame=1,ids=["tie","b","m","a","end"])]
        with self.assertRaisesRegex(ValueError,"id"):
            CalibrationPlan(s)
        s["tracks"][0]["routes"][1] = dict(startFrame=1,nodes=["R10","Y0","L6","Y0"],ids=["tie","m","b","end"])
        p = CalibrationPlan(s).ropes[0]
        states = match_wraps({(1,0):"front",(1,1):"back"}, *p.support_ids[:2], p.routes[1])
        self.assertEqual(states,{(1,0):"back"})
        self.assertEqual(match_wraps(states,["b"],["new"],p.routes[1]),{})

    def test_inferred_names_stay_local_across_view_boundaries(self):
        s = marks()
        s["tracks"][0]["routes"] += [dict(startFrame=1,nodes=["R10","L7","Y0"]),
                        dict(startFrame=4,nodes=["R10","Y0","L7","Y0"])]
        first = timelines(s["tracks"][0]["routes"],2,3)[0]["visits"][1]["id"]
        self.assertEqual(first,timelines(s["tracks"][0]["routes"],1,1)[0]["visits"][1]["id"])
        with self.assertRaises(ValueError):
            apply(s,dict(op="setShape",cord=0,start=2,end=4,between=["start",first],via=[]))

    def test_events_and_restoration(self):
        data = apply(marks(),timeline())
        plan = CalibrationPlan(data).ropes[0]
        self.assertEqual(plan.routes, [s.split() for s in (
            "R10 Y0","R10 Y0","R10 L6 Y0","R10 Y0 L7 Y0","R10 L7 Y0","R10 ~L7 Y0","R10 Y0","R10 Y0")])
        self.assertEqual(plan.supports[3][0]["along"],.5)
        self.assertEqual(data["tracks"][0]["routes"][-1],dict(startFrame=7,nodes=["R10","Y0"]))
        self.assertEqual(data["tracks"][0]["routes"][3]["ids"],["a","mount","left","b"])
        revised = apply(data,dict(op="setSupport",cord=0,start=2,end=4,id="left",support=support("L6")))
        self.assertEqual(CalibrationPlan(revised).ropes[0].routes[3],["R10","Y0","L6","Y0"])
        self.assertEqual(CalibrationPlan(revised).ropes[0].routes[5:],plan.routes[5:])

    def test_contact_identity_and_guide_preservation(self):
        data = marks()
        data["tracks"][0]["routes"] = [dict(startFrame=0,nodes=["R10","L7","Y0","L7","Y0"]),
                          dict(startFrame=4,nodes=["R10","L7","g","Y0","L7","Y0"])]
        data["tracks"][0]["guides"] = {"g":[[4,10,12]]}
        changed = apply(data,dict(op="setSupport",cord=0,start=2,end=5,id="v3",support=support()),
                        dict(op="setShape",cord=0,start=3,end=4,between=["v3","end"],via=["g"]))
        rope = CalibrationPlan(changed).ropes[0]
        self.assertEqual(rope.routes[4], ["R10","L7","g","Y0","L7","g","Y0"])
        self.assertEqual(rope.routes[5], ["R10","L7","g","Y0","L7","Y0"])
        self.assertEqual([r["along"] for r in rope.supports[4]],[0,.5])
        self.assertEqual(rope.supports[6][1]["along"],0)
        view = inspect_calibration(json.dumps(changed).encode(),"1:5")
        self.assertEqual(view["tracks"][0]["segmentCount"],1)
        self.assertEqual(view["tracks"][0]["timeline"][0]["events"][0]["frame"],2)
        self.assertEqual([v["start"] for v in view["tracks"][0]["boundaries"]],[0,6])
        self.assertEqual(apply(changed,dict(op="setTimeline",cord=0, **view["tracks"][0]["timeline"][0]))["tracks"][0]["routes"][-1],
                         changed["tracks"][0]["routes"][-1])

    def test_invalid_events_and_targets(self):
        for op in [
            dict(op="setSupport",cord=0, start=1,end=1,id="start",support=support()),
            dict(op="setShape",cord=0, start=1,end=1,between=["end","start"],via=[]),
            dict(op="setShape",cord=0, start=1,end=1,between=["start","end"],via=["L7"]),
            dict(op="setShape",cord=0, start=1,end=8,between=["start","end"],via=[]),
            dict(op="setRoute",cord=0,startFrame=1,nodes=["R10","Y0"],ids=["a","a"]),
            timeline() | dict(end=4),
            timeline() | dict(visits=[dict(id="a",ref="R10"),dict(id="a",ref="Y0")]),
            timeline() | dict(shape=[dict(start=1,end=3,between=["a","b"],via=[])]),
            timeline() | dict(shape=[timeline()["shape"][0]]*2),
            timeline() | dict(events=[dict(frame=2,action="release",id="a")]),
            timeline() | dict(events=[timeline()["events"][0],
                                      dict(frame=3,action="slide",id="left",ref="R7")]),
            timeline() | dict(events=[timeline()["events"][0],
                                      dict(frame=2,action="release",id="left")])
        ]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                apply(marks(),op)

    def test_observation_ledger_track_edit_and_preview(self):
        s = marks()
        ledger = {k:s[k] for k in ("observations","sha256","fps")}
        ledger["observations"] = [dict(r,lines={}) for r in ledger["observations"]]
        ledger["observations"][2]["status"]="pending"
        updated = apply(ledger,dict(op="setObservations", rows=[
            dict(frame=2,status="partial",lines={"s":[[0,1],[10,12]]})]))
        raw = json.dumps(ledger).encode()
        self.assertEqual(inspect_calibration(raw,"1:4")["pending"],[2])
        self.assertEqual(patch_preview(raw,updated)["changedKeys"],dict(observations=[2]))
        with self.assertRaises(ValueError):
            apply(ledger,timeline())
        tracks = dict(op="setTracks",cord=0,ball=[[2,11,12,0]],grips=[[5,2,4,6,8]],
                      depth=[dict(s["depth"][0],frame=3,ballZ=[.5])],guides={"depth":[[2,110,125]]})
        out = apply(s,tracks)
        self.assertEqual(out["tracks"][0]["ball"][2],[11,12,0])
        view = inspect_calibration(json.dumps(out).encode(),"1:2","tracks")
        self.assertEqual(view["grips"][-1][0],5)
        self.assertEqual(view["depth"][-1]["frame"],3)
        self.assertEqual(patch_preview(json.dumps(s).encode(),out)["changedKeys"]["tracks"][0]["ball"],[2])
        for op in [dict(op="setTracks",cord=0,weight=[[0,0,0,1]]),
                   dict(op="setTracks",cord=0,grips=[[0,1,1,1,1]]*2),
                   dict(op="setTracks",cord=0,ball=[[8,1,2,1]]),
                   dict(op="setObservations",rows=[dict(frame=0,status="visible",lines=[])])]:
            with self.assertRaises(ValueError):
                apply(s,op)

    def test_all_project_calibrations_roundtrip(self):
        for project in layered_projects():
            s, _ = resolve(sources(project))
            for k,track in enumerate(s["tracks"]):
                segments = timelines(track["routes"],0,len(track["ball"])-1)
                keys = [r for window in segments for r in compile_timeline(Timeline.model_validate(window))]
                original = CalibrationPlan(s).ropes[k]
                track["routes"] = keys
                restored = CalibrationPlan(s).ropes[k]
                self.assertEqual(restored.routes,original.routes)
                self.assertEqual(restored.supports,original.supports)
                self.assertEqual([{k:v for k,v in r.items() if k!="ids"} for r in keys],
                                 [dict(startFrame=i,nodes=v) for i,v,_ in compact_routes(original["routes"])])

    def test_window_guards(self):
        raw = json.dumps(marks()).encode()
        for bad in ("-1:1","1:8","2:1","1.2:2"):
            with self.assertRaises(ValueError):
                inspect_calibration(raw,bad)
        with self.assertRaises(ValueError):
            inspect_calibration(raw,"0:2","invalid")
        with self.assertRaisesRegex(ValueError,"摘要"):
            inspect_calibration(raw,"1:2",report={"calibrationSha256":"a"*64})
        report = dict(calibrationSha256=hashlib.sha256(raw).hexdigest())
        with self.assertRaisesRegex(ValueError,"不完整"):
            inspect_calibration(raw,"1:2",report=report)
        with self.assertRaisesRegex(ValueError,"顺序或数量"):
            inspect_calibration(raw,"1:2",report=dict(report,sourceFrames=[{"frame":0}]))
