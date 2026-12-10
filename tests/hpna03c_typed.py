#!/usr/bin/env python3
"""HPNA02A — corrected lossless typed comparator (SCI-03/SCI-04 closure).

Design principles (card §4.A.1):
- LOSSLESS decode of both primitive layouts (driver 'ndarray'/'float'/'hex' and
  CFW10 encoded 'array'/'float'/'hex'): dtype INCLUDING ENDIAN, shape, raw bytes,
  type tags, list vs tuple distinction, bool vs int vs float distinction,
  None-vs-absent distinction, dict typed keys with duplicate rejection.
- Fail-closed on unknown tags / schema violations; NaN/Inf never pass silently.
- Exact comparison NEVER upcasts; engineering metrics upcast to float64 only
  after the exact layer, with explicit units (kpsi -> psi exactly once).
- Diff detection is separate from policy evaluation (1% ceiling, near-zero
  proposal, historical PS-14 absolutes as separate columns).
"""
import math
import numpy as np

REQUIRED_SIMRESULT_FIELDS = [
    "t", "whp", "pump", "hydro", "dyn", "q_in", "q_out",
    "t_atcp", "t_eod", "t_marker", "t_freefall_start", "t_freefall_end",
    "final_hydro_kpsi", "hydro0_kpsi", "t_shutin", "whp_final_psi",
    "bottom_shutin_psi", "diag",
]
CHANNELS = ["t", "whp", "pump", "hydro", "dyn", "q_in", "q_out"]
CHANNEL_UNITS = {"t": "min", "whp": "kpsi", "pump": "kpsi", "hydro": "kpsi",
                 "dyn": "kpsi", "q_in": "bpm", "q_out": "bpm"}
PRESSURE_CHANNELS_KPSI = {"whp", "pump", "hydro", "dyn"}


class SchemaError(ValueError):
    """Fail-closed schema violation (unknown tag, duplicate key, bad layout)."""


# ---------------- lossless decode ---------------------------------------------

def normalize_tree(tree):
    """Normalize both layouts into (kind='dataclass', class, fields) keeping
    original primitive tags. Unknown tags are preserved for fail-closed checks."""
    if not isinstance(tree, (list, tuple)) or len(tree) < 3:
        raise SchemaError(f"tree layout: expected 3-element dataclass record, got {type(tree).__name__}")
    if tree[0] == "dataclass":
        cls = tree[1]
    else:
        cls = f"{tree[0]}.{tree[1]}"
    if not isinstance(tree[2], list):
        raise SchemaError("fields container must be a list of [name, prim] pairs")
    return ("dataclass", cls, [(f[0], normalize_prim(f[1])) for f in tree[2]])


def normalize_prim(p):
    if not isinstance(p, (list, tuple)) or len(p) == 0:
        raise SchemaError(f"primitive must be a tagged list, got {type(p).__name__}")
    tag = p[0]
    if tag == "ndarray":                       # driver layout -> canonical 'array'
        if len(p) != 4:
            raise SchemaError("ndarray primitive needs 4 elements")
        return ("array", p[1], list(p[2]), p[3])
    if tag == "array":                         # CFW10 encoded layout
        if len(p) != 4:
            raise SchemaError("array primitive needs 4 elements")
        return ("array", p[1], list(p[2]), p[3])
    if tag in ("float", "str", "int", "bool"):
        return (tag, p[1])
    if tag == "f64":
        # CFW10 encoded() float: 8-byte LITTLE-ENDIAN float64 hex (verified
        # against known values, e.g. final_hydro_kpsi 8.2494 kpsi) — canonicalize
        # to the exact float value (documented representation difference).
        import struct as _struct
        _v = _struct.unpack("<d", bytes.fromhex(p[1]))[0]
        return ("float", float(_v).hex())
    if tag in ("None", "NoneType"):
        return ("None",)
    if tag == "tuple":
        return ("tuple", [normalize_prim(x) for x in p[1]])
    if tag == "list":
        return ("list", [normalize_prim(x) for x in p[1]])
    if tag == "dict":
        # both shapes: real python dict (driver) | list of [key_prim, value_prim]
        if isinstance(p[1], dict):
            pairs = [[k, v] for k, v in p[1].items()]
        else:
            pairs = [list(kv) for kv in p[1]]
        return ("dict", [[k if isinstance(k, (list, tuple)) else ["str", k],
                          normalize_prim(v)] for k, v in pairs])
    if tag == "dataclass":
        return normalize_tree(p)
    raise SchemaError(f"unknown primitive tag {tag!r} — fail-closed")


