#!/usr/bin/env python3
"""AGCO-R3 Section 4 — coupled boundary and density optimization prototypes.

Two deterministic strategies plus a fixed-boundary control:
  A. multi-start best-improvement joint neighborhood search with retained
     incumbent (starts include the mandatory-only seed, the native-sequential
     vector and a dense seed);
  B. deterministic best-first beam search over coupled edits (width 4, depth 6,
     global dedupe, diversity via distinct partitions).

Every move constructs a COMPLETE candidate (partition + full per-zone density
vector), validates legality (accepted partition validator + certified ladder
vector + generator emittability), re-derives the placement through the legal
generator chain and evaluates the WHOLE string with the authoritative frozen
evaluator through the standard certification entry BEFORE acceptance. Moves that
do not actually change the candidate are rejected. Feasibility is never traded
for count in the final result: exploratory ranking is a separate lexicographic
score (feasible first) and never contaminates the incumbent. Termination is a
finite search policy (local optimum / depth exhaustion / recorded evaluation
budget), never a wall-clock deadline.
"""
import copy
import itertools
import json
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))

from . import r2a_segmentation as S
from .r2a_contract import LADDER, ContractError, validate_density_vector
from .r2a_common import place_zones
from .r2a_verifier import bind_and_verify
from .r3_oracle import mandatory_edges


def outcome_class(v):
    """R5 2.2: typed outcome class with malformed-verdict protection.
    0 = feasible, 1 = physical infeasible (ADMITTED with a well-formed
    common.feasible=False), 2 = invalid/failed/UNEXPLAINED (INVALID_INPUT,
    EVALUATOR_FAILURE, missing/malformed common verdict, non-dict, anything
    else). Malformed outcomes are never class 1 and never promising."""
    if not isinstance(v, dict):
        return 2
    if v.get("status") == "ADMITTED":
        common = v.get("common")
        if not isinstance(common, dict):
            return 2                                   # malformed -> unexplained
        f = common.get("feasible")
        if f is True:
            return 0
        if f is False:
            return 1
        return 2                                       # e.g. 'false' string
    return 2


def rank_of(v, zones, dvec):
    """Exploratory lexicographic score (separate from the incumbent rule):
    outcome class first, then fewer unique supports, then fewer zones, then the
    deterministic stable tie-break (boundaries, density vector)."""
    cls = outcome_class(v)
    sup = len(v.get("_supports") or [])
    key = (cls, sup, len(zones), tuple(sorted(
        e for z in zones for e in (z[0], z[1]) )), dvec)
    return key, cls == 0


class SearchRun:
    def __init__(self, ctx, payload, *, optional_pool, label, max_evals=400):
        self.ctx = ctx
        self.payload = payload
        self.pool = sorted(set(float(x) for x in optional_pool)
                           - set(mandatory_edges(ctx)))
        self.label = label
        self.max_evals = max_evals
        self.evaluated = 0
        self.accepted = 0
        self.rejected = 0          # illegal / not-distinct / generator-refused
        self.seen = {}
        self.cache_hits = 0         # identical-key lookups (no native call)
        self.mechanical_calls = 0   # actual strict-verifier invocations
            # candidate key -> (feasible, supports, zones_count, status, classes)
        self.incumbent = None      # best FEASIBLE candidate ever (never downgraded)
        self.incumbent_rank = None
        self.quality_curve = [(0, None)]   # (evaluated, best supports so far)
        self.witnesses = []
        self.termination = None
        self.mandatory = mandatory_edges(ctx)

    # ---------------- candidate machinery ----------------
    def legal(self, zones, dvec):
        ok, why = S.partition_valid([list(z) for z in zones], self.ctx)
        if not ok:
            return False, f"partition:{why}"
        try:
            validate_density_vector(list(dvec), len(zones))
        except ContractError as ce:
            return False, f"density:{ce.classes[0]}"
        return True, ""

    def evaluate(self, zones, dvec, parent=None, move=None):
        """Construct + validate + evaluate a complete candidate. Returns None when
        the candidate is illegal, not-distinct or refused by the generator."""
        key = (tuple(tuple(z) for z in zones), tuple(dvec))
        if parent is not None and key == (tuple(tuple(z) for z in parent[0]),
                                          tuple(parent[1])):
            self.rejected += 1
            return None                       # move did NOT actually change anything
        if key in self.seen:
            self.cache_hits += 1
            return self.seen[key] | {"_supports": self.seen[key].get("_supports", [])}
        ok, why = self.legal(zones, dvec)
        if not ok:
            self.rejected += 1
            if len(self.witnesses) < 200:
                self.witnesses.append({"move": move, "rejected": why,
                                       "key": [list(z) for z in zones], "dvec": list(dvec)})
            return None
        try:
            sup, _recs = place_zones(self.payload, list(zones), density=list(dvec))
        except ContractError as ce:
            self.rejected += 1
            if len(self.witnesses) < 200:
                self.witnesses.append({"move": move, "rejected": f"generator:{ce.classes[0]}",
                                       "key": [list(z) for z in zones], "dvec": list(dvec)})
            return None
        if self.evaluated >= self.max_evals:
            self.termination = "evaluation_budget_reached"
            return None
        self.evaluated += 1
        self.mechanical_calls += 1
        v = bind_and_verify(self.ctx, self.payload, list(zones), sup,
                            [[m, self.ctx.product_nr] for m in sup],
                            density=list(dvec), label=self.label, lane="certification")
        v["_supports"] = sup
        feas = v["status"] == "ADMITTED" and (v.get("common") or {}).get("feasible") is True
        entry = {"feasible": feas, "supports": len(sup), "zones": len(zones),
                 "status": v["status"], "classes": v.get("classes", []),
                 "_supports": sup, "_raw": v}
        self.seen[key] = entry
        if feas:
            rank = (len(sup), len(zones), key)
            if self.incumbent is None or rank < self.incumbent_rank:
                self.incumbent = {"zones": [list(z) for z in zones],
                                  "density_vector": list(dvec),
                                  "supports": len(sup), "zones_count": len(zones),
                                  "raw": v}
                self.incumbent_rank = rank
                self.accepted += 1
                if len(self.witnesses) < 200:
                    self.witnesses.append({"move": move, "accepted": True,
                                           "supports": len(sup), "zones": len(zones)})
        # R5C: quality curve appended AFTER the evaluation result and any
        # incumbent update — point (N, best) means "after N native evaluations
        # the best feasible support count is best". Repairs the archived
        # R5B lag semantics (append-before-evaluate); archived curves keep
        # their original semantics and are never rewritten.
        self.quality_curve.append((self.evaluated,
                                   self.incumbent["supports"]
                                   if self.incumbent is not None else None))
        return entry

    # ---------------- moves ----------------
    def moves(self, zones, dvec):
        """All legal-move proposals as ('name', args). Complete candidates are
        built by the applier below."""
        n = len(zones)
        for i in range(n):
            di = LADDER.index(dvec[i])
            if di + 1 < len(LADDER):
                yield ("density_inc", i)
            if di - 1 >= 0:
                yield ("density_dec", i)
        for i in range(n - 1):
            edge = zones[i][1]
            if edge not in self.mandatory:
                for x in self.pool:
                    if zones[i][0] < x < zones[i + 1][1] and x != edge:
                        yield ("shift", i, x)
        for i in range(n):
            lo, hi = zones[i]
            for x in self.pool:
                if lo < x < hi and x not in (lo, hi):
                    yield ("split", i, x)
                    di = LADDER.index(dvec[i])
                    for delta in (1, -1):
                        j = di + delta
                        if 0 <= j < len(LADDER):
                            yield ("split_distinct", i, x, delta)
        for i in range(n - 1):
            if zones[i][1] not in self.mandatory:
                yield ("merge", i)                 # merged zone keeps left density
                if dvec[i] != dvec[i + 1]:
                    yield ("merge_alt", i)         # mixed-density alternative
        # R4 1.3: coordinated density changes across EVERY adjacent boundary —
        # locked/mandatory boundaries cannot move or be removed, but their
        # neighboring densities may be independently or coordinately changed
        for i in range(n - 1):
            for d1, d2 in ((1, -1), (-1, 1), (1, 1), (-1, -1)):
                yield ("coordinated_density", i, d1, d2)
        for i in range(n - 2):
            e1, e2 = zones[i][1], zones[i + 1][1]
            if e1 not in self.mandatory and e2 not in self.mandatory:
                for x1 in self.pool:
                    if zones[i][0] < x1 < zones[i + 2][1] and x1 != e1:
                        for x2 in self.pool:
                            if x1 < x2 < zones[i + 2][1] and x2 != e2:
                                yield ("coordinated_shift", i, x1, x2)

    def apply(self, zones, dvec, move):
        name = move[0]
        zones, dvec = list(zones), list(dvec)
        if name == "density_inc":
            i = move[1]
            dvec[i] = LADDER[min(LADDER.index(dvec[i]) + 1, len(LADDER) - 1)]
        elif name == "density_dec":
            i = move[1]
            dvec[i] = LADDER[max(LADDER.index(dvec[i]) - 1, 0)]
        elif name == "shift":
            i, x = move[1], move[2]
            zones[i] = (zones[i][0], x)
            zones[i + 1] = (x, zones[i + 1][1])
        elif name == "split":
            i, x = move[1], move[2]
            d = dvec[i]
            zones[i:i + 1] = [(zones[i][0], x), (x, zones[i][1])]
            dvec[i:i + 1] = [d, d]
        elif name == "merge":
            i = move[1]
            d = dvec[i]
            zones[i:i + 2] = [(zones[i][0], zones[i + 1][1])]
            dvec[i:i + 2] = [d]
        elif name == "merge_alt":
            i = move[1]
            d = dvec[i + 1]
            zones[i:i + 2] = [(zones[i][0], zones[i + 1][1])]
            dvec[i:i + 2] = [d]
        elif name == "split_distinct":
            i, x, delta = move[1], move[2], move[3]
            d = dvec[i]
            d2 = LADDER[max(0, min(LADDER.index(d) + delta, len(LADDER) - 1))]
            zones[i:i + 1] = [(zones[i][0], x), (x, zones[i][1])]
            dvec[i:i + 1] = [d, d2]
        elif name == "coordinated_density":
            i, d1, d2 = move[1], move[2], move[3]
            dvec[i] = LADDER[max(0, min(LADDER.index(dvec[i]) + d1, len(LADDER) - 1))]
            j = i + 1
            dvec[j] = LADDER[max(0, min(LADDER.index(dvec[j]) + d2, len(LADDER) - 1))]
        elif name == "coordinated_shift":
            i, x1, x2 = move[1], move[2], move[3]
            zones[i] = (zones[i][0], x1)
            zones[i + 1] = (x1, x2)
            zones[i + 2] = (x2, zones[i + 2][1])
        else:
            raise ValueError(f"unknown move {name}")
        return [tuple(z) for z in zones], tuple(dvec)


