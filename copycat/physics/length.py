"""Material length, exposed budget and the part reconstructible from one view."""
from itertools import combinations
from math import dist, isfinite
from typing import get_args

from copycat.motion import DIVISIONS, LengthMode, one_contact_change, resolve_node


def validate_options(division, length_mode, cord_lengths):
    if length_mode is None and cord_lengths is None:
        return
    spec = DIVISIONS[division]
    if not spec["lengthSolver"]:
        raise ValueError("绳长选项仅适用于 1A、3A、5A")
    if length_mode is not None and length_mode not in get_args(LengthMode):
        raise ValueError("绳长模式须为 adaptive 或 fixed")
    if cord_lengths is not None:
        if len(cord_lengths) not in (1, spec["count"]):
            raise ValueError("请给一根绳长，3A 可依次指定右、左两根绳长")
        if any(type(x) not in (int, float) or not isfinite(x) or not 0 < x <= 5 for x in cord_lengths):
            raise ValueError("绳长须大于 0 且不超过 5 米")


def path_length(frame, path):
    points = [resolve_node(frame["L"], frame["R"], frame["balls"], frame.get("weight"), k)
              for k in path]
    return sum(map(dist, points, points[1:]))


def candidate_limit(frames, index):
    """Reach for contact decoding, before rejecting unsupported routes.

    A one-frame mount candidate is often a fast crossing. It must not
    determine the length of every exposure, particularly in fixed mode.
    """
    routes = [f["strings"][index] for f in frames]
    direct = [path_length(f, [r[0], r[-1]]) for f, r in zip(frames, routes)]
    supported = []
    for f, route in zip(frames, routes):
        score = f["confidence"][index]
        if route[0] == "CW":
            score = min(score, f["weightConfidence"])
        supported.append(path_length(f, route) if score >= .6 else 0.)
    peak = direct.index(max(direct))
    if len(frames[0]["strings"]) > 1 and 0 < peak < len(frames)-1:
        # In a two-cord shot the other bright string can suggest a long
        # detour via the far hand. Trust a confirmed direct extension over
        # that proposal only when both neighbouring exposures agree.
        if all(len(routes[j]) == 2 and supported[j] for j in (peak-1,peak,peak+1)):
            return direct[peak]
    pairs = [min(a, b) for j, (a, b) in enumerate(zip(supported, supported[1:]))
             if routes[j] == routes[j+1]]
    return max(direct[peak], max(pairs, default=0.))


def track_freehand(frames, budget):
    """Decode optional hand and axle visits between two moving ends.

    Each detection votes for its ordered subsequences. Include intermediate
    releases so two contacts cannot appear/disappear in the same interval.
    """
    observations = [tuple(f["strings"][0][1:-1]) for f in frames]
    def subsequences(route):
        return {seq for size in range(len(route)+1) for seq in combinations(route,size)}

    # The automatic classifier proposes at most three interior visits. A
    # bare Y0 immediately followed by the terminal Y0 has no return leg.
    states = sorted({seq for obs in set(observations) for seq in subsequences(obs)
                     if seq[-1:] != ("Y0",)})
    common = {p:subsequences(p) for p in set(states) | set(observations)}
    edits = {(p,q): len(p)+len(q)-2*max(map(len, common[p] & common[q]))
             for p in states for q in set(observations)}
    neighbors = {p: [q for q in states if one_contact_change(p, q)] for p in states}
    parents = []
    costs = {(): 0.}
    for i, (f, obs) in enumerate(zip(frames, observations)):
        next_costs, prev = {}, {}
        score = min(f["confidence"][0], f["weightConfidence"])
        for p in states:
            if path_length(f, ["CW", *p, "Y0"]) > budget + 1e-8:
                continue
            cost, parent = .3*len(p), ()
            if i:
                cost, parent = min(((costs[q] + .65*(p != q), q) for q in neighbors[p] if q in costs),
                                   default=(float("inf"), ()))
            if isfinite(cost):
                next_costs[p] = cost + score * edits[p,obs]
                prev[p] = parent
        if not next_costs:
            raise ValueError(f"第 {i} 帧配重到球的路径超过可用绳长，请核对两端或绳长")
        parents.append(prev)
        costs = next_costs
    state = min(costs, key=costs.get)
    for f, prev in zip(reversed(frames), reversed(parents)):
        f["strings"][0] = ["CW", *state, "Y0"]
        state = prev[state]
