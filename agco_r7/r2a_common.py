#!/usr/bin/env python3
"""AGCO-R2A common layer: case-driven payloads (A5), instrumented ledger v2 (A5),
pinned-main engine access. All evaluation against the exported pinned-main copy of
a6afac054bdca138b5420e1651ea6067cc1cad73; frozen files imported unmodified."""
import copy
import hashlib
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_DIR = os.path.join(os.path.dirname(HERE), "engine_snapshot")
CASES_DIR_R1 = os.path.join(os.path.dirname(HERE), "fixtures_v2", "repro_r1", "cases")
CASES_DIR_DELTA = os.path.join(os.path.dirname(HERE), "fixtures_v2", "cases_v2_delta")

from . import centralizer_optimizer_engine as eng          # noqa: E402
import centralizer_adapter as adapter               # noqa: E402

PINNED_COMMIT = "a6afac054bdca138b5420e1651ea6067cc1cad73"
ENGINE_SHA256 = "6b5c67eacca09715591ce5aec746fca128a05634c044aa7c2c1b3356ff5a6797"
ADAPTER_SHA256 = "afdc10cfe558ef557e5e2e52e73ad1c83bc44550e6a0099e62457bebe5ea846f"
WINDOW = 1e-6
SEED_DENSITY = "1/4"


def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def sha_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


CATALOG = adapter.load_official_catalog()


_CATALOG_BY_NR = None
_CATALOG_INDEX_INFO = None


def _catalog_index():
    """R5D A2.2: identity-preserving nr -> row index over the certified
    in-process catalog (built once, after the certified loader produced it).

    Rows are the ORIGINAL dict references returned by the frozen adapter's
    resolver — never copies, never converted CentralizerProduct objects
    (Architect A2 trial: indexed row `is` the native resolver's returned row
    for every one of 4692 IDs). Duplicate/malformed IDs REJECT before the
    index exists — they are never silently collapsed (native resolver would
    return the first match; this catalog snapshot has unique integer `nr`
    keys, and any deviation must fail loudly, not shift semantics).
    Missing/invalid lookups keep the native None refusal semantics."""
    global _CATALOG_BY_NR, _CATALOG_INDEX_INFO
    if _CATALOG_BY_NR is not None:
        return _CATALOG_BY_NR
    index = {}
    for row in CATALOG:
        nr = row.get("nr") if isinstance(row, dict) else None
        if not isinstance(nr, int) or isinstance(nr, bool):
            raise ValueError("catalog index refused: malformed row id "
                             f"{nr!r}")
        if nr in index:
            raise ValueError(f"catalog index refused: duplicate id {nr!r}")
        index[nr] = row
    if len(index) != len(CATALOG):
        raise ValueError("catalog index refused: size mismatch after build")
    _CATALOG_BY_NR = index
    _CATALOG_INDEX_INFO = {"rows": len(index),
                           "built_from": "adapter.load_official_catalog() "
                                         "(certified loader, immutable "
                                         "in-process snapshot)"}
    return _CATALOG_BY_NR


def catalog_lookup(nr):
    """Resolve a catalog product row by nr; None if absent.

    R5D A2.2: indexed identity-preserving resolution (Stage A). The R5C
    per-call memo of SHALLOW COPIES was measured unsound in full search and
    remains rejected — this variant returns the original row object, exactly
    as the frozen resolver does."""
    try:
        return _catalog_index()[int(nr)]
    except Exception:
        return None


# [R5H] identity-bound per-process memo for the PURE official-row -> SI
# conversion: CATALOG is loaded once at module import and never mutated
# (static inventory), so (nr, id(row)) binds the memo to the exact source
# row. A fresh SI-dict copy and a fresh CentralizerProduct instance are
# returned per call — no shared mutable object escapes the memo. Failed or
# missing-row lookups are never cached (official error semantics preserved
# call-by-call).
_CPO_MEMO = {}