def decode_prim(p):
    """Decode to Python values for METRIC use only. Exact layer uses the tag form.
    Dict keys decode through their primitive (str/int/...); non-scalar keys are
    stringified deterministically. Duplicate keys raise."""
    tag = p[0]
    if tag == "array":
        return np.frombuffer(bytes.fromhex(p[3]), dtype=np.dtype(p[1])).reshape(p[2])
    if tag == "float":
        return float.fromhex(p[1])
    if tag in ("str", "int", "bool"):
        return p[1]
    if tag == "None":
        return None
    if tag == "tuple":
        return tuple(decode_prim(x) for x in p[1])
    if tag == "list":
        return [decode_prim(x) for x in p[1]]
    if tag == "dict":
        out = {}
        for k, v in p[1]:
            kd = decode_prim(k) if isinstance(k, (list, tuple)) and k else k
            key = kd if isinstance(kd, (str, int, bool, float)) and not isinstance(kd, bool) or isinstance(kd, (str, int, float)) else str(kd)
            if key in out:
                raise SchemaError(f"duplicate dict key {key!r}")
            out[key] = decode_prim(v)
        return out
    if tag == "dataclass":
        return decode_fields(p)
    raise SchemaError(f"unknown tag {tag!r}")


def decode_fields(tree):
    out = {}
    for name, prim in tree[2]:
        if name in out:
            raise SchemaError(f"duplicate field {name!r}")
        out[name] = decode_prim(prim)
    return out


def field_map(tree):
    """Exact-layer field access: name -> normalized primitive tag."""
    out = {}
    for name, prim in tree[2]:
        if name in out:
            raise SchemaError(f"duplicate field {name!r}")
        out[name] = prim
    return out


def load_any_tree(tree):
    return normalize_tree(tree)


# ---------------- exact typed comparison --------------------------------------

def _type_name(p):
    return p[0]


def exact_compare(ref_tree, cand_tree, require_simresult_schema=True):
    """Exact typed diff. Returns dict:
    structural (identical | FIELD_SET_MISMATCH | FIELD_DIFFS | TYPE_DIFFS ...),
    per-field findings, signed-zero findings, nonfinite findings, order changes.
    Never compares NaN as equal; never treats -0.0 == +0.0 at the exact layer
    (bit-level distinct); float32 vs float64 arrays differ by dtype tag."""
    res = {"structural": "identical", "fields": [], "signed_zero": [],
           "nonfinite": [], "order_change": None, "schema_notes": []}
    ref_names = [n for n, _ in ref_tree[2]]
    cand_names = [n for n, _ in cand_tree[2]]
    if ref_names != cand_names:
        if set(ref_names) != set(cand_names):
            res["structural"] = "FIELD_SET_MISMATCH"
            res["fields"].append({"kind": "FIELD_SET",
                                  "missing_in_cand": sorted(set(ref_names) - set(cand_names)),
                                  "extra_in_cand": sorted(set(cand_names) - set(ref_names))})
        else:
            res["structural"] = "FIELD_ORDER_CHANGED"
            res["order_change"] = {"ref": ref_names, "cand": cand_names}
    ref = field_map(ref_tree)
    cand = field_map(cand_tree)
    for name in sorted(set(ref) & set(cand)):
        f = _exact_prim(ref[name], cand[name], name)
        if f:
            res["fields"].append(f)
    if res["fields"] and res["structural"] == "identical":
        res["structural"] = "FIELD_DIFFS"
    # schema: required fields present for SimResult-class trees
    if require_simresult_schema:
        cls = ref_tree[1]
        if cls.endswith("SimResult"):
            missing = [f for f in REQUIRED_SIMRESULT_FIELDS if f not in ref]
            if missing:
                res["schema_notes"].append(f"reference missing required fields: {missing}")
                res["structural"] = "SCHEMA_INVALID"
    return res


