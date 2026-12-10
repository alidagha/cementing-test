"""HPNA03A-R2 — authentic clean-N2 scalar reference (patch-delivered).

Purpose: the exact-to-N2 runtime fallback route (Handoff §4.2: "compiled
unavailable -> authentic N2") and the portable test oracle for the R4A
prototype route, delivered THROUGH the patch so no absolute research path or
collection-time environment change is needed (AR04).

Provenance chain (documented honestly):
1. The analytical kernels below are VERBATIM function bodies from the
   authentic R1 authority `analytic_hb.py`
   (SHA-256 2ef2c5ad636bde4fe19083f5413b1b616ae6d4f69b60303894796b88f0e2e9cb,
   preserved in HPNA01-R1/R2 evidence; restoration over reconstruction was
   the recorded Architect decision).
2. R2 CORRECTION (HPNA03A-R2, Architect technical assistance): the R1
   inversion wrapper was a documented reconstruction whose expansion
   expression `f(ghi) > q` (with `f(G) = ana(G) - q`) effectively tested
   `ana(ghi) > 2*q`, and it lacked authentic R3's no-bracket handling and
   narrow Brent-exception classification.  The authentic R3 source
   (`scripts/hpna01r3/c1c2_final.py`, SHA-256 3b36418b1969c2c2e405f6572cd
   5938c82527e7efed51533e5ac42d37b698586, supplied under
   references/extracted/...) is now the source authority: this module
   restores the authentic expansion (`ana(ghi) > q` with the original
   initial check and 80-iteration structure), the no-bracket event, and the
   narrowly classified Brent exceptions.  The ONLY adaptation beyond the
   authentic body is the approved whole-job routing conversion: authentic
   R3's delegation events (captured-fallback to the research production
   solver) are surfaced as typed `N2MethodInability` events so the caller
   can execute the approved whole-job Frozen restart.  No numerical
   statement differs from the authentic R3 body; a production runtime must
   still not depend on `tests/` (explicit integration seam remains the
   separately proposed HPNA03B design input).
3. Authenticity anchors (fail-closed self-verification):
   a. the archived R4A witness-probe vector (n/K/ty from the qualified R4A
      candidate; G = 0x1.06aa0860c757cp+6) recorded from the qualified
      candidate's probe before this sandbox recycle;
   b. bit-equality with the qualified compiled kernel `en2_compiled_r4a` on
      a deterministic vector grid — the kernel itself was validated against
      the R3 oracle in archived research (HPNA01-R4A) and against archived
      whole-job N2 payloads in HPNA03A (F41 517e2c2e..., H1 325296d3...,
      H2 1b9720bc...).  In the pinned environment the Architect diagnostic
      (assistance/verify_authentic_brent_lean.py) confirmed authentic R3 ==
      archived R4A kernel 8/8 original + 1024/1024 held-out; the R1 report's
      kernel-defect attribution was corrected (the deviation lived in this
      reconstruction, not in the kernel).
   Any mismatch is an integrity failure (install refuses; tests fail).

This module must NOT import numba (pristine OFF-lane purity) — scipy only,
lazily, inside the solver.
"""
import math
from hashlib import sha256
from pathlib import Path

MODULE_SHA256 = sha256(Path(__file__).read_bytes()).hexdigest()

XTOL = 1e-12
RTOL = 8 * 2.0 ** -53          # == 4 * eps, verified (R3/Handoff §3)
MAXITER = 200


def q_pipe_expanded(G, R, n, K, ty):
    # VERBATIM from authentic analytic_hb.py (2ef2c5ad...)
    tw = G * R / 2.0
    if tw <= ty:
        return 0.0
    A = tw - ty
    p = (n + 1.0) / n
    c = 2.0 * n / (G * (n + 1.0) * K ** (1.0 / n))
    rp = 2.0 * ty / G
    up = c * A ** p
    core = A ** p * (R * R - rp * rp) / 2.0
    shear = (4.0 / (G * G)) * (A ** (p + 2.0) / (p + 2.0) + ty * A ** (p + 1.0) / (p + 1.0))
    return 2.0 * math.pi * (c * (core - shear) + up * rp * rp / 2.0)


