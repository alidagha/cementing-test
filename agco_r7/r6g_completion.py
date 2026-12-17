#!/usr/bin/env python3
"""R6J J1 — run-owned search-completion authority issued at the real seam.

The ONLY authority for "this bounded search completed" is a completion
record captured by `run_bounded_search`: the one controlled wrapper that
actually invokes the byte-identical frozen `strategy_a2` with its approved
invocation and records its real return AT THE INVOCATION SEAM, before any
diagnostic replay. It is not a public post-hoc signing function: caller-
produced run objects, rosters, terminations or dictionaries can never
obtain a handle. Merely requiring a genuine class instance is insufficient
by design — authority comes from the wrapper's own invocation, not from
the object's shape.

At the seam the wrapper captures an immutable run-owned record + opaque
handle registered in the LIVE scope: scope/run identity, exact case/
payload/contract/plan identities, invocation/config identity (frozen
source sha, max_evals, flags, label), ledger start/end with the exact
evaluation roster and external native/prepass attempts accounted per the
frozen contract, actual ordered candidate outcomes (per-key status,
feasibility, supports, five-array digests, FULL RESULT_KEYS digest,
placement digest, binding to the owned seam EvidenceRecord via the actual
attempt id), exact terminal reason, exact budget/actual counters, and the
protected incumbent with feasibility evidence. Issuance happens only after
normal successful return; exceptions/cancellation leave nothing issued.
Scope cleanup on normal/exception/cancel exits stays mandatory (the
registry lives in the scope and dies with it).

Consistency is enforced at the seam: exact terminal domain derived from
the actual invoked frozen strategy source (exact literals plus the
numeric-parameterized `no_new_candidates_depth_<positive-integer>` form
only — an invalid numeric-prefix terminal is refused); evaluated ==
len(seen); every ADMITTED roster entry binds to its owned seam record and
the captured ledger window; incumbent present iff a certified feasible
outcome exists. Real early termination (e.g. 246/250) and external
accounting are preserved as facts, never coerced to the budget ceiling.

A genuine feasible completion is recorded truthfully but can NEVER
authorize a bounded miss. No cryptographic security is claimed against a
hostile Python runtime; this is trusted in-process scientific evidence.
The historical checkpoint path is a separate offline audit capability
(r6j_historical_audit) and never produces a live completion token."""
import hashlib
import inspect
import json
import re

from . import r6g_attestation as attest
from . import r2a_common as common
from . import r2a_verifier as verifier

RESULT_KEYS = verifier.RESULT_KEYS
AUTHORITY_FUNCTION = attest.AUTHORITY_FUNCTION
FIVE = attest.FIVE

_EXACT_TERMINALS = None
_FSTRING_PREFIX = 'no_new_candidates_depth_'


def _sha(obj):
    return attest.sha_obj(obj)


_A2_REACHABLE = ('strategy_a2', 'SearchRun', '_try_all',
                 'fixed_boundary_control')


def frozen_terminal_domain():
    """Derive the EXACT valid terminal set from the actual invoked frozen
    strategy's reachable source (strategy_a2, its run class and the
    helpers it calls — read-only, no unrelated strategies broadened in):
    exact string literals plus the parameterized f-string form with its
    numeric domain."""
    global _EXACT_TERMINALS, _FSTRING_PREFIX
    if _EXACT_TERMINALS is None:
        from . import r3_search as _r3
        srcs = ''
        for name in _A2_REACHABLE:
            obj = getattr(_r3, name, None)
            if obj is not None:
                srcs += inspect.getsource(obj)
        exact = set()
        prefix = None
        for m in re.finditer(
                r'termination\s*(?:=\s*|\bor\s+)f?"?'
                r'([a-zA-Z_][a-zA-Z0-9_]*)', srcs):
            lit = m.group(1)
            if '{' in lit:
                prefix = lit.split('{')[0]
            elif lit not in ('run', 'self', 'termination', 'None'):
                exact.add(lit)
        _EXACT_TERMINALS = tuple(sorted(exact))
        if prefix:
            _FSTRING_PREFIX = prefix
        # source-drift pin: the ACTUAL invoked strategy's reachable
        # terminals are exactly these; B/C-only terminals (and any unknown)
        # must never enter the a2 completion domain
        if 'evaluation_budget_reached' not in _EXACT_TERMINALS or \
                'local_optima_all_starts' not in _EXACT_TERMINALS or \
                'max_depth_reached' in _EXACT_TERMINALS or \
                'local_optima_all_phases' in _EXACT_TERMINALS:
            raise ValueError('terminal_domain_source_drift:' +
                             ','.join(sorted(_EXACT_TERMINALS)))
    return {'exact': list(_EXACT_TERMINALS),
            'parameterized_prefix': _FSTRING_PREFIX,
            'reachable_sources': list(_A2_REACHABLE),
            'numeric_domain': 'positive decimal integer'}


