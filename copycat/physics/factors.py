"""Local factor graph for an ordered cord, with positions in metres.

One variable per movable knot (or shared junction). Condition on observed
anchors and exposures outside the window. A factor row lists the participating
knots and their coefficients. Vector observations share a normal matrix
across axes. Contact normals and total length couple axes through a small
Schur complement. Rebuild the local linearization after each mesh change.
"""
import numpy as np


def length_gradient(p):
    edges = np.diff(p,axis=0)
    lengths = np.linalg.norm(edges,axis=1)
    directions = edges/np.maximum(lengths[:,None],1e-10)
    zero = np.zeros_like(p[:1])
    return lengths.sum(), -np.diff(directions,axis=0,prepend=zero,append=zero)


class FactorGraph:
    def __init__(self, points, free, *, dims=3, labels=None):
        self.points = points
        self.dims = dims
        # A junction has one displacement even when the route visits it
        # several times. A lock on any occurrence fixes the whole junction.
        free = np.asarray(free,bool)
        if labels is None:
            self.nodes = np.eye(len(points))[:,free]
        else:
            labels = np.asarray(labels)
            ids = np.setdiff1d(labels[free],labels[~free])
            self.nodes = (labels[:,None]==ids).astype(float)
        n = self.nodes.shape[1]
        self.info = np.zeros((n,n))
        self.rhs = np.zeros((n,dims))
        self.planes = []
        self.loss = {}

    def add(self, name, rows, residual, weight=1.):
        """Add w ||A dx - r||². Rows are already in free-variable coordinates."""
        w = np.asarray(weight).reshape(-1,1)
        pull = rows.T*w.T
        self.info += pull@rows
        self.rhs += pull@residual
        self.loss[name] = self.loss.get(name,0.) + float((w*residual**2).sum())

    def regularize(self, free, *, bend, stretch=0.):
        """Penalise changes in shape, with no bending across a locked pin."""
        zero = np.zeros((len(self.nodes),self.dims))
        self.add("position",self.nodes,zero)
        rows = np.diff(self.nodes,n=2,axis=0)[free[1:-1]]
        self.add("bend",rows,zero[:len(rows)],bend)
        if stretch:
            self.add("stretch",np.diff(self.nodes,axis=0),zero[1:],stretch)

    def contacts(self, name, edge, fraction, normal, deficit, *, weight, opposite=None):
        """One-sided clearance factors at closest points on whole edges."""
        t = fraction[:,None]
        rows = (1-t)*self.nodes[edge]+t*self.nodes[edge+1]
        if opposite is not None:
            other,u = opposite
            rows -= (1-u[:,None])*self.nodes[other]+u[:,None]*self.nodes[other+1]
        jac = rows[:,:,None]*normal[:,None,:self.dims]
        live = np.any(jac,axis=(1,2))
        self.loss[name] = self.loss.get(name,0.) + float(weight*(np.maximum(deficit,0.)**2).sum())
        if live.any():
            self.planes.append((jac[live],deficit[live],np.full(live.sum(),1./weight)))

    def step(self, budget, adaptive):
        return self.solve([(slice(None),budget,adaptive)])

    def solve(self, sections):
        """Solve one system with a separate material law per path slice.

        Fixed mode uses an equality. In adaptive mode tension is unilateral.
        The dual of a squared hinge has non-negative force and compliance
        1/w. Remove separating reactions and activate newly violated planes.
        """
        n,d = self.rhs.shape
        if not n:
            return np.zeros_like(self.points)
        fixed,limits = [],[]
        for section,budget,adaptive in sections:
            if budget is None:
                continue
            length,gradient = length_gradient(self.points[section])
            # -dL/dx dx >= L-budget, or equality for a fixed cord.
            g = -self.nodes[section].T@gradient[:,:d]
            error = max(0.,length-budget) if adaptive else length-budget
            self.loss["length"] = self.loss.get("length",0.) + float(error**2)
            # A fully extended chord has zero first derivative. Check its
            # actual length after the nonlinear step, never divide by zero.
            if (g*g).sum()>1e-16:
                rows = limits if adaptive else fixed
                rows.append((g[None],np.array([length-budget]),np.zeros(1)))
        planes = fixed+limits+self.planes
        if planes:
            jac,b,compliance = [np.concatenate(block) for block in zip(*planes)]
            m = len(b)
            response = np.linalg.solve(self.info,np.c_[self.rhs,jac.transpose(1,0,2).reshape(n,-1)])
            dx = response[:,:d]
            basis = response[:,d:].reshape(n,m,d).transpose(1,0,2)
            rhs = b-np.einsum("ijk,jk->i",jac,dx)
            gram = jac.reshape(m,-1)@basis.reshape(m,-1).T
            gram.flat[::m+1] += compliance
            dx += np.einsum("i,ijk->jk",reactions(gram,rhs,len(fixed)),basis)
        else:
            dx = np.linalg.solve(self.info,self.rhs)
        delta = np.zeros_like(self.points)
        delta[:,:d] = self.nodes@dx
        return delta


def reactions(gram, rhs, equalities):
    """Only the leading equalities can push as well as pull."""
    if len(rhs)==1:
        return (rhs if equalities else np.maximum(0.,rhs))/gram[0,0]
    force = np.zeros_like(rhs)
    active = np.zeros(len(rhs),bool)
    if equalities:
        active[:equalities] = True
        force[:equalities] = np.linalg.solve(gram[:equalities,:equalities],rhs[:equalities])
    # Add one blocking plane at a time. When a plane would attract rather
    # than repel, step only as far as the first vanishing reaction.
    for _ in range(4*len(rhs)+4):
        violation = np.where(active,-np.inf,rhs-gram@force)
        j = violation.argmax()
        if violation[j]<=1e-12:
            return force
        active[j] = True
        while True:
            candidate = np.zeros_like(rhs)
            candidate[active] = np.linalg.solve(gram[np.ix_(active,active)],rhs[active])
            negative = np.flatnonzero(candidate[equalities:]<0)+equalities
            if not len(negative):
                force = candidate
                break
            ratios = force[negative]/(force[negative]-candidate[negative])
            k = ratios.argmin()
            force += ratios[k]*(candidate-force)
            active[negative[k]] = False
            force[negative[k]] = 0.
    raise ValueError("接触反力未收敛，请检查相互冲突的支点或材料长度")
