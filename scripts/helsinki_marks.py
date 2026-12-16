"""Find candidate piano markings in Helsinki PDFs for visual review.

Use one measure at a time. Coordinates and staff spacing are PDF points.
"""
from itertools import combinations
from math import isfinite


def hairpins(drawings, bounds, spacing):
    """Return (kind, left, right, midline) for straight, symmetric hairpins.

    Bounds enclose the space between staves. Ignore cross-bar shapes, filled
    beams and small accents. This detects geometry, not musical time.
    """
    if not isfinite(spacing) or spacing <= 0:
        raise ValueError("Expected a positive staff spacing")
    left, top, right, bottom = bounds
    tolerance = 0.12 * spacing
    lines = []
    for drawing in drawings:
        if drawing["type"] != "s":
            continue
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            (x1, y1), (x2, y2) = sorted(item[1:3], key=lambda pt: pt[0])
            if not (left <= x1 < x2 <= right and top < min(y1, y2)
                    and max(y1, y2) < bottom):
                continue
            if x2 - x1 >= 4 * spacing and 0.25 <= abs(y2 - y1) / spacing <= 1.5:
                lines.append((x1, y1, x2, y2))

    found = set()
    for (a, b, c, d), (e, f, g, h) in combinations(lines, 2):
        if max(abs(a - e), abs(c - g)) > tolerance:
            continue
        if (b - d) * (f - h) >= 0 or abs(b + f - d - h) > 2 * tolerance:
            continue
        if abs(b - f) <= tolerance:
            kind = "crescendo"
        elif abs(d - h) <= tolerance:
            kind = "diminuendo"
        else:
            continue
        found.add((kind, (a + e) / 2, (c + g) / 2, (b + f + d + h) / 4))
    return sorted(found, key=lambda mark: mark[1:])


def staccato_candidates(traces):
    """Yield Helsinki staccato origins, excluding text and augmentation dots."""
    for span in traces:
        if span["font"] == "HelsinkiStd":
            for char in span["chars"]:
                if char[0] == ord("."):
                    yield tuple(char[2])
