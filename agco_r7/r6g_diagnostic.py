#!/usr/bin/env python3
"""R6G diagnostic, R6J-corrected — search-completion authority from the
real seam + immutable scoring domain.

J1/J2: a diagnostic runs ONLY on a run-owned completion handle issued by
`r6g_completion.run_bounded_search` — the one controlled wrapper that
actually invoked the byte-identical frozen strategy_a2 and captured its
real return at the invocation seam into the live scope's registry. Caller
run objects, rosters, terminations or dictionaries can never obtain that
handle; the consumer reads the immutable captured record as authority and
uses only the seam-bound run object (an explicitly passed contradictory
`run` is a typed failure). Exact terminal, incumbent facts, counters,
ledger boundary (the captured SEARCH boundary, not the current total that
includes the diagnostic replay) come from the record — an externally
editable `_run` attribute confers no status.

The scoring domain is IMMUTABLE: regions and the target vector derive ONLY
from the authenticated locked plan (legacy lane: the frozen contract);
caller-supplied copies are cross-checks and any contradiction (changed
length, changed target, substituted/reordered region, invalid number,
extraneous area) is a typed rejection — a far-domain query can never be
certified as no-eligible. The lane and the scorer are derived internally;
`score_fn` and `miss_confirmed` authority are gone (a caller flag may
force NO diagnostic, never a miss). The best observed candidate derives
from the AUTHENTICATED complete captured roster (every entry digest-verified
against the snapshot and its owned seam record — a contradictory eligible
observation refuses the whole diagnostic rather than being silently
dropped), preserving the exact approved lexicographic rank. At consumption
the gate recomputes the FULL result digest from every exact frozen
RESULT_KEYS entry against independently captured seam evidence (missing
fields typed, never inferred), and the replay's recomputed rank and rows
must equal the authoritative best. Enforce positive shortfall for
TARGET_NOT_ACHIEVED; a genuine feasible completion is recorded truthfully
but never authorizes a miss. Only authenticated output asserts
positions_verified / diagnostic_design_certified; failures are explicitly
UNVERIFIED / NOT APPROVED; error/cancel/interruption are never represented
as a target miss; no approved schedule on a miss; installation clearance
NOT_VERIFIABLE. Historical checkpoint evidence is an OFFLINE audit
capability (r6j_historical_audit) and never a live authority.

Ranking (approved, unchanged): lexicographic max regional positive
shortfall, sum positive shortfalls, unique ACTUAL supports, zones count,
deterministic canonical key — on unrounded native fractions. zones stay
zone boundaries; no field, global-optimum or infeasibility claims."""
import json
import math

from . import r6g_attestation as attest
from . import r6g_completion as completion
from . import r6g_consumption as consumption
from . import r6g_region_lane as lane_mod
from .r2a_verifier import _score_regions

FIVE = attest.FIVE
RESULT_KEYS = attest.RESULT_KEYS


def _sha_obj(obj):
    return attest.sha_obj(obj)


def _arrays_complete_finite(raw):
    """Complete finite arrays with explicit shape checks; zones_min rows
    must have the exact native shape."""
    if not isinstance(raw, dict):
        return False, 'raw_not_dict'
    c_md, s_at = raw.get('centralizer_md'), raw.get('stdf_at')
    b_md, b_s = raw.get('between_md'), raw.get('between_stdf')
    for name, arr in (('centralizer_md', c_md), ('stdf_at', s_at),
                      ('between_md', b_md), ('between_stdf', b_s)):
        if not isinstance(arr, list):
            return False, f'shape:{name}'
    if len(c_md) != len(s_at) or len(b_md) != len(b_s):
        return False, 'shape:lengths'
    if not c_md:
        return False, 'shape:empty'
    for name, arr in (('centralizer_md', c_md), ('stdf_at', s_at),
                      ('between_md', b_md), ('between_stdf', b_s)):
        for v in arr:
            if v is None or isinstance(v, bool) or \
                    not isinstance(v, (int, float)) or \
                    not math.isfinite(float(v)):
                return False, f'nonfinite_or_malformed:{name}'
    zmin = raw.get('zones_min')
    if not isinstance(zmin, list) or not zmin:
        return False, 'shape:zones_min'
    for zr in zmin:
        if not isinstance(zr, dict) or \
                set(zr) != {'top_md', 'bottom_md', 'min_stdf', 'min_depth',
                            'density', 'target'}:
            return False, 'shape:zones_min_row'
    return True, None