def _exact_prim(rp, cp, name):
    rt, ct = _type_name(rp), _type_name(cp)
    if rt != ct:
        # bool vs int vs float vs str tags are distinct types here
        if {rt, ct} == {"tuple", "list"}:
            return {"field": name, "kind": "CONTAINER_TYPE", "ref": rt, "cand": ct}
        if {rt, ct} <= {"int", "bool", "float", "str"}:
            # numeric promotions still lose type identity (bool vs int vs float)
            return {"field": name, "kind": "TYPE", "ref": rt, "cand": ct}
        return {"field": name, "kind": "TYPE", "ref": rt, "cand": ct}
    if rt == "array":
        return _exact_array(rp, cp, name)
    if rt == "float":
        rv, cv = float.fromhex(rp[1]), float.fromhex(cp[1])
        if math.isnan(rv) and math.isnan(cv):
            # NaN: bit-identical NaN payloads compare equal; distinct payloads differ
            if rp[1] != cp[1]:
                return {"field": name, "kind": "NAN_PAYLOAD", "ref": rp[1], "cand": cp[1]}
            return None
        if math.isnan(rv) or math.isnan(cv):
            return {"field": name, "kind": "VALUE", "ref": repr(rv), "cand": repr(cv)}
        if math.isinf(rv) or math.isinf(cv):
            return None if (rv == cv and math.copysign(1, rv) == math.copysign(1, cv)) \
                else {"field": name, "kind": "VALUE", "ref": repr(rv), "cand": repr(cv)}
        if rv == cv:
            if math.copysign(1.0, rv) != math.copysign(1.0, cv):
                return {"field": name, "kind": "SIGNED_ZERO", "ref": repr(rv), "cand": repr(cv)}
            return None
        return {"field": name, "kind": "VALUE", "ref": repr(rv), "cand": repr(cv)}
    if rt in ("str", "int", "bool"):
        return None if rp[1] == cp[1] else {"field": name, "kind": "VALUE", "ref": rp[1], "cand": cp[1]}
    if rt == "None":
        return None
    if rt == "tuple":
        return _exact_seq(rp[1], cp[1], name, "TUPLE")
    if rt == "list":
        return _exact_seq(rp[1], cp[1], name, "LIST")
    if rt == "dict":
        return _exact_dict(rp, cp, name)
    if rt == "dataclass":
        sub = exact_compare(rp, cp, require_simresult_schema=False)
        return {"field": name, "kind": "NESTED", **sub} if sub["structural"] != "identical" or sub["fields"] else None
    raise SchemaError(f"unhandled tag {rt}")  # fail-closed


def _exact_array(rp, cp, name):
    if rp[1] != cp[1]:
        return {"field": name, "kind": "DTYPE", "ref": rp[1], "cand": cp[1]}
    if list(rp[2]) != list(cp[2]):
        return {"field": name, "kind": "SHAPE", "ref": list(rp[2]), "cand": list(cp[2])}
    rb, cb = bytes.fromhex(rp[3]), bytes.fromhex(cp[3])
    if rb == cb:
        return None
    dt = np.dtype(rp[1])
    ra = np.frombuffer(rb, dtype=dt)
    ca = np.frombuffer(cb, dtype=dt)
    find = {"field": name, "kind": "BYTES"}
    if dt.kind == "f":
        rn, cn = np.isnan(ra), np.isnan(ca)
        if np.any(rn != cn):
            find["nonfinite_positions"] = int(np.sum(rn != cn))
            find["nonfinite"] = True
        both = rn & cn
        if np.any(ra[both] != ca[both]):  # NaN payload bits differ
            find["nonfinite_payload_diffs"] = True
        finite = ~(rn | cn)
        if np.any(finite):
            vf = ra[finite] != ca[finite]
            if np.any(vf):
                idx = np.where(finite)[0][vf]
                signed_zero = (ra[idx] == 0) & (ca[idx] == 0)
                find["n_value_diffs"] = int(vf.sum())
                find["first_diff_index"] = int(idx[0])
                find["signed_zero_count"] = int(signed_zero.sum())
                if signed_zero.any():
                    find["signed_zero"] = True
        if "n_value_diffs" not in find and find.get("nonfinite") is None and not find.get("nonfinite_payload_diffs"):
            # bytes differ but no value-level difference found => NaN payload only
            if np.array_equal(ra, ca, equal_nan=True):
                find["nan_payload_only"] = True
    else:
        find["n_diff_bytes"] = sum(1 for a, b in zip(rb, cb) if a != b)
        find["first_diff_byte"] = next((i for i, (a, b) in enumerate(zip(rb, cb)) if a != b), None)
    return find


