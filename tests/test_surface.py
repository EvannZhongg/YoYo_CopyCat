"""Contact geometry independent of the tracking and arm fitters."""
import unittest
from unittest.mock import patch

import numpy as np

from copycat.motion import CORD_RADIUS, RIG
from copycat.physics.armcord import body_gaps
from copycat.physics.cord import anchor, arc
from copycat.physics.fingers import DISPLAY, closest_pairs, finger_report, sampled_penetrations
from copycat.physics.surface import project, register, reserve_folds, solve_surfaces, transport_normal
from copycat.playback import sample


def frame(route, ball_x=.25):
    # The index runs along Y at the origin. Only the tied middle finger
    # and this index intersect the plane containing the measured string.
    left = [[1., 1., 1.]] * 21
    right = [[-1., 1., 1.]] * 21
    left[5:9] = [[0., y, 0.] for y in (-.067, -.026, 0., .019)]
    right[9:13] = [[-.2, y, 0.] for y in (-.045, 0., .029, .05)]
    return dict(L=left, R=right, balls=[[ball_x, 0., 0.]], strings=[route])


class Surface(unittest.TestCase):
    def solve(self, f, **options):
        route, _ = project(f, 0, **options)
        report = finger_report(dict(f, strings=[route]))
        self.assertEqual(report["penetrations"], [])
        self.assertEqual((route[0], route[-1]), ("R10", "Y0"))
        return route, np.array([anchor(f, k) for k in route])

    def test_only_inferred_support_can_slide_on_a_blocked_phalanx(self):
        f = dict(frame(["R10", "L7", "Y0"]), body=[])
        def blocked(trial, index, marks, *args, **kwargs):
            if not marks or marks[0]["along"]<.5:
                raise ValueError("blocked")
            return project(trial,index,marks,*args,**kwargs)

        with patch("copycat.physics.surface.project",side_effect=blocked):
            with self.assertRaisesRegex(ValueError,"blocked"):
                register(f,0,[dict(joint="L7",along=0.,side="auto",layer=0)],{},None,True,None,0)
            register(f,0,None,{},None,True,None,0)
        contact, = [k for k in f["strings"][0] if isinstance(k,dict)]
        self.assertEqual((contact["joint"],contact["along"]),("L7",.5))

    def test_requested_hemisphere_and_station_on_a_straight_span(self):
        f = frame(["R10", "L7", "Y0"])
        for side, sign in (("front", 1), ("back", -1)):
            for along in (0., .4, 1.):
                with self.subTest(side=side, along=along):
                    mark = dict(joint="L7", side=side, layer=0, along=along)
                    route, points = self.solve(f, marks=[mark])
                    support, = [k for k in route if isinstance(k, dict)]
                    self.assertEqual(support, dict(mark, point=support["point"]))
                    x, y, z = support["point"]
                    self.assertAlmostEqual(x, 0.)
                    self.assertAlmostEqual(y, .019 * along)
                    self.assertGreaterEqual(sign * z, DISPLAY[1])
                    self.assertLessEqual(sign * z, DISPLAY[1] + .00035)
                    self.assertGreater(arc(points)[-1], .45)

    def test_auto_pickup_stays_on_the_approaching_side_as_pull_reverses(self):
        # The free span approaches from behind the index. As the ends
        # rise through the straight configuration the reaction reverses,
        # without a release or a remount on the far side.
        frames = []
        for i,z in enumerate((-.06,-.04,0.,.08)):
            f = frame(["R10","L7","Y0"] if i else ["R10","Y0"])
            f["R"][10][2] = f["balls"][0][2] = z
            frames.append(dict(f,t=i/30,body=[[0.,1.,0.]]*17))
        solve_surfaces(frames,0)
        for f in frames[1:]:
            self.assertFalse(finger_report(f)["penetrations"])
            contact, = [k for k in f["strings"][0] if isinstance(k,dict)]
            self.assertLess(contact["point"][2],-DISPLAY[1])
        queries = [(i,i+1,(i+u)/30) for i in range(3) for u in (.25,.5,.75)]
        for (i,j,_),row in zip(queries,sample(frames,queries,division="1A"),strict=True):
            path = np.array(row["path"])
            self.assertFalse(sampled_penetrations(frames[i],frames[j],row["u"],path))
            center = np.zeros((1,3))
            _,p = closest_pairs(center,center,path[:-1],path[1:])
            self.assertLess(p[0,2],0.)

    def test_approach_uses_only_the_split_material_span_and_respects_explicit_side(self):
        # The return through the same area is closer to the finger, but
        # the pickup splits the span before the axle, not after it.
        before = frame(["R10", [0.,0.,-.04], "Y0", [0.,0.,.012], "Y0"])
        after = frame(["R10", "L7", "Y0", [0.,0.,.012], "Y0"])
        for side,sign in (("auto",-1),("front",1)):
            mark = dict(joint="L7",side=side,layer=0,along=0.)
            path,_ = self.solve(after,marks=[mark],previous=before)
            contact, = [k for k in path if isinstance(k,dict)]
            self.assertGreater(sign*contact["point"][2],DISPLAY[1])

    def test_pad_normal_follows_finger_rotation(self):
        x,y,z = np.eye(3)
        np.testing.assert_allclose(transport_normal(z,y,z),-y)
        np.testing.assert_allclose(transport_normal(x,y,z),x)
        np.testing.assert_allclose(transport_normal(z,y,-y),z)

    def test_return_takes_opposite_tangents_and_pays_for_the_arc(self):
        f = frame(["R10", "Y0", "L7", "Y0"], ball_x=-.1)
        route, points = self.solve(f, budget=.334)
        self.assertEqual([k for k in route if isinstance(k, str)], ["R10", "Y0", "Y0"])
        ring = points[2:-1]
        self.assertLess(ring[0, 2] * ring[-1, 2], 0.)
        for p in ring[[0, -1]]:
            self.assertAlmostEqual(p @ (points[-1] - p), 0., delta=1e-9)
        # Two tangents from a point d away and the longer of the two
        # circular arcs between them. Chords slightly shorten the polygon.
        r, d = np.linalg.norm(ring[0]), .1
        ideal = .1 + 2 * np.sqrt(d*d - r*r) + r * (np.pi + 2 * np.arcsin(r/d))
        length = arc(points)[-1]
        self.assertAlmostEqual(length, ideal, delta=.0002)
        self.assertLessEqual(length, .334)
        # A centre-to-centre budget would fit the old fold exactly.
        with self.assertRaisesRegex(ValueError, "预算"):
            project(f, 0, budget=.3)

    def test_axle_release_keeps_tangent_order_on_a_loaded_finger(self):
        before = frame(["R10", "Y0", "L7", "Y0"], ball_x=-.1)
        _, prior = project(before,0)
        for z in (-.08,.08):
            after = frame(["R10","L7","Y0"], ball_x=-.1)
            after["R"][9:13] = [[x,y,z] for x,y,_ in after["R"][9:13]]
            _, state = project(after,0,prior=prior,previous=before,adaptive=True)
            old, = prior.values()
            new, = state.values()
            self.assertTrue(old.folded and new.folded)
            self.assertNotEqual(old.neighbors,new.neighbors)
            self.assertGreater(old.entry*new.entry,0.)

    def test_fixed_budget_adjusts_free_bend_without_shortening_the_wrap(self):
        f = frame(["R10", [-.15, .025, 0.], "Y0", "L7", "Y0"], ball_x=-.1)
        _, unrestrained = self.solve(f)
        _, fitted = self.solve(f, budget=.34, adaptive=False)
        self.assertGreater(arc(unrestrained)[-1], .34)
        self.assertAlmostEqual(arc(fitted)[-1], .34, delta=1e-7)
        np.testing.assert_allclose(fitted[2:], unrestrained[2:], atol=1e-8)

    def test_clear_length_iterations_share_one_body_query(self):
        f = frame(["R10",[-.15,.04,0.],"Y0"],ball_x=-.1)
        f["body"] = [[0.,1.,0.]]*17
        # The 3 mm step cap forces several accepted steps. The whole path
        # stays well outside the body, so all of them use the same bound.
        with patch("copycat.physics.surface.body_gaps",wraps=body_gaps) as gaps:
            _, fitted = self.solve(f,budget=.108,adaptive=False,body_constraint=True)
            self.assertEqual(gaps.call_count,1)
        self.assertAlmostEqual(arc(fitted)[-1],.108,delta=2e-8)
        self.assertLess(fitted[1,1],.025)

    def test_body_margin_uses_cumulative_motion_since_last_query(self):
        f = frame(["R10",[-.13,.06,0.],"Y0"],ball_x=-.06)
        body = np.tile([0.,-1.,0.],(17,1))
        # Move the bend towards the crown. A series of small steps can
        # enter the contact margin even if each individual step is safe.
        body[3:5] = [-.13,.013-RIG["headRadius"]-CORD_RADIUS,0.]
        f["body"] = body.tolist()
        _, initial = self.solve(f)
        self.assertGreater(body_gaps(body,initial)[0].min(),.006)
        with patch("copycat.physics.surface.body_gaps",wraps=body_gaps) as gaps:
            _, fitted = self.solve(f,budget=.144,adaptive=False,body_constraint=True)
            self.assertGreater(gaps.call_count,1)
        gap = body_gaps(body,fitted)[0].min()
        self.assertGreaterEqual(gap,0.)
        self.assertLess(gap,.003)

    def test_impossible_pin_budget_skips_contact_iterations(self):
        f = frame(["R10",[-.15,.04,0.],"Y0"],ball_x=-.1)
        f["body"] = [[0.,1.,0.]]*17
        with patch("copycat.physics.surface.body_gaps",wraps=body_gaps) as gaps:
            with self.assertRaisesRegex(ValueError,"预算"):
                project(f,0,budget=.108,locked=(1,),body_constraint=True)
            gaps.assert_not_called()

    def test_backtracking_rejects_length_before_rechecking_a_close_edge(self):
        f = frame(["R10",[-.15,.04,0.],"Y0"],ball_x=-.1)
        body = np.tile([0.,1.,0.],(17,1))
        body[3:5] = [-.15,.041+RIG["headRadius"]+CORD_RADIUS,0.]
        f["body"] = body.tolist()
        # Every fraction of this step lengthens an already overlong path.
        # The bend is inside the body margin, so caching alone cannot help.
        step = np.zeros((3,3))
        step[1,1] = .002
        with patch("copycat.physics.surface.FactorGraph.step",return_value=step) as solve, \
             patch("copycat.physics.surface.body_gaps",wraps=body_gaps) as gaps:
            with self.assertRaisesRegex(ValueError,"预算"):
                project(f,0,budget=.115,adaptive=False,body_constraint=True)
            solve.assert_called_once()
            self.assertEqual(gaps.call_count,1)

    def test_lock_on_one_visit_fixes_the_shared_junction(self):
        junction = [-.12,.04,.01]
        f = frame(["R10", junction, [-.08,.06,.03], junction.copy(), "Y0"], ball_x=-.1)
        _, initial = self.solve(f)
        budget = arc(initial)[-1]-.006
        _, fitted = self.solve(f, budget=budget, adaptive=False, locked=(3,))
        np.testing.assert_array_equal(fitted[[1,3]], [junction,junction])
        self.assertAlmostEqual(arc(fitted)[-1],budget,delta=1e-7)

    def test_body_clearance_even_when_length_is_already_feasible(self):
        # Only the middle of the horizontal edge clips the head by 1 mm.
        # The normal has a Z component. With measured depth locked,
        # fixed length requires compensating for the downward move in X.
        f = frame(["R10",[-.08,.07,0.],[.08,.07,0.],"Y0"])
        body = np.tile([0.,1.,0.],(17,1))
        body[3:5] = [0.,.07,0.] + (RIG["headRadius"]+CORD_RADIUS-.001)*np.array([0.,.8,.6])
        f["body"] = body.tolist()
        _, initial = self.solve(f)
        length = arc(initial)[-1]
        self.assertAlmostEqual(body_gaps(body,initial)[0].min(),-.001)
        for budget,adaptive in ((length,False),(length,True),(length+.01,True),(None,True)):
            with self.subTest(budget=budget,adaptive=adaptive):
                _, solved = self.solve(f,budget=budget,adaptive=adaptive,body_constraint=True,
                                       preserve_depth=not adaptive)
                self.assertGreaterEqual(body_gaps(body,solved)[0].min(),0.)
                np.testing.assert_array_equal(solved[[0,-1]],initial[[0,-1]])
                if adaptive:
                    self.assertLess(arc(solved)[-1],length)
                    self.assertLess(solved[1:3,2].mean(),0.)
                else:
                    self.assertAlmostEqual(arc(solved)[-1],length,delta=2e-8)
                    np.testing.assert_array_equal(solved[:,2],initial[:,2])
        with self.assertRaisesRegex(ValueError,"身体"):
            project(f,0,budget=length,body_constraint=True,locked=(1,2))

    def test_unmarked_crossing_gets_a_detour_without_a_pickup(self):
        f = frame(["R10", "Y0"])
        self.assertEqual(finger_report(f)["nearMm"], {"LIndex": 0.})
        route, points = self.solve(f, budget=.451)
        self.assertGreater(len(route), 2)
        self.assertTrue(all(isinstance(k, list) for k in route[1:-1]))
        self.assertGreater(arc(points)[-1], .45)
        self.assertLessEqual(arc(points)[-1], .451)

    def test_closing_middle_finger_does_not_erase_a_return(self):
        # A return already on the index must keep passing between the
        # index and middle finger as their observed separation decreases.
        frames = [frame(["R10","Y0","L7","Y0"],ball_x=-.1) for _ in range(2)]
        for f,x in zip(frames,(.024,.016)):
            f["L"][9:13] = [[x,y,0.] for y in (-.045,0.,.029,.05)]
        a,b = frames
        a["strings"][0],prior = project(a,0)
        support = dict(joint="L7",side="auto",layer=0,along=0.)
        rest = np.array(b["L"][9:13])
        reserve_folds(frames,1,[support],prior,"1A")
        route,p = self.solve(b,marks=[support],prior=prior)
        finger = np.array(b["L"][9:13])
        np.testing.assert_array_equal(finger[0],rest[0])
        np.testing.assert_allclose(np.linalg.norm(np.diff(finger,axis=0),axis=1),
                                   np.linalg.norm(np.diff(rest,axis=0),axis=1),atol=2e-6)
        self.assertGreater(finger[1,0],2*DISPLAY[1])
        # Positive and negative Z tangents straddle the supporting finger.
        i = next(i for i,k in enumerate(route) if isinstance(k,dict))
        self.assertLess(p[i-1,2]*p[i+1,2],0.)

    def test_parallel_side_is_ambiguous(self):
        f = frame(["R10", "L7", "Y0"])
        with self.assertRaisesRegex(ValueError, "平行"):
            project(f, 0, marks=[dict(joint="L7", side="up", layer=0, along=.5)])