def diag_lane_certified(raw_out):
    return raw_out.get('lane') == 'certification' and \
        raw_out.get('certifiable') is True


def eligible_candidates(run, regions, targets):
    """Non-authoritative analysis helper (kept for caller-side replay
    choice); the diagnostic itself derives its best from the AUTHENTICATED
    captured roster, never from this."""
    out = []
    for key, entry in run.seen.items():
        raw_out = entry.get('_raw') or {}
        if raw_out.get('status') != 'ADMITTED':
            continue
        receipt = raw_out.get('receipt') or {}
        if receipt.get('failure') is True:
            continue
        if not diag_lane_certified(raw_out):
            continue
        gen = receipt.get('generator') or {}
        if not gen.get('identity'):
            if not gen.get('skipped'):
                continue
        raw = raw_out.get('raw') or {}
        ok, why = _arrays_complete_finite(raw)
        if not ok:
            continue
        typed = ([('at', float(m), float(s)) for m, s in
                  zip(raw['centralizer_md'], raw['stdf_at'])] +
                 [('between', float(m), float(s)) for m, s in
                  zip(raw['between_md'], raw['between_stdf'])])
        rows = _score_regions(typed, [list(r) for r in regions],
                              list(targets))
        if not rows or not all(r['samples'] > 0 for r in rows):
            continue
        if any(r['min'] is None or not math.isfinite(r['min']) for r in
               rows):
            continue
        unique_supports = len({round(float(m), 6) for m in
                               raw['centralizer_md']})
        zones, dvec = key
        shortfalls = [max(0.0, t - r['min']) for t, r in zip(targets, rows)]
        out.append({'key': key, 'zones': [list(z) for z in zones],
                    'dvec': list(dvec), 'rows': rows,
                    'supports': unique_supports,
                    'recorded_supports': entry.get('supports'),
                    'zones_count': len(zones),
                    'max_shortfall': max(shortfalls),
                    'sum_shortfall': sum(shortfalls),
                    'shortfalls': shortfalls,
                    'raw': raw_out,
                    'per_md_product_name': ((raw_out.get('receipt') or {})
                                            .get('r6f_plan') or {})
                                           .get('per_md_product_name')})
    return out


def rank_key(cand):
    """Approved lexicographic ranking key (unrounded native fractions,
    unique ACTUAL supports)."""
    return (cand['max_shortfall'], cand['sum_shortfall'], cand['supports'],
            cand['zones_count'],
            tuple(tuple(z) for z in cand['key'][0]),
            tuple(cand['key'][1]))


def best_candidate(run, regions, targets):
    cands = eligible_candidates(run, regions, targets)
    if not cands:
        return None
    return min(cands, key=rank_key)


def verify_ranking_provenance(run, regions, targets, claimed_key):
    best = best_candidate(run, regions, targets)
    return best is not None and best['key'] == tuple(claimed_key)


