"""Sample a recording's individual cords with the viewer's interpolation."""
import json
import subprocess

import numpy as np

from copycat.motion import DIVISIONS, ROOT, ball_profile


def sample(frames,queries,*,division,surface=False,cord=0):
    script = ROOT/"skills/yoyo-analysis/scripts/sample.mjs"
    data = json.dumps(dict(frames=frames,queries=queries,profile=ball_profile(division),surface=surface,
                           cord=cord,pairedCalibration=DIVISIONS[division].get("pairedCalibration",False)))
    try:
        result = subprocess.run(["node",str(script)],input=data,
                                capture_output=True,check=True,text=True)
    except FileNotFoundError as exc:
        raise RuntimeError("标定求解和帧间复核需要 Node，请检查 node 是否在 PATH 中") from exc
    return json.loads(result.stdout)


def intervals(frames,division,steps=8,*,cord=0):
    span = max(1,1024//steps)
    for first in range(0,len(frames)-1,span):
        block = frames[first:first+span+1]
        queries = [(i,i+1,a["t"]+(b["t"]-a["t"])*j/steps)
                   for i,(a,b) in enumerate(zip(block,block[1:])) for j in range(1,steps)]
        paths = iter(sample(block,queries,division=division,cord=cord))
        for j in range(len(block)-1):
            yield first+j,[np.asarray(next(paths)["path"]) for _ in range(steps-1)]
