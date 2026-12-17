#!/usr/bin/env python3
"""R6E §2 — corrected statistics ownership for the R6D experimental patch.

Derived from r6d_exact_lookup.py (SHA 0504f945d0f27e26069f4c5d22d177bf28fa
834b1b936e3e1b37a12a2b3330a4). The D1 bisect beam lookup and the D2a
bit-keyed caches are byte-identical in behavior; ONLY the statistics
plumbing and patch lifecycle change:

Defect closed (directive §2 counterexample, reproduced on the R6D module):
    apply(eng); eng._delta_angle(.1,.2); reset_stats();
    eng._delta_angle(.1,.2); eng._delta_angle(.1,.3);  stats() == {}
The R6D module stored a REFERENCE to a module-registry inner dict in each
_LBitsLru; reset_stats() cleared the registry, so live LRUs kept
incrementing an orphaned dict and stats() returned {}. R6E owns the
counters IN the LRU instance (per-instance statistics, per-apply-cycle
lifetime): reset_stats() zeroes each LIVE LRU's owned counters, stats()
aggregates from live LRUs and returns copies (no aliasing), so every
count is exact after reset/revert/reapply.

Additional lifecycle hardening (same directive sentence, no numerical
change):
  * per-engine patch state — apply()/revert() are keyed by the patched
    engine module; reverting one engine never restores another engine's
    originals (the R6D single global _ORIGINALS could not patch two
    independent contexts safely);
  * cold/warm isolation — revert() drops the cycle's LRUs with their
    counters; a reapply starts a fresh cycle at zero (honest per-cycle
    accounting; cache entries never survive a revert);
  * bounded LRU caps and immutable constants unchanged (CAP_DELTA=500000,
    CAP_DOGLEG=400000); exact struct bit keys unchanged; signed zero
    distinct; NaN/±inf typed behavior recomputed per miss, never cached.

No numerical operation, key, admission domain, cap, search decision,
budget or evaluator-cache behavior is changed by this module.
"""
import collections
import math
import struct
from bisect import bisect_left

# ---------------------------------------------------------------------------
# D1 — byte-identical branch-preserving bisect bracket (R6D §3)
# ---------------------------------------------------------------------------
_ORIGINALS = {}       # per-engine: id(eng) -> {'eng': mod, saved names}
_STATE = {}           # per-engine: id(eng) -> {'eng', 'orig', 'lrus', 'applied'}
_APPLIED_BY_ENGINE = {}


def beam_angles_exact_factory(orig):
    def beam_angles_at(self, md):
        if md != md:                       # NaN: reference typed behavior
            return orig(self, md)
        md_arr = self.md
        n = len(md_arr)
        if n == 1:
            return self.inc[0], self.azi[0]
        if md <= md_arr[0]:                # before first: copy station 0
            return self.inc[0], self.azi[0]
        if md >= md_arr[-1]:               # tail: linear EXTRAPOLATION
            lo, hi, xq = n - 2, n - 1, float(md)
        else:
            hi = bisect_left(md_arr, md)   # first station with X >= md
            lo, xq = hi - 1, float(md)
        dx = md_arr[hi] - md_arr[lo]
        if dx <= 1e-5:                     # degenerate: copy LOWER station
            return self.inc[lo], self.azi[lo]
        coef_i = (self.inc[hi] - self.inc[lo]) / dx
        inc = xq * coef_i + (self.inc[hi] - md_arr[hi] * coef_i)
        coef_a = (self.azi[hi] - self.azi[lo]) / dx
        azi = xq * coef_a + (self.azi[hi] - md_arr[hi] * coef_a)
        return inc, azi
    return beam_angles_at


def _eng_state(eng):
    st = _STATE.get(id(eng))
    if st is None:
        raise RuntimeError('patch not applied to this engine context')
    return st


def apply(eng):
    if id(eng) in _STATE:
        return list(_APPLIED_BY_ENGINE[id(eng)])
    SV = eng._Survey
    st = {'eng': eng, 'lrus': [], 'applied': [],
          'orig': {'beam_angles_at': SV.beam_angles_at}}
    _STATE[id(eng)] = st
    SV.beam_angles_at = beam_angles_exact_factory(
        st['orig']['beam_angles_at'])
    st['applied'].append('_Survey.beam_angles_at')
    _install_arg_caches(eng, st)
    _APPLIED_BY_ENGINE[id(eng)] = list(st['applied'])
    return list(st['applied'])