def q_pipe_stable(G, R, n, K, ty):
    # VERBATIM from authentic analytic_hb.py (2ef2c5ad...)
    tw = G * R / 2.0
    if tw <= ty:
        return 0.0
    A = tw - ty
    p = (n + 1.0) / n
    c = 2.0 * n / (G * (n + 1.0) * K ** (1.0 / n))
    return 4.0 * math.pi * c * A ** p / (G * G) * (
        ty * ty + 2.0 * ty * A * p / (p + 1.0) + A * A * p / (p + 2.0))


def q_slot_stable(G, h, w, n, K, ty):
    # VERBATIM from authentic analytic_hb.py (2ef2c5ad...)
    tw = G * h / 2.0
    if tw <= ty:
        return 0.0
    A = tw - ty
    p = (n + 1.0) / n
    c = n / (G * (n + 1.0) * K ** (1.0 / n))
    return 2.0 * w * c * A ** p / G * (ty + A * p / (p + 1.0))


def ana(kind, G, dims, n, K, ty):
    """R3 lambda semantics: stable q(G) for the given channel kind."""
    if kind == "pipe":
        return q_pipe_stable(G, dims[0], n, K, ty)
    return q_slot_stable(G, dims[0], dims[1], n, K, ty)


class N2MethodInability(Exception):
    """Typed whole-job routing event (R2 adaptation of authentic R3's
    captured-fallback delegation).  `.event` is one of 'no_bracket',
    'brent_valueerror', 'brent_runtimeerror', 'brent_overflow' — the caller
    classifies each as valid-input method inability and executes the
    approved whole-job Frozen restart.  Raised ONLY after admission; all
    other exceptions (e.g. expansion-phase ZeroDivisionError in the
    underflow region) propagate unchanged, exactly as in authentic R3."""

    def __init__(self, event, message):
        self.event = event
        super().__init__(f"{event}: {message}")


def n2_solve_final(kind, q, dims, n, K, ty, N=120, *, fluid=None):
    """Authentic R3 `n2_solve_final` inversion semantics (restored, R2).

    Body mirrors the authentic R3 source
    (`scripts/hpna01r3/c1c2_final.py` 3b36418b...) with its recorded
    expansion (`ana(ghi) > q`), initial upper check, 80-iteration
    exhaustion and narrow Brent exception classification.  The authentic
    delegation events (no_bracket / brent ValueError / RuntimeError /
    OverflowError, which in the research context delegated to the captured
    production solver) surface here as typed N2MethodInability events for
    the approved whole-job Frozen restart (Handoff §4.2 / A6 ledger).
    Admission (typed, identical to the authentic body) is enforced; the
    expansion-phase ZeroDivisionError underflow region propagates
    unchanged.  Returns the wall shear-stress gradient G (Pa/m)."""
    if (kind not in ("pipe", "slot")
            or len(dims) != (1 if kind == "pipe" else 2)
            or not all(isinstance(d, float) and math.isfinite(d) and d > 0.0
                       for d in dims)
            or not (isinstance(n, float) and math.isfinite(n) and n > 0.0)
            or not (isinstance(K, float) and math.isfinite(K) and K > 0.0)
            or not (isinstance(ty, float) and math.isfinite(ty) and ty >= 0.0)
            or not (isinstance(q, float) and math.isfinite(q) and q >= 0.0)):
        raise ValueError("n2_solve_final: invalid input (admission rejected)")
    glo = (2.0 * ty / (dims[0] if kind == "slot" else 2.0 * dims[0])) \
        if ty > 0 else 1e-9
    ghi = max(glo * 2.0 + 1.0, 1.0)
    # authentic R3 expansion: original initial check + 80-iteration loop on
    # `ana(ghi) > q` (the R1 reconstruction's `f(ghi) > q` equivalent is
    # corrected here; Architect diagnostic 8/8 + 1024/1024 in pinned env)
    if ana(kind, ghi, dims, n, K, ty) <= q:
        ok = False
        for _ in range(80):
            if ana(kind, ghi, dims, n, K, ty) > q:
                ok = True
                break
            ghi *= 2.0
        if not ok:
            # authentic R3: SOLVE['no_bracket'] + captured-fallback
            # delegation -> typed whole-job routing event (R2 adaptation)
            raise N2MethodInability(
                "no_bracket", "80-step upper expansion exhausted")
    from scipy.optimize import brentq
    try:
        return float(brentq(lambda G: ana(kind, G, dims, n, K, ty) - q,
                            glo if glo > 0 else 1e-300,
                            ghi, xtol=XTOL, rtol=RTOL, maxiter=MAXITER))
    except ValueError:
        # scipy brentq bracket/sign condition (callback ValueError
        # impossible: the kernels raise only OverflowError — measured)
        raise N2MethodInability(
            "brent_valueerror", "scipy brentq bracket/sign condition") from None
    except RuntimeError:
        # scipy brentq convergence failure
        raise N2MethodInability(
            "brent_runtimeerror", "scipy brentq convergence failure") from None
    except OverflowError:
        # analytic kernel arithmetic overflow at extreme G (measured form:
        # OverflowError(34, 'Numerical result out of range'))
        raise N2MethodInability(
            "brent_overflow", "analytic kernel arithmetic overflow") from None


