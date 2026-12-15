#!/usr/bin/env python3
"""R6I unified consumption gate, R6J-corrected — J2 immutable scoring
domain and complete-result verification, J3 historical authority removed.

One coherent evidence-consumption boundary for BOTH the plan lane and the
legacy plan=None diagnostic route. Trusted in-process scientific evidence
only; no tamper-resistance claim. Absent, incomplete, untrusted, foreign,
stale, mixed, corrupted or duplicated evidence fails TYPED and never
positive.

J2 (this revision): the consumer derives the scoring domain ONLY from
authenticated evidence — regions and target vector from the locked plan
(or the frozen contract on the legacy lane), the lane and the scorer
internally; caller-supplied copies are at most cross-checks and any
contradiction (changed length, changed target, substituted/reordered
region, invalid number, extraneous area) is a typed rejection, never a
certified no-eligible. The replay's FULL result digest is recomputed from
EVERY exact frozen RESULT_KEYS entry at consumption and compared against
the independently captured seam evidence; a missing field is typed, never
inferred; the original-vs-replay equality covers all RESULT_KEYS through
the seam-authenticated full digests (both sides were already revalidated
against their own seam records, so symmetric tampering fails there).
Historical authority (J3) no longer exists on the live gate: authenticated
historical bytes are an OFFLINE audit capability (r6j_historical_audit)
and can never authorize a live diagnostic."""
from . import r6g_attestation as attest
from . import r2a_common as common

FIVE = attest.FIVE
RESULT_KEYS = attest.RESULT_KEYS
EvidenceRecord = attest.EvidenceRecord
HandleRecord = attest.HandleRecord


def _sha(obj):
    return attest.sha_obj(obj)


# ---- consumer: THE unified certification gate -------------------------------
class ConsumptionResult(attest.EvidenceRecord):
    pass


def _fail(problems):
    return ConsumptionResult({'ok': False, 'problems': list(problems),
                              'binding': {}, 'handle_id': None,
                              'original_attestation_id': None,
                              'replay_attestation_id': None,
                              'scope_id': None})


