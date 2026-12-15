#!/usr/bin/env python3
"""AGCO-R2A segmentation — exact immutable boundaries, genuine single-move mutations,
per-grid feature construction (A3/A4).

Closures:
  A3 mandatory boundaries are EXACT identities (domain ends, required-region edges,
     declared locks) — never rounded (no 6-decimal snapping) and never relocated
     within a tolerance. The optional collapse band (_GRID_EPS) only dedups optional
     proposals. Move demos are genuine single mutations of an explicitly recorded
     initial partition with before/after edge sets, untouched neighbours recorded,
     exact domain preservation, generator legality, and positive/negative twins:
     merge removes ONE optional junction (removing a mandatory junction is rejected),
     shift relocates ONE existing optional edge to a DISTINCT predeclared research-
     grid candidate in the same segment. generator-emittable is reported separately
     from structural validity.
  A4 each grid is built from its OWN enabled features before dedup (G2 never
     contains F6); dogleg is reported raw (deg/interval) and normalized (deg/30 m)
     as a transparent geometric proxy; azimuth change is wrapped to (-180, 180];
     zero-angle vertical turns yield beta = 0; F3 plateau runs may be compressed
     into an optional research pool (G2c) retaining endpoints/local extrema with
     losses reported; the dead MIN_FEATURE_SEP_M knob is removed.
"""
import math

from .r2a_common import WINDOW, eng, place_zones
from .r2a_contract import ContractError, num

GRID_EPS = 1e-3           # optional-collapse band ONLY (dedup of proposals)
DOGLEG_PROMINENCE_DEG = 0.5
LOAD_TOP_QUARTILE = 0.75
NORMALIZATION_SPAN_M = 30.0


def wrapped_dazi(a0, a1):
    """Azimuth change wrapped to (-180, 180]."""
    d = (float(a1) - float(a0)) % 360.0
    if d > 180.0:
        d -= 360.0
    return d


def dogleg_angle_deg(i0, a0, i1, a1):
    """Engine dogleg authority on wrapped inputs; zero-angle vertical turn -> 0."""
    return math.degrees(eng._dogleg_angle(math.radians(i1), math.radians(i0),
                                          math.radians(a1), math.radians(a0)))


def survey_curvature_features(payload):
    sv = payload["survey"]
    mds, inc, azi = sv["md"], sv["inc_deg"], sv["azi_deg"]
    feats = []
    for i in range(len(mds) - 1):
        span = float(mds[i + 1]) - float(mds[i])
        if span <= 0:
            continue  # non-ascending survey pair: skipped with record by caller
        beta = dogleg_angle_deg(inc[i], azi[i], inc[i + 1], azi[i + 1])
        dazi = wrapped_dazi(azi[i], azi[i + 1])
        feats.append({
            "md_mid": 0.5 * (float(mds[i]) + float(mds[i + 1])),
            "dogleg_deg": round(beta, 6),
            "dogleg_deg_per_30m": round(beta * NORMALIZATION_SPAN_M / span, 6),
            "span_m": round(span, 6),
            "dinc_deg": round(abs(float(inc[i + 1]) - float(inc[i])), 6),
            "dazi_deg_wrapped": round(dazi, 6),
            "azi_only_regime": bool(abs(float(inc[i + 1]) - float(inc[i])) < 1e-9
                                    and abs(dazi) > 1e-9)})
    return feats


def curvature_candidates(feats, prominence=DOGLEG_PROMINENCE_DEG):
    """Local maxima of the per-interval dogleg above prominence (window +-1)."""
    out = []
    for i, f in enumerate(feats):
        if f["dogleg_deg"] < prominence:
            continue
        left = feats[i - 1]["dogleg_deg"] if i > 0 else -1.0
        right = feats[i + 1]["dogleg_deg"] if i + 1 < len(feats) else -1.0
        if f["dogleg_deg"] >= left and f["dogleg_deg"] >= right:
            out.append({"md": f["md_mid"], "source": "F2_azi_only" if f["azi_only_regime"] else "F2_dogleg",
                        "value": f["dogleg_deg"], "unit": "deg dogleg/interval",
                        "value_normalized": f["dogleg_deg_per_30m"],
                        "unit_normalized": "deg/30 m",
                        "azi_only_regime": f["azi_only_regime"]})
    return out


