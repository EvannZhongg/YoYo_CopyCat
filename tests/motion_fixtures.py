import json

from copycat.motion import MotionFile, ROOT


def opening_motion():
    data = json.loads((ROOT / "tests/fixtures/motion.json").read_bytes())
    frames = data["frames"][:3]
    for frame in frames:
        frame.pop("confidence", None)
    return MotionFile.model_validate(dict(data, frames=frames, steps=data["steps"][:1],
                                          duration=len(frames) / data["fps"], source="estimate")).expanded