def catalog_product_obj(nr):
    row = catalog_lookup(nr)
    key = (nr, id(row) if row is not None else None)
    hit = _CPO_MEMO.get(key)
    if hit is not None:
        si = dict(hit)
    else:
        si = adapter.to_engine_product(row)
        if row is not None:
            _CPO_MEMO[key] = dict(si)
        si = dict(si)
    return eng.CentralizerProduct(**si)


def load_case(case_id):
    """Prefer the versioned v2 delta; R1 originals stay untouched."""
    delta = os.path.join(CASES_DIR_DELTA, f"{case_id}.json")
    if os.path.isfile(delta):
        return json.load(open(delta, encoding="utf-8"))
    return json.load(open(os.path.join(CASES_DIR_R1, f"{case_id}.json"), encoding="utf-8"))


def top_end_bw(payload):
    wb = payload["wellbore"]
    if payload.get("job_type") == "liner":
        return float(wb["string_top"])
    st = payload.get("settings", {})
    return float(st.get("annulus_top_md") or wb.get("annulus_top_md") or wb["string_top"])


def build_payload(case, contract):
    """Effective Static payload derived FROM the case contract — no hardcoded
    fluids/products. Unsupported descriptors raise (never defaulted)."""
    geo, wb = case["geometry"], case["geometry"]["wellbore"]
    dom = case["domain_md"]
    payload = {
        "well_name": f"{case['case_id']} (AGCO synthetic research fixture)",
        "units": "m",
        "job_type": contract["job_type"],
        "casing": {"od": geo["casing"]["od"], "id": geo["casing"]["id"],
                   "weight_kg_m": geo["casing"]["weight_kg_m"],
                   "joint_length": geo["casing"]["joint_length"], "steel_grade": "K55"},
        "wellbore": {"hole_size": wb["hole_size"], "prev_shoe_depth": wb["prev_shoe_depth"],
                     "prev_casing_id": wb["prev_casing_id"],
                     "string_top": dom["string_top"], "string_shoe": dom["string_shoe"],
                     "open_hole_top": wb["prev_shoe_depth"], "open_hole_bottom": dom["string_shoe"]},
        "survey": dict(geo["survey"]),
        "fluids": {"mud_density": contract["mud_density"]},
        "settings": {"calculation_mode": "static", "include_hydrostatic": True,
                     "target_standoff_percent": float(case["target"]["value"]),
                     "joint_position": 0.5, "min_zone_joints": 3, "shoe_buffer_m": 0.0,
                     "bottom_end_condition": "auto", "bottom_tension": 0.0,
                     "min_standoff_threshold": 0.6},
        "zones": [], "products": [],
    }
    return payload


