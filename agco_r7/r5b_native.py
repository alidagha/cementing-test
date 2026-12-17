#!/usr/bin/env python3
"""AGCO-R5B §2.3 — generic native baseline for the standalone lane.

Builds a case-consistent native engine state (nominal-inch hardware strings —
the fixtures are 4dp SI roundings of nominal inch values — plus a zero survey
station when the case survey omits it), runs the frozen adapter optimizer
(solve_static mode="optimize"), bridges the native result through
r3_baselines.baseline_bridge (exact generator reconstruction + strict common
certification on the TRUE standalone payload, fail-closed), and returns a
typed status. The certified design is a floor CANDIDATE for the ONE search —
never fallback physics, never a second production optimizer. If the vector is
unrepresentable or not feasible, no floor is claimed (typed status preserved).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

import pandas as pd

import placement as placement_mod
import materials_db
import centralizer_adapter as adapter
from .r2a_common import load_case, catalog_lookup
from .r3_baselines import baseline_bridge

IN2M = 0.0254
_FRAC = {1: "1/8", 2: "1/4", 3: "3/8", 4: "1/2", 5: "5/8", 6: "3/4", 7: "7/8"}


def _sz(x):
    eighth = round(x * 8) / 8.0
    w, frac = int(eighth), round((eighth - int(eighth)) * 8)
    return f'{w} {_FRAC[frac]}"' if frac else f'{w}"'


def _nom(size_str):
    import re as _re
    m = _re.match(r'([0-9]+)(?: ([0-9]+)/([0-9]+))?"', size_str)
    if not m:
        return float("inf")     # unparseable job label: never nearest
    v = int(m.group(1))
    if m.group(2):
        v += int(m.group(2)) / int(m.group(3))
    return v


def case_native_state(case):
    """Native engine state derived from a standalone case dict (documented
    unit conversions: inch = m / 0.0254; ppf = kg/m / 1.4881639; mud pcf =
    kg/m3 * 0.062428). Survey gets a zero station prepended when absent
    (native-lane convention; certification always uses the true payload)."""
    geo = case["geometry"]
    wb = geo["wellbore"]
    surv = geo["survey"]
    shoe = float(case["domain_md"]["string_shoe"])
    od_in = geo["casing"]["od"] / IN2M
    id_in = geo["casing"]["id"] / IN2M
    wt_ppf = geo["casing"]["weight_kg_m"] / 1.4881639
    oh_in = wb["hole_size"] / IN2M
    prev_id_in = wb["prev_casing_id"] / IN2M

    md_list = [float(m) for m in surv["md"]]
    inc_list = [float(x) for x in surv["inc_deg"]]
    azi_list = [float(x) for x in surv["azi_deg"]]
    if md_list and md_list[0] > 0.0:
        md_list = [0.0] + md_list
        inc_list = [inc_list[0]] + inc_list
        azi_list = [azi_list[0]] + azi_list
    survey = pd.DataFrame({"MD": md_list, "Deviation": inc_list,
                           "Azimuth": azi_list})

    ht = pd.DataFrame({
        "Description": ["Previous Casing", "Casing", "Open Hole Size"],
        "MD (m)": [float(wb["prev_shoe_depth"]), shoe, shoe],
        "Size (in)": [_sz(prev_id_in + 0.96), _sz(od_in), _sz(oh_in)],
        "ID (in)": [prev_id_in, id_in, _nom(_sz(oh_in))],
        "Joint (m)": [float(geo["casing"]["joint_length"])] * 2 + [0.0],
        "Weight (ppf)": [wt_ppf] * 2 + [0.0]})
    fam = [c for c in materials_db.JOB_TYPES
           if c.startswith(case["job_family"] + " ")]
    if not fam:
        return {"status": "no_native_lane", "why": f"no JOB_TYPES for family "
                f"{case['job_family']}"}

    def _in(s):
        return _nom(s)

    job_type = f'{case["job_family"]} {_sz(od_in)}'
    if job_type not in fam:
        job_type = min(fam, key=lambda c: abs(_in(c) - od_in))
    try:
        choices = placement_mod.hardware_choices(
            ht, placement_mod.target_descriptions(job_type))
        target_row = next(iter(choices))
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "no_native_lane", "why": f"hardware_choices: {exc!r}"[:160]}
    return {"status": "ok", "job_type": job_type, "hardware_table": ht,
            "well_geometry": {"type": "Directional", "version": 1,
                              "survey": survey, "td_m": shoe},
            "placement_config": {"chart_excess_mode": "ignore",
                                 "job_type": job_type,
                                 "target_row": target_row},
            "formation_pressure_config": {"mode": "basic", "profile": []},
            "well_data": {}, "pore_gradient_emw_pcf": None,
            "frac_gradient_emw_pcf": None,
            "mud_density": float(case["fluids"]["mud_density_kg_m3"]) * 0.062428}


def native_baseline_candidate(ctx, payload, *, case=None, label="native_baseline"):
    """Typed native floor candidate. Returns dict with status:
    - "feasible_comparator": representable + ADMITTED + feasible under the
      strict common verifier -> zones/density_vector/supports usable as ONE
      incumbent candidate (floor protection);
    - "no_floor_claim": unrepresentable / infeasible / lane unavailable ->
      typed reason preserved, NO floor claim;
    - "unavailable": case/state unavailable (e.g. private input not bundled).
    Includes real cost: native optimizer wall time + bridge attempts."""
    from .r2a_contract import ContractError
    out = {"label": label, "case_id": getattr(ctx, "case_id", None)}
    try:
        if case is None:
            case = load_case(ctx.case_id)
    except Exception as exc:                                    # noqa: BLE001
        out.update({"status": "unavailable", "why": repr(exc)[:200]})
        return out
    st = case_native_state(case)
    if st.get("status") != "ok":
        out.update({"status": "no_native_lane", "why": st.get("why")})
        return out
    import time
    try:
        zones_dicts = [{"top_md": float(t), "bottom_md": float(b),
                        "density": "1/4",
                        "target_standoff": float(case["target"]["value"]),
                        "target_standoff_pct": float(case["target"]["value"]) * 100.0,
                        "product_nr": ctx.product_nr}
                       for t, b in ctx.required_regions]
        products = [catalog_lookup(ctx.product_nr)]
        t0 = time.perf_counter()
        native_res = adapter.solve_static(st, zones_dicts, products,
                                          mode="optimize")
        out["native_wall_s"] = round(time.perf_counter() - t0, 2)
        if native_res is None:
            out.update({"status": "no_floor_claim",
                        "why": "native optimizer returned None"})
            return out
        bridge = baseline_bridge(ctx, payload, native_res, label=label,
                                 product_nr=ctx.product_nr)
        out["bridge"] = {k: bridge.get(k) for k in
                         ("native_density_vector_raw", "native_emitted_supports",
                          "representable", "generator_reconstructed_supports",
                          "density_vector", "why", "generator_reconstructed_supports")}
        out["bridge"]["independent"] = {k: bridge["independent"].get(k)
                                        for k in ("status", "feasible",
                                                  "certifiable")}
        feasible = bool(bridge.get("representable"))
        indep = bridge.get("independent") or {}
        if feasible and indep.get("feasible") and indep.get("status") == "ADMITTED":
            zones = [tuple(r) for r in ctx.required_regions]
            out.update({"status": "feasible_comparator",
                        "zones": [list(z) for z in zones],
                        "density_vector": list(bridge["density_vector"]),
                        "supports": bridge["generator_reconstructed_supports"]})
        else:
            out.update({"status": "no_floor_claim",
                        "why": "representable=%s independent_status=%s feasible=%s"
                               % (bridge.get("representable"),
                                  indep.get("status"), indep.get("feasible"))})
        return out
    except ContractError as ce:
        out.update({"status": "no_floor_claim",
                    "why": f"ContractError {ce.classes}"})
        return out
    except Exception as exc:                                    # noqa: BLE001
        out.update({"status": "no_floor_claim", "why": repr(exc)[:200]})
        return out
