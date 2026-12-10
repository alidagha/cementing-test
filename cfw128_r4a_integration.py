"""Compiled-only R4A method; frozen engine remains an explicit reference authority."""
import collections
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import importlib.metadata
import importlib
import math
from pathlib import Path
import platform
import sys
import cfw128_er03_event_aligned_vertical as v
from cfw128_er03_event_aligned_vertical import fric_pipe_hb, fric_slot_hb, fric_pipe_pl, fric_pipe_bingham, fric_slot_bingham
from cfw128_method_context import current_method_context, method_context, RuntimeUnavailable, MethodIntegrityError, MethodInability

dv = v
EN2_SHA256 = '2f504058825ed746ee03c4417a6aba0fee86f8e759ad84aaf0bc1e20ef92a1f9'
POLICY = 'R4A_COMPILED_ONLY_V1'
_FLUID_ATTRS = ('rho_ppg','mu_p_cp','tau_y','n_pl','K_pl','gel_pa','frictionless_fluid')
_MISS = object()
_FRIC_CAP, _PLAN_CAP, _SPANS_CAP, _SNAP_CAP = 65536,4096,65536,2048
_CROSS_ENTRIES_CAP, _CROSS_FLUIDS_CAP = 4096,64
_FRIC_ZERO, _FRIC_HB, _FRIC_PL, _FRIC_BINGHAM = 0,1,2,3
SEED_SCOPE_HI = 100.0
_orig_fdm = v._seg_fdm_frozen
_orig_cross = v._seg_cross_re_frozen
_orig_cross_sched = v._seg_cross_re_scheduled_frozen
_orig_fric_col = v._fric_col_pa_frozen
_orig_spans = v.Channel._spans_frozen

def _attr_vals(fl):
    return tuple(getattr(fl, a) for a in _FLUID_ATTRS)

def _attrs_equal(cur, ref):
    # Verbatim R4A S4 comparison (signed-zero observable, NaN != NaN).
    for a, b in zip(cur, ref):
        if a != b:
            return False
        if a == 0.0 and b == 0.0:
            if math.copysign(1.0, a) != math.copysign(1.0, b):
                return False
    return True

class RunContext:
    """Per-thread/per-run owner of every prototype cache and counter.

    Ownership and lifetime (AR03, documented honestly):
    - `fluid_snap` / `chan_state`: bounded OrderedDicts (cap 2048 each);
      entries hold a STRONG reference to the snapshotted object, so an id
      cannot be recycled while its snapshot lives.  Eviction drops the
      strong reference; a later re-sight of the same id with a different
      live object cannot be distinguished from a same-object re-sight, so
      the ABA fix (A3) advances the generation on EVERY re-sight without a
      live snapshot (false-MISS safe).
    - Snapshot/generation maps are independently capped at 2048. A job-local
      monotonic generation prevents ABA when either map independently evicts.
    - `cross`: bounded job-owned crossing memo (A8): OrderedDict of
      ((fluid_id, key) -> value) capped at 4096 entries (FIFO eviction) and
      64 distinct fluids; strong object references live in `cross_objs` and
      are dropped when the fluid's last entry ages out or at context end.
      Nothing numerical is stored on engine objects. Exact q_hint is included;
      the research seed-independent optimization is deliberately not assumed.
    - `memo`/`fric_c`/`spans_c`/`fdm`/`solve`: per-job counters and bounded
      caches (`fric` cap 65536, `plan` cap 4096, `spans` cap 65536) with
      strong channel references in every entry tuple.
    - `route`: the job's single numerical method for this attempt.
    """

    __slots__ = ("route", "fric", "plan", "spans_cache", "chan_state",
                 "fluid_snap", "fluid_gen", "chan_gen", "cross", "cross_objs",
                 "solve_counts", "fric_c", "spans_c", "fdm", "memo", "livecheck",
                 "ev", "restarts", "generation", "hb")

    def __init__(self, route):
        self.route = route
        self.fric = collections.OrderedDict()
        self.plan = collections.OrderedDict()
        self.spans_cache = collections.OrderedDict()
        self.chan_state = collections.OrderedDict()
        self.fluid_snap = collections.OrderedDict()
        self.fluid_gen = collections.OrderedDict()
        self.chan_gen = collections.OrderedDict()
        self.cross = collections.OrderedDict()
        self.cross_objs = collections.OrderedDict()
        self.solve_counts = {"admitted": 0, "fallback_input": 0, "no_bracket": 0,
                      "brent_valueerror": 0, "brent_runtimeerror": 0,
                      "brent_overflow": 0, "integrity": 0, "zde": 0,
                      "exp_overflow": 0, "compiled_runtime_failure": 0,
                      "nan_evidence": []}
        self.fric_c = {"calls": 0, "hits": 0, "mutations": 0, "stores": 0,
                       "evictions": 0, "bypass": 0}
        self.spans_c = {"calls": 0, "hits": 0, "mutations": 0, "stores": 0,
                        "evictions": 0, "copies": 0, "bypass": 0}
        self.fdm = {"calls": 0}
        self.memo = {"install": 0, "hit": 0, "miss": 0, "bypass_seed": 0,
                     "cache_error": 0, "livecheck_mismatch": 0}
        self.livecheck = False
        self.ev = []
        self.restarts = []
        self.generation = 0
        self.hb = collections.OrderedDict()

    def note(self, kind, detail):
        if len(self.ev) < 200:
            self.ev.append((kind, detail))

