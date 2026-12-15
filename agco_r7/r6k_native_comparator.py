#!/usr/bin/env python3
"""R6K 2B — fair native comparator for Dual plans (research wrapper; NO
frozen-file edits, no native-algorithm/budget/policy change).

Audited route: `r5b_native.native_baseline_candidate` constructs native
zones from `ctx.required_regions` with ONE case-level
`case['target']['value']` and ONE `ctx.product_nr`, and `r3_baselines.
baseline_bridge` binds the whole string with a single product — a Dual
plan with discriminating products and unequal targets would be compared
against a DIFFERENT Single plan. The frozen adapter itself accepts per-
zone `target_standoff`/`product_nr` (+ official catalog products and
validated custom records), so the fair comparator is pure plumbing:

1. build native zone dicts from the IMMUTABLE plan entries (per-region
   product identity — official catalog nr or custom record id — and
   per-region target; certified density ladder);
2. invoke the EXISTING `adapter.solve_static(..., mode='optimize')`
   unchanged (native sequential optimization sees exactly the same
   geometry, product identities and per-region targets);
3. bridge with the EXISTING `validate_density_vector` + `place_zones`
   reconstruction (`representable` = generator reconstruction equals the
   native-emitted MD set);
4. ONE fresh whole-string verified admission through the SAME plan lane
   as the search (`plan_bind_and_verify` + `verify_plan_receipt` —
   plan-aware per-MD product mapping, deep-side ownership, both-region
   inclusive scoring) — not a second full search;
5. unchanged feasible-floor policy: `feasible_comparator` only if
   representable + ADMITTED + feasible + certifiable + full result
   verified; otherwise a typed `no_floor_claim` with the exact reason
   (never a proven-infeasibility claim, never a different Single plan).

R6K v1.2 wiring: the comparator is the ACTUAL A2NI native prepass for
region plans. It requires the EXACT original native state of the current
input, passed explicitly at the invocation seam (`native_state`);
a fabricated reconstruction (`case_native_state`) or a case-ID lookup of
the old sealed corpus is not a comparator — without the exact state the
result is typed `no_comparator_unavailable_state`. Before any solve the
rebuilt native payload's mechanical projection must be canonically equal
to the admitted payload's (casing, wellbore/active domain, survey,
Layered Fluids and all other mechanics fields), with only the
deliberately changed zone product/target mapping differing; mismatch
types `no_comparator_state_mismatch`.

The original Single path (`native_baseline_candidate`) and the frozen
A2NI source are byte-identical/untouched. The native solve is not a
frozen-contract mechanical call (it invokes the engine directly, outside
the evaluator ledger); the plan-lane admission calls ARE seam-captured
and accounted normally."""
import json


def _mechanical_projection(payload):
    """Every top-level payload key EXCEPT the deliberately changed zone
    product/target mapping (zones/products) — casing, wellbore/active
    domain, survey, fluids (Layered Fluids included) and all other
    mechanics fields."""
    return {k: v for k, v in payload.items()
            if k not in ('zones', 'products')}


def _canonical_hash(obj):
    import hashlib
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     default=str).encode()).hexdigest()


