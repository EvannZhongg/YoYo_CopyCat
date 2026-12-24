"""Evidence for straight runs between successive visits to physical supports.

Match observations against chords only. A kink or extra loop in a solved path
must never make the evidence for the original straight run disappear.
"""
import numpy as np

from copycat.analysis.calibration_spec import route_pins
from copycat.checks.linecheck import distances, path_pins, project_points, samples
from copycat.physics.cord import anchor, arc
from copycat.physics.fingers import visits
from copycat.physics.surface import support_radius


# Pixel distances refer to the analysis raster. Require a sustained run within
# a narrow strip and enough coverage to distinguish it from a crossing.
MIN_RUN_PX = 40
MIN_COVERAGE = .45
STROKE_PX = 2
CHORD_PX = 5


def _spans(frame,points,index):
    """Measure straight flight between the exit and entry tangents.

    A support marker is on the wrap, not necessarily at its tangent. Trim
    only the contiguous surface samples beside it. The complete path is
    still used for line coverage, length, and penetration checks.
    """
    path = frame["strings"][index]
    labels = path_pins(path)
    pins = list(labels)
    bounds = np.column_stack((pins[:-1],pins[1:]))
    for node,joint,k in visits(path):
        if not isinstance(path[node],dict):
            continue
        j = pins.index(node)
        radius = support_radius(k,path[node]["layer"])
        start = 1+4*(k%5)
        digit = np.asarray(frame[joint[0]][start:start+4])
        v = np.diff(digit,axis=0)
        vv = np.maximum((v*v).sum(1),1e-15)
        for span,end,step in ((j,0,1),(j-1,1,-1)):
            if span<0 or span>=len(bounds):
                continue
            for h in range(node+step,bounds[span,1-end],step):
                delta = points[h]-digit[:-1]
                u = np.clip((delta*v).sum(1)/vv,0,1)
                gap = np.linalg.norm(delta-u[:,None]*v,axis=1).min()
                if abs(gap-radius)>.0005:
                    break
                bounds[span,end] = h
    return list(labels.values()),bounds


def _matches(chords, marks, *, fitting=False):
    """Yield each plausible (stroke, span), including ambiguous alternatives."""
    edges = chords[:,1]-chords[:,0]
    length = np.linalg.norm(edges, axis=1)
    for j, stroke in enumerate(marks["lines"]):
        hint = marks["lineHints"][j] if marks.get("lineHints") else {}
        if fitting and (hint.get("use") == "review" or hint.get("weight",1.) < 1):
            continue
        line = np.asarray(stroke, float)
        direction = line[-1]-line[0]
        run = np.linalg.norm(direction)
        if run < MIN_RUN_PX or distances(line, [line[[0, -1]]]).max() > STROKE_PX:
            continue
        along = (line-line[0]) @ (direction/run)
        if (np.maximum.accumulate(along)-along).max() > STROKE_PX:
            continue  # A doubled-back polyline can have zero lateral error.

        delta = line[:, None]-chords[:,0]
        u = np.clip((delta*edges).sum(2)/np.maximum(length**2, 1e-12), 0, 1)
        errors = np.linalg.norm(delta-u[:, :, None]*edges, axis=2).max(0)
        coverage = np.abs(u[-1]-u[0])
        # A longer chord covering the same stroke also makes identification
        # ambiguous, even if the stroke covers too little of that other chord.
        limit = min(CHORD_PX, marks["limit"]) if marks["status"] == "visible" else CHORD_PX
        plausible = errors <= limit
        ambiguous = np.count_nonzero(errors <= max(CHORD_PX, errors.min()+STROKE_PX)) > 1
        if "span" in hint:
            plausible &= np.arange(len(errors)) == hint["span"]
            ambiguous = False
        for k in np.flatnonzero(plausible & (coverage >= MIN_COVERAGE)):
            yield int(k), dict(line=j, status=marks["status"], spanPx=float(length[k]),
                               coverage=float(coverage[k]), chordErrorPx=float(errors[k]),
                               ambiguous=bool(ambiguous))


def match_straight(frame, spec, i):
    """Best unique visible/partial observation per zero-based support span.

    Callable before remeshing. The solver separately protects authored guides,
    turns and transfers. Repeated visits to the same support remain distinct.
    """
    index = spec.index
    marks = spec["observations"][i]
    if marks["status"] not in ("visible", "partial"):
        return {}
    path = frame["strings"][index]
    points = np.array([anchor(frame,k) for k in path])
    _,bounds = _spans(frame,points,index)
    best = {}
    xy = project_points(points,frame["balls"][index],spec["ball"][i][:2],spec["pixelsPerMeter"])
    for span, row in _matches(xy[bounds], marks, fitting=True):
        if row["ambiguous"]:
            continue
        if span not in best or row["coverage"] > best[span]["coverage"]:
            best[span] = row
    return best


