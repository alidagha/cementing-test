#!/usr/bin/env python3
"""AGCO-R2A independent research verifier — fail-closed, case-contract-bound.

Closures:
  A1 admission binds the immutable case contract (domain, required regions, target
     field, locked boundaries, product identity, density ladder, generator chain);
     validates region coverage/order/intervals, target length/range/finiteness,
     partition exact coverage + mandatory EXACT edges, generator identity with
     per-zone count reconciliation, full canonical product map by region and catalog.
     Structural exclusion (no supports) is distinguished from sampled miss and from
     evaluator error. No `all([])`, no zip truncation, no bool-as-number.
  A2 result validation is fail-closed and runs BEFORE any hashing: complete native
     contract (keys, shapes, numeric types, finiteness, physical bounds, ordering,
     identity, raw midpoints, native endpoints, tension/normal/displacement/clearance,
     zones_min audited per payload zone against independent recomputation in native
     scan order). Any defect -> typed non-success outcome; hashes cover only validated
     canonical data; failure receipts are typed and retain raw evidence. Receipts bind
     contract digest, effective payload digest, generator placement, catalog digest,
     regions/targets, result digest and evaluator identity. Certification payloads
     carry the actual candidate zones/products/densities.
Lanes: `certification` (full binding) and `diagnostic:<name>` (e.g. same-placement
repartition: generator identity deliberately not re-derived under the alternate
partition; recorded, never a design certification).
"""
import copy
import json
import math

from .r2a_common import (WINDOW, eng, adapter, LEDGER, CATALOG, top_end_bw,
                        catalog_lookup, catalog_product_obj, sha_obj, place_zones)
from .r2a_contract import (ContractError, LADDER, CertContext, canonical_bytes,
                          finalized_identities, is_num, num, parse_density,
                          target_for_zone, validate_density_vector,
                          validate_partition, validate_support_inputs,
                          _spec_from_bytes)

from . import r2a_contract as _rc
_rc.CATALOG_ROW_RESOLVER = catalog_lookup
_rc.PRODUCT_ENGINE_CONVERTER = adapter.to_engine_product

RESULT_KEYS = ("centralizer_md", "stdf_at", "between_md", "between_stdf",
               "tension_force", "normal_force", "disp_at", "clearance_at",
               "table_min_stdf", "table_min_depth", "zones_min", "tension_bottom",
               "warnings")


def _native_zone_minima(zones, typed):
    out = []
    for z in zones:
        zt, zb = float(z["top_md"]), float(z["bottom_md"])
        best_s, best_d = 2.0, zb
        for _typ, md, s in typed:
            if zt - WINDOW <= md <= zb + WINDOW and s is not None and s < best_s:
                best_s, best_d = s, md
        out.append((min(best_s, 1.0 if best_s < 2 else best_s), best_d))
    return out


def _generator_identity(payload, contract, zones, mds, density):
    """Re-derive the placement through the legal generator chain and require exact
    identity with the supplied supports (canonical set equality) + per-zone counts."""
    derived, records = place_zones(payload, zones, density=density)
    supplied = sorted({round(float(m), 6) for m in mds}, reverse=True)
    ident = derived == supplied
    per_zone_counts = [r["count"] for r in records]
    per_zone_ok = all(
        all(r["zone"][0] - WINDOW <= m <= r["zone"][1] + WINDOW for m in r["mds"])
        for r in records)
    total_consistent = len(derived) == sum(per_zone_counts) or \
        len(supplied) == len(set(m for r in records for m in r["mds"]))
    anchors = [r["anchor"] for r in records]
    return {"identity": ident, "records": records, "anchors": anchors,
            "per_zone_counts": per_zone_counts, "zones_membership_ok": per_zone_ok,
            "count_reconciliation": total_consistent,
            "density": density, "density_in_ladder": density in LADDER}