def plan_native_comparator(ctx, payload, plan, *, native_state=None,
                           label='R6K:dual-native-comparator'):
    """Fair Dual native comparator through the preapproved adapter seam.

    `native_state` MUST be the exact original native state materialized
    from the current input (the harness loader returns it under its
    scoped explicit baseline binding). A fabricated reconstruction or a
    case-ID lookup is NOT a comparator: with no exact state the result is
    a typed `no_comparator_unavailable_state`, never a fabricated
    baseline and never a silent Single fallback."""
    import time
    from . import r5b_native as r5b
    import centralizer_adapter as adapter
    from . import r6g_region_lane as lane
    from .r2a_contract import validate_density_vector, ContractError
    from .r2a_common import place_zones
    from . import r6g_attestation as attest

    out = {'label': label, 'case_id': getattr(ctx, 'case_id', None),
           'plan_digest': plan.digest,
           'mapping': {'source': 'immutable plan entries',
                       'per_region_product': [], 'per_region_target': []}}
    if not isinstance(native_state, dict):
        out.update({'status': 'no_comparator_unavailable_state',
                    'why': 'the exact original native state was not '
                           'supplied at the invocation seam; a fabricated '
                           'reconstruction or case-id lookup is not a '
                           'comparator'})
        return out
    products = []
    customs = []
    for e in plan.entries:
        prod = e.product
        if prod.get('source') == 'official':
            rec = r5b.catalog_lookup(int(prod['nr']))
            if rec not in products:
                products.append(rec)
            out['mapping']['per_region_product'].append(
                {'region_index': e.region_index, 'source': 'official',
                 'nr': int(prod['nr'])})
        else:
            cid = prod.get('custom_product_id')
            rec = None
            for cr in plan.custom_records:
                if cr.get('custom_id') == cid:
                    rec = dict(cr)
                    break
            if rec is None:
                out.update({'status': 'no_floor_claim',
                            'why': 'custom product %r missing from the '
                                   'owned plan custom records' % (cid,)})
                return out
            if all(c.get('custom_id') != cid for c in customs):
                customs.append(rec)
            out['mapping']['per_region_product'].append(
                {'region_index': e.region_index, 'source': 'custom',
                 'custom_product_id': cid})
        out['mapping']['per_region_target'].append(
            {'region_index': e.region_index, 'target': float(e.target)})
    zones_dicts = [{'top_md': float(e.top_md), 'bottom_md': float(e.bottom_md),
                    'density': '1/4',
                    'target_standoff': float(e.target),
                    'target_standoff_pct': float(e.target) * 100.0,
                    'product_nr': (int(e.product['nr']) if
                                   e.product.get('source') == 'official'
                                   else None),
                    'custom_product_id': (e.product.get('custom_product_id')
                                          if e.product.get('source') ==
                                          'custom' else None)}
                   for e in plan.entries]
    # Rebuild the native payload from the ORIGINAL state and the locked
    # plan with the existing adapter, and demonstrate actual canonical
    # equality of ALL mechanical inputs (casing, wellbore/active domain,
    # survey, fluids and other mechanics fields) with the admitted
    # payload, EXCEPT the deliberately changed zone product/target
    # mapping. Products and targets are checked against the immutable
    # plan (above). A mismatch types the comparator unavailable BEFORE
    # any solve — wrong-case state or changed fluid profiles can never
    # produce a fabricated baseline.
    try:
        native_payload = adapter.build_static_payload(
            native_state, zones_dicts, products, mode='optimize',
            custom_products=tuple(customs))
    except Exception as exc:                              # noqa: BLE001
        out.update({'status': 'no_comparator_state_mismatch',
                    'why': 'the exact native state is inconsistent with '
                           'the current input: %r' % (exc,)})
        return out
    if native_payload is None:
        out.update({'status': 'no_comparator_unavailable_state',
                    'why': 'the original state yields a Centralizer N/A '
                           'native job for this input'})
        return out
    mech_native = _mechanical_projection(native_payload)
    mech_admitted = _mechanical_projection(payload)
    equal_mech = _canonical_hash(mech_native) == _canonical_hash(mech_admitted)
    out['native_input_identity'] = {
        'mechanical_projection_equal': equal_mech,
        'native_mechanical_projection_sha256': _canonical_hash(mech_native),
        'admitted_mechanical_projection_sha256':
            _canonical_hash(mech_admitted),
        'expected_differing_keys': ['zones', 'products'],
        'layered_fluids_present': bool(
            (mech_native.get('fluids') or {}).get('annulus_fluids') and
            len((mech_native.get('fluids') or {}).get('annulus_fluids') or
                []) >= 1)}
    if not equal_mech:
        differing = sorted(k for k in set(mech_native) | set(mech_admitted)
                           if json.dumps(mech_native.get(k), sort_keys=True,
                                         default=str) !=
                           json.dumps(mech_admitted.get(k), sort_keys=True,
                                      default=str))
        out['native_input_identity']['differing_mechanical_keys'] = differing
        out.update({'status': 'no_comparator_state_mismatch',
                    'why': 'the supplied native state does not match the '
                           'current input mechanical identity: %s' %
                           (','.join(differing) or 'projection differs')})
        return out
    try:
        t0 = time.perf_counter()
        profile = lane.eng.optimize_placement(native_payload)
        native_res = adapter._normalized_solver_result(
            native_payload, profile, "optimize", zone_sources=zones_dicts)
        out['native_wall_s'] = round(time.perf_counter() - t0, 2)
    except Exception as exc:                              # noqa: BLE001
        out.update({'status': 'no_floor_claim',
                    'why': 'native adapter rejected the plan mapping: %r'
                    % (exc,)})
        return out
    if native_res is None:
        out.update({'status': 'no_floor_claim',
                    'why': 'native optimizer returned None'})
        return out
    zones = [tuple(r) for r in ctx.required_regions]
    zrows = native_res.get('zones', [])
    raw_vec = [z.get('density_computed') for z in zrows]
    native_md = sorted({round(float(m), 6) for z in zrows
                        for m in z.get('centralizer_md', [])}, reverse=True)
    out['native_seen'] = {
        'zones_seen_by_native': [
            {'top_md': z['top_md'], 'bottom_md': z['bottom_md'],
             'target': z.get('target'),
             'product_nr': z.get('product_nr'),
             'custom_product_id': z.get('custom_product_id'),
             'product_name': z.get('product_name'),
             'product_kind': z.get('product_kind')} for z in zrows],
        'native_zone_verdicts': [z.get('meets_target') for z in zrows],
        'native_emitted_supports': len(native_md)}
    try:
        dvec = validate_density_vector(raw_vec, len(zones))
    except ContractError as ce:
        out.update({'status': 'no_floor_claim',
                    'why': 'native density vector not representable: %s' %
                    (ce.classes,), 'native_status_only': True})
        return out
    placed, _gen = place_zones(payload, zones, density=list(dvec))
    representable = sorted({round(float(m), 6) for m in placed},
                           reverse=True) == native_md
    out['bridge'] = {'density_vector': list(dvec),
                     'generator_reconstructed_supports': len(placed),
                     'representable': representable}
    if not representable:
        out.update({'status': 'no_floor_claim',
                    'why': 'generator reconstruction differs from the '
                           'native-emitted MD set (retained as comparator '
                           'only; no unearned savings)',
                    'native_status_only': True})
        return out
    # ONE fresh whole-string verified admission through the SAME plan lane
    pctx = lane.PlanCertContext.from_context(ctx, plan)
    v_rep = lane.plan_bind_and_verify(
        pctx, payload, zones, sorted(placed, reverse=True), [],
        density=list(dvec), label=label, lane='certification', plan=plan)
    admitted = v_rep.get('status') == 'ADMITTED'
    feasible = bool((v_rep.get('common') or {}).get('feasible'))
    certifiable = bool(v_rep.get('certifiable'))
    full = False
    if admitted:
        vrr = lane.verify_plan_receipt(
            v_rep['receipt'], pctx, plan, payload=payload,
            result=v_rep.get('raw') or None, zones=zones, density=list(dvec),
            mds=sorted(placed, reverse=True),
            common=v_rep.get('common'))
        full = bool(vrr.get('full_result_verified'))
        out['independent'] = {
            'status': v_rep.get('status'), 'feasible': feasible,
            'certifiable': certifiable, 'full_result_verified': full,
            'attempt_id': v_rep['receipt'].get('attempt_id'),
            'handle_id': vrr.get('verification_handle'),
            'rows': v_rep.get('common', {}).get('rows'),
            'receipt': {k: v_rep['receipt'].get(k) for k in
                        ('candidate_digest', 'density_vector',
                         'placement_sha256', 'result_digest', 'fresh',
                         'lane')}}
        out['per_md_product_map_verified'] = bool(vrr.get('problems')) is \
            False
        out['positions_md'] = [float(m) for m in
                               sorted(placed, reverse=True)]
    else:
        out['independent'] = {'status': v_rep.get('status'),
                              'classes': v_rep.get('classes', []),
                              'feasible': feasible,
                              'certifiable': certifiable}
    if representable and admitted and feasible and certifiable and full:
        out.update({'status': 'feasible_comparator',
                    'zones': [list(z) for z in zones],
                    'density_vector': list(dvec),
                    'supports': len(placed)})
    else:
        out.update({'status': 'no_floor_claim',
                    'why': 'representable=%s independent_status=%s '
                           'feasible=%s certifiable=%s full_result_verified'
                           '=%s' % (representable, v_rep.get('status'),
                                    feasible, certifiable, full)})
    return out


def original_single_comparator(ctx, payload, *, case=None,
                               label='R6K:single-native-comparator'):
    """The UNTOUCHED original Single route (r5b_native), for parity tests."""
    from . import r5b_native as r5b
    return r5b.native_baseline_candidate(ctx, payload, case=case,
                                         label=label)