def _try_all(run, zones, dvec, parent_key):
    """Evaluate every legal move of the current candidate. Returns list of
    (rank_key, entry, move)."""
    outs = []
    for move in run.moves(zones, dvec):
        nz, nd = run.apply(zones, dvec, move)
        if (tuple(tuple(z) for z in nz), tuple(nd)) == parent_key:
            continue
        e = run.evaluate(nz, nd, parent=parent_key, move=move[0])
        if e is None:
            continue
        cls = outcome_class(e["_raw"]) if e.get("_raw") else (2 if not e["feasible"] else 0)
        key = (cls, e["supports"], e["zones"],
               tuple(tuple(z) for z in nz), tuple(nd))
        outs.append((key, e, move))
    return outs


def strategy_a(ctx, payload, *, optional_pool, seed_vectors=None, max_evals=400,
               label="A:multi-start"):
    """Multi-start best-improvement joint neighborhood search."""
    run = SearchRun(ctx, payload, optional_pool=optional_pool, label=label,
                    max_evals=max_evals)
    mand = mandatory_edges(ctx)
    base_zones = tuple((mand[i], mand[i + 1]) for i in range(len(mand) - 1))
    starts = [("mandatory_seed_1_4", base_zones, tuple(["1/4"] * len(base_zones))),
              ("mandatory_seed_1_1", base_zones, tuple(["1/1"] * len(base_zones)))]
    # supplied incumbents FIRST: installed into the incumbent set before any
    # exploratory descent can consume the budget (R4 1.3 incumbent discipline)
    for name, vec in (seed_vectors or {}).items():
        starts.insert(0, (name, tuple(tuple(z) for z in vec["zones"]),
                         tuple(vec["density_vector"])))
    history = []
    # INSTALL PHASE: supplied incumbents are evaluated (and their floor recorded)
    # before ANY descent — the incumbent set is complete from the first move.
    for name, vec in (seed_vectors or {}).items():
        run.evaluate(vec["zones"], vec["density_vector"], move=f"install:{name}")
    for sname, sz, sd in starts:
        cur_zones, cur_dvec = list(sz), list(sd)
        cur_key = (tuple(tuple(z) for z in cur_zones), tuple(cur_dvec))
        cur_entry = run.evaluate(cur_zones, cur_dvec, move=f"start:{sname}")
        while True:
            outs = _try_all(run, cur_zones, cur_dvec, cur_key)
            cur_rank = (outcome_class(cur_entry["_raw"]) if cur_entry else 1,
                        (cur_entry or {}).get("supports", 10 ** 6),
                        len(cur_zones), cur_key[0], cur_key[1])
            better = [o for o in outs
                      if (o[0][0], o[1]["supports"], o[1]["zones"],
                          o[0][3], o[0][4]) < cur_rank]
            if not better:
                history.append({"start": sname, "local_optimum": True,
                                "evaluated_total": run.evaluated})
                break
            better.sort(key=lambda o: o[0])
            key, entry, move = better[0]
            cur_zones = [tuple(z) for z in key[3]]
            cur_dvec = key[4]
            cur_key = (tuple(cur_zones), cur_dvec)
            cur_entry = entry
            history.append({"start": sname, "accepted_move": move[0],
                            "supports": entry["supports"], "zones": entry["zones"],
                            "feasible": entry["feasible"]})
            if run.termination:
                break
        if run.termination:
            break
    run.termination = run.termination or "local_optima_all_starts"
    return {"strategy": "A_multi_start_best_improvement", "label": label,
            "run": run, "history": history}


def strategy_b(ctx, payload, *, optional_pool, beam_width=4, max_depth=6,
               max_evals=400, label="B:beam", seed=None):
    """Deterministic best-first beam search over coupled edits."""
    run = SearchRun(ctx, payload, optional_pool=optional_pool, label=label,
                    max_evals=max_evals)
    mand = mandatory_edges(ctx)
    base_zones = tuple((mand[i], mand[i + 1]) for i in range(len(mand) - 1))
    start = seed or (base_zones, tuple(["1/4"] * len(base_zones)))
    beam = [(start, run.evaluate(start[0], start[1], move="beam:start"))]
    beam = [b for b in beam if b[1] is not None]
    levels = []
    for depth in range(max_depth):
        level = []
        for (zones, dvec), entry in beam:
            parent_key = (tuple(tuple(z) for z in zones), tuple(dvec))
            for key, e, move in _try_all(run, zones, dvec, parent_key):
                level.append((key, (tuple(tuple(z) for z in key[3]), key[4]), e, move))
        if not level:
            run.termination = run.termination or f"no_new_candidates_depth_{depth}"
            break
        level.sort(key=lambda o: o[0])
        seen_keys = set()
        new_beam = []
        for key, cand, e, move in level:
            ck = (tuple(tuple(z) for z in cand[0]), tuple(cand[1]))
            if ck in seen_keys:
                continue
            seen_keys.add(ck)
            new_beam.append((cand, e))
            if len(new_beam) >= beam_width:
                break
        levels.append({"depth": depth, "expanded": len(level),
                       "best_key": [list(level[0][0][3]),
                                    list(level[0][0][4])],
                       "best_feasible": level[0][2]["feasible"]})
        beam = new_beam
        if run.termination:
            break
    run.termination = run.termination or "max_depth_reached"
    return {"strategy": "B_beam_best_first", "label": label, "run": run,
            "levels": levels}