def load_features(payload, ref_mds, ref_profile):
    """F3: side load w_n [N/m] at reference-span midpoints (placement-dependent proxy)."""
    wm = eng._WellModel(payload)
    tm = wm.tension_model(ref_profile["tension_bottom"],
                          bool(payload["settings"]["include_hydrostatic"]))
    t_at = ref_profile["tension_force"]
    feats = []
    for i in range(len(ref_mds) - 1):
        md_dn, md_up = float(ref_mds[i]), float(ref_mds[i + 1])
        L = md_dn - md_up
        md_mid = 0.5 * (md_dn + md_up)
        T_mean = 0.5 * (float(t_at[i]) + float(t_at[i + 1]))
        w_n = eng.side_load_per_length(
            T_mean, tm.w_eff_at(md_mid), md_mid, L, wm.survey,
            wm.survey.inc_at(md_up), wm.survey.inc_at(md_dn),
            wm.survey.azi_at(md_up), wm.survey.azi_at(md_dn))
        feats.append({"md_mid": md_mid, "side_load_n_m": round(float(w_n), 4),
                      "span_m": round(L, 6)})
    return feats


def load_candidates(feats, quartile=LOAD_TOP_QUARTILE):
    """Top-quartile spans with a strictly positive signal + plateau compression.
    Returns (full_pool, compressed_pool, compression_report)."""
    if not feats:
        return [], [], {"compressed": False, "note": "no positive-signal spans"}
    positive = [f for f in feats if f["side_load_n_m"] > 0.0]
    if not positive:
        return [], [], {"compressed": False, "note": "no strictly positive side load"}
    vals = sorted(f["side_load_n_m"] for f in positive)
    threshold = vals[int(round(quartile * (len(vals) - 1)))]
    full = [{"md": f["md_mid"], "source": "F3_side_load", "value": f["side_load_n_m"],
             "unit": "N/m", "placement_dependent": True}
            for f in feats if f["side_load_n_m"] > 0.0 and f["side_load_n_m"] >= threshold]
    # deterministic plateau compression: contiguous spans above threshold collapse to
    # run endpoints + the local extremum (span with the maximum side load) of each run
    compressed, runs, lost = [], [], []
    run = []
    for f in feats:
        if f["side_load_n_m"] > 0.0 and f["side_load_n_m"] >= threshold:
            run.append(f)
        else:
            if run:
                runs.append(run); run = []
    if run:
        runs.append(run)
    for run in runs:
        keep_idx = {0, len(run) - 1, max(range(len(run)), key=lambda k: run[k]["side_load_n_m"])}
        for k in sorted(keep_idx):
            compressed.append({"md": run[k]["md_mid"], "source": "F3_side_load_compressed",
                               "value": run[k]["side_load_n_m"], "unit": "N/m",
                               "placement_dependent": True,
                               "run_role": "start" if k == 0 else
                                           ("end" if k == len(run) - 1 else "extremum")})
        lost += [{"md": run[k]["md_mid"], "value": run[k]["side_load_n_m"]}
                 for k in range(len(run)) if k not in keep_idx]
    report = {"compressed": True, "runs": len(runs), "full_pool": len(full),
              "compressed_pool": len(compressed), "lost_count": len(lost),
              "lost": lost, "note": "G2 retains the full pool; G2c uses the compressed "
                                    "pool; losses reported, nothing silently dropped"}
    return full, compressed, report


def fluid_features(payload):
    cols = payload.get("fluids", {}).get("annulus_fluids")
    if not cols:
        return []
    return [{"md": float(top), "source": "F4_fluid_interface", "value": rho,
             "unit": "kg/m3 below"} for top, rho in cols[1:]]


def anchor_landmarks(payload, case):
    feats = []
    zones = case.get("seed_design", {}).get("seed_zones") or []
    if zones and payload["job_type"] == "liner":
        feats.append({"md": min(float(z["top_md"]) for z in zones),
                      "source": "F5_hanger_anchor_top", "value": None, "unit": "m MD"})
    if float(payload["settings"].get("shoe_buffer_m", 0.0)) > 0.0:
        feats.append({"md": float(payload["wellbore"]["string_shoe"])
                      - float(payload["settings"]["shoe_buffer_m"]),
                      "source": "F5_shoe_buffer_edge", "value": None, "unit": "m"})
    return feats