def input_pins_valid(context, crecord, plan):
    """Input invalidation check (K2b): the current input bytes and the
    derived scoring domain must still match the owned record pins. Native
    contexts are immutable by type; this check also defends the non-frozen
    construction path. Returns (ok, reason)."""
    import hashlib as _hl
    try:
        if _hl.sha256(context.payload_bytes).hexdigest() != \
                crecord.payload_sha256:
            return False, 'payload_changed'
    except AttributeError:
        return False, 'context_unreadable'
    if plan is not None:
        domain_now = {'regions': [[float(e.top_md), float(e.bottom_md)]
                                  for e in plan.entries],
                      'targets': [float(t) for t in plan.targets()],
                      'source': 'locked plan'}
    else:
        domain_now = {'regions': [list(r) for r in context.required_regions],
                      'targets': list(context.targets),
                      'source': 'frozen contract'}
    domain_now['digest'] = _sha_obj(domain_now)
    if not attest.bit_exact(domain_now['digest'],
                            crecord.domain_pin['digest']):
        return False, 'domain_changed'
    return True, None


def _check_caller_copy(caller, derived, kind):
    """A caller-supplied regions/targets copy is a cross-check only: any
    contradiction (changed length, changed value, reordered region,
    invalid number, extraneous area) is a typed rejection."""
    if caller is None:
        return None
    try:
        norm_c = [[float(x) for x in item] if isinstance(item, (list,
                                                              tuple)) else
                  float(item) for item in caller]
        norm_d = [[float(x) for x in item] if isinstance(item, (list,
                                                               tuple)) else
                  float(item) for item in derived]
    except (TypeError, ValueError):
        return 'caller_%s_invalid_number' % kind
    if len(norm_c) != len(norm_d):
        return 'caller_%s_arity_mismatch:%d_vs_%d' % (kind, len(norm_c),
                                                      len(norm_d))
    if norm_c != norm_d:
        return 'caller_%s_contradicts_authenticated_domain' % kind
    return None


def _roster_best(crecord, run, regions, targets, problems):
    """Derive the best candidate from the AUTHENTICATED complete captured
    roster. Eligibility and rank are computed SOLELY from the owned
    snapshot records (decision-driving certifiability, generator
    admission/failure, region scoring rows, authentic actual support
    count) — never from a mutable live alias. A live object is read only
    for the gate's original-side revalidation of the SELECTED best, and
    only after its contents validate against the owned record; any
    contradictory observation refuses the whole diagnostic (never
    silently dropped). Genuine no-eligible (every snapshot-authentic
    candidate ineligible) stays typed and distinguishable from
    contradiction-refused evidence."""
    eligible = []
    for snap in crecord.evaluation_roster:
        key = (tuple(tuple(z) for z in snap['key'][0]),
               tuple(snap['key'][1]))
        entry = run.seen.get(key)
        if entry is None:
            problems.append('roster_key_missing_from_bound_run')
            continue
        raw_out = entry.get('_raw') or {}
        receipt = raw_out.get('receipt') or {}
        # authenticate the observation against the owned snapshot
        if (entry.get('status') or raw_out.get('status')) != snap['status']:
            problems.append('roster_status_contradicts_snapshot')
        if bool(entry.get('feasible')) != bool(snap['feasible']):
            problems.append('roster_feasibility_contradicts_snapshot')
        if receipt.get('attempt_id') != snap['attempt_id']:
            problems.append('roster_attempt_contradicts_snapshot')
        if snap['certifiable'] is not None and \
                diag_lane_certified(raw_out) != snap['certifiable']:
            problems.append('roster_certifiable_contradicts_snapshot')
        if snap['result_digest_full'] is None:
            # typed non-admission outcome: no eligibility is computed from
            # it, no fabricated design — keep it typed and excluded
            continue
        raw = raw_out.get('raw') or {}
        for k in FIVE:
            if not attest.bit_exact(snap['raw_field_digests'].get(k),
                                    _sha_obj(raw.get(k))):
                problems.append('roster_raw_field_contradicts_snapshot:%s'
                                % k)
        # complete-result authentication vs the owned record (ANY field
        # mutation refuses; no silent drop of a potentially better design)
        if all(k in raw for k in RESULT_KEYS):
            full = _sha_obj({k: raw[k] for k in RESULT_KEYS})
            if not attest.bit_exact(full, snap['result_digest_full']):
                problems.append('roster_full_result_contradicts_snapshot')
        else:
            problems.append('roster_missing_result_keys')
        if problems:
            continue
        # ---- eligibility and rank from OWNED records only ----
        if snap['status'] != 'ADMITTED':
            continue  # typed non-admission outcomes stay typed
        if snap['certifiable'] is not True:
            continue
        gen = snap.get('generator') or {}
        if not gen.get('identity_present') and not gen.get('skipped'):
            continue
        rows = snap.get('region_rows') or []
        if not rows or not all(r['samples'] > 0 for r in rows):
            continue
        if any(r['min'] is None or not math.isfinite(r['min']) for r in
               rows):
            continue
        supports_actual = snap.get('supports_actual')
        if not isinstance(supports_actual, int) or supports_actual <= 0:
            problems.append('roster_support_count_not_authentic')
            continue
        if snap.get('supports_count') is not None and \
                snap['supports_count'] != supports_actual:
            problems.append('roster_support_count_contradicts_snapshot')
            continue
        shortfalls = [max(0.0, t - r['min']) for t, r in
                      zip(targets, rows)]
        cand = {'key': key, 'zones': [list(z) for z in key[0]],
                'dvec': list(key[1]), 'rows': rows,
                'supports': supports_actual,
                'zones_count': snap['zones_count'],
                'max_shortfall': max(shortfalls),
                'sum_shortfall': sum(shortfalls),
                'shortfalls': shortfalls, 'raw': raw_out,
                'per_md_product_name':
                (receipt.get('r6f_plan') or {}).get('per_md_product_name')}
        eligible.append(cand)
    if not eligible:
        return None
    return min(eligible, key=rank_key)


