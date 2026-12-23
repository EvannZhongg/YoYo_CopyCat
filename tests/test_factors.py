"""Numerical and playback contracts for the cord graph."""
import unittest

import numpy as np

from copycat.motion import CORD_RADIUS
from copycat.physics.cord import anchor, arc
from copycat.physics.factors import FactorGraph, length_gradient
from copycat.physics.fingers import finger_report
from copycat.physics.surface import project, solve_surfaces
from copycat.playback import sample


class CordGraph(unittest.TestCase):
    def test_window_has_independent_lengths_and_unilateral_reactions(self):
        # A centre knot per path. Translation in X separates exposures so a
        # phantom edge between them would overwhelm the material budgets.
        path = np.array([[0.,0.,0.],[.1,.1,0.],[.2,0.,0.]])
        p = np.vstack([path+[x,0.,0.] for x in range(4)])
        graph = FactorGraph(p,[False,True,False]*4,dims=2)
        graph.add("tracking",graph.nodes,np.tile([0.,.05],(len(p),1)))
        graph.add("time",np.array([[1.,-2.,1.,0.]]),np.zeros((1,2)))
        length,grad = length_gradient(path)
        changes = [.01,-.01,.002,.2]
        delta = graph.solve([(slice(3*i,3*i+3),length+d,i>=2) for i,d in enumerate(changes)])
        actual = (delta.reshape(4,3,3)*grad).sum(axis=(1,2))
        np.testing.assert_allclose(actual[:3],changes[:3],atol=1e-12)
        self.assertAlmostEqual(delta[-2,1],.05)

    def test_measurement_and_temporal_tradeoff_is_order_independent(self):
        p = np.array([[0.,0.,0.],[.1,0.,0.],[.3,0.,0.]])
        for order in (1,-1):
            graph = FactorGraph(p,[False,True,False],dims=2)
            factors = [("image",.04,3.),("inertia",-.02,1.)]
            for name,dy,w in factors[::order]:
                graph.add(name,graph.nodes[1:2],np.array([[0.,dy]]),w)
            delta = graph.step(.4,True)
            np.testing.assert_allclose(delta,[[0,0,0],[0,.025,0],[0,0,0]],atol=1e-12)
            self.assertEqual(set(graph.loss),{"image","inertia","length"})

    def test_joint_reactions_preserve_linearized_length_and_do_not_pull(self):
        p = np.array([[0.,0.,0.],[.1,.08,.02],[.2,-.04,.01],[.3,0.,0.]])
        length,gradient = length_gradient(p)
        graph = FactorGraph(p,[False,True,True,False])
        graph.regularize(np.array([False,True,True,False]),bend=1.)
        # A finger requires outward motion on the first edge. An independent
        # body plane limits depth. A third distant plane cannot attract it.
        graph.contacts("finger",np.array([0]),np.array([.5]),np.array([[0.,1.,0.]]),
                       np.array([.002]),weight=1e9)
        graph.contacts("body",np.array([1,1]),np.array([.5,.5]),
                       np.array([[0.,0.,1.],[0.,0.,-1.]]),np.array([.003,-.02]),weight=1e9)
        delta = graph.step(length,False)
        self.assertAlmostEqual((gradient*delta).sum(),0.,delta=1e-10)
        self.assertAlmostEqual(delta[1,1]/2,.002,delta=1e-8)
        self.assertAlmostEqual(delta[1:3,2].mean(),.003,delta=1e-8)
        np.testing.assert_array_equal(delta[[0,-1]],0.)

    def test_repeated_guide_alias_and_depth_lock(self):
        p = np.array([[0.,0.,0.],[.1,.1,0.],[.2,0.,0.],[.1,.1,0.],[.4,0.,0.]])
        graph = FactorGraph(p,[False,True,False,True,False],dims=2,labels=[0,1,2,1,3])
        graph.add("image",graph.nodes,np.zeros((5,2)))
        dx = graph.step(arc(p)[-1]-.01,True)
        np.testing.assert_allclose(dx[1],dx[3])
        np.testing.assert_array_equal(dx[:,2],0.)
        self.assertAlmostEqual(np.sum(length_gradient(p)[1]*dx),-.01)
        frozen = FactorGraph(p,[False,True,False,False,False],labels=[0,1,2,1,3])
        np.testing.assert_array_equal(frozen.step(.7,True),0.)


