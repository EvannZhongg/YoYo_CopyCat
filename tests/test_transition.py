"""Temporal behaviour of the free span at a finger pickup or release."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

import numpy as np

from copycat.motion import contact_id, reference
from copycat.physics.cord import Groove, anchor, arc
from copycat.physics.fingers import contact_timeline
from copycat.physics.transition import fit_transitions


def example():
    # Left index already carries the first visit. Only the final R7-Y0
    # span should develop a bight when a second visit arrives.
    frames,marks,records = [],[],{}
    for i in range(6):
        left,right = [np.ones(3).tolist() for _ in range(21)], [[0.,0.,0.]]*21
        left[5:9] = [[.12,.16,z] for z in (-.04,-.01,.01,.04)]
        right[10] = [0.,.22,0.]
        path = ["R10","L7","Y0","R7"]
        if i==5:
            path.append("L6")
        else:
            path.extend([[x,0.,0.] for x in np.arange(.02,.24,.02)])
        path.append("Y0")
        marks.append([dict(joint=k,along=.5 if k=="L6" else 0.,side="auto",layer=0)
                      for k in path[1:] if isinstance(k,str) and k!="Y0"])
        frames.append(dict(L=left,R=right,balls=[[.24,0.,0.]],t=i/30,axes=[[0.,0.,1.]],
                           strings=[path],unresolved=[0.]))
        records[i] = None,np.array([not reference(k) for k in path])
    # The other leg already explains the horizontal observation.
    row = dict(lines=[[[120,100],[240,100]]],status="partial")
    class Spec(dict):
        rope = SimpleNamespace(supports=marks)
        fit_observations = [row]*6
    spec = Spec(pixelsPerMeter=500,ball=[[240,100,1]]*6)
    return frames,spec,records


def length(f):
    return arc([anchor(f,k) for k in f["strings"][0]])[-1]


class TestTransition(unittest.TestCase):
    def test_moving_finger_crosses_before_any_wrap_is_imposed(self):
        frames,spec,records = example()
        # The index moves through the horizontal free span in one exposure.
        # Moving the unbound bight towards it as well would double the catch.
        frames[-1]["L"][5:9] = [[.12,-.16,z] for z in (-.04,-.01,.01,.04)]
        original = deepcopy(frames)
        fit_transitions(frames,0,[1.4]*6,spec,records,Groove.for_division("1A"))
        self.assertEqual(frames,original)

    def test_visible_assigned_straight_leg_wins_over_slack(self):
        frames,spec,records = example()
        spec.fit_observations[4] = dict(status="visible",limit=1,masks=None,
            lines=[[[120,100],[240,100]]],lineHints=[dict(span=3,weight=.01)])
        original = deepcopy(frames)
        fit_transitions(frames,0,[1.4]*6,spec,records,Groove.for_division("1A"))
        self.assertEqual(frames,original)

    def test_diagnostic_uses_split_span_not_existing_contact(self):
        frames,_,_ = example()
        free,held = frames[-2:]
        free["unresolved"] = [.2]
        # The first visit to L7 is already within 1 cm of L6. The span
        # about to split, however, is 16 cm away from the new station.
        for f in (free,held):
            for j,k in enumerate(f["strings"][0]):
                if isinstance(k,str) and k in ("L6","L7","R7"):
                    f["strings"][0][j] = dict(joint=k,point=f[k[0]][int(k[1:])],
                                               along=.5 if k=="L6" else 0.,side="auto",layer=0)
        result = contact_timeline([free,held,free])
        pickup,release = result["events"]
        self.assertAlmostEqual(pickup["freeGapMm"],160-result["thresholdMm"]["LIndex"])
        self.assertEqual(pickup["freeGapMm"],release["freeGapMm"])
        self.assertGreater(pickup["spanDeltaMm"],100.)
        self.assertEqual(pickup["spanDeltaMm"],-release["spanDeltaMm"])
        self.assertEqual(pickup["unresolvedDeltaMm"],-200.)
        self.assertEqual(release["unresolvedDeltaMm"],200.)

    def test_ordered_free_span_and_reserve(self):
        frames,spec,records = example()
        original = deepcopy(frames)
        fit_transitions(frames,0,[1.4]*6,spec,records,Groove.for_division("1A"))
        self.assertLess(abs(length(frames[-1])-length(frames[-2])),
                        abs(length(original[-1])-length(original[-2])))
        self.assertGreater(max(x[1] for x in frames[-2]["strings"][0][4:-1]),.08)
        self.assertEqual(frames[0],original[0])
        self.assertEqual(frames[-1],original[-1])
        for f,old in zip(frames,original):
            self.assertEqual(f["strings"][0][:4],old["strings"][0][:4])
            self.assertLessEqual(length(f),1.4)
            self.assertEqual([contact_id(k) for k in f["strings"][0] if reference(k)],
                             [contact_id(k) for k in old["strings"][0] if reference(k)])

    def test_explicit_lock_and_winding_are_not_free_slack(self):
        for mode in ("locked","winding","missing","noEvidence"):
            with self.subTest(mode=mode):
                frames,spec,records = example()
                old = deepcopy(frames)
                budgets = [1.4]*6
                if mode=="locked":
                    records[4][1][7] = False
                elif mode=="winding":
                    budgets = [length(f)+.1 for f in frames]
                elif mode=="missing":
                    del records[4]
                else:
                    spec.fit_observations[4] = dict(status="not_visible",lines=[])
                fit_transitions(frames,0,budgets,spec,records,Groove.for_division("1A"))
                self.assertEqual(frames,old)

    def test_release_is_pickup_in_reverse(self):
        frames,spec,records = example()
        backward = deepcopy(frames[::-1])
        groove = Groove.for_division("1A")
        fit_transitions(frames,0,[1.4]*6,spec,records,groove)
        spec.rope.supports.reverse()
        for i,f in enumerate(backward):
            f["t"] = i/30
        fit_transitions(backward,0,[1.4]*6,spec,{5-i:v for i,v in records.items()},groove)
        self.assertEqual([f["strings"] for f in frames],[f["strings"] for f in backward[::-1]])