def _ctx():
    return current_method_context()

def seg_fdm_dispatch(remr, n_eff):
    c = _ctx()
    if c is None or c.route == "frozen":
        # A4/AR03: no live candidate context -> genuine original exactly once.
        return _orig_fdm(remr, n_eff)
    c.fdm["calls"] += 1
    c1 = 4.0 / n_eff ** 0.75
    e1 = 1.0 - n_eff / 2.0
    c2 = 0.4 / n_eff ** 1.2
    f = 0.005
    for _ in range(80):
        rhs = c1 * math.log10(max(remr * f ** e1, 1e-12)) - c2
        f_new = 1.0 / (rhs * rhs)
        f = 0.5 * f + 0.5 * f_new
    return f

def _in_seed_scope(q_hint):
    return type(q_hint) is float and math.isfinite(q_hint) \
        and q_hint <= SEED_SCOPE_HI

def _key(fl, kind, dims, n, K, ty, lo, hi):
    return (kind,) + tuple(d.hex() for d in dims) + \
        (n.hex(), K.hex(), ty.hex(), lo.hex(), hi.hex(), fl._rho.hex())

def _cross_store(c, fl, ckey, val):
    """Bounded job-owned crossing cache store (A8/AR03).  Strong reference
    held in `cross_objs` so the fluid cannot be recycled while any of its
    cached entries lives; FIFO eviction bounds both maps."""
    try:
        if (id(fl), ckey) not in c.cross and id(fl) not in c.cross_objs \
                and len(c.cross_objs) >= _CROSS_FLUIDS_CAP:
            drop_fid, _drop_fl = c.cross_objs.popitem(last=False)
            stale = [k for k in c.cross if k[0] == drop_fid]
            for k in stale:
                del c.cross[k]
        if len(c.cross) >= _CROSS_ENTRIES_CAP:
            c.cross.popitem(last=False)
        c.cross[(id(fl), ckey)] = val
        c.cross_objs[id(fl)] = fl
    except Exception:
        c.memo["cache_error"] += 1
        raise