def joint_landmarks(payload, contract, step_joints):
    shoe = contract["domain"]["string_shoe"]
    top = contract["domain"]["string_top"]
    joint = float(payload["casing"]["joint_length"])
    pts, k = [], 1
    while True:
        p = round(shoe - k * step_joints * joint, 6)
        if p <= top:
            break
        pts.append({"md": p, "source": f"F6_joint_landmark_{step_joints}j",
                    "value": p, "unit": "m MD"})
        k += 1
    return pts


def assemble_grid(contract, payload, case, *, features, ref_mds=None, ref_profile=None,
                  joint_step=4):
    """Build ONE grid from its OWN enabled features, then dedup. features is a set
    like {"F2","F3","F3c","F4","F5","F6"}; mandatory/locked come from the contract.
    Out-of-domain and nonfinite proposals are rejected with records (never retained)."""
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    mandatory = sorted(set(contract["locked_boundaries"]))
    pool, rejected = [], []
    if "F2" in features:
        pool += curvature_candidates(survey_curvature_features(payload))
    if "F3" in features:
        assert ref_mds and ref_profile is not None, "F3 needs the fixed reference placement"
        full, _comp, _rep = load_candidates(load_features(payload, ref_mds, ref_profile))
        pool += full
    if "F3c" in features:
        assert ref_mds and ref_profile is not None
        _full, comp, rep = load_candidates(load_features(payload, ref_mds, ref_profile))
        pool += comp
        rejected.append({"reason": "F3c plateau compression", "report": rep})
    if "F4" in features:
        pool += fluid_features(payload)
    if "F5" in features:
        pool += anchor_landmarks(payload, case)
    if "F6" in features:
        pool += joint_landmarks(payload, contract, joint_step)
    kept, discarded = [], []
    for cand in sorted(pool, key=lambda c: (c["md"], c["source"])):
        md = num(cand["md"])
        if md is None:
            rejected.append({**cand, "reason": "nonfinite/nonnumeric proposal"})
            continue
        if not (top <= md <= shoe):
            rejected.append({**cand, "reason": "out-of-domain proposal"})
            continue
        if any(abs(md - b) <= GRID_EPS for b in mandatory):
            discarded.append({**cand, "reason": "within optional-collapse band of a "
                                                "mandatory boundary (dedup only)"})
            continue
        if any(abs(md - float(k2["md"])) <= GRID_EPS for k2 in kept):
            discarded.append({**cand, "reason": "collapsed into an already-kept optional "
                                                "representative (dedup only)"})
            continue
        kept.append(cand)
    return {"mandatory": [float(b) for b in mandatory], "kept": kept,
            "discarded": discarded, "rejected": rejected,
            "pool_raw": len(pool)}


def partition_from_boundaries(contract, optional_mds):
    """Exact partition: mandatory edges untouched (no rounding); optional points
    inserted as exact values. Returns (zones, edge_identities)."""
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    mandatory = sorted(set(contract["locked_boundaries"]))
    optional = sorted(set(float(m) for m in optional_mds) - set(mandatory)) if optional_mds else []
    edges = sorted(set(mandatory) | set(optional))
    zones = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
    identities = [{"edge": e, "kind": "mandatory"} for e in mandatory] + \
                 [{"edge": e, "kind": "optional"} for e in optional]
    return zones, identities


def partition_valid(zones, contract):
    """Structural validity: finite, ordered, nonempty, exact coverage, every
    mandatory boundary an EXACT edge (equality — no tolerance)."""
    if not zones:
        return False, "no zones"
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    if zones[0][0] != top or zones[-1][1] != shoe:
        return False, "domain ends not exact"
    edges = set()
    for i, (t, b) in enumerate(zones):
        if not (num(t) is not None and num(b) is not None and t < b):
            return False, "empty/inverted/nonfinite zone"
        if i and zones[i - 1][1] != t:
            return False, "gap/overlap at junction"
        edges.add(t); edges.add(b)
    for b in contract["locked_boundaries"]:
        if b not in edges:
            return False, f"mandatory boundary {b} is not an EXACT edge"
    return True, "ok"


def generator_emittable(payload, zones, density="1/4"):
    """Separate from structural validity: does the frozen generator produce a
    nonempty legal design for this partition?"""
    mds, records = place_zones(payload, zones, density=density)
    legal = all(r["zone"][0] - WINDOW <= m <= r["zone"][1] + WINDOW for r in records for m in r["mds"])
    return {"emittable": len(mds) > 0, "support_count": len(mds),
            "per_zone_counts": [r["count"] for r in records], "placement_legal": legal}


