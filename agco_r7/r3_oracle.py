#!/usr/bin/env python3
"""AGCO-R3 Section 3 — exact small finite-domain oracle.

Independent exhaustive enumeration of ALL legal subsets of a predeclared small
optional boundary pool crossed with ALL per-zone density assignments. The
implementation deliberately shares NOTHING with the search prototypes (no
proposal, pruning or neighborhood logic): it constructs partitions directly from
mandatory edges + chosen optional edges, performs its own independent structural
validation, and reuses only the trusted certification entry for evaluation.

Raw assignment count for m mandatory base zones and k distinct optional interior
boundaries over the full certified ladder (11 entries):
    sum_{j=0..k} C(k,j) * 11^(m+j) = 11^m * 12^k
A reduced density set must be labelled and yields len(densities)^m * (len+1)^k.
The domain is explicitly finite; nothing is inferred about continuous boundaries.
"""
import itertools
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))

from .r2a_contract import LADDER, ContractError
from .r2a_verifier import bind_and_verify


def mandatory_edges(ctx):
    """Domain ends + required-region/target boundaries + declared locks."""
    top, shoe = ctx.domain
    edges = {float(top), float(shoe)}
    for rt, rb in ctx.required_regions:
        edges.add(float(rt)); edges.add(float(rb))
    for lb in ctx.locked_boundaries:
        edges.add(float(lb))
    return sorted(edges)


def oracle_structural_ok(zones, ctx):
    """Independent structural validation (oracle-local, no shared logic):
    ordered exact coverage of the domain, no gap/overlap, every mandatory edge
    present exactly, zones inside the domain."""
    top, shoe = ctx.domain
    if not zones:
        return False, "empty partition"
    if zones[0][0] != top or zones[-1][1] != shoe:
        return False, "domain ends not exact"
    prev = top
    mandatory = set(mandatory_edges(ctx))
    covered_edges = {zones[0][0], zones[-1][1]}
    for t, b in zones:
        if not (top <= t < b <= shoe):
            return False, f"zone [{t},{b}] outside domain or inverted"
        if t != prev:
            return False, f"gap/overlap at {t} (previous {prev})"
        covered_edges.add(t); covered_edges.add(b)
        prev = b
    missing = mandatory - covered_edges
    if missing:
        return False, f"mandatory edges missing: {sorted(missing)}"
    return True, ""


def oracle_raw_count(m, k, n_densities):
    return sum(len(list(itertools.combinations(range(k), j))) * (n_densities ** (m + j))
               for j in range(k + 1))


