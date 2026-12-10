"""HPNA01-R4A — corrected compiled inner solve (safety closure of R4).

Differences from the R4 module (all traced to review findings S1/S2/S3/S5):
  S2  flags BEFORE NaN interpretation at EVERY evaluation site (expansion
      pre-check, expansion loop, Brent endpoints, Brent loop).  In R4 the
      Brent endpoint checks tested NaN first, which would have converted an
      arithmetic exception into the NaN/ValueError route.
  S3  the Brent lower bound is exactly R3's two-stage bracket:
      `glo if glo > 0 else 1e-300` (expansion and ghi still use raw glo).
      A kernel-level flag reproduces Python's ZeroDivisionError when the
      final denominator G*G underflows to 0.0 (reachable for glo == 0.0 /
      subnormal brackets, where R3 raises through).
  S3  ZeroDivision flag for K**(1/n) underflow (as R4) plus the new G*G flag;
      both map to C_ZDE_* which the wrapper propagates (R3 semantics:
      ZeroDivisionError is NOT in R3's except tuple).
  S5  no module-global flags: _solve_compiled allocates its flags array
      internally per call (per-call ownership, thread-safe).
  S7  _solve_compiled returns (root, code, x_last, funcalls, iterations);
      iteration parity is now actually comparable (R4's validation compared
      res.iterations != res.iterations, a tautology).

Bit-exactness obligations unchanged: expression text/order preserved,
fastmath off, faithful to the installed scipy 1.14.1 brentq.c (archived).
Phase codes: C_OVERFLOW_EXP/C_ZDE_EXP propagate (R3 expansion is outside the
Brent try); C_NAN/C_SIGNERR/C_CONVERR/C_OVERFLOW_BRENT delegate exactly once
through the captured genuine production solver; C_ZDE_BRENT propagates.
"""
import math

import numpy as np
from numba import njit

C_CONVERGED = 0
C_NOBRACKET = 1
C_NAN = 2
C_SIGNERR = 3
C_CONVERR = 4
C_OVERFLOW_BRENT = 5
C_ZDE_BRENT = 6
C_OVERFLOW_EXP = 7
C_ZDE_EXP = 8

_INF = float("inf")
_NAN = float("nan")
_XTOL = 1e-12
_RTOL = 8.881784197001252e-16        # == 8 * 2.0**-53 exactly (verified)


@njit(cache=False)
def _kernel_pipe(G, R, n, K, ty, fl):
    tw = G * R / 2.0
    if tw <= ty:
        return 0.0
    A = tw - ty
    p = (n + 1.0) / n
    kp = K ** (1.0 / n)
    if kp == _INF:
        fl[1] = 1
        return _NAN
    if kp == 0.0 and K > 0.0:
        fl[1] = 2
        return _NAN
    c = 2.0 * n / (G * (n + 1.0) * kp)
    Ap = A ** p
    if Ap == _INF and A != _INF:
        fl[1] = 1
        return _NAN
    gg = G * G
    if gg == 0.0:
        # Python: division by a zero denominator raises ZeroDivisionError
        # (reachable for glo == 0.0 / subnormal brackets, where R3's
        # brentq lower bound 1e-300 makes G*G underflow).
        fl[1] = 2
        return _NAN
    return 4.0 * math.pi * c * Ap / gg * (
        ty * ty + 2.0 * ty * A * p / (p + 1.0) + A * A * p / (p + 2.0))


@njit(cache=False)
def _kernel_slot(G, h, w, n, K, ty, fl):
    tw = G * h / 2.0
    if tw <= ty:
        return 0.0
    A = tw - ty
    p = (n + 1.0) / n
    kp = K ** (1.0 / n)
    if kp == _INF:
        fl[1] = 1
        return _NAN
    if kp == 0.0 and K > 0.0:
        fl[1] = 2
        return _NAN
    c = n / (G * (n + 1.0) * kp)
    Ap = A ** p
    if Ap == _INF and A != _INF:
        fl[1] = 1
        return _NAN
    return 2.0 * w * c * Ap / G * (ty + A * p / (p + 1.0))


@njit(cache=False)
def _f(G, kind, d0, d1, n, K, ty, q, fl):
    """brentq callback: ana(G) - q (R3 lambda semantics, flags preserved)."""
    if kind == 0:
        vv = _kernel_pipe(G, d0, n, K, ty, fl)
    else:
        vv = _kernel_slot(G, d0, d1, n, K, ty, fl)
    return vv - q


@njit(cache=False)
def _ana(G, kind, d0, d1, n, K, ty, fl):
    """Raw kernel value (expansion compares ana(G) <= q, NOT ana(G)-q)."""
    if kind == 0:
        return _kernel_pipe(G, d0, n, K, ty, fl)
    return _kernel_slot(G, d0, d1, n, K, ty, fl)