def diagnostic_record(completion_handle_id, *, replay_outcome=None,
                      replay_handle_id=None, regions=None, targets=None,
                      force_no_diagnostic=False, run=None):
    """Typed diagnostic record through the unified consumption gate.

    completion_handle_id: the run-owned opaque handle issued at the real
    search seam (r6g_completion.run_bounded_search) — the ONLY completion
    authority. `run` may be passed only as the seam-bound object (identity
    enforced); regions/targets only as cross-checks of the authenticated
    domain; force_no_diagnostic may suppress a diagnostic but can never
    manufacture a miss."""
    problems = []
    scope = attest.active_scope()
    handle, crecord, why = completion.resolve_completion_handle(
        completion_handle_id)
    if handle is None:
        return _not_run('completion_authority_unresolvable:' + why,
                        'diagnostics require the run-owned completion '
                        'handle captured at the real search seam; caller '
                        'run objects and dictionaries are never authority')
    bound = completion.bound_run(completion_handle_id)
    if run is not None and run is not bound:
        return _not_run('run_identity_mismatch',
                        'the passed run is not the seam-bound object; '
                        'authority comes from the captured record only')
    if bound is None:
        return _not_run('seam_run_binding_missing', 'internal authority '
                        'error: the completion record has no bound run')
    # ---- run-state cross-check against the immutable snapshot ----
    try:
        roster_now = [_sha_obj([list(k[0]), list(k[1])])
                      for k in bound.seen.keys()]
    except Exception as exc:                              # noqa: BLE001
        return _not_run('run_state_unreadable:%r' % (exc,),
                        'the bound run could not be read')
    if roster_now != [s['key_digest'] for s in crecord.evaluation_roster]:
        return _not_run('run_state_contradicts_seam_record',
                        'the current run roster contradicts the captured '
                        'snapshot; only the immutable snapshot is '
                        'authority')
    if bound.termination != crecord.termination:
        return _not_run('run_termination_contradicts_seam_record',
                        'the current termination contradicts the captured '
                        'exact terminal')
    inc_now = bound.incumbent is None
    if inc_now != crecord.feasible_incumbent_absent:
        return _not_run('run_incumbent_contradicts_seam_record',
                        'the current incumbent state contradicts the '
                        'captured protected incumbent facts')
    # ---- lane + scoring domain derived from authenticated evidence ----
    legacy = crecord.plan_digest == 'legacy-plan-None-route'
    if legacy:
        plan = None
        context = bound.ctx
        regions_d = [list(r) for r in context.required_regions]
        targets_d = list(context.targets)
    else:
        plan = lane_mod.get_active_plan()
        if plan is None or plan.digest != crecord.plan_digest:
            return _not_run('locked_plan_unavailable_or_foreign',
                            'the live scope does not hold the locked plan '
                            'captured at the search seam')
        context = bound.ctx
        regions_d = [[float(e.top_md), float(e.bottom_md)]
                     for e in plan.entries]
        targets_d = [float(t) for t in plan.targets()]
    for kind, caller, derived in (('regions', regions, regions_d),
                                  ('targets', targets, targets_d)):
        problem = _check_caller_copy(caller, derived, kind)
        if problem:
            return _not_run(problem, 'the scoring domain derives ONLY '
                            'from the authenticated plan/contract; a '
                            'contradictory caller copy is rejected, never '
                            'certified')
    # ---- completion facts from the immutable record ----
    if crecord.feasible_incumbent_absent is not True:
        return _not_run('feasible_incumbent_present',
                        'the captured search has a genuine feasible '
                        'incumbent; this is not a bounded miss and no '
                        'TARGET_NOT_ACHIEVED diagnostic may be certified')
    if force_no_diagnostic:
        return _not_run('forced_no_diagnostic',
                        'a caller flag may suppress a diagnostic; it can '
                        'never manufacture a miss')
    best = _roster_best(crecord, bound, regions_d, targets_d, problems)
    if problems:
        return _not_run('roster_authentication_failed:' +
                        ';'.join(problems)[:200],
                        'an eligible observation contradicted the '
                        'authenticated snapshot or its owned seam record; '
                        'the diagnostic is refused rather than silently '
                        'dropping a potentially better design')
    if best is None:
        return {'r6f_diagnostic': {
            'classification': 'NO_ELIGIBLE_CANDIDATE',
            'note': 'the authenticated complete captured roster contains '
                    'no mechanically admitted, certified-generator, legally '
                    'placed, complete finite-sample candidate with '
                    'per-region coverage; typed no-design result; nothing '
                    'approved',
            'not_approved': True,
            'completion': _completion_block(crecord, handle),
            'search_provenance_verified': True}}
    if best['max_shortfall'] <= 0:
        return _not_run('targets_met_no_miss',
                        'the authoritative best candidate meets the '
                        'immutable targets; no bounded miss exists to '
                        'certify')
    # ---- best derivation from the AUTHENTICATED roster (already done) --
    # ---- replay-side derivation (all from independently held evidence);
    # an absent/unverifiable replay yields the explicit UNVERIFIED
    # observation — never a certification, never DIAGNOSTIC_NOT_RUN ----
    rhandle, rwhy = attest.resolve_handle(replay_handle_id)
    rep_att = None
    if rhandle is not None and replay_outcome:
        rep_att = scope.lookup(
            replay_outcome['receipt']['attempt_id']) if isinstance(
            (replay_outcome or {}).get('receipt', {}).get('attempt_id'),
            int) else None
    payload = None
    try:
        payload = json.loads(context.payload_bytes.decode())
    except Exception as exc:                              # noqa: BLE001
        return _not_run('payload_derivation_failed:%r' % (exc,),
                        'the effective payload derives from the '
                        'authenticated context canonical bytes')
    # input invalidation (K2b): the current input bytes and the derived
    # scoring domain must still match the owned record pins; a changed
    # product/target/geometry invalidates prior output — typed refusal,
    # never stale reuse
    ok_pin, why_pin = input_pins_valid(context, crecord, plan)
    if not ok_pin:
        return _not_run('input_invalidated:' + why_pin,
                        'the current inputs no longer match the owned '
                        'completion record pins; prior output is stale '
                        'and was never reused')
    zones_r = [list(z) for z in rep_att.candidate['zones']] \
        if rep_att is not None else None
    dvec_r = list(rep_att.candidate['density']) \
        if rep_att is not None else None
    mds_r = list(rep_att.placement) if rep_att is not None else None
    gate_problems = []
    if rhandle is None:
        gate_problems.append('replay_handle_unresolvable:' + rwhy)
    elif rep_att is None:
        gate_problems.append('replay_seam_record_absent')
    else:
        gate = consumption.certify_replay_evidence(
            best.get('raw'), replay_outcome, replay_handle_id,
            context=context, plan=plan, payload=payload, zones=zones_r,
            density=dvec_r, mds=mds_r,
            common_rows=(replay_outcome or {}).get('common'),
            targets=targets_d)
        gate_problems.extend(gate.problems)
        if gate.ok and gate.binding.get('rank') is not None and \
                not attest.bit_exact(list(gate.binding['rank']),
                                     list(rank_key(best))):
            gate_problems.append('replay_rank_mismatch_vs_authoritative_'
                                 'best')
    replay_ok = not gate_problems
    if not replay_ok:
        gate = consumption._fail(gate_problems)
    regions_out = []
    for r, t, sf in zip(best['rows'], targets_d, best['shortfalls']):
        regions_out.append({'region': r['region'], 'target': t,
                            'achieved_min': r['min'], 'deficit': sf,
                            'samples': r['samples'],
                            'critical_md': r['critical_md'],
                            'critical_type': r['critical_type']})
    replay_ok = bool(gate.ok)
    binding = gate.binding if replay_ok else {}
    supports = binding.get('supports') or []
    names_map = binding.get('per_md_product_name') or {}
    per_md_products = []
    agg = {}
    for md in supports:
        key = '%.6f' % float(md)
        name = names_map.get(key)
        per_md_products.append({'md': float(md), 'product_name': name})
        if name is not None:
            agg[name] = agg.get(name, 0) + 1
    per_product_counts = [{'product_name': k, 'count': agg[k]}
                          for k in sorted(agg)]
    counts_reconciled = bool(supports) and \
        sum(agg.values()) == len(supports) and \
        all(x['product_name'] is not None for x in per_md_products)
    rec = {'r6f_diagnostic': {
        'classification': 'TARGET_NOT_ACHIEVED',
        'not_approved': True,
        'display_banner': 'NOT APPROVED / TARGET NOT ACHIEVED',
        'ranking_rule': 'lexicographic (max regional shortfall, sum '
                        'shortfall, unique ACTUAL supports, zones count, '
                        'canonical key) on unrounded native fractions',
        'best_observed': {
            'zones': best['zones'],
            'zones_note': 'zone boundaries (partition); NOT installation '
                          'positions',
            'density_vector': best['dvec'],
            'unique_supports': best['supports'],
            'zones_count': best['zones_count'],
            'targets_source': 'immutable locked plan' if not legacy else
            'frozen contract',
            'regions_source': 'immutable locked plan' if not legacy else
            'frozen contract',
            'actual_support_count_vs_zones_count': {
                'unique_supports': best['supports'],
                'zones_count': best['zones_count'],
                'note': 'supports are actual placements, not zone '
                        'boundaries'},
            'per_product_counts': per_product_counts if replay_ok else [],
            'per_product_counts_source': 'derived deterministically from '
                                         'the certified independently held '
                                         'binding; caller-supplied counts '
                                         'and untrusted reports are never '
                                         'accepted',
            'per_product_counts_reconciled': counts_reconciled,
            'regions': regions_out,
            'candidate_key': {'zones': best['zones'],
                              'density_vector': best['dvec']},
            'ranking_provenance': 'rank-1 over the authenticated complete '
                                  'captured roster (every entry digest-'
                                  'verified against the seam snapshot)',
            'search_provenance_verified': True,
            'diagnostic_positions': {
                'positions_md': [float(m) for m in supports],
                'per_md_product': per_md_products,
                'positions_verified': replay_ok,
                'status': ('VERIFIED ACTUAL SUPPORT MDs of the exact '
                           'replayed candidate — diagnostic positions '
                           'only, explicitly NOT an approved schedule'
                           if replay_ok else
                           'UNVERIFIED OBSERVED DIAGNOSTIC — replay '
                           'consumption gate FAILED; positions are NOT '
                           'verified and NOT an approved schedule'),
                'note': 'actual installation support MDs (flat ordered '
                        'numeric list) with per-MD product identity'},
            'installation_clearance': 'NOT_VERIFIABLE: installation-path '
                                      'pass-through clearance is not '
                                      'natively validated in this lane; '
                                      'no field qualification claim'},
        'consumption': {
            'gate': 'r6j-unified-verification-consumption-v2',
            'ok': replay_ok,
            'typed_problems': list(gate.problems),
            'handle_id': gate.handle_id,
            'original_attestation_id': gate.original_attestation_id,
            'replay_attestation_id': gate.replay_attestation_id,
            'original_and_replay_never_mutually_authenticated': True,
            'full_result_digest_verified': replay_ok,
            'rank_verified_vs_authoritative_best': replay_ok,
            'note': 'original and replay each revalidated against their '
                    'own seam records incl. the complete RESULT_KEYS '
                    'digest; replay handle resolved in the live scope; '
                    'fresh verification invocation at consumption; '
                    'scoring domain derived from the authenticated plan/'
                    'contract'},
        'fresh_replay': {
            'performed': replay_outcome is not None,
            'verified_same_result': replay_ok,
            'diagnostic_design_certified': replay_ok,
            'status': (replay_outcome or {}).get('status'),
            'gate_problems': list(gate.problems),
            'handle_id': gate.handle_id,
            'note': 'exact independent evidence binding through the unified '
                    'gate: all five raw arrays bit-exact including signed '
                    'zero, the FULL result digest over every frozen '
                    'RESULT_KEYS entry, region rows, actual product map, '
                    'legal ordered placement, exact unique support count, '
                    'partition/density tie from the replay own inputs, and '
                    'the full rank tuple recomputed from the replay own '
                    'freshly scored rows and compared to the authoritative '
                    'best; absence/failure/mismatch is a typed failure and '
                    'the design is NOT certified'},
        'completion': _completion_block(crecord, handle),
        'separation_note': 'kept separate from legacy historical '
                           'classification and feasible incumbent logic; '
                           'explicit extension fields only',
        'no_global_claim': 'no global optimum and no infeasibility proof is '
                           'claimed; bounded search observation only'}}
    return rec


def _completion_block(crecord, handle):
    return {'completion_handle_id': handle.handle_id,
            'completion_id': crecord.completion_id,
            'termination': crecord.termination,
            'terminal_source': crecord.terminal_source,
            'feasible_incumbent_absent': crecord.feasible_incumbent_absent,
            'n_seen': crecord.n_seen,
            'n_admitted': crecord.n_admitted,
            'ledger_search_boundary': [crecord.ledger['start'],
                                       crecord.ledger['end']],
            'invocation': dict(crecord.invocation),
            'note': 'run-owned completion authority captured at the real '
                    'search seam; the search ledger boundary is the '
                    'captured one, not the current total including the '
                    'diagnostic replay'}


def _not_run(reason, note):
    return {'r6f_diagnostic': {
        'classification': 'DIAGNOSTIC_NOT_RUN',
        'not_approved': True,
        'reason': reason,
        'note': note,
        'search_provenance_verified': False}}