def _exact_seq(rp, cp, name, kind):
    if len(rp) != len(cp):
        return {"field": name, "kind": f"{kind}_LENGTH", "ref": len(rp), "cand": len(cp)}
    for i, (a, b) in enumerate(zip(rp, cp)):
        f = _exact_prim(a, b, f"{name}[{i}]")
        if f:
            f["seq_index"] = i
            return f
    return None


def _dict_pairs(side):
    """Normalize a dict primitive into [(key_repr, key_prim, value_prim)]."""
    p1 = side[1]
    if isinstance(p1, dict):
        return [(str(k), ["str", k], v) for k, v in p1.items()]
    out = []
    for kv in p1:
        kp, vp = kv[0], kv[1]
        out.append((str(kp[1]) if isinstance(kp, (list, tuple)) and kp and kp[0] in ("str", "int") else str(kp), kp, vp))
    return out


def _exact_dict(rp, cp, name):
    rps, cps = _dict_pairs(rp), _dict_pairs(cp)
    rk = [k for k, _, _ in rps]
    ck = [k for k, _, _ in cps]
    if len(rk) != len(set(rk)) or len(ck) != len(set(ck)):
        return {"field": name, "kind": "DUP_KEYS", "ref": rk, "cand": ck}
    if sorted(rk) != sorted(ck):
        return {"field": name, "kind": "KEYS",
                "missing_in_cand": sorted(set(rk) - set(ck)),
                "extra_in_cand": sorted(set(ck) - set(rk))}
    rmap = {k: vp for k, _, vp in rps}
    cmap = {k: vp for k, _, vp in cps}
    if rk != ck:
        return {"field": name, "kind": "KEY_ORDER"}
    for kk in rmap:
        f = _exact_prim(rmap[kk], cmap[kk], f"{name}.{kk}")
        if f:
            return f
    return None


# ---------------- engineering metrics (post-exact layer) -----------------------