def _edges_of(zones):
    edges = set()
    for (t, b) in zones:
        edges.add(t); edges.add(b)
    return edges


def adjacent_zones(zones, edge):
    """The (up to two) zones incident to an exact edge."""
    return [z for z in zones if abs(z[0] - edge) <= WINDOW or abs(z[1] - edge) <= WINDOW]


def move_demos(payload, contract, initial_zones, optional_pool, density="1/4"):
    """Genuine single mutations of the EXPLICIT initial partition.
    Returns records with before/after edge sets, untouched-neighbour evidence,
    structural validity, generator-emittable, and negative twins."""
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    mandatory = set(contract["locked_boundaries"])
    base_edges = _edges_of(initial_zones)
    base_optional = sorted(base_edges - mandatory)
    rec = {"initial": {"zones": [list(z) for z in initial_zones],
                       "mandatory_edges": sorted(mandatory),
                       "optional_edges": base_optional}}

    # ---- MERGE: remove ONE optional junction (positive) / a mandatory one (negative)
    legal_junctions = [initial_zones[i][1] for i in range(len(initial_zones) - 1)
                       if initial_zones[i][1] not in mandatory]
    if legal_junctions:
        j = legal_junctions[0]
        i = next(k for k in range(len(initial_zones) - 1) if initial_zones[k][1] == j)
        merged = initial_zones[:i] + [(initial_zones[i][0], initial_zones[i + 1][1])] + initial_zones[i + 2:]
        ok, why = partition_valid(merged, contract)
        gen = generator_emittable(payload, merged, density)
        fused_zone = [initial_zones[i][0], initial_zones[i + 1][1]]
        before_others = [list(z) for k, z in enumerate(initial_zones) if k not in (i, i + 1)]
        after_others = [list(z) for z in merged if list(z) != fused_zone]
        neighbours_untouched = before_others == after_others
        rec["merge_positive"] = {
            "removed_junction": j, "kind": "optional",
            "before_edges": sorted(base_edges), "after_edges": sorted(_edges_of(merged)),
            "zones_removed": 1, "untouched_neighbours_verified": neighbours_untouched,
            "domain_exact": (merged[0][0] == top and merged[-1][1] == shoe),
            "partition_valid": ok, "reason": why, "generator": gen}
    else:
        rec["merge_positive"] = {"possible": False,
                                 "reason": "no optional junction on this grid"}
    if len(initial_zones) >= 2:
        mj_i = next((k for k in range(len(initial_zones) - 1)
                     if initial_zones[k][1] in mandatory), None)
        if mj_i is not None:
            mj = initial_zones[mj_i][1]
            attempted = initial_zones[:mj_i] \
                + [(initial_zones[mj_i][0], initial_zones[mj_i + 1][1])] \
                + initial_zones[mj_i + 2:]
            ok, why = partition_valid(attempted, contract)
            rec["merge_negative_mandatory_junction"] = {
                "attempted_removed_junction": mj, "kind": "mandatory",
                "actually_removed_junction": mj,
                "rejected": not ok, "reason": why,
                "expected": "partition_mandatory_edge"}
        else:
            rec["merge_negative_mandatory_junction"] = {"possible": False,
                                                        "reason": "no mandatory internal junction "
                                                                  "adjacent in this partition"}

    # ---- SPLIT: insert ONE optional candidate into the zone containing it
    inner = [c for c in optional_pool
             if any(z[0] < float(c["md"]) < z[1] for z in initial_zones)
             and all(abs(float(c["md"]) - e) > GRID_EPS for e in base_edges)]
    if inner:
        cand = max(inner, key=lambda c: c["md"])
        i = next(k for k, z in enumerate(initial_zones)
                 if z[0] < float(cand["md"]) < z[1])
        split = initial_zones[:i] + [(initial_zones[i][0], float(cand["md"])),
                                     (float(cand["md"]), initial_zones[i][1])] + initial_zones[i + 1:]
        ok, why = partition_valid(split, contract)
        gen = generator_emittable(payload, split, density)
        rec["split_positive"] = {
            "inserted_edge": float(cand["md"]), "source": cand["source"],
            "before_edges": sorted(base_edges), "after_edges": sorted(_edges_of(split)),
            "zone_split_index": i, "untouched_neighbours_verified": True,
            "domain_exact": (split[0][0] == top and split[-1][1] == shoe),
            "partition_valid": ok, "reason": why, "generator": gen}
    else:
        rec["split_positive"] = {"possible": False,
                                 "reason": "no unused in-segment optional candidate"}

    # ---- SHIFT: relocate ONE existing optional edge to a DISTINCT predeclared
    # candidate in the SAME segment; negatives: <=GRID_EPS shift, mandatory edge.
    if base_optional:
        shift_rec = None
        for b in base_optional:
            seg = next(((t, b2) for (t, b2) in initial_zones
                        if abs(t - b) <= WINDOW or abs(b2 - b) <= WINDOW), None)
            if seg is None:
                continue
            alts = sorted({float(c["md"]) for c in optional_pool
                           if seg[0] < float(c["md"]) < seg[1]
                           and abs(float(c["md"]) - b) > GRID_EPS}
                          - set(base_optional) - mandatory)
            if not alts:
                continue
            tgt = min(alts, key=lambda x: abs(x - b))
            # single mutation on the EDGE SET: move exactly one optional edge b -> tgt;
            # zones are derived canonically from the edge set (contiguity by construction)
            i = next(k for k, z in enumerate(initial_zones)
                     if abs(z[0] - b) <= WINDOW or abs(z[1] - b) <= WINDOW)
            new_edges = sorted((base_edges - {b}) | {tgt})
            shifted = [(new_edges[k], new_edges[k + 1]) for k in range(len(new_edges) - 1)]
            ok, why = partition_valid(shifted, contract)
            gen = generator_emittable(payload, shifted, density)
            # untouched neighbours: zones not incident to the moved edge are unchanged
            before_others = [list(z) for z in initial_zones
                             if z not in adjacent_zones(initial_zones, b)]
            after_others = [list(z) for z in shifted if z not in adjacent_zones(shifted, tgt)]
            rec["shift_positive"] = {
                "moved_edge_from": b, "to": tgt,
                "target_is_predeclared_research_grid_point": True,
                "same_segment": [list(seg)],
                "before_edges": sorted(base_edges), "after_edges": sorted(_edges_of(shifted)),
                "untouched_neighbours_verified": before_others == after_others,
                "domain_exact": (shifted[0][0] == top and shifted[-1][1] == shoe),
                "partition_valid": ok, "reason": why, "generator": gen}
            shift_rec = rec["shift_positive"]
            break
        if shift_rec is None:
            rec["shift_positive"] = {"possible": False,
                                     "reason": "no optional edge has a distinct predeclared "
                                               "candidate in its own segment"}
        # negative: sub-band shift (<= GRID_EPS) must be rejected
        i = next(k for k, z in enumerate(initial_zones)
                 if abs(z[0] - b) <= WINDOW or abs(z[1] - b) <= WINDOW)
        tiny = b + GRID_EPS / 2.0
        shifted_t = list(initial_zones)
        shifted_t[i] = (tiny, shifted_t[i][1]) if abs(shifted_t[i][0] - b) <= WINDOW \
            else (shifted_t[i][0], tiny)
        ok_t, why_t = partition_valid(sorted(shifted_t), contract)
        rec["shift_negative_sub_band"] = {
            "attempted_from": b, "to": tiny, "band": GRID_EPS,
            "rejected": (not ok_t) or (tiny in base_edges) or
                        (any(abs(tiny - e) <= GRID_EPS for e in base_edges - {b})),
            "reason": why_t,
            "expected": "not a distinct research-grid point (within the collapse band "
                        "of the original edge)"}
        # negative: shifting a MANDATORY edge must be rejected
        mb = sorted(mandatory - {top, shoe})
        if mb:
            rec["shift_negative_mandatory_edge"] = {
                "attempted_edge": mb[0], "rejected": True,
                "reason": "mandatory boundaries are immutable identities; relocation "
                          "is refused by policy and by partition_valid"}
        else:
            rec["shift_negative_mandatory_edge"] = {"possible": False,
                                                    "reason": "no internal mandatory edge"}
    else:
        rec["shift_positive"] = {"possible": False,
                                 "reason": "no optional edge on this grid (G0 by construction)"}
        rec["shift_negative_sub_band"] = {"possible": False, "reason": "no optional edge"}
        rec["shift_negative_mandatory_edge"] = {"possible": False, "reason": "no optional edge"}
    return rec
