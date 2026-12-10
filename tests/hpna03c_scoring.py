"""HPNA03C corrected two-input scientific scorer, derived from the supplied R2
scorer and verbatim typed reference. No runtime imports this module.

Exact schema/grid/identity controls precede the approved hybrid channel and
M1/M2/M3 policies. M2 gap uses peak reference holdup with an independent
terminal bound. M4 error sums and original magnitude sums remain separate.
F41 literal M3 FAIL is preserved; only approved_f41_exception can recognize
its exact authenticated historical pair. No project-name exception exists.
"""
import gzip
import hashlib
import json
import math
import sys
from collections import OrderedDict
from pathlib import Path

from tests import hpna03c_typed as TC

M3_FLOOR = 1e-6            # bbl (0.159 mL) single-leaf absolute floor
M2_FLOOR = 1e-4            # bbl (15.9 mL) stream/prefix/terminal floor
LEAK_BOUND = 1e-9          # bbl per branch (native)
M1_TOL = 1e-9              # bbl per step (rate*dt reconciliation)
BBL_PER_M3 = 6.2898107704  # m3 -> bbl (exact engine conversion constant)
NPI_TAG = "CFW128_NATIVE_PORT_INVENTORY_V1"
EXIT_KINDS = ("ANNULAR_MOUTH", "PIPE_HEAD")
ALLOWED_ROW_TAGS = {"str", "float"}
ALLOWED_DIAG_KEYS = {
    "gap_bbl", "head_overflow_bbl", "tail_capped", "lam_alpha_policy",
    "lam_alpha_policy_status", "event_intervals",
    "native_port_inventory_v1", "vol_audit", "shutin_string_slurry_m",
    "shutin_note"}