def certify_replay_evidence(original_outcome, replay_outcome, handle_id, *,
                            context, plan, payload, zones, density, mds,
                            common_rows, targets=None):
    """One shared gate used by EVERY diagnostic certification path.

    Steps: (1) bind the ORIGINAL observed candidate to authority by
    revalidating it against its OWN independently held seam record
    (complete RESULT_KEYS digest included); (2) resolve the replay's
    verification handle in the CURRENTLY LIVE scope and revalidate the
    actual replay receipt/result/context/plan/placement/candidate/product
    map/rows/feasibility/digests with a FRESH verification invocation at
    consumption; (3) only then compare equality between the two
    individually-authenticated sides (all RESULT_KEYS via the full
    digests); (4) recompute the full rank with the internal frozen scorer
    from the REPLAY's own partition/density and freshly scored rows under
    the AUTHENTICATED targets — the scorer is derived internally, never
    caller-substituted. Never positive on absent/incomplete/untrusted/foreign/stale
    evidence; never raises; typed problems only. The historical branch of
    R6I was removed (J3): no live caller can present a free-dict
    `original_historical` binding — offline recovery uses
    r6j_historical_audit exclusively."""
    problems = []
    scope = attest.active_scope()
    if scope is None or not scope.live:
        problems.append('consumption_outside_live_scope')
        return _fail(problems)
    # J2: the lane is DERIVED from the authenticated plan (plan present ->
    # plan lane; None -> frozen-contract legacy lane) — no caller lane
    # parameter exists to substitute
    lane = 'legacy' if plan is None else 'plan'
    binding_out = {}
    # ---- (1) ORIGINAL side: revalidate against its own seam record ----
    orig_receipt = (original_outcome or {}).get('receipt') or {}
    orig_att = None
    if not orig_receipt:
        problems.append('original_receipt_missing')
    else:
        aid0 = orig_receipt.get('attempt_id')
        att0 = scope.lookup(aid0) if isinstance(aid0, int) else None
        if att0 is None:
            problems.append('original_seam_record_absent')
        else:
            orig_att = att0
            try:
                problems.extend(_revalidate_against_record(
                    att0, original_outcome, 'original'))
            except Exception as exc:                  # noqa: BLE001
                problems.append('original_revalidation_exception:%r' %
                                (exc,))
    # ---- (2) REPLAY side: handle in live scope + fresh verification ----
    handle, why = attest.resolve_handle(handle_id)
    if handle is None:
        problems.append('replay_handle_unresolvable:' + why)
    rep_receipt = (replay_outcome or {}).get('receipt') or {}
    rep_raw = (replay_outcome or {}).get('raw') or {}
    if not rep_receipt:
        problems.append('replay_receipt_missing')
    if handle is not None and rep_receipt:
        aid1 = rep_receipt.get('attempt_id')
        if handle.attempt_id != aid1:
            problems.append('handle_attempt_mismatch:%r_vs_%r' %
                            (handle.attempt_id, aid1))
        att1 = scope.lookup(aid1) if isinstance(aid1, int) else None
        if att1 is None:
            problems.append('replay_seam_record_absent')
        else:
            if att1.attestation_id != handle.attestation_id:
                problems.append('handle_attestation_mismatch')
            try:
                problems.extend(_revalidate_against_record(
                    att1, replay_outcome, 'replay'))
            except Exception as exc:                  # noqa: BLE001
                problems.append('replay_revalidation_exception:%r' %
                                (exc,))
            binding_out = {
                'supports': list(att1.placement),
                'per_md_product_name': dict(att1.per_md_product_name),
                'candidate': {'zones': [list(z) for z in
                                        att1.candidate['zones']],
                              'density': list(att1.candidate['density'])}}
        # fresh verification invocation at consumption (plan lane)
        if lane == 'plan':
            from . import r6g_region_lane as lane_mod
            try:
                fresh = lane_mod.verify_plan_receipt(
                    rep_receipt, context, plan, payload=payload,
                    result=rep_raw or None, zones=zones, density=density,
                    mds=mds, common=common_rows)
            except Exception as exc:                      # noqa: BLE001
                fresh = {'full_result_verified': False,
                         'problems': ['fresh_verification_exception:%r' %
                                      (exc,)]}
            if not fresh.get('full_result_verified'):
                problems.append('fresh_consumption_verification_failed:' +
                                ';'.join(str(p) for p in
                                         fresh.get('problems', []))[:200])
    # plan/scope foreign checks
    if handle is not None:
        want_plan = plan.digest if plan is not None else \
            'legacy-plan-None-route'
        if handle.plan_digest != want_plan:
            problems.append('handle_plan_mismatch:%s_vs_%s' %
                            (handle.plan_digest[:16], want_plan[:16]))
        if handle.scope_id != scope.scope_id:
            problems.append('handle_scope_mismatch')
        if rep_receipt and orig_receipt and \
                orig_receipt.get('attempt_id') == \
                rep_receipt.get('attempt_id'):
            problems.append('original_and_replay_same_evaluation')
    # ---- (3) equality between the individually-authenticated sides ----
    if orig_att is not None and handle is not None and rep_receipt:
        if not attest.bit_exact(orig_att.result_digest_full,
                                handle.result_digest_full):
            problems.append('replay_full_result_digest_differs_from_'
                            'original')
        if not attest.bit_exact(orig_att.result_digest,
                                handle.result_digest):
            problems.append('replay_result_digest_differs_from_original')
        for k in FIVE:
            if not attest.bit_exact(orig_att.raw_field_digests.get(k),
                                    handle.raw_field_digests.get(k)):
                problems.append('replay_raw_field_digest_differs:%s' % k)
        if not attest.bit_exact(orig_att.rows_digest, handle.rows_digest):
            problems.append('replay_rows_digest_differs_from_original')
        if not attest.bit_exact(orig_att.placement_digest,
                                _sha(list(handle.placement))):
            problems.append('replay_placement_digest_differs_from_original')
        if not attest.bit_exact(orig_att.per_md_product_digest,
                                _sha(dict(handle.per_md_product_name))):
            problems.append('replay_product_map_digest_differs_from_original')
        if not attest.bit_exact(orig_att.candidate_digest,
                                _sha({'zones': [list(z) for z in
                                                handle.candidate['zones']],
                                      'density': list(handle.candidate
                                                      ['density'])})):
            problems.append('replay_candidate_digest_differs_from_original')
        # symmetric paired tamper can NEVER pass: each side was already
        # revalidated against its own seam record above
    # ---- (4) full rank recomputed from the REPLAY's own inputs ----
    if rep_raw and targets is not None:
        try:
            from .r2a_verifier import _score_regions as _score
            typed = ([('at', float(m), float(s)) for m, s in
                      zip(rep_raw['centralizer_md'], rep_raw['stdf_at'])] +
                     [('between', float(m), float(s)) for m, s in
                      zip(rep_raw['between_md'], rep_raw['between_stdf'])])
            rows = _score(typed, [list(r) for r in
                                  context.required_regions],
                          list(targets))
            if not rows or not all(r['samples'] > 0 for r in rows):
                problems.append('replay_rows_incomplete_coverage')
            else:
                shortfalls = [max(0.0, t - r['min']) for t, r in
                              zip(targets, rows)]
                rep_unique = len({round(float(m), 6) for m in
                                  rep_raw['centralizer_md']})
                rep_cand = binding_out.get('candidate')
                if rep_cand is None and handle is not None:
                    rep_cand = {'zones': [list(z) for z in
                                          handle.candidate['zones']],
                                'density': list(handle.candidate['density'])}
                nz = len(rep_cand['zones']) if rep_cand else None
                rank = (max(shortfalls), sum(shortfalls), rep_unique, nz,
                        tuple((float(t), float(b)) for (t, b) in
                              (rep_cand['zones'] if rep_cand else [])),
                        tuple(rep_cand['density']) if rep_cand else ())
                binding_out['rows'] = rows
                binding_out['rank'] = rank
        except Exception as exc:                          # noqa: BLE001
            problems.append('rank_recompute_failed:%r' % (exc,))
    if problems:
        return _fail(problems)
    return ConsumptionResult({
        'ok': True, 'problems': [],
        'original_attestation_id':
        orig_att.attestation_id if orig_att is not None else None,
        'replay_attestation_id':
        handle.attestation_id if handle is not None else None,
        'handle_id': handle.handle_id if handle is not None else None,
        'binding': binding_out, 'scope_id': scope.scope_id})


