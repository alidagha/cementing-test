#!/usr/bin/env python3
"""R6I I1/I2 — run-owned evidence sidecar, hardened.

Producer side: at the actual native call seam, `capture_attempt` records
exactly one new successful top-level ledger attempt verified by a
BEFORE/AFTER ledger snapshot (actual function, lane and ledger position —
never a synthesized record built from receipt fields) and stores an
IMMUTABLE canonical identity record (EvidenceRecord: MappingProxyType-
frozen, defensive small copies, compact digests — no duplicate large raw
arrays). Duplicate attempt ids are refused; the registry is private to the
live run scope and dies with it (no stale cross-run state, no dangling
scopes, no ambient caches).

Authority side: a successful full verification issues a run-owned opaque
verification handle (HandleRecord, immutable) registered against that
exact evaluation and the complete verifier evidence. `resolve_handle`
resolves ONLY in the currently live scope.

The legacy diagnostic-replay wrapper (`verify_legacy_replay_receipt`)
retains its public signature but is strictly validated and INCAPABLE of
being overridden by caller-supplied evidence: `expected` must be complete
(no empty-loop success), the frozen verifier is re-run internally with
mandatory full arguments under the live scope and the caller-supplied
report must MATCH it (fabricated/None fail typed), the actual raw result,
ledger-before position, zones/density/supports and product identity are
mandatory, context is bound, the complete result (all RESULT_KEYS) is
verified — not only five arrays — and a handle is issued only on genuine
success. Trusted in-process scientific evidence only; no tamper-resistance
claims. Historical receipts never verify as live authority after scope
close."""
import copy
import hashlib
import json
import math
from types import MappingProxyType

from . import r2a_common as common
from . import r2a_verifier as verifier

FIVE = ('centralizer_md', 'stdf_at', 'between_md', 'between_stdf',
        'zones_min')
RESULT_KEYS = verifier.RESULT_KEYS
AUTHORITY_FUNCTION = 'compute_standoff_profile'

_ACTIVE = None


def sha_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str)
                          .encode()).hexdigest()


def bit_exact(a, b):
    """Exact equality INCLUDING signed zero (0.0 != -0.0); JSON sequence
    containers compare elementwise."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) or math.isnan(b):
            return False
        return a == b and math.copysign(1.0, a) == math.copysign(1.0, b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return type(a) == type(b) and a == b
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(bit_exact(x, y) for x, y in
                                        zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(bit_exact(a[k], b[k]) for k in a)
    return a == b


class EvidenceRecord:
    """Immutable owned snapshot over one seam capture. Single ownership
    rule: the record OWNS deep copies of everything captured (caller-side
    mutation after construction cannot alias into it), and every exported
    view is a detached deep copy (nested dicts and lists included), so no
    mutable alias is ever handed out. Canonical identities and bit
    patterns are preserved verbatim by the copy."""

    def __init__(self, data):
        owned = copy.deepcopy(data)
        frozen = {}
        for k, v in owned.items():
            if isinstance(v, dict):
                frozen[k] = MappingProxyType(dict(v))
            elif isinstance(v, list):
                frozen[k] = tuple(
                    MappingProxyType(dict(x)) if isinstance(x, dict) else x
                    for x in v)
            else:
                frozen[k] = v
        object.__setattr__(self, '_data', MappingProxyType(frozen))
        for k, v in frozen.items():
            object.__setattr__(self, k, v)

    def __setattr__(self, *_a):
        raise TypeError('EvidenceRecord is immutable')

    def __delattr__(self, *_a):
        raise TypeError('EvidenceRecord is immutable')

    def as_dict(self):
        return copy.deepcopy(self._data_decomposed())

    def _data_decomposed(self):
        out = {}
        for k, v in self._data.items():
            if isinstance(v, (dict, MappingProxyType)):
                out[k] = dict(v)
            elif isinstance(v, tuple):
                out[k] = [dict(x) if isinstance(x, (dict, MappingProxyType))
                          else x for x in v]
            else:
                out[k] = v
        return out


class HandleRecord(EvidenceRecord):
    pass


class AttestationScope:
    """One live run scope's evidence registry (run-owned, private)."""

    def __init__(self, owner=''):
        import uuid
        self.scope_id = 'r6g-attest-' + uuid.uuid4().hex[:16]
        self.owner = owner
        self.live = True
        self.eval_seq = 0
        self.handle_seq = 0
        self.completion_seq = 0
        self._registry = {}
        self._handles = {}
        self._completions = {}
        self._completion_records = {}
        self._completion_runs = {}

    def lookup(self, attempt_id):
        """Independently held binding; live scopes only (no stale map).
        Returns an immutable EvidenceRecord or None."""
        if not self.live:
            return None
        return self._registry.get(attempt_id)

    def close(self):
        self.live = False
        self._registry = {}
        self._handles = {}
        self._completions = {}
        self._completion_records = {}
        self._completion_runs = {}


