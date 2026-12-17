#!/usr/bin/env python3
"""AGCO-R4 1.3/2.2 pools — R5 §2.1 corrected (RED→GREEN).

Corrections against the recorded RED defects:
  * spherical dogleg severity via the vector-atan2 minimum-curvature formula —
    crossing north (359°→1°) no longer invents a huge DLS;
  * build groups carry a TRUE end (last build-segment end MD), so the F41 build
    end is the last growing segment's end, not a later stationary station;
  * drop groups, azimuth-only turn groups, tangent onset and well ends are
    recorded — no DLS-only inference;
  * evidence ranking keeps feature points ahead of generic landmarks, so pool
    selection never demotes mechanics features by MD order;
  * `equidistant_grid` is the renamed (honest) R4 generator; `joint_landmarks`
    generates actual joint-anchored points (string top + k*joint_length);
  * `refine_around_survivors` refines neighborhoods of boundaries a search
    actually selected (the R4 code computed a level-2 pool from unrelated
    shallow points and never executed a search with it).

Pools are PREDECLARED and deterministic; they never depend on evaluator results.
"""
import math
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE_DIR = os.path.join(os.path.dirname(_HERE), "engine_snapshot")

from . import centralizer_optimizer_engine as eng


def _dogleg_deg(i0, a0, i1, a1):
    """Spherical dogleg angle (degrees) between two stations (incl/azi in
    degrees), via the stable vector atan2 minimum-curvature formula."""
    i0r, a0r, i1r, a1r = map(math.radians, (i0, a0, i1, a1))
    x = math.cos(i1r) * math.sin(a1r) - math.cos(i0r) * math.sin(a0r)
    y = math.cos(i1r) * math.cos(a1r) - math.cos(i0r) * math.cos(a0r)
    z = math.sin(i1r) * math.sin(i0r) + math.cos(i1r) * math.cos(i0r) * math.cos(a1r - a0r)
    beta = math.atan2(math.sqrt(max(0.0, x * x + y * y)), max(-1.0, min(1.0, z)))
    return math.degrees(beta)


def _survey_points(payload):
    """[(md, inc, azi)] from either payload survey style (md/inc_deg/azi_deg
    arrays or column/table format)."""
    survey = payload.get("survey") or {}
    if isinstance(survey.get("md"), list):
        mds, incs = survey["md"], survey.get("inc_deg") or []
        azis = survey.get("azi_deg") or [0.0] * len(mds)
        pts = [(float(m), float(i), float(a)) for m, i, a in zip(mds, incs, azis)]
    else:
        cols = survey.get("columns") or []
        data = survey.get("data") or []
        if not cols or not data:
            return []
        idx = {c.lower(): i for i, c in enumerate(cols)}
        if not any(k in idx for k in ("incl", "inc_deg", "deviation")):
            return []
        inc_i = idx.get("incl", idx.get("inc_deg", idx.get("deviation")))
        md_i = idx["md"]
        azi_i = idx.get("azi", idx.get("azimuth", idx.get("azi_deg")))
        pts = [(float(r[md_i]), float(r[inc_i]),
                float(r[azi_i]) if azi_i is not None else 0.0) for r in data
               if r[md_i] is not None and r[inc_i] is not None]
    pts.sort()
    return pts


def survey_features(payload):
    """Deterministic evidence features from the actual survey: build onset and
    TRUE build end, drop groups, azimuth-only turns, tangent onset, max-DLS
    station and well ends. Returns a list of (md, kind)."""
    pts = _survey_points(payload)
    if len(pts) < 2:
        return []
    segs = []
    for (m0, i0, a0), (m1, i1, a1) in zip(pts, pts[1:]):
        dm = m1 - m0
        if dm <= 0:
            continue
        beta = _dogleg_deg(i0, a0, i1, a1)
        segs.append({"k0": m0, "k1": m1, "dls": beta / dm * 30.0,
                     "dinc": i1 - i0, "dazi": a1 - a0})
    feats = []
    build = [s for s in segs if s["dinc"] > 0.05]
    drop = [s for s in segs if s["dinc"] < -0.05]
    if build:
        feats.append((round(build[0]["k0"], 6), "build_onset"))
        feats.append((round(build[-1]["k1"], 6), "build_end"))     # true build end
    if drop:
        feats.append((round(drop[0]["k0"], 6), "drop_onset"))
        feats.append((round(drop[-1]["k1"], 6), "drop_end"))
    for s in segs:                                    # azimuth-only turn groups
        if abs(s["dazi"]) > 5.0 and abs(s["dinc"]) <= 0.05:
            feats.append((round(s["k1"], 6), "turn"))
    if build:                                         # tangent load/clearance onset
        end = build[-1]["k1"]
        after = [s for s in segs if s["k0"] >= end - 1e-9 and s["k1"] > end + 1e-9]
        if after and abs(after[0]["dinc"]) <= 0.05:
            feats.append((round(after[0]["k1"], 6), "tangent_onset"))
    max_s = max(segs, key=lambda s: s["dls"])
    if max_s["dls"] > 1e-9:
        feats.append((round(max_s["k1"], 6), "max_dls"))
    feats.append((round(pts[0][0], 6), "well_end_start"))      # well ends
    feats.append((round(pts[-1][0], 6), "well_end_finish"))
    seen, out = set(), []
    for m, k in feats:
        if (m, k) not in seen:
            seen.add((m, k))
            out.append((m, k))
    return out


def wall_transitions(payload):
    """G0: effective-wall transition MDs from the wellbore description."""
    wb = payload.get("wellbore") or {}
    walls = wb.get("wall_segments") or wb.get("walls") or []
    out = []
    for w in walls:
        t = w.get("top_md", w.get("top"))
        if t is not None:
            out.append((round(float(t), 6), "wall_transition"))
    return out