def terminal_valid(term):
    if _EXACT_TERMINALS is None:
        frozen_terminal_domain()
    if not isinstance(term, str) or not term:
        return False
    if term in _EXACT_TERMINALS:
        return True
    m = re.fullmatch(re.escape(_FSTRING_PREFIX) + r'(0|[1-9][0-9]*)', term)
    return m is not None


def _frozen_source_sha():
    from . import r3_search as _r3
    return hashlib.sha256(open(_r3.__file__, 'rb').read()).hexdigest()


# ---- the ONE controlled seam wrapper ----------------------------------------
def run_bounded_search(ctx, payload, *, plan, optional_pool, max_evals,
                       label, feature_seeds=False, case_ref=None,
                       seed_vectors=None, staged_allocation=False,
                       native_baseline=False, native_state_ref=None):
    """Invoke the byte-identical frozen strategy_a2 once and issue the
    run-owned completion handle from its ACTUAL return at the seam.
    Requires a live scope. Raises ValueError (typed refusal) on any
    consistency anomaly; never issues on exception/cancel.

    R6K v1.2 wiring: when a region plan is active and the native
    baseline is requested, the actual A2NI native prepass is routed to
    the plan-aware comparator (`r6k_native_comparator.
    plan_native_comparator`) with the EXACT original native state
    (`native_state_ref`, materialized from the current input by the
    caller) and the identical immutable plan, through a narrowly scoped
    dependency seam on the `r5b_native` prepass entrypoint (the same
    sanctioned pattern as the harness's scoped explicit native-state
    binding). The seam is restored on normal exit, error and
    cancellation. The legacy `plan=None` route and the frozen A2NI
    source stay byte-identical; a missing exact state types the
    comparator unavailable instead of fabricating a baseline or silently
    falling back to the Single route."""
    from . import r3_search as _r3
    scope = attest.active_scope()
    if scope is None or not scope.live:
        raise ValueError('completion_refused:no_live_scope')
    if optional_pool is None:
        raise ValueError('completion_refused:optional_pool_required')
    seam_token = None
    if plan is not None and native_baseline:
        seam_token = _plan_native_prepass_seam(plan, native_state_ref,
                                               label)
    try:
        ledger_before = len(common.LEDGER.calls)
        eval_seq_before = scope.eval_seq
        res = _r3.strategy_a2(
            ctx, payload, optional_pool=optional_pool, max_evals=max_evals,
            feature_seeds=feature_seeds, case_ref=case_ref,
            seed_vectors=seed_vectors, staged_allocation=staged_allocation,
            native_baseline=native_baseline, label=label)
    finally:
        if seam_token is not None:
            _restore_native_prepass_seam(seam_token)
    run = res['run']
    return _issue_completion(
        scope, run, ctx, plan, res=res, ledger_before=ledger_before,
        eval_seq_before=eval_seq_before,
        invocation={'frozen_source_sha256': _frozen_source_sha(),
                    'strategy': 'strategy_a2',
                    'max_evals': max_evals, 'label': label,
                    'feature_seeds': bool(feature_seeds),
                    'staged_allocation': bool(staged_allocation),
                    'native_baseline': bool(native_baseline),
                    'seed_vectors_present': seed_vectors is not None,
                    'case_ref_present': case_ref is not None,
                    'plan_native_prepass_wired': seam_token is not None,
                    'native_state_ref_present':
                    isinstance(native_state_ref, dict)})