def oracle_enum(ctx, payload, *, optional_pool, densities=None, max_evals=None,
                eval_fn=None, label="oracle", trace_path=None):
    """Exhaustive enumeration. eval_fn overrides the evaluation callable ONLY for
    deliberate failure/interruption controls (same signature as bind_and_verify
    call made here); default is the standard certification entry."""
    t0 = time.time()
    dens = list(densities) if densities is not None else list(LADDER)
    mand = mandatory_edges(ctx)
    top, shoe = ctx.domain
    pool = sorted(set(float(x) for x in optional_pool) - set(mand))
    pool = [x for x in pool if top < x < shoe]
    m = len(mand) - 1
    k = len(pool)
    raw = oracle_raw_count(m, k, len(dens))
    acc = {"label": label, "case_id": ctx.case_id,
           "mandatory_edges": mand, "optional_pool": pool,
           "m_mandatory_zones": m, "k_optional": k,
           "density_set": dens, "density_set_labelled_reduced":
               densities is not None,
           "raw_assignments_formula": f"{len(dens)}^{m} * {len(dens) + 1}^{k}",
           "raw_assignments": raw,
           "enumerated": 0, "structural_excluded": 0, "evaluated": 0,
           "feasible": 0, "physical_infeasible": 0, "unexplained_terminal": 0,
           "evaluator_failures": 0,
           "duplicates_seen": 0, "generator_illegal": 0,
           "exclusion_reasons": {}, "unexplained_details": [],
           "max_evals": max_evals}
    best_key, best = None, None          # best FEASIBLE candidate only
    best_any_key, best_any = None, None  # diagnostic: best candidate of any kind
    seen = set()
    fh = open(trace_path, "w") if trace_path else None
    interrupted = False
    unexplained_failure = False
    try:
        for j in range(k, -1, -1):                       # deterministic order
            for combo in itertools.combinations(pool, j):
                edges = sorted(set(mand) | set(combo))
                zones = tuple((edges[i], edges[i + 1]) for i in range(len(edges) - 1))
                ok, why = oracle_structural_ok(zones, ctx)
                if not ok:
                    acc["structural_excluded"] += 1
                    acc["exclusion_reasons"][why.split(":")[0]] = \
                        acc["exclusion_reasons"].get(why.split(":")[0], 0) + 1
                    continue
                for dvec in itertools.product(dens, repeat=len(zones)):
                    acc["enumerated"] += 1
                    key = (zones, dvec)
                    if key in seen:
                        acc["duplicates_seen"] += 1
                        continue
                    seen.add(key)
                    if max_evals is not None and acc["evaluated"] >= max_evals:
                        interrupted = True
                        break
                    # --- stage 1: placement generation (generator authority) ---
                    try:
                        from .r2a_common import place_zones
                        sup, _recs = place_zones(payload, list(zones),
                                                 density=list(dvec))
                    except ContractError as ce:
                        # ONLY a ContractError raised by the certified placement
                        # generator is a justified generator exclusion
                        acc["generator_illegal"] += 1
                        acc["exclusion_reasons"]["generator:" + ce.classes[0]] = \
                            acc["exclusion_reasons"].get("generator:" + ce.classes[0], 0) + 1
                        if fh:
                            fh.write(json.dumps({"key": [list(zones), list(dvec)],
                                                 "outcome": "generator_illegal",
                                                 "classes": ce.classes}) + "\n")
                        continue
                    pairs = [[x, ctx.product_nr] for x in sup]
                    # --- stage 2: evaluator invocation (attempt recorded) ---
                    acc["evaluated"] += 1   # solver invoked (incl. exceptions)
                    try:
                        ev = eval_fn if eval_fn is not None else bind_and_verify
                        v = ev(ctx, payload, list(zones), sup, pairs,
                               density=list(dvec), label=label,
                               lane="certification")
                    except ContractError as ce:
                        # a ContractError raised BY the evaluator is an evaluator
                        # exception (unexplained terminal) — NEVER a generator
                        # exclusion; accounting reconciles because evaluated was
                        # already incremented
                        acc["unexplained_terminal"] += 1
                        unexplained_failure = True
                        if fh:
                            fh.write(json.dumps({"key": [list(zones), list(dvec)],
                                                 "outcome": "unexplained",
                                                 "detail": "evaluator_contract_error:"
                                                           + repr(ce)}) + "\n")
                        continue
                    except Exception as exc:              # noqa: BLE001
                        # fail-closed: an exception is an unexplained terminal
                        acc["unexplained_terminal"] += 1
                        unexplained_failure = True
                        if fh:
                            fh.write(json.dumps({"key": [list(zones), list(dvec)],
                                                 "outcome": "unexplained",
                                                 "detail": repr(exc)}) + "\n")
                        continue
                    cls, why = classify_verdict(v)
                    sup_n = len(sup)
                    feas = cls == "feasible"
                    if cls == "feasible":
                        acc["feasible"] += 1
                        outcome, rank = "feasible", (0, sup_n, len(zones),
                                                     tuple(sorted(combo)), dvec)
                    elif cls == "physical_infeasible":
                        # a valid ADMITTED evaluator verdict on a legal candidate:
                        # the ONLY status that can establish physical infeasibility
                        acc["physical_infeasible"] += 1
                        outcome, rank = "physical_infeasible", (1, sup_n, len(zones),
                                                                tuple(sorted(combo)), dvec)
                    elif cls == "evaluator_failure":
                        acc["evaluator_failures"] += 1
                        unexplained_failure = True
                        outcome, rank = "evaluator_failure", None
                    else:
                        # fail-closed: INVALID_INPUT (any class), unknown status,
                        # missing/malformed common verdict or exception CANNOT
                        # establish physical infeasibility or an exact optimum
                        acc["unexplained_terminal"] += 1
                        unexplained_failure = True
                        acc["unexplained_details"].append(
                            {"key": [list(zones), list(dvec)], "status": v.get("status"),
                             "classes": v.get("classes", []), "why": why})
                        outcome, rank = "unexplained", None
                    if fh:
                        fh.write(json.dumps({
                            "key": [list(zones), list(dvec)],
                            "outcome": outcome, "supports": sup_n,
                            "zones": len(zones),
                            "status": v.get("status"),
                            "classes": v.get("classes", []),
                            "feasible": feas,
                            "critical": [(r["region"], r.get("critical_md"),
                                          r.get("critical_type"))
                                         for r in (v.get("common") or {}).get("rows", [])]},
                            default=str) + "\n")
                    diag = {"zones": [list(z) for z in zones],
                            "density_vector": list(dvec),
                            "supports": sup_n, "zones_count": len(zones),
                            "status": v.get("status"),
                            "common_rows": (v.get("common") or {}).get("rows"),
                            "critical_md": [(r.get("critical_md"), r.get("critical_type"))
                                            for r in (v.get("common") or {}).get("rows", [])]}
                    if rank is not None:
                        if feas and (best_key is None or rank < best_key):
                            best_key, best = rank, diag
                        if best_any_key is None or rank < best_any_key:
                            best_any_key, best_any = rank, diag
                if interrupted:
                    break
            if interrupted:
                break
    finally:
        if fh:
            fh.close()
    # full accounting assertion: declared raw universe, justified exclusions and
    # complete terminal result coverage (only when not interrupted)
    if not interrupted:
        assert acc["structural_excluded"] + acc["enumerated"] + \
            acc["duplicates_seen"] >= acc["raw_assignments"] - 0, \
            "accounting does not cover the declared raw universe"
        assert acc["evaluated"] == acc["feasible"] + acc["physical_infeasible"] + \
            acc["unexplained_terminal"] + acc["evaluator_failures"], \
            "terminal results do not reconcile"
        assert acc["enumerated"] == acc["evaluated"] + acc["generator_illegal"], \
            "enumerated candidates do not reconcile"
    acc["elapsed_s"] = round(time.time() - t0, 3)
    if interrupted:
        acc["termination"] = "interrupted_max_evals"
        status = "INTERRUPTED (partial enumeration; incumbent retained, no optimality claim)"
    elif unexplained_failure:
        acc["termination"] = "completed_with_unexplained"
        status = ("OPTIMUM UNCERTAIN: unexplained terminal results remain "
                  "(invalid/unknown verdicts, missing verdicts or exceptions) — "
                  "no infeasibility proof and no optimum claim")
    elif best is None:
        acc["termination"] = "completed_exhaustive"
        status = ("PROVEN_INFEASIBLE_WITHIN_DOMAIN: exhaustive enumeration of the "
                  "predeclared finite domain found no feasible assignment; every "
                  "candidate has a complete terminal result or a justified "
                  "structural/generator exclusion")
    else:
        acc["termination"] = "completed_exhaustive"
        status = "EXACT OPTIMUM within the enumerated finite domain"
    result = {"accounting": acc, "optimum_status": status,
              "best_feasible": best, "best_rank": list(best_key) if best_key else None,
              "best_any": best_any,
              "best_any_rank": list(best_any_key) if best_any_key else None,
              "no_feasible_found": best is None and not interrupted
              and acc["evaluator_failures"] == 0
              and acc["unexplained_terminal"] == 0}
    return result