def joint_landmarks(payload, ctx, max_points=8):
    """Actual joint-anchored landmarks: string top + k*joint_length, inside the
    domain, excluding mandatory edges."""
    jl = float(payload["casing"]["joint_length"])
    top, shoe = ctx.domain
    mand = set(mandatory_edges_local(ctx))
    pts, k = [], 1
    while True:                                        # full domain coverage
        x = round(top + k * jl, 6)
        if x >= shoe - 1e-9:
            break
        if x > top + 1e-9 and x not in mand:
            pts.append((x, "joint_landmark"))
        k += 1
        if k > 100000:                                 # degenerate-input guard
            break
    return pts


def equidistant_grid(ctx, max_points=8):
    """The R4-era generator, renamed honestly: equidistant fractions of the
    domain span (NOT joint-anchored)."""
    top, shoe = ctx.domain
    mand = set(mandatory_edges_local(ctx))
    pts, k = [], 1
    while k <= max_points:
        x = round(top + (shoe - top) * k / (max_points + 1), 6)
        if top < x < shoe and x not in mand:
            pts.append((x, "equidistant"))
        k += 1
    return pts


def joint_grid(payload, ctx, max_points=8):
    """Backwards-compatible name, now returning ACTUAL joint landmarks."""
    return joint_landmarks(payload, ctx, max_points=max_points)


def mandatory_edges_local(ctx):
    top, shoe = ctx.domain
    edges = {float(top), float(shoe)}
    for rt, rb in ctx.required_regions:
        edges.add(float(rt)); edges.add(float(rb))
    for lb in ctx.locked_boundaries:
        edges.add(float(lb))
    return sorted(edges)


_KIND_PRIORITY = {
    "build_onset": 0, "build_end": 0, "drop_onset": 0, "drop_end": 0,
    "wall_transition": 1, "max_dls": 2, "tangent_onset": 3, "turn": 4,
    "joint_landmark": 5, "equidistant": 6, "well_end_start": 8, "well_end_finish": 8}


def _candidate_points(ctx, payload, *, max_points):
    mand = set(mandatory_edges_local(ctx))
    top, shoe = ctx.domain
    # well-end evidence is recorded but is NOT a boundary candidate: the ends
    # are the domain limits (boundaries there are illegal or useless)
    feat = [(md, kind) for md, kind in (wall_transitions(payload)
                                        + survey_features(payload))
            if top < md < shoe and md not in mand
            and kind not in ("well_end_start", "well_end_finish")]
    feat_mds = [md for md, _k in feat]
    # joint landmarks ranked by proximity to the mechanical features: a joint
    # near a build/tangent/turn/wall boundary is mechanically informative; one
    # near the string top in a long cased section usually is not
    land = []
    if feat_mds:
        for md, kind in joint_landmarks(payload, ctx, max_points=max_points):
            if top < md < shoe and md not in mand:
                prox = min(abs(md - f) for f in feat_mds)
                land.append((round(prox, 6), md, kind))
    ranked = sorted(feat, key=lambda mk: (_KIND_PRIORITY.get(mk[1], 7), mk[0]))
    if feat_mds:
        land_ranked = [(md, kind) for _prox, md, kind in sorted(land)]
    else:
        # no mechanical features (e.g. a vertical synthetic case): the honest
        # generic fallback is the equidistant grid (predeclared span fractions),
        # which is also the R4-parity pool for such cases
        land_ranked = equidistant_grid(ctx, max_points=max_points)
    ranked = ranked + land_ranked
    seen, out = set(), []
    for md, kind in ranked:
        if md not in seen:
            seen.add(md)
            out.append((md, kind))
        if len(out) >= max_points:
            break
    return out


def mechanics_pool(ctx, payload, *, max_points=10):
    """Ranked predeclared pool: mechanics features by evidence priority first
    (stable within-kind by MD), then joint landmarks. Sorting by MD never
    demotes features because ranking happens BEFORE the final MD sort."""
    return sorted(md for md, _k in _candidate_points(ctx, payload,
                                                     max_points=max_points))


def pool_evidence(ctx, payload, *, max_points=10):
    """The same pool with evidence labels, for the gate and reports."""
    return [{"md": md, "kind": kind}
            for md, kind in sorted(_candidate_points(ctx, payload,
                                                     max_points=max_points))]


def refine_around_survivors(ctx, payload, survivors, *, span_points=2):
    """G2c: ± joint multiples around search-SURVIVOR boundaries — boundaries the
    staged search actually selected — not unrelated shallow pool points."""
    jl = float(payload["casing"]["joint_length"])
    top, shoe = ctx.domain
    mand = set(mandatory_edges_local(ctx))
    out = set()
    for x in survivors:
        for k in range(1, span_points + 1):
            for s in (1, -1):
                y = round(x + s * k * jl, 6)
                if top < y < shoe and y not in mand:
                    out.add(y)
    return sorted(out)


def refine_pool(ctx, payload, chosen, *, span_points=2):
    """Backwards-compatible alias for refine_around_survivors."""
    return refine_around_survivors(ctx, payload, chosen, span_points=span_points)


def equidistant_pool(ctx, k):
    """The R3-era equidistant pool (kept for the small exact oracle only)."""
    top, shoe = ctx.domain
    mand = set(mandatory_edges_local(ctx))
    pool = []
    for i in range(1, k + 1):
        x = round(top + (shoe - top) * i / (k + 1), 6)
        if x not in mand and top < x < shoe:
            pool.append(x)
    return sorted(set(pool))