class ScorerSchemaError(Exception):
    """Fail-closed schema/tag violation (candidate or reference side)."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _normalize_f64(prim):
    """HPNA02-era leg encoding: 'f64' prims carry big-endian IEEE-754 hex.
    Normalize them to the 'float'+float.hex() form the 02B-era raws use so
    one scorer reads both archives.  Structural tags pass through."""
    import struct
    if prim[0] == "f64":
        val = struct.unpack(">d", bytes.fromhex(prim[1]))[0]
        return ["float", float(val).hex()]
    return prim


def _is_fields_list(x):
    return (isinstance(x, list) and bool(x)
            and isinstance(x[0], (list, tuple)) and len(x[0]) == 2
            and isinstance(x[0][0], str))


def _norm_tree(prim):
    """Fully structural recursion: convert every 'f64' prim (big-endian
    IEEE-754 hex, HPNA02 leg encoding) to the 'float'+float.hex() form
    anywhere in the tree, descending through prim payloads, dataclass
    fields and dict-pair containers alike."""
    if isinstance(prim, list):
        if len(prim)==2 and prim[0]=='dict':
            import ast
            pairs = prim[1].items() if isinstance(prim[1],dict) else prim[1]
            normalized=[]
            for key,value in pairs:
                if isinstance(key,str):
                    # Authenticated research-driver layout stores repr(key).
                    # Decode exactly once; canonical typed keys remain untouched.
                    try: key=['str',ast.literal_eval(key)]
                    except (ValueError,SyntaxError) as exc:
                        raise ScorerSchemaError('Invalid research-driver key encoding') from exc
                    if type(key[1]) is not str:raise ScorerSchemaError('Non-string driver key')
                normalized.append([_norm_tree(key),_norm_tree(value)])
            return ['dict',normalized]
        if prim and prim[0] == "f64" and len(prim) == 2 \
                and isinstance(prim[1], str):
            return _normalize_f64(prim)
        return [_norm_tree(x) for x in prim]
    if isinstance(prim, tuple):
        return tuple(_norm_tree(list(prim)))
    return prim


def load_tree(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt') as handle:
        raw = json.load(handle, object_pairs_hook=_unique_object)
    wrapped = isinstance(raw, dict) and "raw18" in raw
    raw = raw["raw18"] if wrapped else raw
    normalized = _norm_tree(raw)
    _validate_raw(normalized, root=True)
    tree = TC.load_any_tree(normalized)
    _finite_tree(tree)
    return tree, raw


def _dd(diag):
    """diag prim -> plain dict of name -> prim (order preserved)."""
    out = OrderedDict()
    for k, _kp, vp in TC._dict_pairs(diag):
        name = TC.decode_prim(_kp)
        if type(name) is not str or name in out:
            raise ScorerSchemaError('Invalid or duplicate diagnostic key')
        out[name] = vp
    return out


def _check_diag_schema(dp, side):
    keys = set(_dd(dp).keys())
    unknown = keys - ALLOWED_DIAG_KEYS
    if unknown:
        raise ScorerSchemaError(f"{side}: unknown diag tags {sorted(unknown)}")
    missing = {"native_port_inventory_v1", "vol_audit"} - keys
    if missing:
        raise ScorerSchemaError(f"{side}: missing required diag {sorted(missing)}")


def _f(prim):
    if prim[0] != "float":
        raise ScorerSchemaError(f"expected float tag, got {prim[0]}")
    return TC.decode_prim(prim)


def _s(prim):
    if prim[0] != "str":
        raise ScorerSchemaError(f"expected str tag, got {prim[0]}")
    return prim[1]


def _tokens(prim, side, where):
    """tokens prim -> [(name, value)] with strict (str,float) pair shape."""
    if prim[0] != "tuple":
        raise ScorerSchemaError(f"{side} {where}: token list tag {prim[0]}")
    out = []
    for tk in prim[1]:
        if tk[0] != "tuple" or len(tk[1]) != 2:
            raise ScorerSchemaError(f"{side} {where}: token pair shape")
        out.append((_s(tk[1][0]), _f(tk[1][1])))
    return out


def _snapshots(npi):
    """(initial, rows, pump_end, final) from the NPI tuple prim."""
    if npi[0] != 'tuple' or len(npi[1]) != 5:
        raise ScorerSchemaError('Native inventory layout')
    body = npi[1]
    if body[2][0] != 'tuple':
        raise ScorerSchemaError('Native rows container')
    if body[0] != ['str', NPI_TAG] and body[0] != ('str', NPI_TAG):
        raise ScorerSchemaError(f"NPI tag drift: {body[0][1]!r}")
    init = body[1]
    rows = body[2][1]
    pump_end = body[3]
    final = body[4]
    return init, rows, pump_end, final


def _snap_decomp(snap_prim):
    """snapshot -> (when, [(name, vol)...] pipe, [(name, vol)...] ann, gap)."""
    if snap_prim[0] != 'tuple' or len(snap_prim[1]) != 4:
        raise ScorerSchemaError('Stock snapshot layout')
    parts = snap_prim[1]
    return (_f(parts[0]), _tokens(parts[1], "snap", "pipe"),
            _tokens(parts[2], "snap", "ann"), _f(parts[3]))


def _rows_decomp(rows):
    out = []
    for i, row in enumerate(rows):
        if row[0] != "tuple" or len(row[1]) != 8:
            raise ScorerSchemaError(f"row {i}: expected 8-part tuple, got "
                                    f"{len(row[1]) if row[0]=='tuple' else row[0]}")
        p = row[1]
        exits = OrderedDict()
        for e in p[6][1]:
            name = _s(e[1][0])
            if name not in EXIT_KINDS or name in exits:
                raise ScorerSchemaError('Unknown or duplicate port')
            exits[name] = _tokens(e[1][1], "row", f"{i}.exit")
        if tuple(exits) != EXIT_KINDS:
            raise ScorerSchemaError('Missing/reordered port')
        out.append({
            "idx": i,
            "t0": _f(p[0]), "t1": _f(p[1]), "dt": _f(p[2]),
            "branch": _s(p[3]), "fl_in": _s(p[4]),
            "inj": _tokens(p[5], "row", f"{i}.inj"),
            "exits": exits,
            "gap": _f(p[7]),
        })
    return out


def _vol_audit(dd):
    va = dd["vol_audit"]
    out = {}
    for k, _kp, vp in TC._dict_pairs(va):
        name = TC.decode_prim(_kp)
        if type(name) is not str or name in out:
            raise ScorerSchemaError('Invalid volume-audit key')
        if vp[0] == "dict":
            out[name] = {}
            for bk,bp,bv in TC._dict_pairs(vp):
                branch=TC.decode_prim(bp)
                if type(branch) is not str or branch in out[name]:
                    raise ScorerSchemaError('Invalid/duplicate branch key')
                out[name][branch]=_f(bv)
        else:
            out[name] = _f(vp)
    return out


def _rate_grid(fm):
    """(q_in, q_out) pump-rate channels in bbl/min, one point per NPI row.
    Verified semantics: row i spans [t_i, t_{i+1}] at dt minutes; the row's
    injected tokens equal q_in[i]*dt and its exit tokens equal
    q_out[i]*dt (bit-exact on the archived F41/H1/H2 raws)."""
    import numpy as np

    def arr(prim, name):
        if prim[0] != "array":
            raise ScorerSchemaError(f"{name}: expected array prim, got {prim[0]}")
        return np.frombuffer(bytes.fromhex(prim[3]), dtype=np.dtype(prim[1]))

    qin = arr(fm["q_in"], "q_in")
    qout = arr(fm["q_out"], "q_out")
    if len(qin) != len(qout):
        raise ScorerSchemaError("q_in/q_out length mismatch")
    return qin.tolist(), qout.tolist()


def _qin_delta(qgrid, t0, t1):
    """Injected volume (bbl) over [t0, t1] from the independent flow grid.
    Returns None when the grid cannot resolve the interval exactly (the row
    boundary must be an exact grid point for the reconciliation to apply)."""
    def idx_of(t):
        for i, (ti, _qi) in enumerate(qgrid):
            if ti == t:
                return i
        return None
    i0, i1 = idx_of(t0), idx_of(t1)
    if i0 is None or i1 is None or i1 <= i0:
        return None
    return (qgrid[i1][1] - qgrid[i0][1]) * BBL_PER_M3


def aggregate_tokens(tokens, order_log, where):
    """Duplicate same-fluid token aggregation.  Structural order evidence is
    preserved in `order_log` (position, name, value); aggregation only sums
    values per fluid name — never drops or reorders."""
    agg = OrderedDict()
    for pos, (name, val) in enumerate(tokens):
        order_log.append((where, pos, name, val.hex()))
        agg[name] = agg[name] + val if name in agg else val
    return agg


def score_pair(cand_path, ref_path, pair_label, *, expect_exact=False):
    cand_tree, _c_raw = load_tree(cand_path)
    ref_tree, _r_raw = load_tree(ref_path)
    cm, rm = TC.field_map(cand_tree), TC.field_map(ref_tree)
    if cm.get("diag", ["None"])[0] != "dict" or rm.get("diag", ["None"])[0] != "dict":
        raise ScorerSchemaError("diag not a dict on one side")
    cd, rd = _dd(cm["diag"]), _dd(rm["diag"])
    _check_diag_schema(cm["diag"], "cand")
    _check_diag_schema(rm["diag"], "ref")
    if tuple(cd) != tuple(rd):
        raise ScorerSchemaError('Diagnostic key identity/order differs')
    for key in cd:
        if key not in ('native_port_inventory_v1','vol_audit','gap_bbl','head_overflow_bbl','event_intervals','shutin_string_slurry_m') and cd[key] != rd[key]:
            raise ScorerSchemaError('Diagnostic policy/event identity differs: '+key)
    if 'event_intervals' in cd:
        ce,re = cd['event_intervals'],rd['event_intervals']
        if ce[0] != 'tuple' or re[0] != 'tuple' or len(ce[1]) != len(re[1]):
            raise ScorerSchemaError('Event interval layout differs')
        for fields,events in ((cm,ce),(rm,re)):
            qi,qo = _rate_grid(fields)
            if len(events[1]) != len(qi):
                raise ScorerSchemaError('Event/grid coverage differs')
            for i,event in enumerate(events[1]):
                if event[0] != 'tuple' or len(event[1]) != 7:
                    raise ScorerSchemaError('Event interval row layout')
                if _f(event[1][4]) != qi[i] or _f(event[1][5]) != qo[i]:
                    raise ScorerSchemaError('Event rate not bound to own raw grid')
        # Qout is the same already-scored physical channel, not an exact
        # changed-method invariant. Every other event field remains exact.
        for c,r in zip(ce[1],re[1]):
            if c[1][:5] != r[1][:5] or c[1][6] != r[1][6]:
                raise ScorerSchemaError('Event chronology/fluid/regime differs')
    cva,rva = _vol_audit(cd),_vol_audit(rd)
    if tuple(cva) != tuple(rva):
        raise ScorerSchemaError('Volume audit key identity/order differs')
    for key in cva:
        if type(cva[key]) is not type(rva[key]) or (isinstance(cva[key],dict) and tuple(cva[key]) != tuple(rva[key])):
            raise ScorerSchemaError('Volume audit branch identity/order differs')

    res = {"pair": pair_label, "gates": {}, "m4_diagnostic": {}}
    res['scope'] = 'APPROVED_CHANNEL_AND_PORT_POLICY_NOT_FIELD_QUALIFICATION'
    # This is a geometry-derived length diagnostic, not transport bbl. Do not
    # invent a new length tolerance or hide its literal changed-method delta.
    # Same-method exact mode below still compares the complete typed tree.
    if 'shutin_string_slurry_m' in cd:
        cv,rv = _f(cd['shutin_string_slurry_m']),_f(rd['shutin_string_slurry_m'])
        if cv < 0 or rv < 0:
            raise ScorerSchemaError('Negative shut-in slurry length')
        res['diagnostic_length'] = {'reference_m':rv,'candidate_m':cv,
            'signed_delta_m':cv-rv,'literal_equal':cd['shutin_string_slurry_m']==rd['shutin_string_slurry_m'],
            'independent_geometry_qualification':'NOT_EVALUATED'}
    res['channels'] = _channel_metrics(cm, rm)
    res['gates']['channels_and_exact_grid'] = all(v['pass'] for v in res['channels'].values())
    if expect_exact:
        res['gates']['same_method_exact'] = cand_tree == ref_tree

    # ---------- exact row/identity structure (paired) ----------
    ci, cr, ce, cf = _snapshots(cd["native_port_inventory_v1"])
    ri, rr, re_, rf = _snapshots(rd["native_port_inventory_v1"])
    crows, rrows = _rows_decomp(cr), _rows_decomp(rr)
    res["rows"] = {"cand": len(crows), "ref": len(rrows)}
    identity_fail = []
    if len(crows) != len(rrows):
        identity_fail.append("row_count")
    for c_row, r_row in zip(crows, rrows):
        if (c_row["t0"] != r_row["t0"] or c_row["t1"] != r_row["t1"]
                or c_row["dt"] != r_row["dt"]
                or c_row["branch"] != r_row["branch"]
                or c_row["fl_in"] != r_row["fl_in"]):
            identity_fail.append(f"row{c_row['idx']}_identity")
            if len(identity_fail) >= 5:
                break
    res["gates"]["row_identity_exact"] = not identity_fail
    res["row_identity_fail"] = identity_fail[:5]

    # ---------- duplicate aggregation evidence ----------
    dup_log = []
    for side, rows in (("cand", crows), ("ref", rrows)):
        for row in rows:
            aggregate_tokens(row["inj"], dup_log, f"{side}.inj[{row['idx']}]")
            for ek in EXIT_KINDS:
                aggregate_tokens(row["exits"].get(ek, []),
                                 dup_log, f"{side}.{ek}[{row['idx']}]")
    res["structural_order_log_entries"] = len(dup_log)
    res['structural_order_sha256'] = sha(json.dumps(dup_log,separators=(',',':')).encode())

    # ---------- M1: per-step rate*dt reconciliation + per-branch leak ----
    # Verified channel semantics: injected tokens == q_in[i]*dt and exit
    # tokens == q_out[i]*dt (bbl/min * min), bit-exact on the archived
    # corpus.  Reconciled independently per side, per row (rate*dt check).
    cqin, cqout = _rate_grid(cm)
    rqin, rqout = _rate_grid(rm)
    m1 = {"cand": {"checked": 0, "violations": []},
          "ref": {"checked": 0, "violations": []}}
    for side, rows, qin, qout in (("cand", crows, cqin, cqout),
                                  ("ref", rrows, rqin, rqout)):
        for row in rows:
            if row['dt'] != row['t1']-row['t0'] or row['dt']<0:
                m1[side]['violations'].append({'row':row['idx'],'kind':'invalid_duration','abs':abs(row['dt'])})
            if row['dt']==0 and any(v!=0 for tokens in (row['inj'],*row['exits'].values()) for name,v in tokens):
                m1[side]['violations'].append({'row':row['idx'],'kind':'terminal_transport','abs':sum(abs(v) for tokens in (row['inj'],*row['exits'].values()) for name,v in tokens)})
            inj_total = sum(aggregate_tokens(
                row["inj"], [], f"m1.{side}[{row['idx']}].inj").values())
            exit_total = sum(
                sum(aggregate_tokens(row["exits"].get(ek, []),
                                     [], f"m1.{side}[{row['idx']}].{ek}"
                                     ).values()) for ek in EXIT_KINDS)
            want_in = qin[row["idx"]] * row["dt"]
            want_out = qout[row["idx"]] * row["dt"]
            m1[side]["checked"] += 1
            for what, got, want in (("injected", inj_total, want_in),
                                    ("exits", exit_total, want_out)):
                if abs(got - want) > M1_TOL:
                    m1[side]["violations"].append({
                        "row": row["idx"], "kind": what, "tokens_bbl": got,
                        "rate_dt_bbl": want, "abs": abs(got - want)})
    va_c, va_r = _vol_audit(cd), _vol_audit(rd)
    leak_fail = []
    for side, va in (("cand", va_c), ("ref", va_r)):
        for field in ('leak_bbl','dres_pipe_bbl'):
            if field not in va or not isinstance(va[field],dict):
                leak_fail.append(f'{side}.missing_{field}')
                continue
            for branch,value in va[field].items():
                if abs(value)>LEAK_BOUND:
                    leak_fail.append(f'{side}.{field}.{branch}={value!r}')
    res["m1"] = {k: {"checked": v["checked"],
                     "n_violations": len(v["violations"]),
                     "violations": v["violations"][:5]}
                 for k, v in m1.items()}
    res["m1"]["max_abs_residual_bbl"] = max(
        [max((v["abs"] for v in m1[s]["violations"]), default=0.0)
         for s in ("cand", "ref")])
    res["gates"]["m1_rate_dt"] = all(
        len(m1[s]["violations"]) == 0 for s in ("cand", "ref"))
    res["native_leak_fail"] = leak_fail
    res["gates"]["per_branch_leak_bound"] = not leak_fail

    # ---------- streams: M3 leaves + M2 prefix/terminal + M4 sums --------
    streams = OrderedDict()
    leaf_events = []
    for i in range(min(len(crows), len(rrows))):
        crow, rrow = crows[i], rrows[i]
        c_inj = aggregate_tokens(crow["inj"], [], f"p.cand.inj{i}")
        r_inj = aggregate_tokens(rrow["inj"], [], f"p.ref.inj{i}")
        for fname in sorted(set(c_inj) | set(r_inj)):
            key = ("injected", fname)
            st = streams.setdefault(key, _new_stream())
            rv, cv = r_inj.get(fname, 0.0), c_inj.get(fname, 0.0)
            _leaf(st, rv, cv, i, leaf_events, key)
        for ek in EXIT_KINDS:
            c_toks = aggregate_tokens(crow["exits"].get(ek, []),
                                      [], f"p.cand.{ek}{i}")
            r_toks = aggregate_tokens(rrow["exits"].get(ek, []),
                                      [], f"p.ref.{ek}{i}")
            for fname in sorted(set(c_toks) | set(r_toks)):
                key = (ek, fname)
                st = streams.setdefault(key, _new_stream())
                rv, cv = r_toks.get(fname, 0.0), c_toks.get(fname, 0.0)
                _leaf(st, rv, cv, i, leaf_events, key)

    stream_rows = {}
    m2_fail, m3_oop, zero_ref = [], [], []
    for key, st in streams.items():
        name = ".".join(str(x) for x in key)
        signed_total = st["ref_cum"]
        denom = max(M2_FLOOR, 0.01 * abs(signed_total))
        prefix_ok = st["prefix_max"] <= denom
        term_err = abs(st["ref_cum"] - st["cand_cum"])
        term_ok = term_err <= denom
        stream_rows[name] = {
            "ref_signed_total_bbl": st["ref_cum"],
            "cand_signed_total_bbl": st["cand_cum"],
            "terminal_abs_err_bbl": term_err,
            "prefix_max_abs_bbl": st["prefix_max"],
            "leaves": st["leaves"],
            "absolute_error_bbl": st["absolute_error"],
            "m2_pass": prefix_ok and term_ok,
            "m4_abs_sum_ref_bbl": st["ref_abs"],
            "m4_abs_sum_cand_bbl": st["cand_abs"],
        }
        if not (prefix_ok and term_ok):
            m2_fail.append(name)
        for z in st["zero_ref_nonzero"]:
            # zero-ref->nonzero allowed only at true stream start/stop with
            # terminal agreement; otherwise a violation
            indices = st['reference_nonzero_rows']
            at_boundary = bool(indices) and z['row'] in reference_boundaries(indices) and term_ok
            rec = {"stream": name, **z, "at_boundary": at_boundary}
            zero_ref.append(rec)
            if not at_boundary:
                m3_oop.append(rec)
    res["streams"] = stream_rows
    res["m2_fail_streams"] = m2_fail
    res["gates"]["m2_prefix_terminal"] = not m2_fail
    res["zero_ref_nonzero_events"] = zero_ref[:20]
    res["gates"]["m3_zero_ref_boundary_only"] = all(
        z["at_boundary"] for z in zero_ref)

    # M3 out-of-policy leaves (excluding zero-ref handled above)
    for ev in leaf_events:
        if ev["cls"] == "out_of_policy":
            m3_oop.append({"stream": ".".join(ev["key"]), **ev})
    res["m3_out_of_policy_leaves"] = m3_oop[:20]
    res["m3_out_of_policy_count"] = len(m3_oop)
    res["gates"]["m3_per_leaf"] = len(m3_oop) == 0

    # ---------- all-step stock + snapshots (M2 stock prefix/terminal) ----
    # v1.3 M2 semantics: per compartment stock, max absolute PREFIX error
    # over ALL rows/snapshots and TERMINAL error <= max(1e-4 bbl, 1% of
    # that compartment's signed reference total).  Every row's gap stock is
    # compared (all-step, never accumulated as throughput).
    stock = {}
    gap_diffs = []
    for i in range(min(len(crows), len(rrows))):
        d = abs(crows[i]["gap"] - rrows[i]["gap"])
        gap_diffs.append(d)
        stock[f"gap.row{i}"] = {"ref": rrows[i]["gap"], "cand": crows[i]["gap"],
                                "abs_bbl": d}
    gap_prefix_max = max(gap_diffs, default=0.0)
    # Owner-approved transient gap stock scale; terminal is checked separately.
    ref_gap_scale = max((abs(r["gap"]) for r in rrows), default=0.0)
    gap_denom = max(M2_FLOOR, 0.01 * ref_gap_scale)
    gap_terminal = gap_diffs[-1] if gap_diffs else 0.0
    stock_fail = []
    terminal_allowance = max(M2_FLOOR, .01 * abs(rrows[-1]["gap"]))
    if gap_prefix_max > gap_denom or gap_terminal > terminal_allowance:
        stock_fail.append("gap.compartment")
    res["stock_all_steps_checked"] = len(stock)
    res["stock_gap_prefix_max_bbl"] = gap_prefix_max
    res["stock_gap_terminal_bbl"] = gap_terminal
    res["stock_gap_denominator_bbl"] = gap_denom
    res["stock_gap_scale_used"] = "peak_abs_gap_reference"
    res["stock_max_row_diff_bbl"] = max(gap_diffs, default=0.0)
    res["stock_fail_steps"] = stock_fail

    snap_fail = []
    for label, cp, rp in (("initial", ci, ri), ("pump_end", ce, re_),
                          ("final", cf, rf)):
        csn, rsn = _snap_decomp(cp), _snap_decomp(rp)
        if csn[0] != rsn[0]:
            snap_fail.append(f"{label}.when")
        for comp_idx, comp in ((1, "pipe"), (2, "ann")):
            cmap = aggregate_tokens(csn[comp_idx], [], label+comp)
            rmap = aggregate_tokens(rsn[comp_idx], [], label+comp)
            if tuple(cmap) != tuple(rmap):
                snap_fail.append(f'{label}.{comp}.fluid_order')
            comp_ref_total = sum(rmap.values())
            comp_denom = max(M2_FLOOR, 0.01 * abs(comp_ref_total))
            comp_prefix = 0.0
            for n in sorted(set(cmap) | set(rmap)):
                rv, cv = rmap.get(n, 0.0), cmap.get(n, 0.0)
                d = abs(cv - rv)
                comp_prefix = max(comp_prefix, d)
                if d > comp_denom:
                    snap_fail.append(f"{label}.{comp}.{n}")
            res.setdefault('stock_pointwise', {}).update({f'{label}.{comp}.{name}':
                {'ref':rmap.get(name,0.),'cand':cmap.get(name,0.),'signed_delta':cmap.get(name,0.)-rmap.get(name,0.)}
                for name in set(cmap)|set(rmap)})
            res.setdefault("snapshot_prefix", {})[f"{label}.{comp}"] = \
                {"prefix_max_bbl": comp_prefix, "denominator_bbl": comp_denom,
                 "ref_total_bbl": comp_ref_total}
        if abs(csn[3] - rsn[3]) > max(M2_FLOOR, 0.01 * abs(rsn[3])):
            snap_fail.append(f"{label}.gap")
    res["snapshot_fail"] = snap_fail[:10]
    res["gates"]["stock_m2_prefix_terminal"] = not stock_fail and not snap_fail

    # ---------- own balance: qi - qo vs delta inventory (both sides) -----
    # qi - qo == (inventory_final - inventory_initial) within the leak bound
    own_fail = []
    for side, va, tree, dd_ in (("cand", va_c, cand_tree, cd),
                                ("ref", va_r, ref_tree, rd)):
        qi, qo = va.get("qi_tot"), va.get("qo_tot")
        if qi is None or qo is None:
            own_fail.append(f"{side}.missing_qi_qo")
            continue
        npi = dd_["native_port_inventory_v1"]
        _i0, _r0, _p0, _f0 = _snapshots(npi)
        inv_init = _inventory_total(_i0)
        inv_final = _inventory_total(_f0)
        resid = abs((qi - qo) - (inv_final - inv_init))
        if resid > LEAK_BOUND:
            own_fail.append(f"{side}.balance_resid={resid!r}")
    res["gates"]["own_balance_qi_qo"] = not own_fail
    res["own_balance_fail"] = own_fail

    # ---------- M4 diagnostic (never gated) ----------
    res["m4_diagnostic"] = {
        "abs_sums_by_stream_bbl": {n: {"ref": r["m4_abs_sum_ref_bbl"],
                                       "cand": r["m4_abs_sum_cand_bbl"]}
                                   for n, r in stream_rows.items()},
        "total_abs_sum_ref_bbl": sum(r["m4_abs_sum_ref_bbl"]
                                     for r in stream_rows.values()),
        "total_abs_sum_cand_bbl": sum(r["m4_abs_sum_cand_bbl"]
                                      for r in stream_rows.values()),
        "sum_absolute_differences_by_stream": {k:r["absolute_error_bbl"] for k,r in stream_rows.items()},
        'stock_error_sum_DIAGNOSTIC_NOT_THROUGHPUT':{
            'gap':sum(gap_diffs),
            'snapshots':{k:abs(v['signed_delta']) for k,v in res['stock_pointwise'].items()}},
        'gap_signed_terminal':crows[-1]['gap']-rrows[-1]['gap'],
        'gap_max_error_row':gap_diffs.index(gap_prefix_max) if gap_diffs else None,
        "note": "M4 raw magnitude sums are DIAGNOSTIC; never gated, never netted",
    }

    # ---------- verdict ----------
    res["verdict"] = "PASS" if all(res["gates"].values()) else "FAIL"
    res["failed_gates"] = [k for k, ok in res["gates"].items() if not ok]
    return res


def _row_exit(rows, idx, ek):
    if idx >= len(rows):
        return []
    return rows[idx]["exits"].get(ek, [])


def _new_stream():
    return {"ref_cum": 0.0, "cand_cum": 0.0, "ref_abs": 0.0, "cand_abs": 0.0,
            "prefix_max": 0.0, "absolute_error": 0.0, "leaves": 0, "zero_ref_nonzero": [],
            "boundary_rows": set(), "seen_nonzero": False, "reference_nonzero_rows": set()}


def _leaf(st, rv, cv, i, leaf_events, key):
    if rv == cv == 0.0 and math.copysign(1.,rv) != math.copysign(1.,cv):
        raise ScorerSchemaError('Signed zero transport mismatch')
    st["leaves"] += 1
    st["ref_cum"] += rv
    st["cand_cum"] += cv
    st["ref_abs"] += abs(rv)
    st["cand_abs"] += abs(cv)
    st["prefix_max"] = max(st["prefix_max"],
                           abs(st["ref_cum"] - st["cand_cum"]))
    d = abs(cv - rv)
    st["absolute_error"] += d
    if rv == 0.0 and cv != 0.0:
        st["zero_ref_nonzero"].append({"row": i, "ref": rv, "cand": cv,
                                       "abs_bbl": d})
        if not st["seen_nonzero"]:
            st["boundary_rows"].add(i)
        leaf_events.append({"key": key, "row": i, "cls": "zero_ref",
                            "ref": rv, "cand": cv, "abs_bbl": d})
        return
    if rv != 0.0:
        st['reference_nonzero_rows'].add(i)
        st["seen_nonzero"] = True
    if d <= M3_FLOOR:
        leaf_events.append({"key": key, "row": i, "cls": "rounding_residual",
                            "ref": rv, "cand": cv, "abs_bbl": d})
    elif d / max(abs(st["ref_cum"]), 1e-12) <= 0.01:
        leaf_events.append({"key": key, "row": i, "cls": "in_policy_M3",
                            "ref": rv, "cand": cv, "abs_bbl": d})
    else:
        leaf_events.append({"key": key, "row": i, "cls": "out_of_policy",
                            "ref": rv, "cand": cv, "abs_bbl": d})


def _inventory_total(npi):
    """(pipe+ann+gap) total volume of ONE stock snapshot prim."""
    _when, pipe, ann, gap = _snap_decomp(npi)
    return sum(v for _n, v in pipe) + sum(v for _n, v in ann) + gap



def _finite_tree(node):
    if isinstance(node, (tuple,list)):
        if node and node[0] == 'float':
            value = float.fromhex(node[1])
            if not math.isfinite(value):
                raise ScorerSchemaError('Nonfinite numerical primitive')
        elif node and node[0] == 'array':
            import numpy as np
            a = np.frombuffer(bytes.fromhex(node[3]), dtype=node[1])
            if a.dtype.kind in 'fc' and not np.isfinite(a).all():
                raise ScorerSchemaError('Nonfinite numerical array')
        for child in node:
            _finite_tree(child)


def approved_f41_exception(result, candidate_path, reference_path):
    candidate = gzip.decompress(Path(candidate_path).read_bytes())
    reference = gzip.decompress(Path(reference_path).read_bytes())
    if (sha(reference),sha(candidate)) != (
        '541321d84069a5d963b061fdf52fc68b22b18fcc8cee9f47472bccf27a79dc7c',
        '517e2c2e5091dec922e4ae518b0db563302057a0c8a9c8d67e13263207401e73'):
        return False
    expected = [(11817,.009578653696865197,.010186889068726224),
                (11818,.007685565089739693,.007077329714211933)]
    leaves = result['m3_out_of_policy_leaves']
    return (result['failed_gates']==['m3_per_leaf'] and len(leaves)==2
            and all(ev['stream']=='ANNULAR_MOUTH.Scavenger' and
                    (ev['row'],ev['ref'],ev['cand'])==want
                    for ev,want in zip(leaves,expected)))


ROOT_FIELDS = ('t','whp','pump','hydro','dyn','q_in','q_out','t_atcp','t_eod','t_marker',
               't_freefall_start','t_freefall_end','final_hydro_kpsi','hydro0_kpsi',
               't_shutin','whp_final_psi','bottom_shutin_psi','diag')

def _unique_object(pairs):
    result = {}
    for key,value in pairs:
        if key in result: raise ScorerSchemaError('Duplicate JSON key')
        result[key] = value
    return result

def _validate_raw(p, root=False):
    import numpy as np
    if not isinstance(p,(tuple,list)) or not p or not isinstance(p[0],str):
        raise ScorerSchemaError('Malformed primitive')
    tag = p[0]
    if root or tag=='dataclass':
        if len(p)!=3 or (p[1] if tag=='dataclass' else p[0]+'.'+p[1])!='cfw128_er03_event_aligned_vertical.SimResult':
            raise ScorerSchemaError('Wrong root class')
        if tuple(f[0] for f in p[2]) != ROOT_FIELDS:
            raise ScorerSchemaError('Root field identity/order differs')
        for name,value in p[2]: _validate_raw(value)
    elif tag in ('array','ndarray'):
        if len(p)!=4 or not isinstance(p[2],list) or any(type(d)is not int or d<0 for d in p[2]):
            raise ScorerSchemaError('Array layout')
        dtype=np.dtype(p[1]); data=bytes.fromhex(p[3])
        if dtype.hasobject or dtype.kind not in 'fiu' or len(data)!=math.prod(p[2])*dtype.itemsize:
            raise ScorerSchemaError('Array dtype/shape/bytes')
    elif tag in ('str','float','int','bool'):
        if len(p)!=2: raise ScorerSchemaError('Scalar layout')
        wanted={'str':str,'float':str,'int':int,'bool':bool}[tag]
        if type(p[1]) is not wanted: raise ScorerSchemaError('Scalar type')
        if tag=='float' and not math.isfinite(float.fromhex(p[1])):raise ScorerSchemaError('Nonfinite scalar')
    elif tag in ('None','NoneType'):
        if len(p) not in (1,2) or (len(p)==2 and p[1] is not None):raise ScorerSchemaError('None layout')
    elif tag in ('tuple','list'):
        if len(p)!=2 or not isinstance(p[1],list):raise ScorerSchemaError('Sequence layout')
        for child in p[1]:_validate_raw(child)
    elif tag=='dict':
        if len(p)!=2:raise ScorerSchemaError('Dict layout')
        pairs = p[1].items() if isinstance(p[1],dict) else p[1]
        seen=set()
        for k,v in pairs:
            key=json.dumps(['str',k] if isinstance(k,str) else k,sort_keys=True)
            if key in seen:raise ScorerSchemaError('Duplicate typed key')
            seen.add(key)
            if not isinstance(k,str):_validate_raw(k)
            _validate_raw(v)
    else:raise ScorerSchemaError('Unknown primitive tag '+tag)

def _channel_metrics(candidate, reference):
    import numpy as np
    result={}
    for name in ('t','q_in','t_atcp','t_eod','t_marker','t_freefall_start','t_freefall_end','t_shutin'):
        result[name]={'pass':candidate[name]==reference[name], 'policy':'EXACT'}
    for name,scale,allow,factor in [('whp',1.,.05,1000.),('pump',1.,.05,1000.),
                                   ('hydro',1.,.005,1000.),('dyn',10.,.25,1000.),('q_out',.05,.02,1.)]:
        c,r=candidate[name],reference[name]
        if c[:3]!=r[:3]:raise ScorerSchemaError('Channel type/dtype/shape differs')
        ca=np.frombuffer(bytes.fromhex(c[3]),dtype=c[1])*factor
        ra=np.frombuffer(bytes.fromhex(r[3]),dtype=r[1])*factor
        if np.any((ca==0)&(ra==0)&(np.signbit(ca)!=np.signbit(ra))):
            raise ScorerSchemaError('Signed zero mismatch')
        delta=np.abs(ca-ra);bound=np.where(np.abs(ra)<=scale,allow,.01*np.abs(ra))
        result[name]={'pass':bool(np.all(delta<=bound)), 'max_abs':float(delta.max(initial=0.)),
                      'literal_one_percent_violations':int(np.sum(delta>.01*np.abs(ra))),
                      'zero_transitions':int(np.sum((ra==0)&(ca!=0)))}
    for side, fields in (('candidate',candidate),('reference',reference)):
        hydro=TC.decode_prim(fields['hydro'])
        result[side+'_hydro_summary']={'pass':(_f(fields['final_hydro_kpsi'])==float(hydro[-1])
                                             and _f(fields['hydro0_kpsi'])==float(hydro[0])),
                                      'policy':'EXACT_PRODUCER_BINDING'}
    result['bottom_shutin_psi']={'pass':candidate['bottom_shutin_psi']==reference['bottom_shutin_psi'],
                                 'policy':'EXACT_INPUT_TARGET'}
    c,r=candidate['whp_final_psi'],reference['whp_final_psi']
    if c[0]=='None' or r[0]=='None':
        result['whp_final_psi']={'pass':c==r,'policy':'EXACT_PRESENCE'}
    else:
        cv,rv=_f(c),_f(r)
        result['whp_final_psi']={'pass':abs(cv-rv)<= (.05 if abs(rv)<=1 else .01*abs(rv)),
                                 'policy':'APPROVED_WHP_QUANTITY'}
    return result


def reference_boundaries(nonzero_indices):
    return {i+delta for i in nonzero_indices for delta in (-1,1)
            if i+delta>=0 and i+delta not in nonzero_indices}