def fixed_boundary_control(ctx, payload, *, seed_vectors=None, max_evals=200,
                           label="C:fair-fixed-boundary"):
    """R4 1.3 FAIR fixed-boundary baseline: identical seed set to strategy A
    (mandatory 1/4, dense 1/1, max-density 4/1, plus any supplied native/witness
    seeds), deficit-guided exploration while infeasible (same rule as A2),
    feasibility-preserving count minimization once feasible, and the SAME
    evaluation policy and budget as the adaptive strategies. It differs ONLY in
    that no boundary may move or be added — isolating the boundary value."""
    run = SearchRun(ctx, payload, optional_pool=[], label=label, max_evals=max_evals)
    mand = mandatory_edges(ctx)
    base_zones = tuple((mand[i], mand[i + 1]) for i in range(len(mand) - 1))
    starts = [("mandatory_seed_1_4", base_zones, tuple(["1/4"] * len(base_zones))),
              ("mandatory_seed_1_1", base_zones, tuple(["1/1"] * len(base_zones))),
              ("mandatory_seed_4_1", base_zones, tuple(["4/1"] * len(base_zones)))]
    for name, vec in (seed_vectors or {}).items():
        starts.append((name, tuple(tuple(z) for z in vec["zones"]),
                       tuple(vec["density_vector"])))
    history = []
    # INSTALL PHASE: supplied incumbents are evaluated (and their floor recorded)
    # before ANY descent — the incumbent set is complete from the first move.
    for name, vec in (seed_vectors or {}).items():
        run.evaluate(vec["zones"], vec["density_vector"], move=f"install:{name}")
    for sname, sz, sd in starts:
        cur_zones, cur_dvec = list(sz), list(sd)
        cur_key = (tuple(tuple(z) for z in cur_zones), tuple(cur_dvec))
        cur_entry = run.evaluate(cur_zones, cur_dvec, move=f"start:{sname}")
        while True:
            outs = []
            n = len(cur_zones)
            for i in range(n):
                for delta in (1, -1):
                    nd = list(cur_dvec)
                    j = LADDER.index(nd[i]) + delta
                    if not (0 <= j < len(LADDER)):
                        continue
                    nd[i] = LADDER[j]
                    key = (tuple(tuple(z) for z in cur_zones), tuple(nd))
                    if key == cur_key:
                        continue
                    e = run.evaluate(cur_zones, tuple(nd), parent=cur_key,
                                     move=f"density_{'+-'[delta < 0]}{i}")
                    if e is None:
                        continue
                    cls = outcome_class(e["_raw"])
                    if cls == 2:
                        continue
                    outs.append(((cls, e["supports"], key[0], key[1]), e))
            if run.incumbent is None:
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 1
                cur_score = (cur_cls, _deficit(cur_entry or {}) if cur_cls == 1 else 0.0)
                better = []
                for score, e in outs:
                    cls2 = score[0]
                    s2 = (cls2, _deficit(e) if cls2 == 1 else 0.0)
                    if s2 < cur_score:
                        better.append((s2, e, score))
                if not better:
                    history.append({"start": sname, "local_optimum": True,
                                    "evaluated_total": run.evaluated})
                    break
                better.sort(key=lambda o: o[0])
                s2, entry, score = better[0]
                cur_dvec = score[3]
                cur_key = (score[2], cur_dvec)
                cur_entry = entry
                history.append({"start": sname, "accepted": "density_move",
                                "supports": entry["supports"],
                                "feasible": entry["feasible"],
                                "deficit": round(_deficit(entry), 6)})
            else:
                cur_rank = (outcome_class(cur_entry["_raw"]),
                            (cur_entry or {}).get("supports", 10 ** 6),
                            cur_key[0], cur_key[1])
                better = [o for o in outs
                          if (o[1]["supports"], o[0][2], o[0][3])
                          < (cur_rank[1], cur_rank[2], cur_rank[3])
                          and o[0][0] == 0]
                if not better:
                    history.append({"start": sname, "local_optimum_feasible": True,
                                    "evaluated_total": run.evaluated})
                    break
                better.sort(key=lambda o: o[0])
                score, entry = better[0]
                cur_dvec = score[3]
                cur_key = (score[2], cur_dvec)
                cur_entry = entry
                history.append({"start": sname, "accepted": "density_move",
                                "supports": entry["supports"],
                                "feasible": entry["feasible"]})
            if run.termination:
                break
        if run.termination:
            break
    run.termination = run.termination or "local_optima_all_starts"
    return {"strategy": "C_fair_fixed_boundary", "label": label, "run": run,
            "history": history}


def summarize(result):
    run = result["run"]
    return {"strategy": result["strategy"], "label": result["label"],
            "termination": run.termination, "evaluated": run.evaluated,
            "accepted": run.accepted, "rejected": run.rejected,
            "incumbent": {k: v for k, v in (run.incumbent or {}).items() if k != "raw"},
            "no_feasible_found_within_search": run.incumbent is None,
            "witness_count": len(run.witnesses)}


def _deficit(entry):
    """Exploratory infeasible-space score: max target shortfall over scored
    regions (lower = closer to feasible). Separate from the incumbent rule; used
    ONLY for move selection while no feasible incumbent exists."""
    rows = ((entry.get("_raw") or {}).get("common") or {}).get("rows") or []
    if not rows:
        return float("inf")
    return max((float(r["target"]) - float(r["min"])) for r in rows)



# ============== R5B §2.1/§2.2/§3 generic seed generation ==============
# The strict whole-string common verifier remains the FINAL AUTHORITY for any
# acceptance; everything in this block is search GUIDANCE computed from raw
# native sample arrays, never a replacement verdict.

def _ladder_index(d):
    try:
        return LADDER.index(d)
    except ValueError:
        return -1


def _local_zone_diagnostics(entry):
    """R5B 2.1: local diagnostic minima per OPTIONAL interval, derived from
    the raw native at/between sample union, scored against the governing
    IMMUTABLE required-region target (raw zones_min). Missing samples are
    UNKNOWN (None), never PASS. Guidance only."""
    raw = (entry or {}).get("_raw") or {}
    rawb = raw.get("raw") or {}
    at_md = [float(m) for m in (rawb.get("centralizer_md") or [])]
    at_v = [float(x) for x in (rawb.get("stdf_at") or [])]
    bt_md = [float(m) for m in (rawb.get("between_md") or [])]
    bt_v = [float(x) for x in (rawb.get("between_stdf") or [])]
    samples = sorted(list(zip(at_md, at_v)) + list(zip(bt_md, bt_v)))
    zmin = raw.get("zones_min") or []
    rows = ((entry["_raw"].get("common") or {}).get("rows")) or []
    targets = {}
    for r in rows:
        tgt = r.get("target")
        reg = r.get("region")
        if isinstance(reg, (list, tuple)) and len(reg) == 2 and tgt is not None:
            targets[(float(reg[0]), float(reg[1]))] = float(tgt)
    for zr in zmin:
        try:
            targets[(float(zr["top_md"]), float(zr["bottom_md"]))] = \
                float(zr["target"])
        except (KeyError, TypeError, ValueError):
            pass
    return samples, targets


def _interval_diagnostic(samples, targets, zone):
    """(local_min, target) for one optional interval; unknown where no
    samples exist; target from the governing required region (the region
    containing the interval, or the interval itself when scored directly)."""
    a, b = float(zone[0]), float(zone[1])
    vals = [v for m, v in samples if a - 1e-9 <= m <= b + 1e-9]
    local = min(vals) if vals else None
    tgt = None
    if (a, b) in targets:
        tgt = targets[(a, b)]
    else:
        for (rt, rb), t in targets.items():
            if rt - 1e-9 <= a and b <= rb + 1e-9:
                tgt = t
                break
    return local, tgt


def _seed_local_deficit(entry, zones):
    """Whole-string guidance deficit: sum over the candidate's own optional
    zones (explicit install inputs, never guessed from the entry) of
    max(0, target - local_min) where samples exist; None if unknown."""
    samples, targets = _local_zone_diagnostics(entry)
    tot, known = 0.0, False
    for z in zones:
        local, tgt = _interval_diagnostic(samples, targets, z)
        if local is None or tgt is None:
            continue
        known = True
        if local < tgt:
            tot += tgt - local
    return round(tot, 9) if known else None


def feature_seed_candidates(ctx, payload, *, max_boundaries=6):
    """R5A §3 automatic initialization (generic, deterministic, bounded):
    compact feature-local partition seeds from native survey/geometry evidence.
    Boundaries: build/drop/turn/tangent features and wall transitions ranked by
    evidence priority (mechanics pool ordering, generic landmarks excluded);
    tangent segments are included even with low DLS because side load matters.
    Family: one base partition plus ±1-joint legal neighbors of each boundary
    (one boundary shifted per variant). No per-well hardcoding."""
    from .r4_pools import pool_evidence, mandatory_edges_local
    mand = mandatory_edges(ctx)
    regions = [(float(rt), float(rb)) for rt, rb in ctx.required_regions]
    jl = float(payload["casing"]["joint_length"])
    bounds = []
    for e in pool_evidence(ctx, payload, max_points=14):
        md, kind = e["md"], e["kind"]
        if kind in ("joint_landmark", "equidistant"):
            continue
        for rt, rb in regions:
            if rt < md < rb and md not in mand:
                bounds.append(round(md, 6))
                break
        if len(bounds) >= max_boundaries:
            break
    bounds = sorted(set(bounds))
    if not bounds:
        return []
    fam = []

    def _legal_partition(edges):
        es = sorted(set(mand) | set(edges))
        zones = []
        for rt, rb in regions:
            zr = [(es[i], es[i + 1]) for i in range(len(es) - 1)
                  if es[i] >= rt - 1e-9 and es[i + 1] <= rb + 1e-9]
            zones.extend(zr)
        covered = sum(b - a for a, b in zones)
        total = sum(rb - rt for rt, rb in regions)
        if zones and abs(covered - total) < 1e-6:
            return tuple(zones)
        return None

    base = _legal_partition(bounds)
    if base is None:
        return []
    fam.append(("feature_base", base, ["1/4"] * len(base)))
    seen_keys = {tuple(base)}
    for x in bounds:                                   # ±1-joint neighbors
        for s in (1, -1):
            y = round(x + s * jl, 6)
            legal = any(rt < y < rb for rt, rb in regions) and y not in mand \
                and y not in bounds
            if not legal:
                continue
            alt = _legal_partition([b for b in bounds if b != x] + [y])
            if alt is not None and tuple(alt) not in seen_keys:
                seen_keys.add(tuple(alt))
                fam.append((f"feature_shift_{x:g}_{'+' if s > 0 else '-'}1j",
                            alt, ["1/4"] * len(alt)))
    return fam