if __name__ == "__main__":
    from .r2a_common import load_case, build_payload, place_zones
    from .r2a_contract import contract_spec, finalize_contract
    case = load_case("CSG-V-01")
    spec = contract_spec(case)
    payload = build_payload(case, spec)
    ctx = finalize_contract(case, payload, spec)
    res = oracle_enum(ctx, payload, optional_pool=[500.0, 1000.0],
                      trace_path=os.path.join(os.path.dirname(HERE), "results",
                                              "r3_oracle_trace_V01.jsonl"))
    print(json.dumps(res["accounting"], indent=1, sort_keys=True, default=str))
    print(json.dumps({"optimum": res["best_feasible"], "status": res["optimum_status"]},
                     indent=1, sort_keys=True, default=str))

def classify_verdict(v):
    """Fail-closed verdict classification (R4 1.1).

    feasible: ADMITTED with a well-formed common.feasible=True.
    physical_infeasible: ADMITTED with common.feasible=False — the ONLY terminal
    that can establish physical infeasibility (valid solver verdict on a legal
    candidate). evaluator_failure: EVALUATOR_FAILURE. Everything else —
    INVALID_INPUT of any class, unknown status, missing/malformed common verdict,
    missing feasible key — is 'unexplained' and blocks optimality/infeasibility
    certificates. A genuinely illegal assignment is excluded only by an
    independently justified structural or generator rule (oracle structural check
    or typed generator exception), never by an arbitrary status."""
    if not isinstance(v, dict):
        return "unexplained", "non_dict_verdict"          # None, list, anything
    st = v.get("status")
    if st == "ADMITTED":
        common = v.get("common")
        if not isinstance(common, dict) or "feasible" not in common:
            return "unexplained", "missing_or_malformed_common_verdict"
        f = common.get("feasible")
        if f is True:
            return "feasible", ""
        if f is False:
            return "physical_infeasible", ""
        return "unexplained", "malformed_feasible_verdict"  # e.g. 'false' string
    if st == "EVALUATOR_FAILURE":
        return "evaluator_failure", ""
    return "unexplained", f"invalid_or_unknown_status:{st!r}"