class CallLedger:
    """Ledger v2 (A5): records ATTEMPTS including exceptions, outcome, and both
    inclusive and exclusive times. optimize_placement's nested profile calls are
    attributed to the optimizer call (inclusive) and excluded from the optimizer's
    exclusive time; totals keep both counts distinct."""

    def __init__(self):
        self.calls = []
        self._depth = 0
        self._orig_profile = eng.compute_standoff_profile
        self._orig_optimize = eng.optimize_placement
        eng.compute_standoff_profile = self._wrap(self._orig_profile, "compute_standoff_profile")
        eng.optimize_placement = self._wrap(self._orig_optimize, "optimize_placement")

    def _wrap(self, fn, name):
        def wrapper(*args, **kwargs):
            rec = {"fn": name, "attempt": len(self.calls) + 1, "nested": self._depth > 0,
                   "outcome": None, "inclusive_s": None, "exclusive_s": None,
                   "exception": None}
            self.calls.append(rec)
            t0 = time.perf_counter()
            self._depth += 1
            try:
                out = fn(*args, **kwargs)
            except BaseException as exc:                     # noqa: BLE001 — recorded, re-raised
                rec["outcome"] = "exception"
                rec["exception"] = repr(exc)
                rec["inclusive_s"] = rec["exclusive_s"] = round(time.perf_counter() - t0, 6)
                raise
            finally:
                self._depth -= 1
            inclusive = time.perf_counter() - t0
            rec["inclusive_s"] = round(inclusive, 6)
            rec["outcome"] = "ok"
            if name == "optimize_placement":
                nested = sum(c["inclusive_s"] for c in self.calls
                             if c["fn"] == "compute_standoff_profile" and c["nested"]
                             and c["attempt"] > rec["attempt"])
                rec["nested_profile_calls"] = sum(
                    1 for c in self.calls if c["fn"] == "compute_standoff_profile"
                    and c["nested"] and c["attempt"] > rec["attempt"])
                rec["exclusive_s"] = round(inclusive - nested, 6)
            else:
                rec["exclusive_s"] = rec["inclusive_s"]
            return out
        wrapper.__name__ = name
        return wrapper

    def profile(self, payload, mds, products):
        return eng.compute_standoff_profile(payload, centralizer_mds=mds, products=products)

    def optimize(self, payload):
        return eng.optimize_placement(payload)

    def calls_since(self, n):
        return len(self.calls) - n

    def summary(self):
        prof = [c for c in self.calls if c["fn"] == "compute_standoff_profile"]
        opt = [c for c in self.calls if c["fn"] == "optimize_placement"]
        prof_top = [c for c in prof if not c["nested"]]
        prof_nested = [c for c in prof if c["nested"]]
        excl = sum(c["exclusive_s"] for c in prof_top) + sum(c["exclusive_s"] for c in opt)
        incl = sum(c["inclusive_s"] for c in self.calls)
        return {
            "attempts_total": len(self.calls),
            "outcome_exceptions": sum(1 for c in self.calls if c["outcome"] == "exception"),
            "profile_attempts_total": len(prof),
            "profile_attempts_top_level": len(prof_top),
            "profile_attempts_nested_in_optimizer": len(prof_nested),
            "optimize_attempts": len(opt),
            "elapsed_exclusive_s": round(excl, 6),
            "elapsed_inclusive_s_all_calls": round(incl, 6),
            "distinction": "exclusive = top-level profile time + optimizer time minus its "
                           "nested probes; inclusive sums every attempt (double counts)",
            "note": "attempt = every invocation incl. exceptions (A5)"}


LEDGER = CallLedger()


def place_zones(payload, zones, density=SEED_DENSITY):
    """Legal generator chain; zone dicts carry density/target per contract.

    R3 per-zone density vector: `density` may be a certified ladder string
    (explicit uniform wrapper) or an ordered per-zone sequence with EXACT length
    match, every entry on the ladder — no truncation, no coercion. Native
    `_zone_anchor` is called for the full partition; `place_zone_centralizers`
    per zone with the zone's OWN density and the operational settings."""
    from .r2a_contract import validate_density_vector
    dvec = validate_density_vector(density, len(zones))
    job = payload["job_type"]
    st = payload.get("settings", {}) or {}
    target = float(st.get("target_standoff_percent", 0.70))
    zone_dicts = [{"top_md": t, "bottom_md": b, "density": d,
                   "target_standoff": target}
                  for (t, b), d in zip(zones, dvec)]
    all_mds, records = [], []
    for zi, zd in enumerate(zone_dicts):
        anchor = eng._zone_anchor(job, zone_dicts, zi)
        placed = eng.place_zone_centralizers(
            zd, payload["casing"]["joint_length"], anchor=anchor,
            joint_position=float(st.get("joint_position", 0.5)),
            shoe_md=payload["wellbore"]["string_shoe"],
            min_zone_joints=int(st.get("min_zone_joints", 3)),
            shoe_buffer_m=float(st.get("shoe_buffer_m", 0.0)),
            collar_mds=None)
        mds = [round(m, 6) for m in placed.get("mds", [])]
        records.append({"zone": [zd["top_md"], zd["bottom_md"]], "anchor": anchor,
                        "density": zd["density"], "mds": mds, "count": len(mds)})
        all_mds.extend(mds)
    canonical = sorted(set(all_mds), reverse=True)
    return canonical, records