def paired_feature_candidates(ctx, payload, *, max_partitions=6):
    """R5B §3 generalized compact PAIRED feature initialization (generic;
    the family SHAPE is justified by the Architect's development experiment,
    not by an assumed monotone feasibility rule; no per-well constants).
    For each build/drop segment group: pair its onset with ±1-joint offsets
    and its end with +0/+1/+2-joint offsets, clipped inside the governing
    required region; densities are coordinated multi-rung LADDER slices —
    elevated rungs (indices >= 3/2) inside the feature span, reduced rungs
    (the four rungs at/below 1/1) in the tangent/post span, base 1/4 above.
    Every candidate is strictly natively evaluated. Wells without build/drop
    groups yield an empty family (the caller falls back to single-shift
    feature seeds + fixed 2.1 density variants)."""
    from .r4_pools import survey_features
    mand = mandatory_edges(ctx)
    regions = [(float(rt), float(rb)) for rt, rb in ctx.required_regions]
    jl = float(payload["casing"]["joint_length"])
    feats = survey_features(payload)
    kinds = {k: m for m, k in feats}

    def _region_of(md):
        for rt, rb in regions:
            if rt - 1e-9 <= md <= rb + 1e-9:
                return (rt, rb)
        return None

    groups = []
    if "build_onset" in kinds and "build_end" in kinds:
        groups.append((kinds["build_onset"], kinds["build_end"], "build"))
    if "drop_onset" in kinds and "drop_end" in kinds:
        groups.append((kinds["drop_onset"], kinds["drop_end"], "drop"))
    if not groups:
        return []
    fam = []
    seen_parts = set()
    for onset, end, gname in groups[:max_partitions]:
        rt_o = _region_of(onset)
        rt_e = _region_of(end)
        if rt_o is None or rt_e is None:
            continue
        onsets = {round(onset, 6)}
        for s in (-1, 1):
            y = round(onset + s * jl, 6)
            if rt_o[0] < y < rt_o[1] and y not in mand:
                onsets.add(y)
        ends = {round(end, 6)}
        for k in (1, 2):
            y = round(end + k * jl, 6)
            if rt_e[0] < y < rt_e[1] and y not in mand:
                ends.add(y)
        for a in sorted(onsets):
            for b in sorted(ends):
                if a >= b:
                    continue
                es = sorted(set(mand) | {a, b})
                zones = []
                ok = True
                for rt, rb in regions:
                    zr = [(es[i], es[i + 1]) for i in range(len(es) - 1)
                          if es[i] >= rt - 1e-9 and es[i + 1] <= rb + 1e-9]
                    if not zr:
                        ok = False
                        break
                    zones.extend(zr)
                if not ok:
                    continue
                key = (tuple(map(tuple, zones)), a, b)
                if key in seen_parts:
                    continue
                seen_parts.add(key)
                ELEV = [d for d in LADDER if _ladder_index(d) >= _ladder_index("3/2")]
                SPARSE = [d for d in LADDER if _ladder_index(d) <= _ladder_index("1/1")]
                SPARSE = SPARSE[len(SPARSE) - 4:] if len(SPARSE) >= 4 else SPARSE
                for elev in ELEV[:3]:
                    for post in SPARSE:
                        dvec = []
                        for x, y in zones:
                            if x >= a - 1e-9 and y <= b + 1e-9:
                                dvec.append(elev)     # inside the feature span
                            elif x >= b - 1e-9:
                                dvec.append(post)     # tangent / post span
                            else:
                                dvec.append("1/4")    # above the onset
                        # R5C (a): deterministic stage ordering — the NATIVE
                        # (onset, end) pair is stage 1; +-1-joint offsets next
                        # (+end +2jl last). Ordering only; every candidate
                        # remains available under the declared policy.
                        stage = (0 if (a == round(onset, 6) and
                                       b == round(end, 6)) else
                                 1 if (abs(a - onset) <= jl + 1e-9 and
                                       abs(b - end) <= jl + 1e-9) else
                                 2 if abs(b - end) <= 2 * jl + 1e-9 else 3)
                        fam.append((stage, f"paired_{gname}_{a:g}_{b:g}_{elev}_{post}",
                                    tuple(zones), dvec))
    # dedup identical (zones, dvec) candidates across pairs; the DEFAULT
    # order is the R5B construction order (parity with R5B trajectories);
    # stage-sorted order only under the flag-gated staged variant
    seen_c = set()
    uniq = []
    for stage, name, z, d in fam:
        key = (tuple(map(tuple, z)), tuple(d))
        if key not in seen_c:
            seen_c.add(key)
            uniq.append((name, z, d))
    return uniq[:84]


def evidence_density_variants(run, payload, partitions, *, per_partition=6):
    """R5B 2.1 (fixed semantics): coordinated density variants on retained
    partitions driven by LOCAL DIAGNOSTICS — the raw native at/between sample
    union mapped to each optional interval and scored against the governing
    IMMUTABLE target; unknown where samples are missing (never PASS).
    Infeasible partitions: deficit zones take one ladder step up (coordinated
    up_all plus one-at-a-time). Feasible partitions: over-dense zones (local
    margin above threshold) take one step down from the EXPLICIT dvec of the
    candidate (never a guessed stored key). Hypothesis candidates only — every
    variant is revalidated by the strict whole-string verifier through the
    caller's run.evaluate; no monotone rule is assumed. Bounded family."""
    partitions = [(n, z, list(d)) for n, z, d in partitions]
    out = []
    for pname, zones, base_dvec in partitions:
        key = (tuple(tuple(z) for z in zones), tuple(base_dvec))
        entry = run.seen.get(key)
        if entry is None or not entry.get("_raw"):
            continue
        samples, targets = _local_zone_diagnostics(entry)
        diag = {}
        for i, z in enumerate(zones):
            diag[i] = _interval_diagnostic(samples, targets, z)
        if entry["feasible"]:
            dvec = list(base_dvec)
            made = 0
            for i, z in enumerate(zones):
                local, tgt = diag[i]
                if local is None or tgt is None:
                    continue
                if local - tgt > 0.10:
                    k = _ladder_index(dvec[i])
                    if k > 0:
                        alt = list(dvec)
                        alt[i] = LADDER[k - 1]
                        out.append((f"{pname}_coarsen_z{i}", zones, alt))
                        made += 1
                        if made >= per_partition:
                            break
        else:
            deficit_zones = [i for i in range(len(zones))
                             if diag[i][0] is not None and diag[i][1] is not None
                             and diag[i][0] < diag[i][1]]
            if not deficit_zones:
                continue
            dvec = list(base_dvec)
            up_all = list(dvec)
            for i in deficit_zones:
                k = _ladder_index(up_all[i])
                if k >= 0:
                    up_all[i] = LADDER[min(k + 1, len(LADDER) - 1)]
            out.append((f"{pname}_up_all", zones, up_all))
            made = 1
            for i in deficit_zones[1:]:
                alt = list(dvec)
                k = _ladder_index(alt[i])
                if k >= 0:
                    alt[i] = LADDER[min(k + 1, len(LADDER) - 1)]
                    out.append((f"{pname}_up_z{i}", zones, alt))
                    made += 1
                    if made >= per_partition:
                        break
    seen = set()
    uniq = []
    for name, z, d in out:
        key = (tuple(tuple(x) for x in z), tuple(d))
        if key not in seen and key not in run.seen:
            seen.add(key)
            uniq.append((name, z, d))
    return uniq[:per_partition * len(partitions)]