def bind_and_verify(context, payload, partition_zones, mds, product_raw_pairs, *,
                    density="1/4", label="", lane="certification"):
    """Certification entry (R2B): validates trusted context identity, current
    physical payload equality (canonical bytes) and full structural contract
    invariants BEFORE calling the solver. Typed rejections carry zero evaluator
    attempts. Diagnostic lanes are never certifiable."""
    outcome = {"lane": lane, "label": label, "status": None, "classes": [],
               "receipt": None, "raw": None}
    try:
        # ---- entry 0: lane validation ----
        if not (lane == "certification" or lane.startswith("diagnostic:")):
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["lane_invalid"]
            return outcome
        outcome["certifiable"] = lane == "certification"
        diag = lane.startswith("diagnostic")

        # ---- entry 1: trusted context identity (frozen typed object) ----
        if not isinstance(context, CertContext):
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["context_invalid"]
            outcome["detail"] = ("certification requires a finalized CertContext; "
                                 "caller-mutable contract dictionaries are not accepted")
            return outcome
        import hashlib as _h
        if _h.sha256(context.case_bytes).hexdigest() != context.case_sha256 or \
                _h.sha256(context.payload_bytes).hexdigest() != context.payload_sha256:
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["context_identity_stale"]
            return outcome
        if context.identity not in finalized_identities():
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["context_not_finalized"]
            outcome["detail"] = ("context identity is not in the finalization registry: "
                                 "a recomputed caller-owned digest is not authentication")
            return outcome
        rederived = _spec_from_bytes(context.case_bytes)
        checks = (
            ("case_id", context.case_id, rederived["case_id"]),
            ("domain", context.domain,
             (rederived["domain"]["string_top"], rederived["domain"]["string_shoe"])),
            ("required_regions", [list(r) for r in context.required_regions],
             [list(r) for r in rederived["required_regions"]]),
            ("targets", list(context.targets), list(rederived["targets"])),
            ("locked_boundaries", list(context.locked_boundaries),
             list(rederived["locked_boundaries"])),
            ("product_nr", context.product_nr, rederived["product_nr"]),
            ("mud_density", context.mud_density, rederived["mud_density"]),
            ("job_type", context.job_type, rederived["job_type"]),
            ("target_mode", context.target_mode, rederived["target_mode"]))
        for name, got, want in checks:
            if got != want:
                outcome["status"] = "INVALID_INPUT"
                outcome["classes"] = ["context_spec_mismatch"]
                outcome["detail"] = f"context field {name} does not match retained case bytes"
                return outcome

        base_chk = json.loads(context.physical_base_bytes.decode("utf-8"))
        st_chk = base_chk.get("settings") or {}
        if st_chk.get("calculation_mode") != "static" \
                or st_chk.get("include_hydrostatic") is not True:
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["context_settings_nonstatic"]
            outcome["detail"] = ("Static-only admission: frozen physical base settings "
                                 f"are {st_chk!r}")
            return outcome

        # ---- entry 2: current physical payload equality (canonical bytes) ----
        if canonical_bytes(payload) != context.payload_bytes:
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["payload_mismatch"]
            outcome["detail"] = ("current payload differs from the finalized canonical "
                                 "physical input (geometry/survey/casing/fluids/settings "
                                 "are immutable at the certification boundary)")
            return outcome

        # ---- entry 3: full structural invariants from the frozen context ----
        if not context.required_regions:
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["contract_regions_empty"]
            return outcome
        if len(context.targets) != len(context.required_regions):
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["contract_targets_count"]
            return outcome
        if any(not (0.0 < t <= 1.0) for t in context.targets):
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ["contract_target_range"]
            return outcome

        # ---- stage 0: structural exclusion FIRST (before any input rejection) ----
        if len(mds) == 0:
            outcome["status"] = "STRUCTURAL_EXCLUDED"
            outcome["note"] = "no supports: not evaluable under the frozen API (FC 2.2.5)"
            return outcome

        # ---- stage 1: partition + input validation (A1) ----
        spec = {"domain": {"string_top": context.domain[0],
                           "string_shoe": context.domain[1]},
                "locked_boundaries": list(context.locked_boundaries)}
        try:
            zones = validate_partition(partition_zones, spec)
        except ContractError as ce:
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ce.classes
            outcome["detail"] = ce.detail
            return outcome
        try:
            canon = validate_support_inputs(
                mds, product_raw_pairs,
                {"product_nr": context.product_nr,
                 "domain": {"string_top": context.domain[0],
                            "string_shoe": context.domain[1]}}, catalog_lookup)
        except ContractError as ce:
            if ce.classes == ["structural_no_supports"]:
                outcome["status"] = "STRUCTURAL_EXCLUDED"
                return outcome
            outcome["status"] = "INVALID_INPUT"
            outcome["classes"] = ce.classes
            outcome["detail"] = ce.detail
            return outcome
        products = {k: catalog_product_obj(context.product_nr) for k in canon}

        # ---- stage 2: density vector (R3) + generator identity ----
        dvec = validate_density_vector(density, len(zones))
        gen = None
        if not diag:
            gen = _generator_identity(payload, context, zones, mds, dvec)
            if not gen["identity"]:
                outcome["status"] = "INVALID_INPUT"
                outcome["classes"] = ["generator_identity"]
                outcome["detail"] = ("supplied supports are not the canonical generator "
                                     "output for the declared partition/density")
                outcome["generator_receipt"] = {k: gen[k] for k in
                                                ("per_zone_counts", "anchors", "density")}
                return outcome
            if not gen["count_reconciliation"] or not gen["zones_membership_ok"]:
                outcome["status"] = "INVALID_INPUT"
                outcome["classes"] = ["zone_count_reconciliation"]
                return outcome

        # ---- stage 3: effective candidate payload RECONSTRUCTED from the frozen
        #      physical base + declared legal candidate (never caller materialization);
        #      target bound by CONTAINING required region ----
        eff = context.reconstruct_effective(zones, dvec)
        name = eff["products"][0]["name"]
        zone_binding = all(z["product_name"] == name for z in eff["zones"])

        # ---- stage 4: solver call (attempt recorded incl. exceptions) ----
        attempt0 = len(LEDGER.calls)
        try:
            res = LEDGER.profile(eff, sorted({round(float(m), 6) for m in mds}, reverse=True),
                                 products)
            attempt_id = LEDGER.calls[-1]["attempt"] if LEDGER.calls else None
        except Exception as exc:                              # noqa: BLE001 — typed failure
            outcome["status"] = "EVALUATOR_FAILURE"
            outcome["classes"] = ["evaluator_exception"]
            outcome["receipt"] = {"failure": True, "exception": repr(exc),
                                  "lane": lane, "label": label,
                                  "attempts": [c["attempt"] for c in LEDGER.calls[attempt0:]]}
            return outcome
        attempts = [c["attempt"] for c in LEDGER.calls[attempt0:]]

        # ---- stage 5: fail-closed result validation (BEFORE any hashing) ----
        classes, evidence = _validate_result(res, eff, mds, context)
        if classes:
            outcome["status"] = "EVALUATOR_RESULT_INVALID"
            outcome["classes"] = classes
            outcome["receipt"] = {"failure": True, "lane": lane, "label": label,
                                  "attempts": attempts, "evidence": evidence,
                                  "note": "raw result retained locally; not hashed"}
            outcome["raw"] = res
            return outcome

        # ---- stage 6: strict common feasibility on the CONTEXT regions ----
        typed = ([("at", float(m), float(s)) for m, s in zip(res["centralizer_md"], res["stdf_at"])]
                 + [("between", float(m), float(s)) for m, s in zip(res["between_md"], res["between_stdf"])])
        rows = _score_regions(typed, [list(r) for r in context.required_regions],
                              list(context.targets))
        if not rows:
            outcome["status"] = "EVALUATOR_RESULT_INVALID"
            outcome["classes"] = ["score_regions_empty"]
            outcome["detail"] = "no scored regions: feasible is never vacuously True"
            outcome["raw"] = res
            return outcome
        feasible = all(r["verdict"] == "PASS" for r in rows)
        dup = {}
        for typ, md, s in typed:
            dup.setdefault(md, []).append((typ, s))

        # ---- stage 7: receipt over VALIDATED canonical data only ----
        candidate = {"zones": [[t, b] for (t, b) in zones], "density": list(dvec)}
        receipt = {
            "failure": False,
            "lane": lane, "certifiable": lane == "certification", "label": label,
            "case_id": context.case_id,
            "contract_digest": context.contract_digest,
            "case_sha256": context.case_sha256,
            "payload_sha256": context.payload_sha256,
            "physical_base_sha256": context.physical_base_sha256,
            "identity": context.identity,
            "derivation": context.derivation,
            "effective_payload_digest": sha_obj(eff),
            "candidate_digest": sha_obj(candidate),
            "placement_sha256": sha_obj(sorted({round(float(m), 6) for m in mds}, reverse=True)),
            "product_map_digest": sha_obj({f"{float(m):.6f}": name for m in mds}),
            "generator": gen if gen else {"skipped": True, "reason": "diagnostic lane"},
            "density_vector": list(dvec),
            "catalog_row_digest": sha_obj({k: v for k, v in catalog_lookup(context.product_nr).items()}),
            "catalog_sha256": context.catalog_sha256,
            "product_binding_by_region_ok": zone_binding,
            "regions": [list(r) for r in context.required_regions],
            "targets": list(context.targets),
            "result_digest": sha_obj({k: res[k] for k in RESULT_KEYS}),
            "evaluator": {"function": "compute_standoff_profile", "commit": context.pinned_commit,
                          "engine_sha256": context.engine_sha256},
            "attempt_id": attempt_id,
            "ledger_attempts": attempts,
            "fresh": True,
        }
        outcome["status"] = "ADMITTED"
        outcome["classes"] = []
        outcome["receipt"] = receipt
        outcome["raw"] = res
        outcome["common"] = {"rows": rows, "feasible": feasible,
                             "note": "strict >= on context regions; zero-sample region "
                                     "cannot PASS; ADMITTED never implies FEASIBLE"}
        outcome["native"] = {
            "rows_recomputed": _native_zone_minima(eff["zones"], typed),
            "zones_returned": len(res["zones_min"]),
            "zone_status_recomputed_strict": [
                {"zone": [float(z["top_md"]), float(z["bottom_md"])],
                 "min_stdf": rr[0], "min_depth": rr[1],
                 "recomputed_strict_pass": (rr[0] != 2.0 and rr[0] >= float(z["target_standoff"]) - 1e-9)}
                for rr, z in zip(_native_zone_minima(eff["zones"], typed), eff["zones"])],
            "label": "recomputed from native arrays under the strict common rule; "
                     "NOT a native Direct Check verdict",
        }
        outcome["duplicates"] = {str(k): v for k, v in dup.items() if len(v) > 1}
        return outcome
    except ContractError as ce:
        outcome["status"] = "INVALID_INPUT"
        outcome["classes"] = ce.classes
        outcome["detail"] = ce.detail
        return outcome
    except Exception as exc:                                  # noqa: BLE001 — typed
        import traceback
        outcome["status"] = "VERIFIER_INTERNAL_ERROR"
        outcome["classes"] = ["verifier_internal"]
        outcome["detail"] = repr(exc)
        outcome["traceback"] = traceback.format_exc()
        return outcome