def seg_cross_memo(fl, kind, dims, n, K, ty, lo, hi, q_hint):
    c = _ctx()
    if c is None or c.route == "frozen":
        return _orig_cross(fl, kind, dims, n, K, ty, lo, hi, q_hint)
    if not _in_seed_scope(q_hint):
        c.memo["bypass_seed"] += 1
        return _orig_cross(fl, kind, dims, n, K, ty, lo, hi, q_hint)
    ckey = _key(fl, kind, dims, n, K, ty, lo, hi) + (q_hint.hex(),)
    val = c.cross.get((id(fl), ckey), _MISS)
    if val is not _MISS:
        c.memo["hit"] += 1
        if c.livecheck:
            ref = _orig_cross(fl, kind, dims, n, K, ty, lo, hi, q_hint)
            if type(ref) is not float or type(val) is not float \
                    or ref.hex() != val.hex():
                c.memo["livecheck_mismatch"] += 1
                c.note("livecheck_mismatch", (kind, ckey[:2]))
                # A8: never return the stale cached value.
                _cross_store(c, fl, ckey, ref)
                return ref
        return val
    c.memo["miss"] += 1
    val = _orig_cross(fl, kind, dims, n, K, ty, lo, hi, q_hint)
    _cross_store(c, fl, ckey, val)
    return val

def seg_cross_sched_memo(fl, dims, n, K, ty, lo, hi, q_hint):
    c = _ctx()
    if c is None or c.route == "frozen":
        return _orig_cross_sched(fl, dims, n, K, ty, lo, hi, q_hint)
    if not _in_seed_scope(q_hint):
        c.memo["bypass_seed"] += 1
        return _orig_cross_sched(fl, dims, n, K, ty, lo, hi, q_hint)
    ckey = _key(fl, "slot_scheduled", dims, n, K, ty, lo, hi) + (q_hint.hex(),)
    val = c.cross.get((id(fl), ckey), _MISS)
    if val is not _MISS:
        c.memo["hit"] += 1
        if c.livecheck:
            ref = _orig_cross_sched(fl, dims, n, K, ty, lo, hi, q_hint)
            if type(ref) is not float or type(val) is not float \
                    or ref.hex() != val.hex():
                c.memo["livecheck_mismatch"] += 1
                c.note("livecheck_mismatch", ("slot_scheduled", ckey[:2]))
                _cross_store(c, fl, ckey, ref)
                return ref
        return val
    c.memo["miss"] += 1
    val = _orig_cross_sched(fl, dims, n, K, ty, lo, hi, q_hint)
    _cross_store(c, fl, ckey, val)
    return val

def _touch(odct, key, val, cap):
    odct[key] = val
    while len(odct) > cap:
        odct.popitem(last=False)

def _fluid_sig(c, fluids, names):
    """Identity+generation signature for the referenced fluids, with per-call
    attribute validation against the first-sight snapshot (verbatim R4A S4
    plus the A3 ABA fix: an id re-sighted without a live snapshot ALWAYS
    advances the generation.  The recycled-id case would otherwise inherit
    the previous object's generation and produce a stale fric/plan hit for
    different physics.  A needless bump (same object, snapshot merely
    evicted) only costs recomputation; safety before hit rate."""
    sig = []
    for nm in names:
        if nm not in fluids:
            return None
        fl = fluids[nm]
        fid = id(fl)
        snap = c.fluid_snap.get(fid)
        if snap is None or snap[0] is not fl or fid not in c.fluid_gen:
            _touch(c.fluid_snap, fid, (fl, _attr_vals(fl)), _SNAP_CAP)
            # A3 ABA fix: a seen id without a live snapshot is a new witness.
            if fid in c.fluid_gen:
                c.generation += 1
                _touch(c.fluid_gen, fid, c.generation, _SNAP_CAP)
                c.note("fluid_resight_no_snapshot", (nm, fid))
            else:
                c.generation += 1
                _touch(c.fluid_gen, fid, c.generation, _SNAP_CAP)
        else:
            cur = _attr_vals(fl)
            if not _attrs_equal(cur, snap[1]):
                c.generation += 1
                _touch(c.fluid_gen, fid, c.generation, _SNAP_CAP)
                c.fric_c["mutations"] += 1
                c.note("fluid_mutation", (nm, fid))
                _touch(c.fluid_snap, fid, (fl, cur), _SNAP_CAP)
        sig.append((fid, c.fluid_gen.get(fid, 0)))
    return tuple(sig)