def strategy_a2(ctx, payload, *, optional_pool, seed_vectors=None, max_evals=400,
                label="A2:deficit-guided", feature_seeds=False,
                native_baseline=True, case_ref=None, staged_allocation=False):
    """Multi-start best-improvement with a SEPARATE exploratory score while
    infeasible: candidates are ranked by target shortfall (closeness to
    feasibility) instead of support count. Once a feasible incumbent exists,
    selection reverts to the strict lexicographic rule (feasible, supports,
    zones, deterministic tie-break). The incumbent itself is never contaminated:
    only feasible candidates can become incumbents, exactly as in strategy A."""
    # R5B §4 ONE LEDGER: external native attempts (bridge certification) and
    # the fixed-partition prepass are counted AGAINST the same ceiling — no
    # hidden prepass cost. The in-run budget is the ceiling minus those.
    ext_attempts = 0
    external = {}
    t_seed = time.perf_counter()
    native_info = None
    if native_baseline:
        from .r5b_native import native_baseline_candidate
        native_info = native_baseline_candidate(ctx, payload, case=case_ref,
                                                label=label + ":native_baseline")
        native_info["installed"] = False
        external["native_baseline"] = native_info
        if native_info["status"] == "feasible_comparator":
            ext_attempts += 1        # strict-verifier certification attempt
    pre = None
    run = SearchRun(ctx, payload, optional_pool=optional_pool, label=label,
                    max_evals=max_evals - ext_attempts)
    # R5C (a) predeclared allocation policy is FLAG-GATED
    # (staged_allocation=True): family staged (native pair first) with a seed
    # sub-budget and a conditional prepass. DEFAULT = the exact R5B seed
    # order (prepass first, full family), because the staged variant — while
    # faster on the research scenario and better on 3/5 regressed dev
    # cases — MISSED feasibility on LNR-J-15 (a previously-successful case),
    # which the contract forbids. The staged variant is disclosed in the R5C
    # report as measured-but-not-selected.
    SEED_SUBBUDGET = 96
    seed_cap = min(SEED_SUBBUDGET, run.max_evals - 8) if staged_allocation \
        else None
    mand = mandatory_edges(ctx)
    base_zones = tuple((mand[i], mand[i + 1]) for i in range(len(mand) - 1))
    ordinary = [("mandatory_seed_1_4", base_zones, tuple(["1/4"] * len(base_zones))),
                ("mandatory_seed_1_1", base_zones, tuple(["1/1"] * len(base_zones))),
                ("mandatory_seed_4_1", base_zones, tuple(["4/1"] * len(base_zones)))]
    # SEED PHASE (R5A §2.2): EVERY meaningful seed — supplied incumbents,
    # ordinary mandatory seeds, and (when feature_seeds) the generic
    # feature-local partitions with a fixed-partition pre-pass candidate — is
    # evaluated BEFORE any descent can consume the budget. Each evaluation is
    # recorded with the seed name and the exact attempt cost. The descent loop
    # then starts only from already-evaluated positions (cache hits).
    seeds_evaluated = []

    def _install(name, zones, dvec):
        before = (run.evaluated, run.rejected)
        e = run.evaluate(zones, dvec, move=f"install:{name}")
        seeds_evaluated.append({"seed": name, "evaluated": e is not None,
                                "supports": e["supports"] if e else None,
                                "feasible": bool(e and e["feasible"]),
                                "zones": [list(z) for z in zones],
                                "dvec": list(dvec),
                                "local_deficit":
                                    _seed_local_deficit(e, zones)
                                    if e is not None else None,
                                "attempts_spent": run.evaluated - before[0],
                                "rejected": run.rejected - before[1]})
        return e

    if native_info is not None and native_info["status"] == "feasible_comparator":
        # the certified native floor is installed IN-RUN as ONE candidate
        _install("native_baseline", native_info["zones"],
                 native_info["density_vector"])
        native_info["installed"] = True
    for name, vec in (seed_vectors or {}).items():
        _install(name, vec["zones"], vec["density_vector"])
    for sname, sz, sd in ordinary:
        _install(f"ordinary_{sname}", sz, list(sd))
    if feature_seeds:
        if staged_allocation:
            fam = paired_feature_candidates(ctx, payload)
            if not fam:
                fam = feature_seed_candidates(ctx, payload)
            installed_any_feasible = False
            for name, fz, fd in fam:
                if run.evaluated >= seed_cap:
                    break                  # staged cap; recorded as staged_out
                e = _install(name, fz, list(fd))
                if e is not None and e["feasible"]:
                    installed_any_feasible = True
            external["family_staged"] = {
                "family_size": len(fam),
                "installed": min(len(fam), max(0, seed_cap)),
                "staged_out": max(0, len(fam) - max(0, seed_cap)),
                "feasible_generated_seed": installed_any_feasible}
            if not installed_any_feasible and \
                    run.evaluated < run.max_evals - 8:
                pre = fixed_boundary_control(ctx, payload,
                                             max_evals=min(25, run.max_evals
                                                           - run.evaluated - 8),
                                             label=label + ":seed_prepass")
                ext_attempts += pre["run"].evaluated
                run.max_evals -= pre["run"].evaluated
                external["prepass"] = {"evaluated": pre["run"].evaluated,
                                       "incumbent_supports":
                                           (pre["run"].incumbent["supports"]
                                            if pre["run"].incumbent else None)}
                pre_inc = pre["run"].incumbent
                if pre_inc is not None:
                    _install("fixed_partition_prepass", pre_inc["zones"],
                             pre_inc["density_vector"])
        else:
            # R5B-exact seed order (selected candidate): prepass first, full
            # family in construction order, then deficit-ranked variants
            pre = fixed_boundary_control(ctx, payload,
                                         max_evals=min(25, run.max_evals),
                                         label=label + ":seed_prepass")
            ext_attempts += pre["run"].evaluated
            run.max_evals -= pre["run"].evaluated
            external["prepass"] = {"evaluated": pre["run"].evaluated,
                                   "incumbent_supports":
                                       (pre["run"].incumbent["supports"]
                                        if pre["run"].incumbent else None)}
            pre_inc = pre["run"].incumbent
            if pre_inc is not None:
                _install("fixed_partition_prepass", pre_inc["zones"],
                         pre_inc["density_vector"])
            fam = paired_feature_candidates(ctx, payload)
            if not fam:
                fam = feature_seed_candidates(ctx, payload)
            for name, fz, fd in fam:
                _install(name, fz, list(fd))
        # R5B 2.1 (fixed): deficit-ranked retained partitions (LOCAL
        # diagnostics, not region-scored rows) -> density variants
        ranked = sorted([s for s in seeds_evaluated
                         if s["seed"].startswith(("feature_", "paired_"))
                         and s["evaluated"]],
                        key=lambda s: (0 if s["feasible"] else 1,
                                       s["local_deficit"] if s["local_deficit"]
                                       is not None else 10 ** 6,
                                       s["supports"] if s["supports"]
                                       else 10 ** 6))
        parts = [(s["seed"], s["zones"], list(s["dvec"])) for s in ranked[:2]]
        for name, fz, fd in evidence_density_variants(run, payload, parts):
            _install(f"variant:{name}", fz, fd)
    history = []
    # R5B 2.2: generated seeds are GENUINE starts. Descent order: supplied
    # incumbents first (incumbent discipline), then the top generated seeds
    # (feasible first, then smallest local deficit) whose refinement is
    # explicitly exercised, then the ordinary seeds. All starts are cache
    # hits by now; every class is recorded with transparent budget accounting.
    gen = [s for s in seeds_evaluated
           if s["evaluated"] and s["seed"].startswith(
               ("feature_", "paired_", "variant:", "fixed_partition",
                "native_baseline"))]
    gen.sort(key=lambda s: (0 if s["feasible"] else 1,
                            s["local_deficit"] if s["local_deficit"] is not None
                            else 10 ** 6,
                            s["supports"] if s["supports"] else 10 ** 6))
    starts = [(name, tuple(tuple(z) for z in vec["zones"]),
               tuple(vec["density_vector"]), "supplied")
              for name, vec in (seed_vectors or {}).items()]
    starts += [(s["seed"], tuple(tuple(z) for z in s["zones"]),
                tuple(s["dvec"]), "generated") for s in gen[:3]]
    starts += [(f"ordinary_{sname}", sz, list(sd), "ordinary")
               for sname, sz, sd in ordinary]
    seed_phase_s = time.perf_counter() - t_seed
    for sname, sz, sd, sclass in starts:
        sname = f"{sclass}:{sname}"
        cur_zones, cur_dvec = list(sz), list(sd)
        cur_key = (tuple(tuple(z) for z in cur_zones), tuple(cur_dvec))
        cur_entry = run.evaluate(cur_zones, cur_dvec, move=f"start:{sname}")
        while True:
            outs = _try_all(run, cur_zones, cur_dvec, cur_key)
            if not outs:
                history.append({"start": sname, "local_optimum": True,
                                "evaluated_total": run.evaluated})
                break
            # R5A: the exploratory frontier is keyed on the WALK POSITION, not
            # on incumbent existence — the seed phase may legitimately install a
            # feasible floor (e.g. a dense ordinary seed) before the first
            # descent, and the deficit-guided exploration that reaches good
            # designs must still run from infeasible walk positions. Incumbent
            # protection is independent: evaluate() upgrades it opportunistically
            # and never downgrades.
            cur_cls_now = outcome_class(cur_entry["_raw"]) if cur_entry else 1
            if cur_cls_now != 0:
                cur_cls = cur_cls_now
                cur_score = (cur_cls,
                             _deficit(cur_entry or {}) if cur_cls == 1 else 0.0)
                better = []
                for key, e, move in outs:
                    cls = outcome_class(e["_raw"])
                    if cls == 2:
                        continue  # invalid/failed: never promising
                    score = (cls, _deficit(e) if cls == 1 else 0.0)
                    if score < cur_score:
                        better.append((score, e, move, key))
                if not better:
                    history.append({"start": sname, "local_optimum_deficit": True,
                                    "evaluated_total": run.evaluated})
                    break
                better.sort(key=lambda o: (o[0], o[3]))
                score, entry, move, key = better[0]
            else:
                # R5A §2.2 typed control: only ADMITTED-feasible candidates are
                # walk candidates on this branch; malformed/invalid/failed and
                # physically-infeasible outcomes are NEVER promising regardless
                # of their support count (the R4 code mapped every nonfeasible
                # entry to class 1 and could prefer an invalid candidate over a
                # physical verdict once the walk position was itself infeasible)
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 2
                cur_rank = (cur_cls, (cur_entry or {}).get("supports", 10 ** 6),
                            len(cur_zones), cur_key[0], cur_key[1])
                better = []
                for o in outs:
                    cls = outcome_class(o[1]["_raw"]) if o[1].get("_raw") else 2
                    if cls == 2:
                        # malformed/invalid/failed are NEVER promising; physical
                        # infeasibility (cls 1) remains a legitimate walk step
                        continue
                    rank = (cls, o[1]["supports"], o[1]["zones"], o[0][3], o[0][4])
                    if rank < cur_rank:
                        better.append(o)
                if not better:
                    history.append({"start": sname, "local_optimum_feasible": True,
                                    "evaluated_total": run.evaluated})
                    break
                better.sort(key=lambda o: o[0])
                key, entry, move = better[0][0], better[0][1], better[0][2]
            cur_zones = [tuple(z) for z in key[3]]
            cur_dvec = key[4]
            cur_key = (tuple(cur_zones), cur_dvec)
            cur_entry = entry
            history.append({"start": sname, "accepted_move": move[0],
                            "supports": entry["supports"],
                            "zones": entry["zones"],
                            "feasible": entry["feasible"],
                            "deficit": round(_deficit(entry), 6)})
            if run.termination:
                break
        if run.termination:
            break
    run.termination = run.termination or "local_optima_all_starts"
    return {"strategy": "A2_deficit_guided", "label": label, "run": run,
            "history": history, "seeds_evaluated": seeds_evaluated,
            "feature_seeds": bool(feature_seeds),
            "native_baseline": native_info,
            "external_attempts": external,
            "ledger_total": {"in_run": run.evaluated,
                             "external_attempts": ext_attempts,
                             "total": run.evaluated + ext_attempts,
                             "ceiling": max_evals},
            "phase_wall_s": {"seed_phase_s": round(seed_phase_s, 2),
                             "descent_phase_s":
                                 round(time.perf_counter() - t_seed
                                       - seed_phase_s, 2)},
            "seed_ledger": {"seed_evaluations": len(seeds_evaluated),
                            "attempts": run.evaluated,
                            "rejections": run.rejected,
                            "accepted": run.accepted,
                            "termination": run.termination}}