def _validate_result(res, eff, mds, contract):
    """Complete native result contract. Returns (classes, evidence)."""
    classes, ev = [], {}
    for k in RESULT_KEYS:
        if k not in res:
            classes.append(f"missing_key:{k}")
    if classes:
        return classes, ev
    c_md, s_at = res["centralizer_md"], res["stdf_at"]
    b_md, b_s = res["between_md"], res["between_stdf"]
    n = len(c_md)
    if not isinstance(n, int) or isinstance(n, bool):
        return ["shape_support_count"], ev
    shape_specs = [("stdf_at", s_at, n), ("tension_force", res["tension_force"], n),
                   ("normal_force", res["normal_force"], n), ("disp_at", res["disp_at"], n),
                   ("clearance_at", res["clearance_at"], n),
                   ("between_md", b_md, n + 1), ("between_stdf", b_s, n + 1)]
    for name, arr, want in shape_specs:
        if not isinstance(arr, list) or len(arr) != want:
            classes.append(f"shape:{name}")
    if classes:
        return classes, ev
    if len(res["zones_min"]) != len(eff["zones"]):
        classes.append("shape:zones_min")

    def nums(arr):
        out = []
        for v in arr:
            if not is_num(v):
                out.append(None)
            else:
                out.append(float(v))
        return out

    cf, sf = nums(c_md), nums(s_at)
    bf, bs = nums(b_md), nums(b_s)
    ts, nf = nums(res["tension_force"]), nums(res["normal_force"])
    ds, cl = nums(res["disp_at"]), nums(res["clearance_at"])
    if any(v is None for v in cf + sf + bf + bs + ts + nf + ds + cl):
        classes.append("non_finite")
        bad = [x for x in (c_md + s_at + b_md + b_s) if not is_num(x)]
        ev["nonfinite_examples"] = [repr(x) for x in bad[:5]]
        return classes, ev
    zrows_ok = all(isinstance(row, dict) and is_num(row.get("min_stdf"))
                   and is_num(row.get("min_depth")) for row in res["zones_min"])
    if not zrows_ok:
        classes.append("zones_min_malformed")
        return classes, ev

    # physical bounds
    if any(not (0.0 <= v <= 1.0) for v in sf + bs):
        classes.append("range_stdf")
    # tension may be NEGATIVE in compression near the string top (frozen model);
    # normal force, displacement and clearance are magnitudes and stay >= 0
    if any(v < 0 for v in nf + ds + cl):
        classes.append("range_force_or_geometry")
    zrows = [(float(row["min_stdf"]), float(row["min_depth"])) for row in res["zones_min"]]
    if any(not (0.0 <= v <= 1.0 or v == 2.0) for v, _d in zrows):
        classes.append("range_zones_min")

    # ordering / identity / construction / native endpoints
    if any(cf[i] <= cf[i + 1] for i in range(n - 1)):
        classes.append("order_supports")
    for i in range(len(bf) - 1):
        if bf[i] < bf[i + 1]:
            classes.append("order_between")
    supplied = sorted({round(float(m), 6) for m in mds}, reverse=True)
    if [round(v, 6) for v in cf] != supplied:
        classes.append("identity_supports")
    expect_mids = [0.5 * (cf[i] + cf[i + 1]) for i in range(n - 1)]
    if bf[1:-1] != expect_mids:
        classes.append("construction_midpoint")
        ev["midpoint_first_mismatch"] = {
            "emitted": bf[1] if n else None,
            "expected": expect_mids[0] if expect_mids else None}
    shoe = float(eff["wellbore"]["string_shoe"])
    teb = top_end_bw(eff)
    if bf[0] != shoe or bf[-1] != teb:
        classes.append("end_identity")
        ev["ends"] = {"between0": bf[0], "shoe": shoe, "betweenN": bf[-1], "top_end_bw": teb}

    # zones_min audit in native scan order against independent recomputation
    typed = [("at", m, s) for m, s in zip(cf, sf)] + [("between", m, s) for m, s in zip(bf, bs)]
    recomp = _native_zone_minima(eff["zones"], typed)
    if len(zrows) == len(recomp):
        for i, ((got, gd), (want, wd)) in enumerate(zip(zrows, recomp)):
            if abs(got - want) > 1e-12 or abs(gd - wd) > 1e-12:
                classes.append("zones_min_unreconciled")
                ev.setdefault("zones_min_mismatch", []).append(
                    {"zone_index": i, "zone": [eff["zones"][i]["top_md"], eff["zones"][i]["bottom_md"]],
                     "returned": [got, gd], "recomputed": [want, wd]})
    elif "shape:zones_min" not in classes:
        classes.append("zones_min_unreconciled")
    return classes, ev