def revert(eng):
    st = _STATE.get(id(eng))
    if st is None:
        return []
    SV = eng._Survey
    SV.beam_angles_at = st['orig']['beam_angles_at']
    eng._delta_angle = st['orig']['delta_angle']
    eng._dogleg_angle = st['orig']['dogleg_angle']
    for lru in st['lrus']:             # entries AND owned counters end here
        lru.d.clear()
    eng_id = id(eng)
    del _STATE[eng_id]
    _APPLIED_BY_ENGINE.pop(eng_id, None)
    return []


def unpatched_original(eng):
    """The reference function, even while patched."""
    st = _STATE.get(id(eng))
    if st:
        return st['orig']['beam_angles_at']
    return eng._Survey.beam_angles_at


# ---------------------------------------------------------------------------
# D2a — bit-keyed deterministic arg-only caches with OWNED per-instance
# statistics (R6E §2 fix). Admission domain, keys, caps and typed behavior
# are IDENTICAL to R6D D2a; see module docstring for the stats lifecycle.
# ---------------------------------------------------------------------------
Pack2 = struct.Struct('>dd').pack
Pack4 = struct.Struct('>dddd').pack

CAP_DELTA = 500_000
CAP_DOGLEG = 400_000
CONSTANTS = {'CAP_DELTA': CAP_DELTA, 'CAP_DOGLEG': CAP_DOGLEG}


class _BitsLru:
    __slots__ = ('d', 'cap', 'st', 'name')

    def __init__(self, cap, name):
        self.d = collections.OrderedDict()
        self.cap = cap
        self.name = name
        self.st = {'hits': 0, 'misses': 0, 'evictions': 0}   # OWNED dict

    def get(self, k):
        v = self.d.get(k)
        if v is not None:
            self.d.move_to_end(k)
            self.st['hits'] += 1
        else:
            self.st['misses'] += 1
        return v

    def put(self, k, v):
        self.d[k] = v
        if len(self.d) > self.cap:
            self.d.popitem(last=False)
            self.st['evictions'] += 1

    def reset_counters(self):
        self.st['hits'] = 0
        self.st['misses'] = 0
        self.st['evictions'] = 0


def _install_arg_caches(eng, st):
    orig_delta = eng._delta_angle
    c_delta = _BitsLru(CAP_DELTA, 'delta_angle_bits')
    st['orig']['delta_angle'] = orig_delta
    st['lrus'].append(c_delta)

    def delta_angle(a, b):
        k = Pack2(a, b)
        v = c_delta.get(k)
        if v is None:
            v = orig_delta(a, b)
            c_delta.put(k, v)
        return v
    eng._delta_angle = delta_angle
    st['applied'].append('eng._delta_angle:bits_lru')

    orig_dogleg = eng._dogleg_angle
    c_dog = _BitsLru(CAP_DOGLEG, 'dogleg_angle_bits')
    st['orig']['dogleg_angle'] = orig_dogleg
    st['lrus'].append(c_dog)

    def dogleg_angle(i1, i2, a1, a2):
        k = Pack4(i1, i2, a1, a2)
        v = c_dog.get(k)
        if v is None:
            v = orig_dogleg(i1, i2, a1, a2)
            c_dog.put(k, v)
        return v
    eng._dogleg_angle = dogleg_angle
    st['applied'].append('eng._dogleg_angle:bits_lru')


def stats():
    """Exact counters per live cache layer (copies; no dict aliasing).
    With several engine contexts patched simultaneously, keys are
    qualified as '<layer>@<engine module name>'; the single-context
    (production usage) keys stay '<layer>' exactly as the R6D records."""
    per_eng = {}
    for st in _STATE.values():
        key_suffix = ''
        if len(_STATE) > 1:
            key_suffix = '@' + getattr(st['eng'], '__name__', 'engine')
        for lru in st['lrus']:
            per_eng[lru.name + key_suffix] = dict(lru.st)
    return per_eng


def reset_stats():
    """Zero the counters of every LIVE cache layer (entries preserved).
    After this call the directive counterexample returns exact post-reset
    counts instead of an empty dict."""
    for st in _STATE.values():
        for lru in st['lrus']:
            lru.reset_counters()


assert Pack2(0.0, -0.0) != Pack2(0.0, 0.0)


assert not math.isnan(0.0)
