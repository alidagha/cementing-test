"""APRO-CFW07E static-bound P2 candidate — CFW07D with the per-call runtime
checks removed as mathematically redundant (proof: cfw07e_static_proof.md).

Identical to p2_kernels_cfw07d.py (c30e75f3...) EXCEPT: the wrapper's post-power
checks (pwsup = np.max(pw), ub/pairb/dpb products, _bounds_ok) are deleted, because
on the admitted domain every jitted intermediate is statically bounded below 2^634
(margin >= 2^390 below overflow) without any pow-monotonicity or mexp reliance:
nodes <= R < 2^17 (rp < R and ye < h/2 follow exactly from the oracle's own
tw > ty gate), mvals <= tw <= 2^47 elementwise, pw < 2^424, velocities < 2^582,
products < 2^618, reduction < 2^627, results < 2^633. The checks could never reject
and never alter values; np.max cost is removed with zero safety loss. The deleted
np.float64 bound arithmetic was the only wrapper code that could raise
FloatingPointError under np.seterr(over='raise') — removed, not assumed unreachable.
Everything else — type admission, declared domain incl. _G_LO, the oracle's own
short-circuit, errstate-under gate, oracle-order prelude, stage-1 admission,
NumPy pow/reduction, jitted quadrature (byte-identical), self-alias-refusing
binding, fail-closed exactly-once fallback — is unchanged.

Successor to p2_kernels_cfw07c.py (0a2bf6e0...), per closure card §4B. The
jitted QUADRATURE arithmetic (node construction, raw max values, diff, fused
trapezoid terms, numpy pow segment, numpy pairwise .sum()) is byte-identical
to the CFW05C/CFW07R/CFW07C-qualified kernels. Only ADMISSION arithmetic
changed, on three points proven in cfw07d_bound_proof.md:

1. The CFW07C slot bound tbound = 2*ymax^2*usmax has the wrong shape for the
   radial-free slot term (proportional to ymax*usmax); ymax^2 does NOT dominate
   ymax for ymax < 0.5. The slot now uses the smallest correct set:
   pbound = 2*usmax (adjacent-velocity sum) and dpbound = 2*ymax*usmax
   (d times the adjacent sum, astep <= ymax). The pipe keeps tbound (its terms
   DO carry the radial factor rs*us, so 2*ymax^2*usmax is the correct d*pair
   bound) and ADDS pairb = 2*ymax*usmax (its adjacent sum is of rs*us values).
2. The elementwise velocity bound us_i <= usmax relied on pw[i] <= mexp, i.e.
   on monotonicity of the platform pow across the numba/libm and numpy/SIMD
   implementations — not guaranteed off-glibc. The wrappers now compute the
   EXACT elementwise suprema after the numpy pow segment (triangle inequality,
   no monotonicity assumption): pwsup = max(pw); ub = |c|*(|ap1| + pwsup)
   bounds |us_i|; 2*ymax*ub bounds the adjacent sums; ymax*that bounds the
   d*pair products. All bound arithmetic uses np.float64 (saturates to inf,
   never raises — a raising bound would itself diverge from the oracle, whose
   corresponding numpy op warns instead of raising). Non-finite bound =>
   delegate to the pristine original exactly once (the oracle then produces
   its own values/warnings; when the pow segment itself produced non-finite
   values it warned identically on both sides and the jit path PROCEEDS,
   because inf propagation is value-identical and warning-silent on both).
3. The declared gradient lower bound is now actually enforced: _G_LO = 2**-32
   (the engine cache's own range) — the CFW07C module compared the gradient
   against _DIM_LO = 2**-16, silently narrower than declared. Widening to the
   declared 2**-32 is justified by the proof (every bound chain uses G >=
   2**-32) and re-verified by fresh parity tests at the new sub-range.

set_oracle is self-contained with a self-alias guard against THIS module's
wrappers (the CFW07C module delegated binding to the base module, whose guard
only knew the base wrappers — a revised self-binding could recurse). Fail-closed
direct references, immutable after binding, repeated initialization idempotent.

Domain (unchanged from the engine's own cache-admissibility, _hb_quadrature_
evaluator lines 2431-2451): builtin float dims/K in [2^-16, 2^16], n in
[0.125, 4.0], ty == +0.0 or in [2^-16, 2^16], builtin-int N in [2, 1024],
gradient builtin float in [2^-32, 2^32], errstate under == 'ignore'.
"""
import math

import numpy as np
from numba import njit

INF = float("inf")
_ORACLE_PIPE = None
_ORACLE_SLOT = None

_DIM_LO, _DIM_HI = 2.0 ** -16, 2.0 ** 16
_N_LO, _N_HI = 0.125, 4.0
_G_LO, _G_HI = 2.0 ** -32, 2.0 ** 32