@njit(cache=False)
def _solve_compiled(kind, q, d0, d1, n, K, ty):
    """R3 admitted path: glo/ghi + expansion (80) + faithful brentq.

    Returns (root, code, x_last, funcalls, iterations).
    Per-call flags array allocated here (S5: no shared global state).
    """
    fl = np.zeros(4, dtype=np.int64)
    if ty > 0:
        if kind == 1:
            glo = 2.0 * ty / d0
        else:
            glo = 2.0 * ty / (2.0 * d0)
    else:
        glo = 1e-9
    ghi = glo * 2.0 + 1.0
    if ghi < 1.0:
        ghi = 1.0

    # ---- expansion phase (outside R3's brent try: exceptions propagate) ----
    ana_ghi = _ana(ghi, kind, d0, d1, n, K, ty, fl)
    if fl[1] != 0:
        if fl[1] == 1:
            return _NAN, C_OVERFLOW_EXP, ghi, 0, 0
        return _NAN, C_ZDE_EXP, ghi, 0, 0
    if ana_ghi <= q:
        ok = False
        iterations = 0
        for _ in range(80):
            ana_ghi = _ana(ghi, kind, d0, d1, n, K, ty, fl)
            if fl[1] != 0:
                if fl[1] == 1:
                    return _NAN, C_OVERFLOW_EXP, ghi, 0, iterations
                return _NAN, C_ZDE_EXP, ghi, 0, iterations
            if ana_ghi > q:
                ok = True
                break
            ghi *= 2.0
            iterations += 1
        if not ok:
            return _NAN, C_NOBRACKET, ghi, 0, iterations

    # ---- brentq phase: scipy/optimize/Zeros/brentq.c, op-for-op ----
    # R3's two-stage lower bound (S3): raw glo drives ghi/expansion, but the
    # Brent call itself uses `glo if glo > 0 else 1e-300`.
    if glo > 0.0:
        a_lo = glo
    else:
        a_lo = 1e-300
    xpre = a_lo
    xcur = ghi
    xblk = 0.0
    fpre = _f(xpre, kind, d0, d1, n, K, ty, q, fl)
    funcalls = 1
    if fl[1] != 0:
        if fl[1] == 1:
            return xpre, C_OVERFLOW_BRENT, xpre, funcalls, 0
        return xpre, C_ZDE_BRENT, xpre, funcalls, 0
    if fpre != fpre:
        return xpre, C_NAN, xpre, funcalls, 0
    fcur = _f(xcur, kind, d0, d1, n, K, ty, q, fl)
    funcalls = 2
    if fl[1] != 0:
        if fl[1] == 1:
            return xcur, C_OVERFLOW_BRENT, xcur, funcalls, 0
        return xcur, C_ZDE_BRENT, xcur, funcalls, 0
    if fcur != fcur:
        return xcur, C_NAN, xcur, funcalls, 0
    if fpre == 0.0:
        return xpre, C_CONVERGED, xpre, funcalls, 0
    if fcur == 0.0:
        return xcur, C_CONVERGED, xcur, funcalls, 0
    if (math.copysign(1.0, fpre) < 0.0) == (math.copysign(1.0, fcur) < 0.0):
        return 0.0, C_SIGNERR, xcur, funcalls, 0
    fblk = 0.0
    spre = 0.0
    scur = 0.0
    iterations = 0
    for _ in range(200):
        iterations += 1
        if fpre != 0.0 and fcur != 0.0 and \
                (math.copysign(1.0, fpre) < 0.0) != \
                (math.copysign(1.0, fcur) < 0.0):
            xblk = xpre
            fblk = fpre
            spre = xcur - xpre
            scur = xcur - xpre
        if math.fabs(fblk) < math.fabs(fcur):
            xpre = xcur
            xcur = xblk
            xblk = xpre
            fpre = fcur
            fcur = fblk
            fblk = fpre
        delta = (_XTOL + _RTOL * math.fabs(xcur)) / 2
        sbis = (xblk - xcur) / 2
        if fcur == 0.0 or math.fabs(sbis) < delta:
            return xcur, C_CONVERGED, xcur, funcalls, iterations
        if math.fabs(spre) > delta and math.fabs(fcur) < math.fabs(fpre):
            if xpre == xblk:
                stry = -fcur * (xcur - xpre) / (fcur - fpre)
            else:
                dpre = (fpre - fcur) / (xpre - xcur)
                dblk = (fblk - fcur) / (xblk - xcur)
                stry = -fcur * (fblk * dblk - fpre * dpre) / \
                    (dblk * dpre * (fblk - fpre))
            m = math.fabs(spre) if math.fabs(spre) < 3.0 * math.fabs(sbis) - delta \
                else 3.0 * math.fabs(sbis) - delta
            if 2.0 * math.fabs(stry) < m:
                spre = scur
                scur = stry
            else:
                spre = sbis
                scur = sbis
        else:
            spre = sbis
            scur = sbis
        xpre = xcur
        fpre = fcur
        if math.fabs(scur) > delta:
            xcur += scur
        else:
            if sbis > 0.0:
                xcur += delta
            else:
                xcur -= delta
        fcur = _f(xcur, kind, d0, d1, n, K, ty, q, fl)
        funcalls += 1
        if fl[1] != 0:
            if fl[1] == 1:
                return xcur, C_OVERFLOW_BRENT, xcur, funcalls, iterations
            return xcur, C_ZDE_BRENT, xcur, funcalls, iterations
        if fcur != fcur:
            return xcur, C_NAN, xcur, funcalls, iterations
    return xcur, C_CONVERR, xcur, funcalls, iterations