def _guide_info(spec, i, route, start, stop, chord):
    """Interpret the annotated guide track independently of the fitted path."""
    guides = route[start+1:stop]
    if not guides:
        return None
    if any(k not in spec["guides"] for k in guides):
        return "contact"  # Forearm or release marker
    if any(k in spec["curves"] or route.count(k) > 1 for k in guides):
        return "loop"
    points = []
    for name in guides:
        times, x, y = np.asarray(spec["guides"][name]).T
        points.append([np.interp(i, times, x), np.interp(i, times, y)])
    points = np.asarray(points)
    axis = chord[1]-chord[0]
    along = (points-chord[0]) @ (axis/np.linalg.norm(axis))
    if (np.maximum.accumulate(along)-along).max() > CHORD_PX:
        return "loop"
    return "guideBend" if distances(points, [chord]).max() > CHORD_PX else None


def _straight(frames, spec):
    """Review cues only. Deviation summaries count each unique match once."""
    review, deviations = [], []
    index = spec.index
    for i, frame in enumerate(frames):
        marks = spec["observations"][i]
        explicit = spec.straight.get(i, set())
        if not marks["lines"] and not explicit:
            continue
        path = frame["strings"][index]
        points = np.asarray([anchor(frame, k) for k in path])
        refs,bounds = _spans(frame,points,index)
        xy = project_points(points,frame["balls"][index],spec["ball"][i][:2],spec["pixelsPerMeter"])
        route = spec.routes[i]
        keys = route_pins(route)
        same_route = [route[j] for j in keys] == refs
        matches = list(_matches(xy[bounds], marks))
        # A named material span can be known even where the image does not
        # identify a strand. Do not invent a line or a perfect pixel fit.
        if same_route:
            identified = {span for span, row in matches if not row["ambiguous"]}
            for span in sorted(explicit-identified):
                length = np.linalg.norm(xy[bounds[span,1]]-xy[bounds[span,0]])
                matches.append((span, dict(line=None, status=marks["status"], spanPx=float(length),
                                           coverage=None, chordErrorPx=None, ambiguous=False)))
        counted = set()
        for span, row in matches:
            a, b = bounds[span]
            chord = xy[[a, b]]
            segment = xy[a:b+1]
            row["explicit"] = same_route and span in explicit
            if same_route:
                start, stop = keys[span:span+2]
                row["guides"] = route[start+1:stop]
                shape = _guide_info(spec, i, route, start, stop, chord)
            else:
                shape = "routeMismatch"
            if row["line"] is None:
                reason = "explicit"
                row.update(spanErrorPx=None, pathErrorPx=None)
            else:
                reason = ("ambiguous" if row["ambiguous"] else shape or
                          ("uncertain" if marks["status"] == "uncertain" else "matched"))
                line = samples(marks["lines"][row["line"]])
                row.update(spanErrorPx=float(distances(line, [segment]).max()),
                           pathErrorPx=float(distances(line, [xy]).max()))
            deviation = float(distances(segment, [chord]).max())
            extra = arc(points[a:b+1])[-1]-np.linalg.norm(points[b]-points[a])
            row.update(frame=i, span=span, to=refs[span+1], reason=reason,
                       firstNode=int(a), lastNode=int(b),
                       deviationPx=deviation, extraMm=max(0., float(extra)*1000))
            row["from"] = refs[span]
            row["cord"] = index
            if row["line"] is not None:
                row["line"] = spec.line_indices[i][row["line"]]
            review.append({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()})
            if reason == "matched" and span not in counted:
                counted.add(span)
                deviations.append(deviation)
    return review,deviations


def check_straight(frames,spec):
    review, deviations = [], []
    for rope in spec.ropes:
        rows,gaps = _straight(frames,rope)
        review.extend(rows)
        deviations.extend(gaps)
    med, p95, worst = ([round(float(x), 3) for x in np.percentile(deviations, [50, 95, 100])]
                       if deviations else [None]*3)
    return dict(matched=len(deviations), ambiguous=sum(r["ambiguous"] for r in review),
                medianDeviationPx=med, p95DeviationPx=p95, maxDeviationPx=worst,
                review=review)