def validate_trace(accounting, trace_path):
    """Independent recomputation from the raw JSONL trace (R5 §2.2).

    For every row the declared outcome is recomputed from the row's own recorded
    status and typed verdict — a declared label that disagrees with the recorded
    evidence is a defect (a forged 'feasible' row carrying status INVALID_INPUT
    can no longer pass). Required fields (key, status, outcome) are enforced,
    duplicate keys detected, and counts reconciled against the recorded
    accounting, including generator exclusions and evaluated totals. Digest
    equality is NOT treated as proof of solver execution."""
    counts = {"feasible": 0, "physical_infeasible": 0, "unexplained": 0,
              "evaluator_failure": 0, "generator_illegal": 0, "rows": 0}
    problems = []
    keys_seen = set()
    if not trace_path or not os.path.isfile(trace_path):
        return {"ok": False, "problems": ["trace_missing"], "counts": counts}
    for line in open(trace_path):
        counts["rows"] += 1
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"unparseable row: {exc}")
            continue
        if not isinstance(row, dict):
            problems.append("non-dict trace row")
            continue
        key = json.dumps(row.get("key"), sort_keys=True)
        if key in keys_seen:
            problems.append(f"duplicate trace key: {key[:60]}")
        keys_seen.add(key)
        for field in ("key", "status", "outcome"):
            if field not in row:
                problems.append(f"row missing required field {field!r}")
        declared = row.get("outcome")
        # recompute the outcome from the row's own recorded typed verdict
        # (status + typed feasible field), written by the oracle for every
        # evaluated row
        if declared == "generator_illegal":
            counts["generator_illegal"] += 1
            continue
        if "status" not in row:
            if declared in ("feasible", "physical_infeasible"):
                problems.append(f"{declared} row missing typed verdict fields")
            counts[declared] = counts.get(declared, 0) + 1
            continue
        pseudo = {"status": row.get("status"),
                  "common": {"feasible": row.get("feasible")}}
        recomputed, _why = classify_verdict(pseudo)
        if recomputed == "feasible":
            recomputed_outcome = "feasible"
        elif recomputed == "physical_infeasible":
            recomputed_outcome = "physical_infeasible"
        elif recomputed == "evaluator_failure":
            recomputed_outcome = "evaluator_failure"
        else:
            recomputed_outcome = "unexplained"
        if declared == "exception" or declared == "unexplained":
            if row.get("status") not in (None, "INVALID_INPUT", "EVALUATOR_FAILURE") \
                    and recomputed_outcome in ("feasible", "physical_infeasible"):
                problems.append(f"declared {declared} but recorded verdict is "
                                f"{recomputed_outcome} (status={row.get('status')!r})")
            counts["unexplained"] += 1
            continue
        if declared != recomputed_outcome:
            problems.append(f"declared outcome {declared!r} != recomputed "
                            f"{recomputed_outcome!r} from row evidence "
                            f"(status={row.get('status')!r})")
        if declared in counts:
            counts[declared] += 1
        else:
            problems.append(f"unknown outcome {declared!r}")
        # a feasible row must carry a positive supports count in its key context
        if declared == "feasible" and row.get("supports") is not None \
                and not isinstance(row.get("supports"), int):
            problems.append("feasible row carries non-integer supports")
    expect = {"feasible": accounting.get("feasible"),
              "physical_infeasible": accounting.get("physical_infeasible"),
              "unexplained": accounting.get("unexplained_terminal"),
              "evaluator_failure": accounting.get("evaluator_failures"),
              "generator_illegal": accounting.get("generator_illegal")}
    for k, want in expect.items():
        if want is not None and counts[k] != want:
            problems.append(f"trace {k}={counts[k]} != accounting {want}")
    if accounting.get("evaluated") is not None and \
            counts["rows"] != accounting["evaluated"] + counts["generator_illegal"]:
        problems.append(f"trace rows {counts['rows']} != evaluated+generator_illegal")
    return {"ok": not problems, "problems": problems, "counts": counts}


def recompute_certificate(accounting, trace_path):
    """Recompute whether the recorded certificate is justified from the trace:
    zero unexplained terminals and zero evaluator failures are required for both
    EXACT OPTIMUM and PROVEN_INFEASIBLE; digest equality is never proof."""
    val = validate_trace(accounting, trace_path)
    clean = (not val["problems"] and val["counts"]["unexplained"] == 0
             and val["counts"]["evaluator_failure"] == 0)
    return {"trace_ok": not val["problems"], "certificate_justified": clean,
            "problems": val["problems"], "counts": val["counts"]}