def active_scope():
    return _ACTIVE


def enter_scope(scope):
    global _ACTIVE
    if _ACTIVE is not None:
        raise RuntimeError('another attestation scope is already active; '
                           'no nested or concurrent run ownership')
    _ACTIVE = scope


def exit_scope(scope):
    global _ACTIVE
    if _ACTIVE is scope:
        scope.close()
        _ACTIVE = None


# ---- producer: shared capture for BOTH paths --------------------------------
def capture_attempt(scope, *, context, plan, eff, zones, dvec, mds_canon,
                    names, lane, ledger_before, raw, result_digest, rows,
                    feasible, generator, status, expected_fn=None):
    """Verify the ACTUAL ledger delta (exactly one new successful top-level
    attempt, actual function and ledger position) and store an immutable
    canonical identity record. Raises ValueError (typed refusal) on any
    anomaly; returns (attestation_id, scope_id) or (None, None) when no
    live scope exists."""
    if scope is None or not getattr(scope, 'live', False):
        return None, None
    fn = expected_fn or AUTHORITY_FUNCTION
    problems = []
    delta = common.LEDGER.calls[ledger_before:]
    if len(delta) != 1:
        problems.append('ledger_delta_not_exactly_one:%d' % len(delta))
    rec = delta[0] if len(delta) == 1 else None
    if rec is None or rec.get('fn') != fn or rec.get('outcome') != 'ok' or \
            rec.get('nested') is not False:
        problems.append('ledger_delta_not_successful_top_level_attempt')
    attempt_id = rec.get('attempt') if rec else None
    if not isinstance(attempt_id, int) or isinstance(attempt_id, bool) or \
            attempt_id != ledger_before + 1:
        problems.append('attempt_id_not_actual_ledger_position')
    if problems:
        raise ValueError('capture_refused:' + ';'.join(problems))
    missing_keys = [k for k in RESULT_KEYS
                    if not isinstance(raw, dict) or k not in raw]
    if missing_keys:
        raise ValueError('capture_refused:result_missing_keys:%s' %
                         ','.join(missing_keys))
    att = {
        'schema': 'r6j-evidence-record-v1',
        'scope_id': scope.scope_id,
        'eval_seq': scope.eval_seq + 1,
        'attempt_id': attempt_id,
        'attempt_record': {'fn': rec['fn'], 'outcome': rec['outcome'],
                           'nested': rec['nested'],
                           'attempt': rec['attempt']},
        'lane': lane,
        'status': status,
        'success_state': status == 'ADMITTED',
        'context': {'case_sha256': context.case_sha256,
                    'payload_sha256': context.payload_sha256,
                    'contract_digest': context.contract_digest,
                    'identity': context.identity,
                    'engine_sha256': context.engine_sha256,
                    'pinned_commit': context.pinned_commit},
        'plan_digest': plan.digest if plan is not None
        else 'legacy-plan-None-route',
        'effective_payload_digest': sha_obj(eff),
        'placement': tuple(float(m) for m in mds_canon),
        'placement_digest': sha_obj(list(mds_canon)),
        'per_md_product_name': dict(names),
        'per_md_product_digest': sha_obj(dict(names)),
        'candidate': {'zones': tuple((float(t), float(b))
                                     for (t, b) in zones),
                      'density': tuple(dvec)},
        'candidate_digest': sha_obj({'zones': [list(z) for z in zones],
                                     'density': list(dvec)}),
        'result_digest': result_digest,
        'result_digest_full': sha_obj({k: raw[k] for k in RESULT_KEYS}),
        'raw_field_digests': {k: sha_obj((raw or {}).get(k)) for k in FIVE
                              if k in (raw or {})},
        'rows_digest': sha_obj(list(rows) if rows is not None else []),
        'feasible': bool(feasible) if feasible is not None else None,
        'generator_digest': sha_obj(generator) if generator is not None
        else None,
    }
    att['attestation_id'] = sha_obj({k: v for k, v in att.items()
                                     if k != 'attestation_id'})
    if attempt_id in scope._registry:
        raise ValueError('capture_refused:duplicate_attempt_id:%d'
                         % attempt_id)
    scope.eval_seq += 1
    scope._registry[attempt_id] = EvidenceRecord(att)
    return att['attestation_id'], scope.scope_id


