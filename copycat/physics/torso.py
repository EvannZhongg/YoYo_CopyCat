"""Conservative clearance of cord segments from the turned chest shell."""
import numpy as np
from copycat.motion import CORD_RADIUS, RIG


def chest_planes():
    # Support the entire elliptical lathe by tangent planes at each slope.
    # Their intersection also covers the shallow recess at the waist.
    profile = np.array(RIG["chestProfile"])
    dr,dy = np.diff(profile,axis=0).T
    count = RIG["chestPlaneCount"]
    angles = np.arange(count)*(2*np.pi/count)
    x,z = np.cos(angles),np.sin(angles)/RIG["chestScaleZ"]
    slopes = dr[dy>0]/dy[dy>0]
    normals = np.stack(np.broadcast_arrays(x,-slopes[:,None],z),axis=-1).reshape(-1,3)
    normals = np.vstack([normals,[0,1,0],[0,-1,0]])
    normals /= np.linalg.norm(normals,axis=1)[:,None]
    radial = np.hypot(normals[:,0],normals[:,2]*RIG["chestScaleZ"])
    offsets = (np.c_[radial,normals[:,1]]@profile.T).max(1)
    return normals,offsets+CORD_RADIUS


NORMALS,OFFSETS = chest_planes()


def chest_frame(body):
    center = body[5:7].mean(0)
    up = center-body[11:13].mean(0)
    front = np.cross(body[5]-body[6],up)
    if np.linalg.norm(front)<1e-8:
        return None
    up /= np.linalg.norm(up)
    front /= np.linalg.norm(front)
    return center,np.array([np.cross(up,front),up,front])


def chest_gaps(basis,points):
    center,axes = basis
    # A single separating plane must clear both endpoints, hence every
    # interior point too. Its tighter endpoint receives the reaction.
    margin = ((points-center)@axes.T)@NORMALS.T-OFFSETS
    gaps = np.minimum(margin[:-1],margin[1:])
    j = np.arange(len(gaps))
    k = gaps.argmax(1)
    t = (margin[j,k]>margin[j+1,k]).astype(float)
    return gaps[j,k],t,NORMALS[k]@axes