def channel_metrics(ref_tree, cand_tree):
    """Per-channel engineering metrics with explicit units. Upcast to float64
    happens HERE only, after the exact layer. Reports per-point rel over
    NONZERO references (no floors), counts of zero-ref/nonzero-cand, NaN/Inf
    counts, first-diff and worst-witness separately, signed deltas."""
    rf = field_map(ref_tree)
    cf = field_map(cand_tree)
    out = {}
    for ch in CHANNELS:
        rec = {"unit": CHANNEL_UNITS[ch]}
        if ch not in rf or ch not in cf:
            rec["missing"] = True
            out[ch] = rec
            continue
        rp, cp = rf[ch], cf[ch]
        if rp[0] != "array" or cp[0] != "array":
            rec["non_array"] = True
            out[ch] = rec
            continue
        r = np.frombuffer(bytes.fromhex(rp[3]), dtype=np.dtype(rp[1])).astype(np.float64)
        c = np.frombuffer(bytes.fromhex(cp[3]), dtype=np.dtype(cp[1])).astype(np.float64)
        if r.shape != c.shape:
            rec["shape_mismatch"] = [list(r.shape), list(c.shape)]
            out[ch] = rec
            continue
        d = c - r
        ad = np.abs(d)
        nonzero = r != 0.0
        rel = np.full(r.shape, np.nan)
        rel[nonzero] = np.abs(c[nonzero] - r[nonzero]) / np.abs(r[nonzero])
        nan_mask = np.isnan(r) | np.isnan(c)
        inf_mask = np.isinf(r) | np.isinf(c)
        finite_pair = ~(nan_mask | inf_mask)

        def pct(a, p):
            a = np.sort(a[np.isfinite(a)])
            if a.size == 0:
                return None
            k = (a.size - 1) * p
            f = int(math.floor(k)); cc = min(f + 1, a.size - 1)
            return float(a[f] + (a[cc] - a[f]) * (k - f))

        rec.update({
            "n": int(r.size),
            "bit_equal": int(np.sum(r == c) if not (nan_mask.any() or inf_mask.any()) else
                             int(np.sum((r == c) & ~nan_mask))),
            "nan_count": int(nan_mask.sum()),
            "inf_count": int(inf_mask.sum()),
            "abs_max": float(ad[finite_pair].max()) if finite_pair.any() else None,
            "abs_p50": pct(ad, 0.5), "abs_p95": pct(ad, 0.95), "abs_p99": pct(ad, 0.99),
            "rel_max_over_nonzero_ref": float(np.nanmax(rel)) if np.any(nonzero & finite_pair) else None,
            "rel_p50_over_nonzero": pct(rel, 0.5), "rel_p95_over_nonzero": pct(rel, 0.95),
            "n_rel_gt_1pct": int(np.sum(rel[nonzero & finite_pair] > 0.01)) if np.any(nonzero & finite_pair) else 0,
            "zero_ref_nonzero_cand": int(np.sum((~nonzero) & (c != 0.0) & finite_pair)),
            "zero_ref_zero_cand": int(np.sum((r == 0.0) & (c == 0.0))),
            "first_diff_index": int(np.argmax(ad > 0)) if np.any(ad > 0) else None,
            "worst_abs_index": int(np.argmax(ad)) if finite_pair.any() and np.any(ad[finite_pair] > 0) else None,
        })
        if rec["worst_abs_index"] is not None:
            i = rec["worst_abs_index"]
            rec["worst_abs_signed_delta"] = float(d[i])
            rec["worst_abs_ref"] = float(r[i]); rec["worst_abs_cand"] = float(c[i])
        if rec["first_diff_index"] is not None:
            i = rec["first_diff_index"]
            rec["first_diff_signed_delta"] = float(d[i])
            rec["first_diff_ref"] = float(r[i]); rec["first_diff_cand"] = float(c[i])
        # psi projection exactly once for pressure channels
        if ch in PRESSURE_CHANNELS_KPSI and rec["abs_max"] is not None:
            rec["abs_max_psi"] = rec["abs_max"] * 1000.0
        out[ch] = rec
    return out


def scalar_fields(ref_tree, cand_tree):
    """Event/terminal scalar extraction with None-vs-absent and signed-zero
    awareness, for the exact invariants gate."""
    rf = field_map(ref_tree); cf = field_map(cand_tree)
    scalars = {}
    for name in ("t_atcp", "t_eod", "t_marker", "t_freefall_start", "t_freefall_end",
                 "t_shutin", "final_hydro_kpsi", "hydro0_kpsi",
                 "whp_final_psi", "bottom_shutin_psi"):
        rhas, chas = name in rf, name in cf
        rv = decode_prim(rf[name]) if rhas else None
        cv = decode_prim(cf[name]) if chas else None
        scalars[name] = {"ref_present": rhas, "cand_present": chas,
                         "ref": rv, "cand": cv,
                         "bit_equal": (rhas and chas and type(rv) is type(cv) and
                                       ((rv == cv) if not (isinstance(rv, float) and (math.isnan(rv) or math.isnan(cv)))
                                        else repr(rv) == repr(cv))),
                         "signed_zero_diff": (rhas and chas and isinstance(rv, float) and isinstance(cv, float)
                                              and rv == cv and math.copysign(1.0, rv) != math.copysign(1.0, cv))}
    return scalars


def full_compare(ref_tree, cand_tree):
    """Exact layer + engineering metrics + scalars, one entry point."""
    ex = exact_compare(ref_tree, cand_tree)
    return {"exact": ex, "channels": channel_metrics(ref_tree, cand_tree),
            "scalars": scalar_fields(ref_tree, cand_tree)}
