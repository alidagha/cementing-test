#!/usr/bin/env python3
"""R6F §4 — zero-count / zero-sample ruling checker (approved rule).

Ruling: distinguish zero INSTALLED SUPPORTS from zero SAMPLED POINTS. Sample
membership is derived from the authoritative raw arrays using the frozen
inclusive window (rt - 1e-6 <= md <= rb + 1e-6).

  * a zone/region with no sampled point displays None/N/A (the native 2.0
    internal empty sentinel is never a physical 200%);
  * a zero-support zone WITH an actual sampled point must report its actual
    minimum and reconcile native vs mechanical (1e-12);
  * a required region without samples cannot pass (frozen scorer already
    enforces CANNOT_PASS);
  * no threshold tolerance change; the frozen comparison policy for native UI
    display reconciliation is separate from feasibility.

Checks native zone results (adapter solve_static output) against the
mechanical profile window minima, and provides negative-mutation controls.
"""
import math

from .r2a_verifier import WINDOW


def window_min(profile, top, bottom):
    """Mechanical window minimum from the ACTUAL raw arrays under the frozen
    inclusive window; 2.0 sentinel when no sample exists."""
    best, best_d = None, None
    for md, s in zip(profile.get('centralizer_md') or [],
                     profile.get('stdf_at') or []):
        if top - WINDOW <= float(md) <= bottom + WINDOW and \
                s is not None and math.isfinite(float(s)):
            if best is None or float(s) < best:
                best, best_d = float(s), float(md)
    for md, s in zip(profile.get('between_md') or [],
                     profile.get('between_stdf') or []):
        if top - WINDOW <= float(md) <= bottom + WINDOW and \
                s is not None and math.isfinite(float(s)):
            if best is None or float(s) < best:
                best, best_d = float(s), float(md)
    if best is None:
        return None, None, 0
    return best, best_d, 1


def check_zone(native_zone, mech_profile, zone_bounds):
    """Check ONE zone under the ruling. native_zone: {'count', 'min_stdf'}
    (adapter solve_static zone row); mech_profile: the mechanical raw arrays;
    zone_bounds: (top, bottom)."""
    count = native_zone.get('count')
    nmin = native_zone.get('min_stdf')
    top, bottom = zone_bounds
    mech_min, mech_md, n_samples = window_min(mech_profile, top, bottom)
    detail = {'zone': [top, bottom], 'installed_supports': count,
              'native_min_stdf': nmin, 'sampled_points': n_samples,
              'mechanical_window_min': mech_min,
              'mechanical_window_min_md': mech_md}
    if count is None or not isinstance(count, int) or isinstance(count, bool):
        return False, dict(detail, verdict='malformed_count')
    if n_samples == 0:
        # no sampled point at all: native may be None; mechanical must show
        # the empty sentinel (2.0) — never a physical value
        ok = (nmin is None) or \
            (mech_min is None and abs(float(nmin) - 2.0) <= 1e-12)
        detail['verdict'] = 'empty_optional_zone_none_na'
        return bool(ok), detail
    # at least one sampled point exists: report the ACTUAL minimum and
    # reconcile native vs mechanical
    if nmin is None:
        detail['verdict'] = 'sampled_zone_native_missing'
        return False, detail
    if mech_min is None:
        detail['verdict'] = 'sampled_zone_mechanical_missing'
        return False, detail
    ok = abs(float(nmin) - float(mech_min)) <= 1e-12
    detail['verdict'] = 'sampled_zone_reconciled' if ok else \
        'sampled_zone_mismatch'
    return bool(ok), detail


def check_direct_check(native_zones, mech_profile, zone_bounds_list):
    """Full R6F zero-count/zero-sample reconciliation over all zones.
    Returns (all_ok, per-zone details, corrected legacy flag)."""
    details = []
    ok_all = True
    for z, bounds in zip(native_zones, zone_bounds_list):
        ok, d = check_zone(z, mech_profile, bounds)
        ok_all &= ok
        details.append(d)
    # corrected legacy flag semantics: TRUE iff every zero-support zone is
    # EITHER an empty (unsampled) optional zone reported as None/N-A with the
    # 2.0 internal sentinel, OR a sampled zero-support zone whose actual
    # minimum reconciles native vs mechanical. The old semantics ("every
    # zero-count zone shows None or 2.0") was misleading for sampled
    # zero-support zones and is superseded by this rule.
    corrected_flag = ok_all
    return ok_all, details, corrected_flag


def negative_mutations(native_zones, mech_profile, zone_bounds_list):
    """Mutation-based controls: each must FAIL under the checker."""
    fails = []
    if native_zones and mech_profile:
        z0 = dict(native_zones[0])
        b0 = zone_bounds_list[0]
        mm, _md, n0 = window_min(mech_profile, *b0)
        # M1: sampled zone with fabricated native None must fail
        if n0 > 0:
            ok, _ = check_zone(dict(z0, min_stdf=None), mech_profile, b0)
            if not ok:
                fails.append('M1_sampled_native_none_rejected')
        # M2: value tampering must fail
        if n0 > 0 and z0.get('min_stdf') is not None:
            ok, _ = check_zone(dict(z0, min_stdf=float(z0['min_stdf']) + 0.5),
                               mech_profile, b0)
            if not ok:
                fails.append('M2_value_tamper_rejected')
        # M3: unsampled zone fabricating a native value != sentinel must fail
        if n0 == 0:
            ok, _ = check_zone(dict(z0, min_stdf=1.0), mech_profile, b0)
            if not ok:
                fails.append('M3_empty_zone_fake_value_rejected')
    return fails