class RepeatedMount(unittest.TestCase):
    # Two local pose estimates from frames 123–124 of 0e7ce6bbc6e0243b9aa12b76f8aa3bfd.
    # The same-station radial order is a hypothesis, not an image measurement.
    def frames(self):
        estimates = [
            ([[-.10609,-.25934,.36053],[-.092,-.28152,.39201],[-.08306,-.29558,.41197],[-.07653,-.30585,.42655]],
             [[-.1232,-.27426,.35896],[-.10124,-.30712,.38049],[-.08709,-.32829,.39437],[-.07685,-.34362,.40441]],
             [[.11655,-.30419,.35272],[.11226,-.31525,.39197],[.10202,-.32839,.41193],[.09321,-.33896,.42503]],
             [-.06394,-.3501,.45547]),
            ([[-.10639,-.2566,.35616],[-.09288,-.27871,.38794],[-.08432,-.29273,.40809],[-.07806,-.30298,.42282]],
             [[-.12371,-.2713,.35477],[-.10081,-.30446,.37478],[-.08729,-.32672,.38754],[-.07749,-.34283,.39679]],
             [[.11604,-.30273,.35209],[.11374,-.31297,.39172],[.10319,-.32572,.41178],[.09308,-.3364,.4238]],
             [-.06223,-.34343,.45302])]
        frames = []
        for i,(index,tie,other,ball) in enumerate(estimates):
            r,l = [[-1.,1.,1.]]*21,[[1.,1.,1.]]*21
            r[5:9],r[9:13],l[5:9] = index,tie,other
            frames.append(dict(t=i/30,R=r,L=l,body=[[1.,1.,1.]]*17,balls=[ball],axes=[[0.,0.,1.]],
                               strings=[["R10","Y0","R7","Y0","L7","Y0","R7","Y0"]]))
        return frames

    def test_layer_spacing_through_remeshing_and_ball_surface(self):
        frames = self.frames()
        inner = dict(joint="R7",along=0.,side="up",layer=0)
        marks = [inner,dict(joint="L7",along=0.,side="auto",layer=0),dict(inner,layer=1)]
        solve_surfaces(frames,0,[1.,1.],supports=[marks]*2)
        for f in frames:
            self.assertFalse(finger_report(f)["penetrations"])
            a,_,b = [k for k in f["strings"][0] if isinstance(k,dict)]
            gap = np.linalg.norm(np.subtract(b["point"],a["point"]))
            self.assertAlmostEqual(gap,2*CORD_RADIUS)
            used = arc(np.array([anchor(f,k) for k in f["strings"][0]]))[-1]
            f["unresolved"] = [1.-used]
        queries = [(0,1,t) for t in np.linspace(0,1/30,17)]
        for row in sample(frames,queries,division="1A",surface=True):
            u = row["u"]
            center = (1-u)*np.array(frames[0]["R"][7])+u*np.array(frames[1]["R"][7])
            for key in ("path","surface"):
                # Both pins survive length compensation. Look for the pair
                # on one radial line, not just the closest two vertices.
                v = np.asarray(row[key])-center
                lengths = np.linalg.norm(v,axis=1)
                inner = next(k for k in frames[0]["strings"][0] if isinstance(k,dict))
                radius = np.linalg.norm(np.subtract(inner["point"],frames[0]["R"][7]))
                normals = v[abs(lengths-radius)<1e-7]/radius
                candidates = normals*(radius+2*CORD_RADIUS)
                self.assertTrue(len(candidates))
                self.assertLess(np.linalg.norm(candidates[:,None]-v,axis=2).min(),1e-7)

    def test_outer_wrap_costs_real_material(self):
        f = self.frames()[0]
        mark = dict(joint="R7",along=0.,side="up",layer=0)
        middle = dict(joint="L7",along=0.,side="auto",layer=0)
        def total(outer):
            path,_ = project(f,0,[mark,middle,outer])
            return arc(np.array([anchor(f,k) for k in path]))[-1]
        base = total(mark)
        outer = dict(mark,layer=1)
        self.assertGreater(total(outer),base+2*CORD_RADIUS)
        with self.assertRaisesRegex(ValueError,"预算"):
            project(f,0,[mark,middle,outer],budget=base)