def set_oracle(pipe_fn, slot_fn):
    """Bind direct references to the untouched original callables. Fail-closed:
    refuses non-callables and THIS module's own wrappers (self-aliasing would
    recurse); storing callables (not modules) is immune to later rebinding."""
    global _ORACLE_PIPE, _ORACLE_SLOT
    if not callable(pipe_fn) or not callable(slot_fn):
        raise TypeError("set_oracle expects the original kernel callables")
    if pipe_fn is _hb_q_pipe_p2 or slot_fn is _hb_q_slot_p2:
        raise ValueError("refusing to bind the CFW07D candidate as its own fallback")
    if (pipe_fn is slot_fn or getattr(pipe_fn, "__name__", None) != "_hb_q_pipe"
            or getattr(slot_fn, "__name__", None) != "_hb_q_slot"):
        raise ValueError("pristine pipe/slot roles required")
    if _ORACLE_PIPE is not None and (_ORACLE_PIPE is not pipe_fn or _ORACLE_SLOT is not slot_fn):
        raise ValueError("oracle pair is init-once")
    _ORACLE_PIPE = pipe_fn
    _ORACLE_SLOT = slot_fn


def _fallback_pipe(G, R, n, K, ty, N):
    if _ORACLE_PIPE is None:
        raise RuntimeError("P2 fallback unavailable: original pipe kernel not "
                           "bound (call set_oracle with the original callables)")
    return _ORACLE_PIPE(G, R, n, K, ty, N)


def _fallback_slot(G, h, w, n, K, ty, N):
    if _ORACLE_SLOT is None:
        raise RuntimeError("P2 fallback unavailable: original slot kernel not "
                           "bound (call set_oracle with the original callables)")
    return _ORACLE_SLOT(G, h, w, n, K, ty, N)


@njit(cache=False)
def _pipe_stage1(G, ty, R, p1, ap1, c, N):
    rs = np.empty(N, np.float64)
    mvals = np.empty(N, np.float64)
    d = np.empty(N - 1, np.float64)
    rp = 2.0 * ty / G
    delta = R - rp
    step = delta / (N - 1)
    astep = step if step >= 0.0 else -step
    ar = rp if rp >= 0.0 else -rp
    at = ty if ty >= 0.0 else -ty
    A = (G * R / 2.0) - ty
    aA = A if A >= 0.0 else -A
    ac = c if c >= 0.0 else -c
    aap1 = ap1 if ap1 >= 0.0 else -ap1
    ymax = 1023.0 * astep + ar
    rawb = G * ymax / 2.0 + at
    bm = aA if aA > rawb else rawb
    mexp = bm ** p1
    usmax = ac * (aap1 + mexp)
    pairb = 2.0 * ymax * usmax          # CFW07D: adjacent rs*us sum bound
    tbound = 2.0 * ymax * ymax * usmax  # d*(rs*us+rs*us) bound (radial kernel)
    ok = (astep > 0.0 and step == step and delta == delta and -INF < delta < INF
          and ymax == ymax and -INF < ymax < INF
          and rawb == rawb and -INF < rawb < INF
          and mexp == mexp and -INF < mexp < INF
          and usmax == usmax and -INF < usmax < INF
          and pairb == pairb and -INF < pairb < INF
          and tbound == tbound and -INF < tbound < INF)
    if ok:
        for i in range(N):
            y = i * step + rp
            if i == N - 1:
                y = R
            rs[i] = y
        for i in range(N):
            raw = G * rs[i] / 2.0 - ty
            mvals[i] = raw if (raw > 0.0 or raw != raw) else 0.0
        for i in range(N - 1):
            d[i] = rs[i + 1] - rs[i]
    return rs, mvals, d, ok


@njit(cache=False)
def _slot_stage1(A, G, ye, p1, ap1, c, N):
    mvals = np.empty(N, np.float64)
    d = np.empty(N - 1, np.float64)
    delta = ye - 0.0
    step = delta / (N - 1)
    astep = step if step >= 0.0 else -step
    aG = G if G >= 0.0 else -G
    aA = A if A >= 0.0 else -A
    ac = c if c >= 0.0 else -c
    aap1 = ap1 if ap1 >= 0.0 else -ap1
    ymax = 1023.0 * astep
    rawb = aG * ymax + aA
    bm = aA if aA > rawb else rawb
    mexp = bm ** p1
    usmax = ac * (aap1 + mexp)
    pbound = 2.0 * usmax                # CFW07D: adjacent velocity sum bound
    dpbound = 2.0 * ymax * usmax        # CFW07D: d*(us_i+us_prev) bound (astep<=ymax)
    ok = (astep > 0.0 and step == step and delta == delta and -INF < delta < INF
          and ymax == ymax and -INF < ymax < INF
          and rawb == rawb and -INF < rawb < INF
          and mexp == mexp and -INF < mexp < INF
          and usmax == usmax and -INF < usmax < INF
          and pbound == pbound and -INF < pbound < INF
          and dpbound == dpbound and -INF < dpbound < INF)
    if ok:
        for i in range(N):
            y = i * step + 0.0
            if i == N - 1:
                y = ye
            raw = A - G * y
            mvals[i] = raw if (raw > 0.0 or raw != raw) else 0.0
        for i in range(N - 1):
            d[i] = (i + 1) * step + 0.0 - (i * step + 0.0)
        d[N - 2] = ye - ((N - 2) * step + 0.0)
    return mvals, d, ok