# ---- authority: verification handles ----------------------------------------
def issue_handle(scope, report, record, *, plan_digest=None):
    """Register an opaque run-owned verification handle against the exact
    evaluation and the COMPLETE verifier evidence (immutable record)."""
    if not report.get('full_result_verified'):
        raise ValueError('handle_requires_full_verified_report')
    data = {
        'schema': 'r6i-verification-handle-v1',
        'scope_id': scope.scope_id,
        'handle_seq': scope.handle_seq + 1,
        'attempt_id': record.attempt_id,
        'attestation_id': record.attestation_id,
        'plan_digest': plan_digest if plan_digest is not None
        else record.plan_digest,
        'context': dict(record.context),
        'placement': tuple(float(m) for m in record.placement),
        'per_md_product_name': dict(record.per_md_product_name),
        'candidate': {'zones': tuple((float(t), float(b)) for (t, b) in
                                     record.candidate['zones']),
                      'density': tuple(record.candidate['density'])},
        'result_digest': record.result_digest,
        'result_digest_full': record.result_digest_full,
        'raw_field_digests': dict(record.raw_field_digests),
        'rows_digest': record.rows_digest,
        'feasible': record.feasible,
        'verifier_evidence_digest': sha_obj({
            k: v for k, v in report.items()
            if k not in ('verified_binding', 'attestation_scope_verified',
                         'verification_handle')}),
    }
    data['handle_id'] = sha_obj({k: v for k, v in data.items()
                                 if k != 'handle_id'})
    scope.handle_seq += 1
    scope._handles[data['handle_id']] = HandleRecord(data)
    return data['handle_id']


def resolve_handle(handle_id):
    """Resolve ONLY in the currently live scope; stale/closed/foreign
    tokens never resolve."""
    scope = _ACTIVE
    if scope is None or not scope.live:
        return None, 'no_live_scope'
    rec = scope._handles.get(handle_id)
    if rec is None:
        return None, 'handle_not_registered_in_live_scope'
    return rec, None


def verify_against_sidecar(report, receipt, attempt_id, expected):
    """Independent lookup + field-by-field comparison against the live
    scope's registry (NOT the receipt). Typed problems only; never raises.
    (Sidecar-level reconciliation used inside the full plan-lane
    verifier.)"""
    problems = report.setdefault('problems', [])
    scope = _ACTIVE
    rec = scope.lookup(attempt_id) if scope is not None else None
    if rec is None:
        problems.append('attestation_absent_or_scope_closed')
        return
    att = rec.as_dict()
    report['attestation_scope_verified'] = scope.scope_id
    if receipt.get('attestation_scope') != scope.scope_id:
        problems.append('attestation_scope_mismatch')
    if receipt.get('attestation_id') != att['attestation_id']:
        problems.append('attestation_id_mismatch')
    plan_expected = dict(expected)
    for field, want in plan_expected.items():
        got = att.get(field)
        if not bit_exact(got, want):
            problems.append('attestation_mismatch:%s' % field)
    report['verified_binding'] = {
        'supports': list(att['placement']),
        'per_md_product_name': dict(att['per_md_product_name']),
        'candidate': {'zones': [list(z) for z in att['candidate']['zones']],
                      'density': list(att['candidate']['density'])}}


def capture_legacy_replay(*, context, zones, dvec, mds_canon, names, raw,
                          result_digest, rows, feasible, status,
                          ledger_before, label='', expected_fn=None):
    """R6I-hardened legacy-route capture: requires the BEFORE ledger
    snapshot and verifies the actual delta; builds the attempt record from
    the ACTUAL ledger (never from receipt fields); independently derived
    identities only."""
    return capture_attempt(
        _ACTIVE, context=context, plan=None,
        eff={'legacy_replay_label': label, 'zones': [list(z) for z in zones],
             'density': list(dvec)},
        zones=zones, dvec=dvec, mds_canon=mds_canon, names=dict(names),
        lane='certification', ledger_before=ledger_before, raw=raw,
        result_digest=result_digest, rows=rows, feasible=feasible,
        generator=None, status=status, expected_fn=expected_fn)