def _score_regions(typed, regions, targets):
    if len(regions) != len(targets):
        return [{"region": None, "verdict": "CANNOT_SCORE",
                 "reason": "region/target length mismatch (no zip truncation)"}]
    out = []
    for (rt, rb), t in zip(regions, targets):
        rt, rb, t = float(rt), float(rb), float(t)
        members = [(typ, md, s) for (typ, md, s) in typed
                   if s is not None and rt - WINDOW <= md <= rb + WINDOW]
        if not members:
            out.append({"region": [rt, rb], "target": t, "samples": 0, "min": None,
                        "critical_md": None, "critical_type": None, "verdict": "CANNOT_PASS"})
            continue
        mn = min(members, key=lambda r: (r[2], -r[1], 0 if r[0] == "at" else 1))
        out.append({"region": [rt, rb], "target": t, "samples": len(members),
                    "min": mn[2], "critical_md": mn[1], "critical_type": mn[0],
                    "verdict": "PASS" if mn[2] >= t else "FAIL"})
    return out


def verify_receipt(receipt, context, *, payload=None, result=None, zones=None,
                   density=None, mds=None):
    """Receipt verification with EXPLICIT scope and complete field checking.

    Claim scope: digest equality is INTEGRITY OF SUPPLIED DATA — not
    authentication and not proof that a solver executed. The `label` field is
    free-form and never used in verification decisions; authority fields
    (case_id, contract/case/payload/base digests, identity, engine/catalog
    identity, evaluator.function, commit, lane, certifiable) are checked against
    exact known values. Freshness requires an authoritative actual attempt
    receipt (the ledger attempt record for this very evaluation: fn
    compute_standoff_profile, outcome ok) or the freshness claim is labelled
    unproven. Where partition/density evidence is supplied the actual legal
    placement is re-derived from the candidate through the certified generator
    chain and compared to the supplied placement. The FINAL authority remains a
    fresh uncached native solver replay; no self-reported digest or metadata-only
    receipt certifies feasibility."""
    AUTHORITY_FUNCTION = "compute_standoff_profile"
    report = {"problems": [], "missing_evidence": [], "checked": [],
              "metadata_only": True, "full_result_verified": False}
    problems, missing, checked = report["problems"], report["missing_evidence"], report["checked"]
    if not isinstance(receipt, dict) or receipt.get("failure") is True or not receipt:
        report["problems"] = ["receipt_missing_or_failure_receipt"]
        return report
    if not isinstance(context, CertContext):
        report["problems"] = ["context_invalid"]
        return report
    need = lambda ev, name: (missing.append(name) if ev is None else None)

    # --- always-checkable identity/consistency fields ---
    if receipt.get("contract_digest") != context.contract_digest:
        problems.append("contract_digest_stale")
    checked.append("contract_digest")
    if receipt.get("case_sha256") != context.case_sha256:
        problems.append("case_digest_stale")
    checked.append("case_sha256")
    if receipt.get("payload_sha256") != context.payload_sha256:
        problems.append("payload_digest_stale")
    checked.append("payload_sha256")
    if receipt.get("physical_base_sha256") != context.physical_base_sha256:
        problems.append("physical_base_digest_stale")
    checked.append("physical_base_sha256")
    if receipt.get("identity") != context.identity:
        problems.append("context_identity_stale")
    checked.append("identity")
    ev = receipt.get("evaluator") or {}
    if receipt.get("case_id") != context.case_id:
        problems.append("case_id_stale")
    checked.append("case_id")
    if ev.get("function") != AUTHORITY_FUNCTION:
        problems.append("evaluator_function_stale")
    checked.append("evaluator_function")
    if receipt.get("catalog_sha256") != context.catalog_sha256:
        problems.append("catalog_digest_stale")
    checked.append("catalog_sha256")
    ev = receipt.get("evaluator") or {}
    if ev.get("engine_sha256") != context.engine_sha256:
        problems.append("evaluator_identity_stale")
    if ev.get("commit") != context.pinned_commit:
        problems.append("evaluator_commit_stale")
    checked.append("evaluator_identity")
    row = catalog_lookup(context.product_nr)
    if receipt.get("catalog_row_digest") != sha_obj({k: v for k, v in row.items()}):
        problems.append("catalog_row_tampered")
    checked.append("catalog_row_digest")
    lane = receipt.get("lane")
    if receipt.get("certifiable") is not (lane == "certification"):
        problems.append("lane_certifiable_inconsistent")
    checked.append("lane_consistency")
    if receipt.get("fresh") is not True:
        problems.append("freshness_stale")
    else:
        aid = receipt.get("attempt_id")
        ledger_calls = LEDGER.calls
        att = (ledger_calls[aid - 1] if isinstance(aid, int)
               and 1 <= aid <= len(ledger_calls) else None)
        if not att or att.get("fn") != AUTHORITY_FUNCTION or att.get("outcome") != "ok":
            problems.append("freshness_unproven")
    checked.append("freshness")
    if not receipt.get("ledger_attempts"):
        problems.append("attempts_unrecorded")
    checked.append("ledger_attempts")
    if receipt.get("regions") != [list(r) for r in context.required_regions]:
        problems.append("regions_stale")
    if receipt.get("targets") != list(context.targets):
        problems.append("targets_stale")
    checked.append("regions_targets")
    if receipt.get("product_binding_by_region_ok") is not True:
        problems.append("product_binding_unverified")
    checked.append("product_binding")
    if lane is not None and lane.startswith("diagnostic") and receipt.get("certifiable"):
        problems.append("diagnostic_certified")
    if receipt.get("derivation") != context.derivation:
        problems.append("derivation_stale")
    checked.append("derivation")

    # --- evidence-dependent fields ---
    need(payload, "payload")
    if payload is not None:
        if canonical_bytes(payload) != context.payload_bytes:
            problems.append("payload_mismatch")
        checked.append("payload_equality")
    need(result, "result")
    if result is not None:
        want = sha_obj({k: result[k] for k in RESULT_KEYS if k in result})
        if receipt.get("result_digest") != want:
            problems.append("result_digest_tampered")
        checked.append("result_digest")
    need(zones, "partition")
    need(density, "density_vector")
    if zones is not None and density is not None:
        try:
            dvec = validate_density_vector(density, len(zones))
        except ContractError as ce:
            problems.append("density_vector_invalid")
            dvec = None
        if dvec is not None:
            if receipt.get("density_vector") != list(dvec):
                problems.append("density_vector_stale")
            candidate = {"zones": [[t, b] for (t, b) in zones], "density": list(dvec)}
            if receipt.get("candidate_digest") != sha_obj(candidate):
                problems.append("candidate_digest_tampered")
            eff = context.reconstruct_effective(zones, dvec)
            if receipt.get("effective_payload_digest") != sha_obj(eff):
                problems.append("effective_payload_digest_tampered")
            checked.extend(["candidate_digest", "effective_payload_digest",
                            "density_vector"])
        need(mds, "canonical_placement")
        if mds is not None and dvec is not None:
            from .r2a_common import place_zones as _pz
            try:
                derived, _recs = _pz(payload, list(zones), density=list(dvec))
                if sorted(derived, reverse=True) != sorted(
                        {round(float(m), 6) for m in mds}, reverse=True):
                    problems.append("placement_rederivation_mismatch")
                checked.append("placement_rederivation")
            except ContractError:
                problems.append("placement_rederivation_mismatch")
            if receipt.get("placement_sha256") != sha_obj(
                    sorted({round(float(m), 6) for m in mds}, reverse=True)):
                problems.append("placement_digest_tampered")
            name = eff["products"][0]["name"]
            if receipt.get("product_map_digest") != sha_obj(
                    {f"{float(m):.6f}": name for m in mds}):
                problems.append("product_map_digest_tampered")
            checked.extend(["placement_digest", "product_map_digest"])
    if "payload" in missing or "result" in missing or "partition" in missing \
            or "density_vector" in missing or "canonical_placement" in missing:
        report["metadata_only"] = True
        report["full_result_verified"] = False
    else:
        report["metadata_only"] = False
        report["full_result_verified"] = not problems
    report["problems"] = problems
    report["missing_evidence"] = missing
    report["checked"] = checked
    return report


def eff_product_name(product_nr):
    row = catalog_lookup(product_nr)
    return adapter.to_engine_product(row)["name"]


def engine_product_dict(product_nr):
    return adapter.to_engine_product(catalog_lookup(product_nr))


def sampling_diagnostics(sample_mds, bounds):
    mds = sorted(sample_mds)
    gaps = [{"from": a, "to": b, "span": round(b - a, 6)} for a, b in zip(mds, mds[1:])]
    worst = max(gaps, key=lambda g: g["span"]) if gaps else None
    nearest = []
    for bnd in sorted(set(float(x) for x in bounds)):
        if mds:
            near = min(mds, key=lambda m: abs(m - bnd))
            nearest.append({"boundary": bnd, "nearest_sample": near,
                            "distance_m": round(abs(near - bnd), 6)})
        else:
            nearest.append({"boundary": bnd, "nearest_sample": None, "distance_m": None})
    return {"gap_max": worst, "gaps": gaps, "nearest_per_boundary": nearest}
