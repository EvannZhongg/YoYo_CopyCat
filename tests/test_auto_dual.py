"""Automatic dual-cord tracking and dense mesh contacts."""
import unittest

import numpy as np

from copycat.analysis.analyze import candidates, lift, tracks
from copycat.motion import ball_profile, reference
from copycat.physics.fingers import finger_report
from copycat.physics.length import candidate_limit, path_length
from copycat.physics.surface import project


class AutoDual(unittest.TestCase):
    def test_looping_keeps_direct_ties_despite_bright_crossing_strands(self):
        points = np.zeros((3,133,2))
        points[:,5,0],points[:,6,0] = 50,-50
        points[:,7],points[:,8] = [70,38],[-70,38]
        points[:,9],points[:,10] = [35,45],[-35,45]
        points[:,11],points[:,12] = [20,130],[-20,130]
        paths = [(np.array([[x,80],[x,75],[x,72]]),np.ones(3)) for x in (15,-28)]
        rays = [{tuple(p[i]):(1.,1.,0.) for p,_ in paths} for i in range(3)]
        frames = lift(points,np.ones((3,133)),paths,[100.]*3,[0,.04,.08],"2A",None,rays,
                      cord_lengths=[.75,.8])
        for f in frames:
            contacts = [[ref for node in path if (ref:=reference(node))] for path in f["strings"]]
            self.assertEqual(contacts,[["R10","Y0"],["L10","Y1"]])
            self.assertEqual(f["axes"],[[1,0,0]]*2)
            self.assertEqual(f["phase"],["normal"]*2)
            for i,path in enumerate(f["strings"]):
                self.assertAlmostEqual(path_length(f,path)+f["unresolved"][i],(.75,.8)[i],places=6)

    def test_confirmed_extension_limits_only_its_own_mount_proposals(self):
        frames = []
        for i,x in enumerate((.7,.8,.76,.1,.1)):
            strings = [["R10","Y0"],["L10","Y1"]]
            if i>=3:
                strings[0].insert(1,"L7")
                strings[1].insert(1,"R7")
            frames.append(dict(L=[[.6,0.,0.]]*21, R=[[0.,0.,0.]]*21, strings=strings,
                               balls=[[x,0.,0.],[.6,.5,0.]], confidence=[.9,.9]))
        self.assertAlmostEqual(candidate_limit(frames,0),.8)
        self.assertGreater(candidate_limit(frames,1),1.)
        frames[2]["confidence"][0] = 0.
        self.assertAlmostEqual(candidate_limit(frames,0),1.1)

    def test_embedded_sample_on_dense_second_tie_keeps_the_clear_span(self):
        # The inferred L10 exit doubles back into the neighbouring index.
        # Splitting the blocked edge repeatedly used up the projection
        # iterations while shaving knots off the already clear span.
        hand = [[2.,2.,2.]]*21
        hand[5:13] = (np.array([[5,47,-18],[10,16,7],[6,-1,27],[-1,-10,42],
                                [-4,31,-32],[0,0,0],[-8,-14,24],[-18,-20,41]])/1000).tolist()
        exit_point = [.003,.005,.004]
        trapped = [.003,.005,.008]
        tail = np.linspace([.01,-.012,.04],[.004,-.02,.064],50).tolist()
        first = ["R10","Y0"]
        right = [[3.,3.,3.]]*21
        right[9:13] = [[1.,1.,z] for z in (-.045,0.,.029,.05)]
        frame = dict(L=hand, R=right, balls=[[1.,.7,0.],[.005,-.052,.075]],
                     strings=[first, ["L10",exit_point,trapped,*tail,"Y1"]])
        frame["strings"][1],_ = project(frame,1)
        path = frame["strings"][1]
        self.assertEqual(frame["strings"][0],first)
        self.assertEqual(path[:2],["L10",exit_point])
        self.assertEqual(path[-1],"Y1")
        np.testing.assert_allclose(path[-len(tail)-1:-1],tail,atol=1e-9)
        self.assertFalse(finger_report(frame)["penetrations"])

    def test_lone_candidate_is_not_claimed_by_the_first_track(self):
        points = np.zeros((8,133,2))
        points[:,121,0] = np.arange(8)
        points[:,100,0] = 150
        left = (.95,np.array([150.,10.]))
        right = (.57,np.array([7.,15.]))
        records = [[left]]*4 + [[left,right]]*4
        for division in ("2A","3A"):
            paths,grip = tracks(records,points,np.full(8,100.),division,[{}]*8)
            self.assertIsNone(grip)
            (r,qr),(l,ql) = paths
            np.testing.assert_equal(qr,[0.]*4+[.57]*4)
            np.testing.assert_equal(ql,[.95]*8)
            np.testing.assert_equal(l,np.tile(left[1],(8,1)))
            np.testing.assert_equal(r[4:],np.tile(right[1],(4,1)))
            np.testing.assert_equal(r[:4]-points[:4,121],np.tile(r[4]-points[4,121],(4,1)))

    def test_metallic_cup_at_extension(self):
        image = np.zeros((320,320,3),np.uint8)
        image[252:268,152:168] = [255,193,150]
        points = np.zeros((133,2))
        points[[100,121]] = [160,30]
        diameter = ball_profile("3A")["diameter"]/1000
        found,_ = candidates(image,np.zeros(image.shape[:2],np.uint8),points,100,diameter)
        self.assertTrue(found)
        score,center = found[0]
        self.assertGreater(score,.28)
        np.testing.assert_allclose(center,[160,260],atol=2)

    def test_crossed_strings_have_evidence_independent_of_hand_order(self):
        points = np.zeros((4,133,2))
        points[:,100,0] = 100
        left = np.array([-40.,30.])
        right = np.array([140.,30.])
        records = [[(.85,left),(.85,right)] for _ in points]
        rays = [{tuple(left):(2.,0.,0.),tuple(right):(0.,2.,0.)} for _ in points]
        paths,_ = tracks(records,points,np.full(4,100.),"3A",rays)
        np.testing.assert_equal(paths[0][0],np.tile(right,(4,1)))
        np.testing.assert_equal(paths[1][0],np.tile(left,(4,1)))