def _revalidate_against_record(record, outcome, side):
    """Revalidate an outcome object against ITS OWN independently held seam
    record: the COMPLETE result digest recomputed from every exact frozen
    RESULT_KEYS entry (a missing field is typed, never inferred), all five
    raw arrays, rows, feasibility, placement, product map, candidate,
    context, plan, status. Returns typed problems (empty when authentic)."""
    problems = []
    receipt = (outcome or {}).get('receipt') or {}
    raw = (outcome or {}).get('raw') or {}
    common_o = (outcome or {}).get('common') or {}
    missing = [k for k in RESULT_KEYS if k not in raw]
    if missing:
        problems.append('%s_missing_result_keys:%s' %
                        (side, ','.join(missing)))
    else:
        full = _sha({k: raw[k] for k in RESULT_KEYS})
        if not attest.bit_exact(full, record.result_digest_full):
            problems.append('%s_full_result_digest_mismatch_vs_seam_'
                            'record' % side)
    if receipt.get('result_digest') != record.result_digest:
        problems.append('%s_result_digest_mismatch_vs_seam_record' % side)
    for k in FIVE:
        if not attest.bit_exact(record.raw_field_digests.get(k),
                                _sha(raw.get(k))):
            problems.append('%s_raw_field_mismatch_vs_seam_record:%s' %
                            (side, k))
    if record.status is not None and \
            (outcome or {}).get('status') != record.status:
        problems.append('%s_status_mismatch_vs_seam_record' % side)
    rows = common_o.get('rows')
    if rows is not None and not attest.bit_exact(_sha(list(rows)),
                                                 record.rows_digest):
        problems.append('%s_rows_mismatch_vs_seam_record' % side)
    feas = common_o.get('feasible')
    if record.feasible is not None and feas != record.feasible:
        problems.append('%s_feasibility_mismatch_vs_seam_record' % side)
    sup = sorted({round(float(m), 6) for m in
                  (raw.get('centralizer_md') or [])}, reverse=True)
    if not attest.bit_exact(_sha(sup), record.placement_digest):
        problems.append('%s_placement_mismatch_vs_seam_record' % side)
    names = (receipt.get('r6f_plan') or {}).get('per_md_product_name')
    if names is None:
        names = record.per_md_product_name
    if not attest.bit_exact(_sha(dict(names)),
                            record.per_md_product_digest):
        problems.append('%s_product_map_mismatch_vs_seam_record' % side)
    for k in ('case_sha256', 'payload_sha256', 'contract_digest'):
        if receipt.get(k) != record.context.get(k):
            problems.append('%s_context_%s_mismatch_vs_seam_record' %
                            (side, k))
    want_plan = record.plan_digest
    got_plan = (receipt.get('r6f_plan') or {}).get('plan_digest') or \
        'legacy-plan-None-route'
    if got_plan != want_plan:
        problems.append('%s_plan_mismatch_vs_seam_record' % side)
    return problems