@njit(cache=False)
def _pipe_terms(rs, pw, d, ap1, c, N):
    terms = np.empty(N - 1, np.float64)
    us_prev = c * (ap1 - pw[0])
    for i in range(1, N):
        us_i = c * (ap1 - pw[i])
        terms[i - 1] = d[i - 1] * (rs[i] * us_i + rs[i - 1] * us_prev) / 2.0
        us_prev = us_i
    return terms


@njit(cache=False)
def _slot_terms(pw, d, ap1, c, N):
    terms = np.empty(N - 1, np.float64)
    us_prev = c * (ap1 - pw[0])
    for i in range(1, N):
        us_i = c * (ap1 - pw[i])
        terms[i - 1] = d[i - 1] * (us_i + us_prev) / 2.0
        us_prev = us_i
    return terms


def _in_domain(dims, n, K, ty, G):
    if not (_G_LO <= G <= _G_HI):        # CFW07D: declared _G_LO (was _DIM_LO)
        return False
    for value in dims:
        if not (_DIM_LO <= value <= _DIM_HI):
            return False
    if not (_DIM_LO <= K <= _DIM_HI and _N_LO <= n <= _N_HI):
        return False
    if ty == 0.0:
        if math.copysign(1.0, ty) <= 0.0:
            return False
    elif not (_DIM_LO <= ty <= _DIM_HI):
        return False
    return True


def _hb_q_pipe_p2(G, R, n, K, ty, N=800):
    # 1. type admission first — no P2 arithmetic on exotic types, ever
    if (type(G) is not float or type(R) is not float or type(n) is not float
            or type(K) is not float or type(ty) is not float
            or type(N) is not int or N < 2 or N > 1024):
        return _fallback_pipe(G, R, n, K, ty, N)
    # 2. conservative positive physical domain (declared engine ranges)
    if not _in_domain((R,), n, K, ty, G):
        return _fallback_pipe(G, R, n, K, ty, N)
    # 3. short-circuit before the errstate read (oracle's literal 0.0, no warnings)
    tw = G * R / 2.0
    if tw <= ty:
        return 0.0
    # 4. underflow handling must match the engine's cache requirement
    if np.geterr()["under"] != "ignore":
        return _fallback_pipe(G, R, n, K, ty, N)
    # 5. oracle-order scalar prelude — exceptions here are the oracle's own
    A = tw - ty
    p1 = (n + 1.0) / n
    c = 2.0 * n / (G * (n + 1.0) * K ** (1.0 / n))
    rp = 2.0 * ty / G
    ap1 = A ** p1
    rs, mvals, d, ok = _pipe_stage1(G, ty, R, p1, ap1, c, N)
    if not ok:
        return _fallback_pipe(G, R, n, K, ty, N)
    pw = mvals ** p1
    # CFW07E: no post-pow checks — statically redundant (cfw07e_static_proof.md
    # sections 3-5): pw < 2^424 elementwise, velocities < 2^582, all products,
    # the reduction and the tail are finite with >= 2^390 exponent margin.
    terms = _pipe_terms(rs, pw, d, ap1, c, N)
    return 2 * math.pi * (float(terms.sum()) + (c * ap1) * rp ** 2 / 2.0)


def _hb_q_slot_p2(G, h, w, n, K, ty, N=800):
    # 1. type admission first
    if (type(G) is not float or type(h) is not float or type(w) is not float
            or type(n) is not float or type(K) is not float or type(ty) is not float
            or type(N) is not int or N < 2 or N > 1024):
        return _fallback_slot(G, h, w, n, K, ty, N)
    # 2. conservative positive physical domain (declared engine ranges)
    if not _in_domain((h, w), n, K, ty, G):
        return _fallback_slot(G, h, w, n, K, ty, N)
    # 3. short-circuit before the errstate read
    tw = G * h / 2.0
    if tw <= ty:
        return 0.0
    # 4. underflow handling must match the engine's cache requirement
    if np.geterr()["under"] != "ignore":
        return _fallback_slot(G, h, w, n, K, ty, N)
    # 5. oracle-order scalar prelude (slot: A, p1, ye, c, then array expr)
    A = tw - ty
    p1 = (n + 1.0) / n
    ye = A / G
    c = n / (G * (n + 1.0) * K ** (1.0 / n))
    ap1 = A ** p1
    mvals, d, ok = _slot_stage1(A, G, ye, p1, ap1, c, N)
    if not ok:
        return _fallback_slot(G, h, w, n, K, ty, N)
    pw = mvals ** p1
    # CFW07E: no post-pow checks — statically redundant (cfw07e_static_proof.md).
    terms = _slot_terms(pw, d, ap1, c, N)
    Q_half = float(terms.sum()) + (c * ap1) * (h / 2.0 - ye)
    return 2.0 * w * Q_half