LEGACY_EXPECTED_FIELDS = ('placement', 'per_md_product_name', 'candidate',
                          'result_digest')


def verify_legacy_replay_receipt(receipt, context, expected,
                                 frozen_report=None, *, raw=None,
                                 ledger_before=None, zones=None, dvec=None,
                                 sup=None, product_name=None):
    """Strict adapter over the canonical legacy verification. Retains the
    old public signature but is INCAPABLE of being overridden:
      - `expected` must be a complete dict (every mandatory field); it is
        cross-checked against independently derived values and can never
        substitute for them;
      - the frozen verifier is RE-RUN internally with mandatory full
        arguments (payload from the context canonical bytes, the actual raw
        result, zones, density, supports) under the live scope; the
        caller-supplied frozen_report must MATCH the internal one (None or
        a fabricated report fail typed);
      - the actual raw result, ledger-before position, partition/density
        and supports are mandatory (None -> typed incomplete evidence);
      - the COMPLETE result is verified (all RESULT_KEYS), not only five
        arrays;
      - context is bound; historical receipt schema is unchanged;
      - a verification handle is issued only on genuine success.
    Never raises; typed problems only."""
    problems = []
    missing = []
    report = trusted_report(
        schema='r6g-legacy-replay-verification-v2 (R6I unified gate)',
        historical_schema_unchanged=True)
    # --- mandatory actual evidence (never caller-manufactured) ---
    if raw is None or not isinstance(raw, dict):
        missing.append('actual_raw_result')
    if ledger_before is None or not isinstance(ledger_before, int) or \
            ledger_before < 0:
        missing.append('ledger_before_snapshot')
    if zones is None or dvec is None or sup is None or \
            not isinstance(sup, list) or not sup:
        missing.append('partition_density_supports')
    if product_name is None:
        missing.append('product_identity')
    # --- strict validation of the retained signature arguments ---
    if expected is None:
        problems.append('expected_missing')
    elif not isinstance(expected, dict):
        problems.append('expected_not_dict')
    else:
        absent = [f for f in LEGACY_EXPECTED_FIELDS if f not in expected]
        if absent:
            problems.append('expected_incomplete:%s' % ','.join(absent))
    scope = _ACTIVE
    if scope is None or not scope.live:
        problems.append('legacy_verification_outside_live_scope')
    # --- internal frozen verification with mandatory full arguments ---
    internal_frozen = None
    if missing:
        report['missing_evidence'] = missing
        report['full_result_verified'] = False
        report['problems'] = problems
        return report
    try:
        payload = json.loads(context.payload_bytes.decode())
    except Exception as exc:                              # noqa: BLE001
        problems.append('payload_derivation_failed:%r' % (exc,))
        payload = None
    if payload is not None:
        try:
            internal_frozen = verifier.verify_receipt(
                receipt, context, payload=payload, result=raw, zones=zones,
                density=list(dvec), mds=list(sup))
        except Exception as exc:                          # noqa: BLE001
            internal_frozen = {'full_result_verified': False,
                               'problems': ['frozen_verify_exception:%r' %
                                            (exc,)]}
        if internal_frozen.get('problems') or \
                internal_frozen.get('full_result_verified') is not True:
            problems.append('frozen_verifier_not_clean:' + ','.join(
                str(x) for x in (internal_frozen.get('problems') or []))
                [:160])
        report['frozen_verifier_clean'] = \
            not internal_frozen.get('problems')
        # caller-supplied frozen_report must MATCH the internal one
        if frozen_report is None:
            problems.append('frozen_report_missing')
        elif not isinstance(frozen_report, dict):
            problems.append('frozen_report_not_dict')
        else:
            # the caller's report must carry EVERY internal field with the
            # exact same value (a bare {'full_result_verified': True} dict
            # is a fabricated report and fails)
            same = (frozen_report.get('full_result_verified') ==
                    internal_frozen.get('full_result_verified') and
                    sorted(map(str, frozen_report.get('problems') or [])) ==
                    sorted(map(str, internal_frozen.get('problems') or [])))
            for k, v in internal_frozen.items():
                if k not in frozen_report or \
                        not bit_exact(frozen_report.get(k), v):
                    same = False
                    break
            if not same:
                problems.append('frozen_report_fabricated_or_stale')
    # --- complete-result verification (not only five arrays) ---
    for k in RESULT_KEYS:
        if k not in raw:
            problems.append('legacy_result_missing_key:%s' % k)
    c_md = raw.get('centralizer_md')
    if isinstance(c_md, list) and sup:
        if not bit_exact([round(float(m), 6) for m in c_md],
                         [round(float(m), 6) for m in sup]):
            problems.append('legacy_result_supports_not_actual_placement')
    zmin = raw.get('zones_min')
    if not isinstance(zmin, list) or not zmin:
        problems.append('legacy_result_zones_min_shape')
    # --- context binding ---
    for k in ('case_sha256', 'payload_sha256', 'contract_digest'):
        if receipt.get(k) != getattr(context, k):
            problems.append('legacy_context_%s_mismatch' % k)
    # --- sidecar reconciliation against the seam record ---
    aid = receipt.get('attempt_id')
    rec = scope.lookup(aid) if scope is not None else None
    if rec is None:
        problems.append('attestation_absent_or_scope_closed')
    else:
        att = rec.as_dict()
        report['attestation_scope_verified'] = scope.scope_id
        sup_canon = sorted({round(float(m), 6) for m in sup}, reverse=True)
        names = {'%.6f' % float(m): product_name for m in sup_canon}
        want = {
            'placement': sup_canon,
            'per_md_product_name': names,
            'candidate': {'zones': [list(z) for z in zones],
                          'density': list(dvec)},
            'result_digest': receipt.get('result_digest'),
            'raw_field_digests': {k: sha_obj(raw.get(k)) for k in FIVE
                                  if k in raw},
            'plan_digest': 'legacy-plan-None-route',
            'lane': 'certification',
            'status': 'ADMITTED',
            'context': {'case_sha256': context.case_sha256,
                        'payload_sha256': context.payload_sha256,
                        'contract_digest': context.contract_digest,
                        'identity': context.identity,
                        'engine_sha256': context.engine_sha256,
                        'pinned_commit': context.pinned_commit},
        }
        for field, w in want.items():
            if not bit_exact(att.get(field), w):
                problems.append('attestation_mismatch:%s' % field)
        live_rec = None
        if isinstance(aid, int) and 1 <= aid <= len(common.LEDGER.calls):
            live_rec = {k: common.LEDGER.calls[aid - 1].get(k)
                        for k in ('fn', 'outcome', 'nested', 'attempt')}
        if not bit_exact(att.get('attempt_record'), live_rec):
            problems.append('attempt_record_not_actual_ledger')
        # cross-check the caller's expected values (cannot override)
        if isinstance(expected, dict):
            if 'placement' in expected and \
                    not bit_exact(expected['placement'], sup_canon):
                problems.append('expected_placement_mismatch')
            if 'result_digest' in expected and \
                    expected['result_digest'] != receipt.get('result_digest'):
                problems.append('expected_result_digest_mismatch')
        report['verified_binding'] = {
            'supports': list(att['placement']),
            'per_md_product_name': dict(att['per_md_product_name']),
            'candidate': {'zones': [list(z) for z in
                                    att['candidate']['zones']],
                          'density': list(att['candidate']['density'])}}
    # --- ledger delta assertion (actual before/after capture) ---
    if isinstance(ledger_before, int):
        delta = common.LEDGER.calls[ledger_before:]
        if len(delta) != 1 or delta[0].get('fn') != AUTHORITY_FUNCTION or \
                delta[0].get('outcome') != 'ok' or \
                delta[0].get('nested') is not False:
            problems.append('ledger_delta_assertion_failed')
        elif isinstance(aid, int) and delta[0].get('attempt') != aid:
            problems.append('ledger_delta_attempt_mismatch')
    report['problems'] = problems
    report['full_result_verified'] = bool(
        not problems and not missing and report.get('frozen_verifier_clean'))
    if report['full_result_verified'] and scope is not None and \
            isinstance(aid, int):
        rec2 = scope._registry.get(aid)
        if rec2 is not None:
            try:
                report['verification_handle'] = issue_handle(
                    scope, report, rec2,
                    plan_digest='legacy-plan-None-route')
            except ValueError as exc:                     # noqa: BLE001
                problems.append('handle_issuance_refused:%s' % exc)
                report['full_result_verified'] = False
    report['problems'] = problems
    return report


def trusted_report(**kw):
    rep = TrustedReport(kw)
    rep.setdefault('problems', [])
    rep.setdefault('missing_evidence', [])
    return rep


class TrustedReport(dict):
    """Marker type: only reports produced by the trusted verification
    paths carry this class. Manufactured dicts are never trusted."""
    trusted = True