def _chan_check(c, chan):
    """Channel validation -> generation (verbatim R4A S4, with the same ABA
    discipline as fluids for a re-sighted id without a live snapshot)."""
    fid = id(chan)
    st = c.chan_state.get(fid)
    sec_ids = tuple(map(id, chan.sections))
    if st is None or st[0] is not chan or fid not in c.chan_gen:
        _touch(c.chan_state, fid, (chan, sec_ids), _SNAP_CAP)
        if fid in c.chan_gen:
            c.generation += 1
            _touch(c.chan_gen, fid, c.generation, _SNAP_CAP)
            c.note("chan_resight_no_snapshot", fid)
        else:
            c.generation += 1
            _touch(c.chan_gen, fid, c.generation, _SNAP_CAP)
        return c.chan_gen[fid]
    if sec_ids != st[1]:
        c.generation += 1
        _touch(c.chan_gen, fid, c.generation, _SNAP_CAP)
        c.chan_state[fid] = (chan, sec_ids)
        c.note("chan_sections_changed", fid)
        return c.chan_gen[fid]
    return c.chan_gen[fid]

def _col_sig(col):
    return tuple((nm, vl) for nm, vl in col)

def fric_col_memo(col, v_or_chan, q_m3s, fluids, geom, is_pipe,
                  lam_alpha=1.0):
    c = _ctx()
    if c is None or c.route == "frozen":
        return _orig_fric_col(col, v_or_chan, q_m3s, fluids, geom, is_pipe,
                              lam_alpha)
    c.fric_c["calls"] += 1
    if not (type(q_m3s) is float and math.isfinite(q_m3s)
            and isinstance(v_or_chan, dv.Channel)):
        c.fric_c["bypass"] += 1
        return _orig_fric_col(col, v_or_chan, q_m3s, fluids, geom, is_pipe,
                              lam_alpha)
    cgen = _chan_check(c, v_or_chan)
    names = []
    for nm, vl in col:
        if nm not in names:
            names.append(nm)
    fsig = _fluid_sig(c, fluids, names)
    if fsig is None:
        c.fric_c["bypass"] += 1
        return _orig_fric_col(col, v_or_chan, q_m3s, fluids, geom, is_pipe,
                              lam_alpha)
    fp = (cgen, _col_sig(col), fsig, lam_alpha, is_pipe)
    key = (id(v_or_chan), q_m3s)
    ent = c.fric.get(key)
    if ent is not None and ent[0] is v_or_chan and ent[1] == fp:
        c.fric_c["hits"] += 1
        c.fric.move_to_end(key)
        return ent[2]
    if ent is not None:
        c.fric_c["mutations"] += 1
        c.fric.pop(key, None)
    pkey = (id(v_or_chan), id(col), is_pipe, lam_alpha)
    pent = c.plan.get(pkey)
    if pent is not None and pent[0] is v_or_chan and pent[1] is col \
            and pent[2] == fp:
        plan = pent[3]
        c.plan.move_to_end(pkey)
    else:
        if pent is not None:
            c.plan.pop(pkey, None)
        plan = _build_plan(col, v_or_chan, fluids, is_pipe)
        _touch(c.plan, pkey, (v_or_chan, col, fp, plan), _PLAN_CAP)
    val = _replay_plan(plan, q_m3s, is_pipe)
    if type(val) is float and math.isfinite(val):
        _touch(c.fric, key, (v_or_chan, fp, val), _FRIC_CAP)
        c.fric_c["stores"] += 1
    return val

