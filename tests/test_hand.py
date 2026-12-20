import unittest

import numpy as np

from copycat.rig.hand import BASE, LENGTHS, REST, basis, forward_kinematics, hand_pose, jacobian
from copycat.physics.reach import catch_volume, compress_guides
from copycat.physics.cord import arc, anchor
from copycat.physics.fingers import candidates


class ArticulatedHand(unittest.TestCase):
    def setUp(self):
        self.frame = basis(np.array([[.1,1.,0.]]),np.array([[.8,0.,.5]]),1)
        self.digits,self.along = forward_kinematics(self.frame,REST[None])

    def test_angular_derivatives_match_motion(self):
        jac = jacobian(self.frame,self.digits,self.along)[0,1:]
        for i in range(15):
            angles = REST.copy()
            angles.flat[i] += 1.e-6
            perturbed = forward_kinematics(self.frame,angles[None])[0]
            actual = (perturbed-self.digits).reshape(20,3)/1.e-6
            np.testing.assert_allclose(jac[:,:,3+i],actual,atol=2.e-7)

    def test_rigid_palm_during_occlusion_and_finger_motion(self):
        raw = np.zeros((20,21,2))
        raw[:,1:] = self.digits.reshape(20,3)[:,:2]
        scores = np.ones((20,21))
        reference = hand_pose(raw,1,scores)
        raw[6:10] = np.nan
        scores[6:10] = 0
        h = hand_pose(raw,1,scores)
        self.assertTrue(np.isfinite(h).all())
        self.assertLess(np.max(np.linalg.norm(h-reference,axis=2)),.025)
        for a,b in ((5,9),(9,13),(13,17),(5,17)):
            size = np.linalg.norm(BASE[(a-1)//4]-BASE[(b-1)//4])
            np.testing.assert_allclose(np.linalg.norm(h[:,a]-h[:,b],axis=1),size)
        links = np.diff(h[:,1:].reshape(-1,5,4,3),axis=2)
        np.testing.assert_allclose(np.linalg.norm(links,axis=3),np.tile(LENGTHS,(20,1,1)))
        poses = candidates(h[0,9:13],True)
        np.testing.assert_allclose(poses[:,0],np.tile(h[0,9],(len(poses),1)))

    def test_degenerate_views_are_finite_and_mirrored(self):
        raw = np.zeros((3,21,2))
        missing = np.zeros((3,21))
        left = hand_pose(raw,-1,missing)
        right = hand_pose(raw,1,missing)
        np.testing.assert_allclose(left,right*[-1,1,1],atol=1.e-8)
        np.testing.assert_array_equal(left[:,0],0.)

    def test_catch_bounds_and_free_guides(self):
        center,active = catch_volume(np.zeros((2,3)),np.array([[.06,0],[0,0]]),
                                     np.array([.1,.8]))
        self.assertAlmostEqual(center[0,2],.08)
        np.testing.assert_array_equal(active,[True,False])
        f = dict(R=[[0.,0.,0.]]*21,balls=[[.3,0.,0.]],
                 strings=[["R10",[.15,.2,0.],"Y0"]])
        compress_guides(f,.45)
        path = f["strings"][0]
        self.assertEqual((path[0],path[-1]),("R10","Y0"))
        self.assertAlmostEqual(arc(np.array([anchor(f,k) for k in path]))[-1],.45,delta=.0002)