# ===================== R5 §2.3 staged single-search S1 =====================

def feature_partitions(ctx, payload, *, max_zones=6):
    """Generic compact seed partitions from real mechanical features (R5 §3.1):
    mandatory edges plus survey/wall feature boundaries (build onset/end, tangent
    onset, turns, max-DLS, wall transitions) clipped into the open domain, each
    within a single required region, capped for compactness. No per-well
    hardcoding; deterministic."""
    from .r4_pools import survey_features, wall_transitions, mandatory_edges_local
    mand = mandatory_edges_local(ctx)
    top, shoe = ctx.domain
    regions = [(float(rt), float(rb)) for rt, rb in ctx.required_regions]
    cand = set()
    for md, kind in (wall_transitions(payload) + survey_features(payload)):
        for rt, rb in regions:
            if rt < md < rb and md not in mand:
                cand.add(round(md, 6))
    bounds = sorted(cand)[:max_zones - 1]
    zones = []
    edges = sorted(set(mand) | set(bounds))
    for i in range(len(edges) - 1):
        zones.append((edges[i], edges[i + 1]))
    return [tuple(zones)] if zones else []


def _lb_worse_than_incumbent(run, count, nz, key):
    """Safe lower-bound test (R5 §2.3): with a feasible incumbent and the exact
    lexicographic policy (feasible, supports, zones, boundaries, dvector), a
    candidate whose canonical generator count already equals or exceeds the
    incumbent's supports cannot beat it under any later evaluation outcome
    (feasible-with-more-supports is worse; infeasible is worse). Connectivity is
    preserved: the incumbent and its neighborhood remain reachable and skipped
    candidates are recorded, not silently dropped from the search space."""
    inc = run.incumbent
    if inc is None:
        return False
    inc_rank = (inc["supports"], inc.get("zones_count", len(inc["zones"])),
                tuple(tuple(z) for z in inc["zones"]), tuple(inc["density_vector"]))
    cand_rank = (count, len(nz), key[0], key[1])
    return cand_rank >= inc_rank


def _try_all_pruned(run, zones, dvec, parent_key, *, skipped_counter,
                    apply_lb=True, cur_rank=None):
    """Neighbor evaluation with the safe generator-count lower bound (R5 §2.3).

    A candidate whose canonical generator count already equals or exceeds the
    feasible incumbent's supports cannot beat it under the exact lexicographic
    policy, so no NATIVE profile evaluation is spent on it — but the candidate
    is returned as a STRUCTURE candidate (count from the certified generator,
    no evaluator verdict): single-move pruning must not disconnect multi-move
    paths toward better designs (R5: do not prune exploration that could lead
    to better future designs solely because the current count is larger).
    Returns (evaluated_outs, structure_candidates)."""
    outs = []
    structures = []
    for move in run.moves(zones, dvec):
        nz, nd = run.apply(zones, dvec, move)
        if nz is None:
            continue
        key = (tuple(tuple(z) for z in nz), tuple(nd))
        if key == parent_key:
            continue
        if key in run.seen:
            e = run.seen[key]
            if e is not None:
                cls = outcome_class(e["_raw"]) if e.get("_raw") else 2
                outs.append(((cls, e["supports"], e["zones"], key[0], key[1]),
                             e, move))
            continue
        try:
            sup, _recs = place_zones(run.payload, [tuple(z) for z in nz],
                                     density=list(nd))
        except ContractError:
            skipped_counter["generator_illegal"] += 1
            continue
        count = len(sup)
        # LB skip only when the candidate is worse than BOTH the incumbent and
        # the current walk position: candidates between the two are needed for
        # descent connectivity (the walk may cross them to reach improvements)
        if apply_lb and run.incumbent is not None and cur_rank is not None:
            # LB only with a live incumbent: the deficit frontier (no incumbent
            # yet) must evaluate every neighbor — deficit-improving moves are
            # often count-worse and a count-first floor would blind the walk
            cand_rank = (count, len(nz), key[0], key[1])
            inc = run.incumbent
            inc_rank = (inc["supports"], inc.get("zones_count", len(inc["zones"])),
                        tuple(tuple(z) for z in inc["zones"]),
                        tuple(inc["density_vector"]))
            if cand_rank >= inc_rank and cand_rank >= tuple(cur_rank):
                skipped_counter["lower_bound_skipped"] += 1
                structures.append((count, len(nz), key[0], key[1]))
                continue
        e = run.evaluate(nz, nd, parent=parent_key, move=move[0])
        if e is None:
            continue
        cls = outcome_class(e["_raw"]) if e.get("_raw") else (2 if not e["feasible"] else 0)
        outs.append(((cls, e["supports"], e["zones"], key[0], key[1]), e, move))
    return outs, structures


def _deficit_of(entry):
    """Exploratory deficit: total shortfall of sampled points below target
    (0.0 when feasible); invalid/failed entries are excluded by the caller."""
    if entry is None:
        return 0.0
    raw = entry.get("_raw") or {}
    common = raw.get("common") if isinstance(raw, dict) else None
    if isinstance(common, dict) and common.get("feasible") is True:
        return 0.0
    total = 0.0
    for row in (common or {}).get("rows", []):
        total += max(0.0, row["target"] - row["min"])
    return total