def _build_plan(col, chan, fluids, is_pipe):
    # Verbatim R4A plan builder.
    plan = []
    cursor = 0.0
    for name, vol in col:
        for sec, v_seg in chan.spans(cursor, cursor + vol, True):
            L = v_seg / sec.cap_bbl_per_m
            fl = fluids[name]
            if fl.frictionless_fluid:
                plan.append((_FRIC_ZERO, L, 0.0, 0.0, fl, name))
            elif fl.mu_p_cp > 0.0:
                plan.append((_FRIC_BINGHAM, L, sec.dims[0], sec.dims[-1],
                             fl, name))
            elif is_pipe:
                plan.append((_FRIC_HB if (fl.n_pl > 0.0 and fl.K_pl > 0.0)
                             else _FRIC_PL, L, sec.dims[0], 0.0, fl, name))
            else:
                if fl.n_pl > 0.0 and fl.K_pl > 0.0:
                    plan.append((_FRIC_HB, L, sec.dims[0], sec.dims[1],
                                 fl, name))
                else:
                    plan.append((_FRIC_PL, L, sec.dims[0], sec.dims[1],
                                 fl, name))
        cursor += vol
    return plan

def _replay_plan(plan, q_m3s, is_pipe):
    # Verbatim R4A replay.
    F = 0.0
    for cls, L, dA, dB, fl, _nm in plan:
        if cls == _FRIC_ZERO:
            continue
        if is_pipe:
            if cls == _FRIC_HB:
                F += fric_pipe_hb(q_m3s, L, dA * 0.0254, fl)
            elif cls == _FRIC_BINGHAM:
                F += fric_pipe_bingham(q_m3s, L, dA * 0.0254, fl._rho,
                                       fl._mu, fl._ty)
            else:
                F += fric_pipe_pl(q_m3s, L, dA * 0.0254, fl._rho,
                                  fl.n_pl, fl.K_pl)
        else:
            if cls == _FRIC_HB:
                F += fric_slot_hb(q_m3s, L, dA * 0.0254, dB * 0.0254, fl)
            elif cls == _FRIC_BINGHAM:
                F += fric_slot_bingham(q_m3s, L, dA * 0.0254, dB * 0.0254,
                                       fl._rho, fl._mu, fl._ty)
            else:
                if q_m3s <= 0.0 or L <= 0.0:
                    continue
                Do = dA * 0.0254
                Di = dB * 0.0254
                h = (Do - Di) / 2.0
                w = math.pi * (Do + Di) / 2.0
                V = q_m3s / (w * h)
                gw = (2.0 + 1.0 / fl.n_pl) * 2.0 * V / h
                tw = fl.K_pl * gw ** fl.n_pl
                F += 2.0 * tw * L / h
    return F

def spans_memo(self, v0, v1, from_bottom=True):
    c = _ctx()
    if c is None or c.route == "frozen":
        return _orig_spans(self, v0, v1, from_bottom)
    c.spans_c["calls"] += 1
    if not (type(v0) is float and type(v1) is float and math.isfinite(v0)
            and math.isfinite(v1)):
        c.spans_c["bypass"] += 1
        return _orig_spans(self, v0, v1, from_bottom)
    cgen = _chan_check(c, self)
    key = (id(self), v0, v1)
    ent = c.spans_cache.get(key)
    if ent is not None and ent[0] is self and ent[1] == (cgen, from_bottom):
        c.spans_c["hits"] += 1
        c.spans_cache.move_to_end(key)
        c.spans_c["copies"] += 1
        return list(ent[2])
    if ent is not None:
        c.spans_c["mutations"] += 1
        c.spans_cache.pop(key, None)
    val = _orig_spans(self, v0, v1, from_bottom)
    _touch(c.spans_cache, key, (self, (cgen, from_bottom), val), _SPANS_CAP)
    c.spans_c["stores"] += 1
    return list(val)

@dataclass(frozen=True, slots=True)
class Runtime:
    fingerprint: str
    kernel: object
    versions: tuple
    mode: str = 'R4A_COMPILED'