# ---- fail-closed self-verification ------------------------------------------
# External anchor: the archived qualified R4A witness-probe vector
# (candidate inputs; G recorded from the qualified candidate's probe).
_ANCHOR_INPUTS = (0.02, (0.108394,), float.fromhex("0x1.7e46864e0c7e9p-2"),
                  float.fromhex("0x1.05448e105b49dp+0"),
                  float.fromhex("0x1.be9376374fcadp-59"))
_ANCHOR_G_HEX = "0x1.06aa0860c757cp+6"

# Deterministic grid (same domain the compiled kernel was qualified on).
_GRID = [
    ("pipe", 0.02, (0.108394,), 0.6, 0.4, 2.0),
    ("pipe", 0.005, (0.054197,), 0.35, 1.2, 0.0),
    ("slot", 0.0125, (0.0333375, 0.872774), 0.6, 0.4, 2.0),
    ("slot", 0.03, (0.02, 0.5), 0.8, 0.05, 0.1),
    ("pipe", 0.09, (0.1778,), 1.0, 0.02, 0.0),
    ("slot", 0.05, (0.05, 0.3), 0.45, 2.5, 12.0),
    ("pipe", 1e-4, (0.02,), 0.2, 8.0, 30.0),
    ("slot", 0.002, (0.01, 0.2), 0.9, 0.01, 0.05),
]


def verify_reference():
    """Fail-closed self-check.  Returns True only if every anchor holds."""
    try:
        g = n2_solve_final("pipe", *_ANCHOR_INPUTS)
        if g.hex() != _ANCHOR_G_HEX:
            return False
        # internal consistency: stable form == expanded form (benign inputs)
        G, R, n, K, ty = 85.0, 0.054197, 0.6, 0.4, 2.0
        if q_pipe_stable(G, R, n, K, ty) != q_pipe_expanded(G, R, n, K, ty):
            return False
        for kind, q, dims, n, K, ty in _GRID:
            g = n2_solve_final(kind, q, dims, n, K, ty)
            if not (type(g) is float and math.isfinite(g) and g > 0.0):
                return False
            # bracket sanity: f(a_lo) <= 0 <= f(ghi) shape for this grid
            lo = (2.0 * ty / (dims[0] if kind == "slot" else 2.0 * dims[0])) \
                if ty > 0 else 1e-9
            if ana(kind, max(lo, 1e-300) if lo > 0 else 1e-300, dims, n, K,
                   ty) - q > 0.0:
                return False
        return True
    except Exception:
        return False


if __name__ == "__main__":
    print(f"module_sha256={MODULE_SHA256}")
    print(f"verify={verify_reference()}")
