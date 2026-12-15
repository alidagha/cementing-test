#!/usr/bin/env python3
"""AGCO-R3 baseline bridge (Section 1.3 repair).

The R2B controls runner materialized zones/products into the payload and
submitted it on a diagnostic lane with a scalar density; the frozen-context
byte check correctly rejected it, so the recorded V-01/J-02 numbers were native
counts ONLY. This bridge: (1) reads the native-returned per-zone density vector
from the optimizer result, (2) reconstructs the canonical candidate placement
through the legal generator chain with that exact vector, (3) checks
representability against the native-emitted MD set, (4) submits the
reconstructed candidate through the standard certification entry with the same
physical context for an independent strict common feasibility verdict, and (5)
preserves the native status separately. Native emitted candidates that are not
generator-representable are retained as comparators only — no unearned savings.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

from .r2a_common import LEDGER, place_zones, catalog_product_obj
from .r2a_contract import validate_density_vector, ContractError
from .r2a_verifier import bind_and_verify


def baseline_bridge(ctx, payload, native_res, *, label, product_nr=None):
    """Bridge a native optimizer result to the trusted certification entry."""
    product_nr = product_nr if product_nr is not None else ctx.product_nr
    zrows = native_res.get("zones", [])
    zones = [tuple(r) for r in ctx.required_regions]
    raw_vec = [z.get("density_computed") for z in zrows]
    native_md = sorted({round(float(m), 6) for z in zrows
                        for m in z.get("centralizer_md", [])}, reverse=True)
    rec = {"label": label, "case_id": ctx.case_id,
           "native_density_vector_raw": raw_vec,
           "native_emitted_supports": len(native_md),
           "native_zone_verdicts": [z.get("meets_target") for z in zrows]}
    try:
        dvec = validate_density_vector(raw_vec, len(zones))
    except ContractError as ce:
        rec.update({"representable": False,
                    "why": f"native density vector not representable: {ce.classes}",
                    "native_status_only": True,
                    "note": "retained as comparator only; no unearned savings"})
        return rec
    rec["density_vector"] = list(dvec)
    try:
        placed, gen_records = place_zones(payload, zones, density=list(dvec))
    except ContractError as ce:
        rec.update({"representable": False, "why": f"generator rejected vector: {ce.classes}",
                    "native_status_only": True})
        return rec
    rec["generator_reconstructed_supports"] = len(placed)
    rec["representable"] = placed == native_md
    if not rec["representable"]:
        only_native = sorted(set(native_md) - set(placed), reverse=True)
        only_gen = sorted(set(placed) - set(native_md), reverse=True)
        rec["why"] = ("generator reconstruction differs from native-emitted MD set; "
                      f"native-only {len(only_native)}, generator-only {len(only_gen)}")
        rec["native_only_md"] = only_native[:40]
        rec["generator_only_md"] = only_gen[:40]
        rec["note"] = "native emitted set retained as comparator only; no unearned savings"
    v = bind_and_verify(ctx, payload, zones, placed,
                        [[m, product_nr] for m in placed],
                        density=list(dvec), label=label, lane="certification")
    rec["independent"] = {
        "status": v["status"], "classes": v.get("classes", []),
        "feasible": v.get("common", {}).get("feasible"),
        "certifiable": v.get("certifiable"),
        "rows": v.get("common", {}).get("rows"),
        "receipt": {k: v["receipt"].get(k) for k in
                    ("physical_base_sha256", "candidate_digest", "density_vector",
                     "placement_sha256", "result_digest", "fresh", "lane")}
        if v.get("receipt") else None}
    rec["native"] = {"status_source": "native optimizer zones/meets_target",
                     "zone_verdicts": rec["native_zone_verdicts"],
                     "supports": rec["native_emitted_supports"],
                     "note": "native status preserved separately; native verdicts are "
                             "NOT the strict common feasibility rule"}
    return rec