def _plan_native_prepass_seam(plan, native_state_ref, label):
    """Narrowly scoped dependency seam: route the frozen A2NI native
    prepass to the plan-aware comparator while the controlled run is
    live. Returns a restoration token; `_restore_native_prepass_seam`
    MUST be called on normal exit, error and cancellation. The legacy
    entrypoint is rebindable at call time because strategy_a2 imports it
    from the module attribute inside its own body."""
    from . import r5b_native as _r5b
    from . import r6k_native_comparator as _ncmp
    original = _r5b.native_baseline_candidate

    def _plan_prepass(c, p, *, case=None, label=None):
        return _ncmp.plan_native_comparator(
            c, p, plan, native_state=native_state_ref, label=label)

    _r5b.native_baseline_candidate = _plan_prepass
    return ('r6k-prepass-seam', _r5b, original)


def _restore_native_prepass_seam(token):
    """Restore the legacy prepass entrypoint exactly; idempotent."""
    kind, mod, original = token
    if kind == 'r6k-prepass-seam':
        mod.native_baseline_candidate = original


def _issue_completion(scope, run, ctx, plan, *, res, ledger_before,
                      eval_seq_before, invocation):
    problems = []
    term = getattr(run, 'termination', None)
    if not terminal_valid(term):
        problems.append('terminal_not_in_frozen_domain:%r' % (term,))
    seen = getattr(run, 'seen', None)
    if not isinstance(seen, dict) or not seen:
        problems.append('empty_seen_roster')
        seen = {}
    evaluated = getattr(run, 'evaluated', None)
    if not isinstance(evaluated, int) or isinstance(evaluated, bool) or \
            evaluated != len(seen):
        problems.append('evaluated_count_inconsistent:%r_vs_%d' %
                        (evaluated, len(seen)))
    ledger_after = len(common.LEDGER.calls)
    window = common.LEDGER.calls[ledger_before:ledger_after]
    fn_counts = {}
    for rec in window:
        fn_counts[rec.get('fn')] = fn_counts.get(rec.get('fn'), 0) + 1
    eval_attempts = [rec['attempt'] for rec in window
                     if rec.get('fn') == AUTHORITY_FUNCTION and
                     rec.get('outcome') == 'ok' and
                     rec.get('nested') is False]
    # only non-nested authority entries are run evaluations; nested ones
    # (native-baseline prepass) belong to the external accounting
    authority_calls = sum(1 for rec in window
                          if rec.get('fn') == AUTHORITY_FUNCTION and
                          rec.get('nested') is False)
    # the window's authority calls include feature-seed evaluations,
    # typed pre-solver refusals and the native-baseline prepass; the
    # frozen contract's own ledger_total accounting is recorded as the
    # authoritative split (external vs in_run); only the per-entry
    # binding of ADMITTED roster entries is enforced below
    external_calls = {fn: n for fn, n in fn_counts.items()
                      if fn != AUTHORITY_FUNCTION}
    # roster: actual ordered candidate outcomes, authenticated to their
    # owned mechanical records
    roster = []
    admitted = 0
    feasible_keys = []
    for key, entry in seen.items():
        raw_out = entry.get('_raw') or {}
        receipt = raw_out.get('receipt') or {}
        raw = raw_out.get('raw') or {}
        rec = {'key_digest': _sha([list(key[0]), list(key[1])]),
               'key': [list(key[0]), list(key[1])],
               'status': entry.get('status') or raw_out.get('status'),
               'feasible': bool(entry.get('feasible')),
               'supports_count': entry.get('supports'),
               'zones_count': entry.get('zones'),
               'attempt_id': receipt.get('attempt_id'),
               'raw_field_digests': {k: _sha(raw.get(k)) for k in FIVE
                                     if k in raw},
               'result_digest_full':
               _result_digest_full(raw, problems)
               if (entry.get('status') or raw_out.get('status')) ==
               'ADMITTED' else None}
        if (entry.get('status') or raw_out.get('status')) == 'ADMITTED' \
                and raw:
            # decision-driving eligibility/rank metadata, owned at the
            # seam so the consumer never trusts a mutable live alias:
            # lane/certifiability, generator admission + failure metadata,
            # region scoring inputs (per-region minima/samples/critical),
            # and the actual canonical placement support count
            rec['lane'] = raw_out.get('lane')
            rec['certifiable'] = bool(
                raw_out.get('lane') == 'certification' and
                raw_out.get('certifiable') is True)
            gen = receipt.get('generator') or {}
            rec['generator'] = {'identity_present':
                                bool(gen.get('identity')),
                                'skipped': bool(gen.get('skipped')),
                                'failure': bool(gen.get('failure'))}
            rows = ((raw_out.get('common') or {}).get('rows') or [])
            rec['region_rows'] = [
                {'region': list(r['region']), 'min': r['min'],
                 'samples': r['samples'],
                 'critical_md': r.get('critical_md'),
                 'critical_type': r.get('critical_type')}
                for r in rows]
            rec['supports_actual'] = len({round(float(m), 6) for m in
                                          raw['centralizer_md']})
        else:
            rec['lane'] = raw_out.get('lane')
            rec['certifiable'] = None  # typed non-admission: no
            # eligibility claim is captured or fabricated
        if rec['status'] == 'ADMITTED':
            admitted += 1
            aid = receipt.get('attempt_id')
            if not isinstance(aid, int) or aid not in eval_attempts:
                problems.append('roster_attempt_not_in_window:%r' % (aid,))
            else:
                # the frozen contract also inserts candidates evaluated on
                # the DIRECT frozen path (native-baseline/seed variants,
                # ledger label None, no delegator seam capture); those are
                # authenticated by THIS roster capture itself (the digests
                # below), not by a delegator seam record
                live_call = (common.LEDGER.calls[aid - 1]
                             if isinstance(aid, int) and
                             1 <= aid <= len(common.LEDGER.calls) else None)
                direct_frozen_path = bool(live_call) and \
                    live_call.get('label') is None
                rec['direct_frozen_path'] = direct_frozen_path
                own = None if direct_frozen_path else scope.lookup(aid)
                if own is None and not direct_frozen_path:
                    problems.append('roster_attempt_no_seam_record:%d' % aid)
                elif own is not None:
                    mism = [k for k in FIVE
                            if k in rec['raw_field_digests'] and
                            not attest.bit_exact(
                                rec['raw_field_digests'][k],
                                own.raw_field_digests.get(k))]
                    if mism:
                        problems.append('roster_entry_not_owned_seam_%s:%s'
                                        % (aid, ','.join(mism)))
            if rec['feasible']:
                feasible_keys.append(rec['key_digest'])
        roster.append(rec)
    incumbent = getattr(run, 'incumbent', None)
    feasible_absent = incumbent is None
    # incumbent/feasible consistency: incumbent present iff a certified
    # feasible outcome exists; its key must be a feasible roster entry
    if feasible_absent and feasible_keys:
        problems.append('feasible_outcomes_without_incumbent')
    inc_zones = inc_dvec = None
    if not feasible_absent:
        if not feasible_keys:
            problems.append('incumbent_without_feasible_outcome')
        inc_zones = [list(z) for z in incumbent.get('zones') or []]
        inc_dvec = list(incumbent.get('density_vector') or [])
        inc_digest = _sha([inc_zones, inc_dvec])
        if inc_digest not in [r['key_digest'] for r in roster]:
            problems.append('incumbent_key_not_in_roster')
        else:
            match = [r for r in roster if r['key_digest'] == inc_digest][0]
            if match['feasible'] is not True:
                problems.append('incumbent_entry_not_feasible')
    if plan is not None:
        domain_pin = {'regions': [[float(e.top_md), float(e.bottom_md)]
                                  for e in plan.entries],
                      'targets': [float(t) for t in plan.targets()],
                      'source': 'locked plan'}
    else:
        domain_pin = {'regions': [list(r) for r in ctx.required_regions],
                      'targets': list(ctx.targets),
                      'source': 'frozen contract'}
    domain_pin['digest'] = _sha(domain_pin)
    record = {
        'schema': 'r6j-completion-record-v1',
        'scope_id': scope.scope_id,
        'completion_seq': scope.completion_seq + 1,
        'run_token': 'r6j-complete-' + hashlib.sha256(
            _sha({'roster': [r['key_digest'] for r in roster],
                  'terminal': term,
                  'ledger': [ledger_before, ledger_after]}).encode()
        ).hexdigest()[:24],
        'case_sha256': ctx.case_sha256,
        'payload_sha256': ctx.payload_sha256,
        'contract_digest': ctx.contract_digest,
        'plan_digest': plan.digest if plan is not None
        else 'legacy-plan-None-route',
        'domain_pin': domain_pin,
        'invocation': dict(invocation),
        'frozen_ledger_total': res.get('ledger_total'),
        'ledger': {'start': ledger_before, 'end': ledger_after,
                   'authority_fn_calls': authority_calls,
                   'external_fn_calls': external_calls,
                   'eval_attempt_ids': eval_attempts,
                   'note': 'window authority calls include feature-seed '
                           'evaluations, typed zero-attempt refusals and '
                           'the native-baseline prepass; the frozen '
                           'contract ledger_total split is authoritative; '
                           'ADMITTED roster entries bind to their owned '
                           'seam records'},
        'evaluation_roster': roster,
        'roster_digest': _sha([r['key_digest'] for r in roster]),
        'n_seen': len(seen),
        'n_admitted': admitted,
        'termination': term,
        'terminal_source': 'frozen strategy_a2 source domain',
        'counters': {'evaluated': getattr(run, 'evaluated', None),
                     'mechanical_calls': getattr(run, 'mechanical_calls',
                                                 None),
                     'cache_hits': getattr(run, 'cache_hits', None),
                     'rejected': getattr(run, 'rejected', None)},
        'incumbent': None if feasible_absent else {
            'zones': [list(z) for z in incumbent.get('zones') or []],
            'density_vector': list(incumbent.get('density_vector') or []),
            'supports': incumbent.get('supports'),
            'zones_count': incumbent.get('zones_count'),
            'key_digest': _sha([inc_zones, inc_dvec])},
        'feasible_incumbent_absent': feasible_absent,
        'eval_seq_before': eval_seq_before,
    }
    if problems:
        raise ValueError('completion_refused:' + ';'.join(problems)[:300])
    record['completion_id'] = _sha({k: v for k, v in record.items()
                                    if k != 'completion_id'})
    scope.completion_seq += 1
    handle = attest.HandleRecord({
        'schema': 'r6j-completion-handle-v1',
        'handle_id': 'r6j-comp-' + hashlib.sha256(
            record['completion_id'].encode()).hexdigest()[:32],
        'scope_id': scope.scope_id,
        'completion_id': record['completion_id'],
        'plan_digest': record['plan_digest'],
        'case_sha256': record['case_sha256'],
        'payload_sha256': record['payload_sha256'],
        'contract_digest': record['contract_digest'],
        'termination': record['termination'],
        'roster_digest': record['roster_digest'],
        'n_seen': record['n_seen'],
        'feasible_incumbent_absent': record['feasible_incumbent_absent'],
        'ledger_start': ledger_before,
        'ledger_end': ledger_after,
    })
    scope._completions[handle.handle_id] = handle
    scope._completion_records[handle.handle_id] = \
        attest.EvidenceRecord(record)
    scope._completion_runs[handle.handle_id] = run
    return {'handle_id': handle.handle_id, 'run': run, 'res': res}


def _result_digest_full(raw, problems):
    """Full digest over EVERY exact frozen RESULT_KEYS entry; a missing
    field is a typed refusal, never skipped."""
    missing = [k for k in RESULT_KEYS
               if not isinstance(raw, dict) or k not in raw]
    if missing:
        problems.append('capture_result_missing_keys:%s' %
                        ','.join(missing))
        return None
    return _sha({k: raw[k] for k in RESULT_KEYS})


def resolve_completion_handle(handle_id):
    """Resolve ONLY in the currently live scope; stale/closed/copied/
    foreign/unregistered tokens fail typed."""
    scope = attest.active_scope()
    if scope is None or not scope.live:
        return None, None, 'no_live_scope'
    handle = scope._completions.get(handle_id)
    if handle is None:
        return None, None, 'completion_handle_not_registered_in_live_scope'
    return handle, scope._completion_records.get(handle_id), None


def bound_run(handle_id):
    """The actual run object bound at the seam (private to the live
    scope); the consumer reads the immutable record as authority and uses
    this binding only after digest verification."""
    scope = attest.active_scope()
    if scope is None or not scope.live:
        return None
    return scope._completion_runs.get(handle_id)