def strategy_s1(ctx, payload, *, optional_pool, seed_vectors=None, max_evals=400,
                prepass_evals=60, label="S1:staged"):
    """R5 recommended staged single-search architecture (deterministic).

    Phase 0 INSTALL: every supplied incumbent candidate is evaluated first and
    recorded in seeds_evaluated (supplied witnesses and native baselines enter
    ONLY through this explicit seeded interface — never automatically).
    Phase 1 SEEDS: mandatory fixed-partition seeds (1/4, 1/1, 4/1) plus generic
    compact feature partitions.
    Phase 2 PRE-PASS: fair fixed-boundary density-only descent on the fixed
    mandatory partition — a candidate generator of this SAME single search (no
    fallback engine); a feasible pre-pass design is installed as an incumbent
    candidate.
    Phase 3 ADAPTIVE: deficit-frontier descent while no incumbent exists (typed
    ranks: invalid/failed are never promising); once an incumbent exists, strict
    lexicographic count descent with the safe generator-count lower bound.
    Phase 4 REFINE: the same descent restricted to a refinement pool built
    around the survivor boundaries actually selected by phases 1-3."""
    run = SearchRun(ctx, payload, optional_pool=optional_pool, label=label,
                    max_evals=max_evals)
    skipped = {"lower_bound_skipped": 0, "generator_illegal": 0}
    mand = mandatory_edges(ctx)
    fixed_zones = tuple((mand[i], mand[i + 1]) for i in range(len(mand) - 1))
    seeds_evaluated = []

    # phase 0 — supplied incumbents, installed FIRST
    for name, vec in (seed_vectors or {}).items():
        e = run.evaluate(vec["zones"], vec["density_vector"],
                         move=f"install:{name}")
        seeds_evaluated.append({"seed": name, "evaluated": e is not None,
                                "supports": e["supports"] if e else None})
    # phase 1 — ordinary seeds + generic feature partitions
    starts = [("fixed_1_4", fixed_zones, tuple(["1/4"] * len(fixed_zones))),
              ("fixed_1_1", fixed_zones, tuple(["1/1"] * len(fixed_zones))),
              ("fixed_4_1", fixed_zones, tuple(["4/1"] * len(fixed_zones)))]
    for fz in feature_partitions(ctx, payload):
        starts.append(("feature_partition", fz, tuple(["1/4"] * len(fz))))
        starts.append(("feature_partition", fz, tuple(["1/1"] * len(fz))))
    # compact-partition diversification: evenly-indexed subsets of the
    # predeclared pool as 2..5-zone partitions (generic; the generator's
    # boundary anchoring makes per-zone counts non-monotone in the partition)
    pts = sorted(optional_pool)
    if len(pts) >= 2:
        for m in range(2, 6):
            idxs = sorted({round(i * (len(pts) - 1) / (m - 1))
                           for i in range(1, m)})
            bounds = sorted({pts[i] for i in idxs})
            edges = sorted(set(mand) | set(bounds))
            if len(edges) - 1 != m:
                continue
            pz = tuple((edges[i], edges[i + 1]) for i in range(len(edges) - 1))
            starts.append((f"partition_{m}z_eq", pz, tuple(["1/4"] * m)))
    history = []
    for name, vec in (seed_vectors or {}).items():
        starts.insert(0, (name, tuple(tuple(z) for z in vec["zones"]),
                         tuple(vec["density_vector"])))

    def descend(zones0, dvec0, phase, force_deficit=False):
        cur_zones, cur_dvec = list(zones0), list(dvec0)
        cur_key = (tuple(tuple(z) for z in cur_zones), tuple(cur_dvec))
        cur_entry = run.seen.get(cur_key) or run.evaluate(cur_zones, cur_dvec,
                                                          move=f"start:{phase}")
        try:
            cur_count = len(place_zones(payload, cur_zones, density=cur_dvec)[0])
        except ContractError:
            cur_count = None
        steps = 0
        while True:
            if run.termination:
                return cur_zones, cur_dvec, cur_key, cur_entry
            # deficit-frontier exploration needs evaluator verdicts for ALL
            # neighbors — the count lower bound would blind it (it skips
            # candidates whose verdict is exactly what exploration consumes)
            cur_rank_for_lb = None
            if cur_entry is not None:
                # supports-first floor comparable with cand_rank
                # (count, zones, boundaries, dvector); the outcome class is NOT
                # part of this comparison — mixing class-first with count-first
                # tuples made every candidate look "worse than cur"
                cur_rank_for_lb = ((cur_entry or {}).get("supports", 10 ** 6),
                                   (cur_entry or {}).get("zones", 10 ** 6),
                                   cur_key[0], cur_key[1])
            # MEASURED FINDING (R5 §2.3): the safe count lower bound — even
            # correctly implemented against both floors — removed A2's
            # opportunistic incumbent upgrades (neighbors worse than the walk
            # position but better than the incumbent) and cost more quality on
            # hard wells than it saved in evaluations. Disabled by default;
            # the code path remains for the recorded experiment.
            outs, structures = _try_all_pruned(run, cur_zones, cur_dvec, cur_key,
                                               skipped_counter=skipped,
                                               apply_lb=False,
                                               cur_rank=cur_rank_for_lb)
            # outs entries: (composite (cls, supports, zones, zones_key, dvec),
            # entry, move); the candidate identity is (zones_key, dvec)
            if run.incumbent is None or force_deficit:
                # deficit frontier: typed exploration ranks, invalid excluded
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 1
                cur_score = (cur_cls, _deficit_of(cur_entry) if cur_cls == 1 else 0.0)
                better = []
                for comp, e, move in outs:
                    cls = comp[0]
                    if cls == 2:
                        continue
                    score = (cls, _deficit_of(e) if cls == 1 else 0.0)
                    if score < cur_score:
                        better.append((score, e, (comp[3], comp[4]), comp))
                if not better:
                    history.append({"phase": phase, "note": "local_optimum_deficit",
                                    "steps": steps})
                    return cur_zones, cur_dvec, cur_key, cur_entry
                # A2-parity tie-break: equal (class, deficit) scores resolve by
                # the full candidate key (cls, supports, zones, boundaries, dvec)
                better.sort(key=lambda o: (o[0], o[3]))
                _s, entry, ident, _comp = better[0]
                cur_zones = [tuple(z) for z in ident[0]]
                cur_dvec = list(ident[1]); cur_key = ident; cur_entry = entry
            else:
                # lexicographic count descent: accept candidates better than the
                # CURRENT walk position (R4-A2 walk semantics); the incumbent is
                # protected independently by run.evaluate and can only improve
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 1
                cur_rank = (cur_cls,
                            (cur_entry or {}).get("supports", 10 ** 6),
                            (cur_entry or {}).get("zones", 10 ** 6),
                            cur_key[0], cur_key[1])
                better = []
                for comp, e, move in outs:
                    if comp[0] != 0:
                        continue
                    rank = (comp[0], e["supports"], e["zones"], comp[3], comp[4])
                    if rank < cur_rank:
                        better.append((rank, e, (comp[3], comp[4])))
                if not better and structures:
                    # connectivity lookahead (R5 §2.3): LB-skipped single moves
                    # cannot beat the incumbent THEMSELVES, but their follow-up
                    # moves may reach designs that do. Expand each skipped
                    # structure one extra move (generator placements only —
                    # cheap, no native evaluation) and natively evaluate any
                    # expansion whose generator count beats the incumbent.
                    # Deterministic; expansion budget bounded per pass.
                    expansions = 0
                    improved = None
                    structures.sort()
                    for count, nz_c, k0, k1 in structures:
                        if expansions >= 120 or run.termination:
                            break
                        nz1 = [tuple(z) for z in k0]
                        nd1 = list(k1)
                        for move2 in run.moves(nz1, nd1):
                            if expansions >= 120 or run.termination:
                                break
                            nz2, nd2 = run.apply(nz1, nd1, move2)
                            if nz2 is None:
                                continue
                            key2 = (tuple(tuple(z) for z in nz2), tuple(nd2))
                            if key2 in run.seen:
                                continue
                            try:
                                sup2, _r2 = place_zones(payload, [tuple(z) for z in nz2],
                                                        density=list(nd2))
                            except ContractError:
                                continue
                            expansions += 1
                            if _lb_worse_than_incumbent(run, len(sup2), nz2, key2):
                                continue
                            e2 = run.evaluate(nz2, nd2, parent=(k0, k1),
                                              move="lookahead2")
                            if e2 is None:
                                continue
                            if outcome_class(e2["_raw"]) == 0:
                                inc = run.incumbent
                                if (e2["supports"], e2["zones"], key2[0], key2[1]) < \
                                        (inc["supports"],
                                         inc.get("zones_count", len(inc["zones"])),
                                         tuple(tuple(z) for z in inc["zones"]),
                                         tuple(inc["density_vector"])):
                                    improved = (e2, key2)
                                    break
                        if improved is not None:
                            break
                    history.append({"phase": phase, "note": "lookahead2",
                                    "expansions": expansions})
                    if improved is not None:
                        entry, ident = improved
                        cur_entry = entry
                        cur_key = ident
                        cur_dvec = list(ident[1])
                        cur_zones = [tuple(z) for z in ident[0]]
                        try:
                            cur_count = len(place_zones(payload, cur_key[0],
                                                        density=list(cur_key[1]))[0])
                        except ContractError:
                            cur_count = None
                        steps += 1
                        continue
                if not better:
                    history.append({"phase": phase, "note": "no_count_improvement",
                                    "steps": steps})
                    return cur_zones, cur_dvec, cur_key, cur_entry
                better.sort(key=lambda o: o[0])
                _rank, entry, ident = better[0]
                cur_zones = [tuple(z) for z in ident[0]]
                cur_dvec = list(ident[1]); cur_key = ident; cur_entry = entry
                try:
                    cur_count = len(place_zones(payload, cur_key[0],
                                                density=list(cur_key[1]))[0])
                except ContractError:
                    cur_count = None
            steps += 1

    # phase 2 — deficit-frontier frontier FIRST (deterministic, half budget):
    # on hard wells the fixed 1/4 seed is infeasible and the deficit frontier
    # needs a large contiguous exploration budget (measured A2 evidence); on
    # easy wells it stalls immediately (the seed is feasible) and costs almost
    # nothing. The incumbent can only improve, never downgrade.
    reserve = max(60, max_evals // 2)
    start_evals = run.evaluated
    # the frontier is the PRIMARY infeasible seed only — feature partitions
    # are descended in the later adaptive phase, never at the cost of the
    # measured A2 trajectory
    infeasible_starts = [("fixed_1_4", fixed_zones, ["1/4"] * len(fixed_zones))]
    for rname, sz, sd in infeasible_starts:
        if run.termination or run.evaluated - start_evals >= reserve:
            break
        # normal descend: deficit frontier while no incumbent exists, then the
        # strict count descent takes over the moment feasibility is reached —
        # the measured A2 per-start semantics
        descend(sz, list(sd), f"deficit_frontier:{rname}")
    # the three FIXED starts with A2-exact semantics get the bulk of the budget:
    # 1/4 (deficit frontier), then 1/1 and 4/1 (feasible count walks) — this is
    # the measured A2 trajectory, subsumed as the first stage of S1
    for rname, sz, sd in (("fixed_1_1", fixed_zones, ["1/1"] * len(fixed_zones)),
                          ("fixed_4_1", fixed_zones, ["4/1"] * len(fixed_zones))):
        if run.termination or run.evaluated >= max_evals * 0.7:
            break
        descend(sz, list(sd), f"frontier_fixed:{rname}")
    history.append({"phase": "deficit_frontier", "evals_spent":
                    run.evaluated - start_evals, "reserve": reserve})
    # phase 4 — fair fixed-boundary pre-pass (same search, candidate generator)
    prepass = fixed_boundary_control(ctx, payload, max_evals=min(prepass_evals,
                                     max(10, max_evals - run.evaluated)),
                                     label=label + ":prepass")
    pre_inc = prepass["run"].incumbent
    history.append({"phase": "prepass", "feasible": bool(pre_inc),
                    "supports": pre_inc["supports"] if pre_inc else None})
    if pre_inc is not None:
        e = run.evaluate(pre_inc["zones"], pre_inc["density_vector"],
                         move="install:prepass_incumbent")
        if e is not None:
            seeds_evaluated.append({"seed": "prepass_incumbent", "evaluated": True,
                                    "supports": e["supports"]})

    def descend(zones0, dvec0, phase, force_deficit=False):
        cur_zones, cur_dvec = list(zones0), list(dvec0)
        cur_key = (tuple(tuple(z) for z in cur_zones), tuple(cur_dvec))
        cur_entry = run.seen.get(cur_key) or run.evaluate(cur_zones, cur_dvec,
                                                          move=f"start:{phase}")
        try:
            cur_count = len(place_zones(payload, cur_zones, density=cur_dvec)[0])
        except ContractError:
            cur_count = None
        steps = 0
        while True:
            if run.termination:
                return cur_zones, cur_dvec, cur_key, cur_entry
            # deficit-frontier exploration needs evaluator verdicts for ALL
            # neighbors — the count lower bound would blind it (it skips
            # candidates whose verdict is exactly what exploration consumes)
            cur_rank_for_lb = None
            if cur_entry is not None:
                # supports-first floor comparable with cand_rank
                # (count, zones, boundaries, dvector); the outcome class is NOT
                # part of this comparison — mixing class-first with count-first
                # tuples made every candidate look "worse than cur"
                cur_rank_for_lb = ((cur_entry or {}).get("supports", 10 ** 6),
                                   (cur_entry or {}).get("zones", 10 ** 6),
                                   cur_key[0], cur_key[1])
            # MEASURED FINDING (R5 §2.3): the safe count lower bound — even
            # correctly implemented against both floors — removed A2's
            # opportunistic incumbent upgrades (neighbors worse than the walk
            # position but better than the incumbent) and cost more quality on
            # hard wells than it saved in evaluations. Disabled by default;
            # the code path remains for the recorded experiment.
            outs, structures = _try_all_pruned(run, cur_zones, cur_dvec, cur_key,
                                               skipped_counter=skipped,
                                               apply_lb=False,
                                               cur_rank=cur_rank_for_lb)
            # outs entries: (composite (cls, supports, zones, zones_key, dvec),
            # entry, move); the candidate identity is (zones_key, dvec)
            if run.incumbent is None or force_deficit:
                # deficit frontier: typed exploration ranks, invalid excluded
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 1
                cur_score = (cur_cls, _deficit_of(cur_entry) if cur_cls == 1 else 0.0)
                better = []
                for comp, e, move in outs:
                    cls = comp[0]
                    if cls == 2:
                        continue
                    score = (cls, _deficit_of(e) if cls == 1 else 0.0)
                    if score < cur_score:
                        better.append((score, e, (comp[3], comp[4]), comp))
                if not better:
                    history.append({"phase": phase, "note": "local_optimum_deficit",
                                    "steps": steps})
                    return cur_zones, cur_dvec, cur_key, cur_entry
                # A2-parity tie-break: equal (class, deficit) scores resolve by
                # the full candidate key (cls, supports, zones, boundaries, dvec)
                better.sort(key=lambda o: (o[0], o[3]))
                _s, entry, ident, _comp = better[0]
                cur_zones = [tuple(z) for z in ident[0]]
                cur_dvec = list(ident[1]); cur_key = ident; cur_entry = entry
            else:
                # lexicographic count descent: accept candidates better than the
                # CURRENT walk position (R4-A2 walk semantics); the incumbent is
                # protected independently by run.evaluate and can only improve
                cur_cls = outcome_class(cur_entry["_raw"]) if cur_entry else 1
                cur_rank = (cur_cls,
                            (cur_entry or {}).get("supports", 10 ** 6),
                            (cur_entry or {}).get("zones", 10 ** 6),
                            cur_key[0], cur_key[1])
                better = []
                for comp, e, move in outs:
                    if comp[0] != 0:
                        continue
                    rank = (comp[0], e["supports"], e["zones"], comp[3], comp[4])
                    if rank < cur_rank:
                        better.append((rank, e, (comp[3], comp[4])))
                if not better and structures:
                    # connectivity lookahead (R5 §2.3): LB-skipped single moves
                    # cannot beat the incumbent THEMSELVES, but their follow-up
                    # moves may reach designs that do. Expand each skipped
                    # structure one extra move (generator placements only —
                    # cheap, no native evaluation) and natively evaluate any
                    # expansion whose generator count beats the incumbent.
                    # Deterministic; expansion budget bounded per pass.
                    expansions = 0
                    improved = None
                    structures.sort()
                    for count, nz_c, k0, k1 in structures:
                        if expansions >= 120 or run.termination:
                            break
                        nz1 = [tuple(z) for z in k0]
                        nd1 = list(k1)
                        for move2 in run.moves(nz1, nd1):
                            if expansions >= 120 or run.termination:
                                break
                            nz2, nd2 = run.apply(nz1, nd1, move2)
                            if nz2 is None:
                                continue
                            key2 = (tuple(tuple(z) for z in nz2), tuple(nd2))
                            if key2 in run.seen:
                                continue
                            try:
                                sup2, _r2 = place_zones(payload, [tuple(z) for z in nz2],
                                                        density=list(nd2))
                            except ContractError:
                                continue
                            expansions += 1
                            if _lb_worse_than_incumbent(run, len(sup2), nz2, key2):
                                continue
                            e2 = run.evaluate(nz2, nd2, parent=(k0, k1),
                                              move="lookahead2")
                            if e2 is None:
                                continue
                            if outcome_class(e2["_raw"]) == 0:
                                inc = run.incumbent
                                if (e2["supports"], e2["zones"], key2[0], key2[1]) < \
                                        (inc["supports"],
                                         inc.get("zones_count", len(inc["zones"])),
                                         tuple(tuple(z) for z in inc["zones"]),
                                         tuple(inc["density_vector"])):
                                    improved = (e2, key2)
                                    break
                        if improved is not None:
                            break
                    history.append({"phase": phase, "note": "lookahead2",
                                    "expansions": expansions})
                    if improved is not None:
                        entry, ident = improved
                        cur_entry = entry
                        cur_key = ident
                        cur_dvec = list(ident[1])
                        cur_zones = [tuple(z) for z in ident[0]]
                        try:
                            cur_count = len(place_zones(payload, cur_key[0],
                                                        density=list(cur_key[1]))[0])
                        except ContractError:
                            cur_count = None
                        steps += 1
                        continue
                if not better:
                    history.append({"phase": phase, "note": "no_count_improvement",
                                    "steps": steps})
                    return cur_zones, cur_dvec, cur_key, cur_entry
                better.sort(key=lambda o: o[0])
                _rank, entry, ident = better[0]
                cur_zones = [tuple(z) for z in ident[0]]
                cur_dvec = list(ident[1]); cur_key = ident; cur_entry = entry
                try:
                    cur_count = len(place_zones(payload, cur_key[0],
                                                density=list(cur_key[1]))[0])
                except ContractError:
                    cur_count = None
            steps += 1

    # phase 5 — adaptive descent over the DIVERSIFIED starts (feature partitions
    # and partition variants; the fixed starts were already descended above)
    for sname, sz, sd in starts:
        if run.termination:
            break
        if sname.startswith("fixed_") or sname in (seed_vectors or {}):
            continue
        descend(sz, list(sd), f"adaptive:{sname}")
    # phase 4 — refinement around survivor boundaries actually selected
    survivors = sorted({z[1] for st in starts for z in st[1]
                        if z[1] not in mand}
                       | {e for inc in [run.incumbent] if inc
                          for z in inc["zones"] for e in (z[0], z[1])
                          if e not in mand})
    if survivors and not run.termination:
        from .r4_pools import refine_around_survivors
        ref_pool = refine_around_survivors(ctx, payload, survivors, span_points=2)
        run.pool = sorted(set(run.pool) | set(ref_pool))
        inc = run.incumbent
        if inc is not None:
            # descend from the incumbent itself across the refined neighborhood
            descend([tuple(z) for z in inc["zones"]], list(inc["density_vector"]),
                    "refine_from_incumbent")
        for x in survivors[:4]:
            if run.termination:
                break
            zones_r = _partition_with(ctx, x)
            if zones_r is None:
                continue
            descend(zones_r, ["1/4"] * len(zones_r), "refine")
    # phase 5 — diverse dense restarts from the predeclared partitions
    # (generic plateau escape: different basins, incumbent retained, budget-
    # guarded; the deficit frontier alone cannot cross a feasible plateau)
    dense = ("1/1", "4/1", "2/1")
    restarts = []
    for name, sz, _sd in starts:
        if "partition" in name or "feature" in name:
            restarts.append((name, sz))
    for rname, pz in restarts:
        for dseed in dense:
            if run.termination:
                break
            descend(pz, [dseed] * len(pz), f"restart:{rname}:{dseed}")
    run.termination = run.termination or "local_optima_all_phases"
    return {"strategy": "S1_staged", "label": label, "run": run, "history": history,
            "seeds_evaluated": seeds_evaluated, "skipped": skipped,
            "survivors": survivors}


def _partition_with(ctx, x):
    """Zones for a single optional boundary at x (within one required region),
    or None when x is not a legal optional boundary."""
    mand = mandatory_edges(ctx)
    for rt, rb in ctx.required_regions:
        if rt < x < rb:
            edges = sorted(set(mand) | {x})
            return tuple((edges[i], edges[i + 1]) for i in range(len(edges) - 1))
    return None