@lru_cache(maxsize=1)
def runtime():
    path = Path(__file__).with_name('en2_compiled_r4a.py').resolve()
    if sha256(path.read_bytes()).hexdigest() != EN2_SHA256:
        raise MethodIntegrityError('R4A compiled source digest mismatch')
    if sys.version_info[:3] != (3, 12, 16):
        raise RuntimeUnavailable('Unqualified R4A Python runtime')
    required = (('numpy','2.1.3'),('scipy','1.14.1'),('numba','0.61.2'),('llvmlite','0.44.0'))
    for name, version in required:
        try:
            found = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError as e:
            if name in ('numba','llvmlite'):
                raise RuntimeUnavailable('Missing simulation dependency: '+name) from e
            raise
        if found != version:
            raise RuntimeUnavailable('Unqualified R4A '+name+' version: '+found)
    loaded = {}
    for name, version in required:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name in ('numba', 'llvmlite'):
                raise RuntimeUnavailable('Missing simulation dependency: '+exc.name) from exc
            raise
        expected_origin = importlib.metadata.distribution(name).locate_file(name+'/__init__.py').resolve()
        if Path(module.__file__).resolve() != expected_origin or module.__version__ != version:
            raise MethodIntegrityError('Imported dependency identity mismatch: '+name)
        loaded[name] = module
    numba = loaded['numba']
    if numba.config.DISABLE_JIT:
        raise RuntimeUnavailable('Numba JIT is disabled')
    import en2_compiled_r4a as kernel
    if Path(kernel.__file__).resolve() != path:
        raise MethodIntegrityError('R4A kernel module origin mismatch')
    identity = sha256(repr((POLICY,EN2_SHA256,required,sys.version,platform.system(),platform.machine())).encode()).hexdigest()
    return Runtime(identity,kernel,required)

def solve(kind, q, dims, n, K, ty, N=120, *, fluid=None):
    if (kind not in ('pipe','slot') or len(dims)!=(1 if kind=='pipe' else 2)
        or any(not isinstance(x,float) or not math.isfinite(x) or x<=0 for x in (*dims,n,K))
        or any(not isinstance(x,float) or not math.isfinite(x) or x<0 for x in (q,ty))):
        raise MethodInability('R4A input domain not admitted')
    root,code,*_ = runtime().kernel._solve_compiled(0 if kind=='pipe' else 1,q,dims[0],dims[1] if kind=='slot' else 0.,n,K,ty)
    if type(code) is not int or code not in range(9):
        raise MethodIntegrityError('Unknown R4A return code')
    if code != 0:
        raise MethodInability('R4A method inability code '+str(code))
    if type(root) is not float or not math.isfinite(root) or root < 0 or (q > 0 and root == 0):
        raise MethodIntegrityError('R4A converged root is invalid')
    return root

def hb_G_cached(fl, kind, dims, q, n, K, ty):
    c = _ctx()
    key = (kind,tuple(x.hex() for x in dims),q.hex(),n.hex(),K.hex(),ty.hex(),fl._rho.hex())
    if key in c.hb:
        return c.hb[key]
    result=solve(kind,q,dims,n,K,ty,fluid=fl)
    _touch(c.hb,key,result,4096)
    return result

RunContext.solve = staticmethod(solve)
RunContext.seg_fdm = staticmethod(seg_fdm_dispatch)
RunContext.cross_re = staticmethod(seg_cross_memo)
RunContext.cross_re_scheduled = staticmethod(seg_cross_sched_memo)
RunContext.fric_col = staticmethod(fric_col_memo)
RunContext.spans = staticmethod(spans_memo)
RunContext.hb_G_cached = staticmethod(hb_G_cached)


@lru_cache(maxsize=1)
def qualify_runtime():
    record = runtime()
    kernel = record.kernel
    root, code, *_ = kernel._solve_compiled(0,.02,.108394,0.,.6,.4,2.)
    if code != 0 or type(root) is not float or not math.isfinite(root) or root < 0:
        raise MethodIntegrityError('R4A runtime qualification failed')
    if not kernel._solve_compiled.nopython_signatures:
        raise MethodIntegrityError('R4A requires nopython compilation')
    return record
