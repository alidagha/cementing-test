#!/usr/bin/env python3
"""R6G corrected region-plan research lane (G1/G2/G3) — NO frozen source change.

G1 strict Single/Dual semantics and product admission:
  * single = ONE product and ONE target across the entire active string,
    represented as the same product/target in ALL geometry-derived regions
    (or one full-span entry, expanded internally; no manual UI duplication);
    a 'single' schema with distinct products/targets is a contradictory
    schema and typed-refused (single-product unequal-target goes through
    dual with equal products);
  * dual = exactly the geometry-derived regions, independently selected
    products/targets, equal permitted; fully cased/single-medium (incl.
    Tie Back) is single-only; region indices must arrive in EXACT geometry
    order (no sorting/reversal admission, no silent repair);
  * product-geometry admission through the native adapter's certified
    logic: official nr must survive filter_official_products(CATALOG,
    active pipe OD); custom record pipe size must equal the active OD; the
    active OD derives from the immutable payload casing segments
    (uniform-hardware check). Catalog lookup alone is not admission.
    Installation-path clearance stays NOT_VERIFIABLE (never claimed);
  * malformed nested fields (non-list custom records, forged
    product_records, booleans, non-finite) are typed refusals.

G2 truly immutable plan, context and runtime ownership:
  * Plan is built ONLY from authoritative serialized canonical bytes; every
    exposed field is independently re-derived from those bytes as immutable
    structures (namedtuples + MappingProxyType; defensive deep copies at
    public boundaries); digest, self-state digest and context binding
    (case/payload/contract digests + active OD + product row digests) are
    computed at construction and verified at every use;
  * plan_bind_and_verify re-derives the authoritative plan from the plan's
    own bytes and refuses mutated/forged/foreign-context plans and caller
    pairs that disagree with the resolved per-MD map (empty/None = derive
    from plan); receipts bind the RESOLVED pairs and an evaluation_binding
    (exactly one fresh top-level native attempt);
  * PlanCertContext binds plan digest + case/payload/contract identity; a
    plan created under another context is refused;
  * run-scoped ownership: PlanRunScope context manager (try/finally), one
    active scope, no plan switching mid-run, evaluator uninstall on exit.
    SearchRun caches are legitimate only inside a scope.

G3 independent fail-closed receipt verifier: verify_plan_receipt reconciles
EVERY authoritative field against independently derived evidence and returns
full_result_verified=True only with zero problems, zero missing evidence,
certification lane and complete result checks; missing evidence and
malformed input are typed and fail closed; no unhandled exceptions; explicit
shape checks make zip truncation impossible; native zone minima and the
zero-count ruling re-derived; non-authoritative metadata explicitly listed.
No frozen byte is modified; no search decision/budget/move/sampling change.
"""
import hashlib
import json
import math
from collections import namedtuple
from types import MappingProxyType

from . import r2a_contract as contract
from . import r2a_verifier as verifier
from . import r2a_common as common
import centralizer_adapter as adapter
from . import centralizer_optimizer_engine as eng
from .r2a_contract import (ContractError, canonical_bytes,
                          validate_density_vector, validate_partition)
from .r2a_common import LEDGER, WINDOW, catalog_product_obj, catalog_lookup
from .r2a_verifier import (_generator_identity, _native_zone_minima,
                          _score_regions, _validate_result)
from . import r6f_zero_check as zc
from . import r6g_attestation as attest

PLAN_SCHEMA = 'r6f-region-plan-v1'
AUTHORITY_FUNCTION = 'compute_standoff_profile'


# ---------------------------------------------------------------------------
# immutable primitives
# ---------------------------------------------------------------------------
def _frozen(obj):
    return MappingProxyType(obj)


PlanRecord = namedtuple('PlanRecord', 'kind nr custom_product_id '
                        'row_digest engine_name')
PlanEntry = namedtuple('PlanEntry', 'region_index top_md bottom_md target '
                       'product product_record')


def _num_strict(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    if not math.isfinite(f):
        return None
    return f


def _parse_size(s):
    import engineering_tools as et
    return et.parse_fractional_size(s)


def _active_pipe_od(payload):
    """Active pipe OD (inches) from the immutable payload casing contract
    (frozen uniform-active-hardware: one authoritative casing section)."""
    casing = payload.get('casing') or {}
    od_m = casing.get('od')
    if not isinstance(od_m, (int, float)) or isinstance(od_m, bool) or \
            not math.isfinite(float(od_m)) or float(od_m) <= 0:
        raise ContractError(['r6f_plan_geometry_uniformity'],
                            'payload casing OD missing or invalid')
    od_in = float(od_m) / adapter.INCH_TO_M
    return od_in


_CATALOG_CACHE = None


def _catalog_rows(catalog_lookup_fn):
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        rows = []
        nr = 1
        while nr <= 6000:
            row = catalog_lookup_fn(nr)
            if row is not None:
                rows.append(row)
            nr += 1
        _CATALOG_CACHE = rows
    return _CATALOG_CACHE


class Plan:
    """Immutable region plan built only from authoritative serialized bytes.
    Mutations of caller-held references cannot influence any evaluation."""

    def __init__(self, canonical, ctx, entries, row_digests, active_od_in):
        self._canonical_bytes = json.dumps(canonical, sort_keys=True,
                                           default=str).encode()
        self._digest = verifier.sha_obj(canonical)
        self._entries = entries
        self._row_digests = _frozen(dict(row_digests))
        self._custom_records = tuple(_frozen(dict(r)) for r in
                                     (canonical.get('custom_records') or []))
        self._mode = canonical['mode']
        self._names = tuple(e.product_record.engine_name for e in entries)
        self.context_binding = _frozen({
            'case_sha256': ctx.case_sha256,
            'payload_sha256': ctx.payload_sha256,
            'contract_digest': ctx.contract_digest,
            'context_identity': ctx.identity,
            'active_pipe_od_in': active_od_in,
            'product_row_digests': dict(row_digests)})
        self._self_digest = self._compute_self_digest()

    def _compute_self_digest(self):
        state = json.dumps({'digest': self._digest,
                            'entries': [[e.region_index, e.top_md,
                                         e.bottom_md, e.target,
                                         dict(e.product),
                                         e.product_record._asdict()]
                                        for e in self._entries],
                            'mode': self._mode}, sort_keys=True,
                          default=str)
        return hashlib.sha256(state.encode()).hexdigest()

    # ---- public immutable surface ----------------------------------------
    @property
    def digest(self):
        return self._digest

    @property
    def mode(self):
        return self._mode

    @property
    def engine_names(self):
        return self._names

    @property
    def entries(self):
        return self._entries

    @property
    def row_digests(self):
        return self._row_digests

    @property
    def custom_records(self):
        return self._custom_records

    @property
    def self_digest(self):
        return self._self_digest

    def authoritative_bytes(self):
        return self._canonical_bytes

    @property
    def canonical(self):
        """Defensive deep copy of the canonical dict (public boundary);
        attribute-style access, always a fresh copy."""
        return json.loads(self._canonical_bytes.decode())

    def integrity_ok(self):
        """Independent rederivation from the authoritative bytes."""
        try:
            c = json.loads(self._canonical_bytes.decode())
            if verifier.sha_obj(c) != self._digest:
                return False
            return self._self_digest == self._compute_self_digest()
        except Exception:                                    # noqa: BLE001
            return False

    def entry_at_region(self, idx):
        return self._entries[idx]

    def targets(self):
        return tuple(e.target for e in self._entries)

    def owner_region_index(self, md):
        owner = None
        for i, e in enumerate(self._entries):
            if e.top_md <= md <= e.bottom_md:
                owner = i
        return owner

    def product_ref_at_md(self, md):
        i = self.owner_region_index(md)
        if i is None:
            raise ContractError(['r6f_support_out_of_plan'],
                                f'support {md!r} inside no plan region')
        return dict(self._entries[i].product)


# ---------------------------------------------------------------------------
# G1 validation (strict semantics, ordered input, OD admission)
# ---------------------------------------------------------------------------
def validate_region_plan(plan, ctx, payload, catalog_lookup_fn=catalog_lookup):
    """Validate and freeze a region plan. Typed refusals only; malformed
    input is never sorted, repaired or silently admitted."""
    if not isinstance(plan, dict):
        raise ContractError(['r6f_plan_type'], 'region plan must be a mapping')
    if plan.get('schema') != PLAN_SCHEMA:
        raise ContractError(['r6f_plan_schema'],
                            f'plan schema must be {PLAN_SCHEMA}')
    allowed = {'schema', 'mode', 'regions', 'custom_records',
               'product_records'}
    extra = set(plan) - allowed
    if extra:
        raise ContractError(['r6f_plan_extraneous_field'],
                            f'unknown plan fields {sorted(extra)}')
    mode = plan.get('mode')
    if mode not in ('single', 'dual') or isinstance(mode, bool):
        raise ContractError(['r6f_plan_mode'],
                            "plan mode must be 'single' or 'dual'")
    regions = plan.get('regions')
    if not isinstance(regions, list) or not regions:
        raise ContractError(['r6f_plan_regions'],
                            'plan.regions must be a non-empty ordered list')
    req = [(float(r[0]), float(r[1])) for r in ctx.required_regions]
    n_req = len(req)
    customs = plan.get('custom_records')
    if customs is None:
        customs = []
    if not isinstance(customs, list):
        raise ContractError(['r6f_plan_custom_records'],
                            'custom_records must be a list when present')
    try:
        adapter.validate_custom_products(list(customs))
    except ValueError as exc:
        raise ContractError(['r6f_plan_custom_record_invalid'], str(exc))
    custom_by_id = {r['custom_id']: r for r in customs}
    if len(custom_by_id) != len(customs):
        raise ContractError(['r6f_plan_custom_duplicate'],
                            'duplicate custom_id in custom_records')
    prs = plan.get('product_records')
    if prs is not None and (not isinstance(prs, list) or
                            len(prs) != len(regions)):
        raise ContractError(['r6f_plan_product_records'],
                            'product_records must align with regions')
    active_od = _active_pipe_od(payload)
    pipe_nrs = {p['nr'] for p in adapter.filter_official_products(
        _catalog_rows(catalog_lookup_fn), active_od)}
    if mode == 'dual':
        if n_req < 2:
            raise ContractError(['r6f_plan_dual_single_medium'],
                                'dual mode requires two physical regions; '
                                'this geometry has one (single medium); '
                                'fully cased/single-medium is single-only')
        wb = (payload.get('wellbore') or {})
        oht, ohb = wb.get('open_hole_top'), wb.get('open_hole_bottom')
        if not (isinstance(oht, (int, float)) and
                isinstance(ohb, (int, float)) and float(ohb) > float(oht)):
            raise ContractError(['r6f_plan_dual_no_open_interval'],
                                'dual mode requires a genuine open interval')
    if len(regions) != n_req and not (mode == 'single' and
                                      len(regions) == 1):
        raise ContractError(['r6f_plan_cardinality'],
                            f'plan declares {len(regions)} regions for '
                            f'{n_req} geometry-derived required regions')

    entries = []
    for i, reg in enumerate(regions):
        if not isinstance(reg, dict):
            raise ContractError(['r6f_plan_region_type'],
                                f'plan region {i} must be a mapping')
        allowed_r = {'region_index', 'top_md', 'bottom_md', 'product',
                     'target'}
        extra_r = set(reg) - allowed_r
        if extra_r:
            raise ContractError(['r6f_plan_extraneous_field'],
                                f'region {i} unknown fields {sorted(extra_r)}')
        idx = reg.get('region_index')
        if not isinstance(idx, int) or isinstance(idx, bool) or \
                not (0 <= idx < n_req):
            raise ContractError(['r6f_plan_region_index'],
                                f'plan region {i} index {idx!r} invalid')
        if idx != i:
            raise ContractError(['r6f_plan_region_order'],
                                f'plan region {i} declares index {idx}; '
                                'regions must arrive in exact geometry '
                                'order 0..n-1 (no sorting/reversal)')
        top = _num_strict(reg.get('top_md'))
        bottom = _num_strict(reg.get('bottom_md'))
        if top is None or bottom is None:
            raise ContractError(['r6f_plan_geometry_binding'],
                                f'plan region {i} coordinates '
                                f'{(reg.get("top_md"),
                                    reg.get("bottom_md"))!r} must be '
                                'finite strict numerics')
        if len(regions) == n_req and (top, bottom) != req[idx]:
            raise ContractError(['r6f_plan_geometry_binding'],
                                f'plan region {idx} coordinates '
                                f'{(top, bottom)!r} do not EXACTLY match '
                                f'the geometry-derived region {req[idx]!r}')
        tgt = _num_strict(reg.get('target'))
        if tgt is None or not (0.0 < tgt <= 1.0):
            raise ContractError(['r6f_plan_target_range'],
                                f'plan region {i} target '
                                f'{reg.get("target")!r} must be a finite '
                                'fraction in (0, 1]')
        prod = reg.get('product')
        if not isinstance(prod, dict):
            raise ContractError(['r6f_plan_product_type'],
                                f'plan region {i} product must be a mapping')
        source = prod.get('source')
        if source == 'official':
            if set(prod) != {'source', 'nr'}:
                raise ContractError(['r6f_plan_product_fields'],
                                    'official product identity must be '
                                    'exactly {source, nr}')
            nr = prod.get('nr')
            if not isinstance(nr, int) or isinstance(nr, bool):
                raise ContractError(['r6f_plan_product_identity'],
                                    f'plan region {i} nr {nr!r} not an int')
            row = catalog_lookup_fn(nr)
            if row is None:
                raise ContractError(['r6f_plan_product_identity'],
                                    f'plan region {i} nr {nr} not resolvable '
                                    'in the source catalog')
            if nr not in pipe_nrs:
                raise ContractError(['r6f_plan_product_od_mismatch'],
                                    f'official product {nr} is not '
                                    'compatible with the active pipe OD '
                                    f'{active_od} in (certified '
                                    'filter_official_products)')
            rec = PlanRecord('official', nr, None,
                             verifier.sha_obj({k: v for k, v in
                                               row.items()}),
                             f'OFFICIAL-CENT-{nr}')
        elif source == 'custom':
            if set(prod) != {'source', 'custom_product_id'}:
                raise ContractError(['r6f_plan_product_fields'],
                                    'custom product identity must be exactly '
                                    '{source, custom_product_id}')
            cid = prod.get('custom_product_id')
            if not isinstance(cid, str) or not cid:
                raise ContractError(['r6f_plan_product_identity'],
                                    f'plan region {i} custom_product_id '
                                    f'{cid!r} invalid')
            if cid not in custom_by_id:
                raise ContractError(['r6f_plan_custom_unresolved'],
                                    f'plan region {i} references custom id '
                                    f'{cid!r} not present in custom_records')
            crec = custom_by_id[cid]
            size = crec.get('pipe_size_in')
            sz = _num_strict(size) if not isinstance(size, str) else \
                _num_strict(_parse_size(size))
            if sz is None or abs(float(sz) - active_od) > 1e-9:
                raise ContractError(['r6f_plan_product_od_mismatch'],
                                    f'custom product {cid!r} pipe size '
                                    f'{size!r} is not compatible with the '
                                    f'active pipe OD {active_od}')
            rec = PlanRecord('custom', None, cid,
                             verifier.sha_obj(crec), f'CUSTOM-CENT-{cid}')
        else:
            raise ContractError(['r6f_plan_product_source'],
                                f'plan region {i} product source '
                                f'{source!r} must be official or custom')
        entries.append({'region_index': idx, 'top_md': top, 'bottom_md': bottom,
                        'target': tgt, 'product': dict(prod),
                        'product_record': rec})
    if mode == 'single':
        if len(regions) == 1:
            span = (entries[0]['top_md'], entries[0]['bottom_md'])
            if span != (req[0][0], req[-1][1]):
                raise ContractError(['r6f_plan_geometry_binding'],
                                    'single-mode full-span entry must cover '
                                    'the entire active string exactly '
                                    f'{(req[0][0], req[-1][1])!r}')
            expanded = []
            for i, (t, b) in enumerate(req):
                e = dict(entries[0])
                e.update({'region_index': i, 'top_md': t, 'bottom_md': b})
                expanded.append(e)
            entries = expanded
        prods = {json.dumps(e['product'], sort_keys=True) for e in entries}
        tgts = {e['target'] for e in entries}
        if len(prods) != 1 or len(tgts) != 1:
            raise ContractError(['r6f_plan_single_uniform'],
                                'single mode requires ONE product and ONE '
                                'target across the entire active string; a '
                                'single-product unequal-target plan is a '
                                'dual configuration with equal products')
    if [e['region_index'] for e in entries] != list(range(n_req)):
        raise ContractError(['r6f_plan_coverage'],
                            'plan regions must cover the required regions '
                            'exactly once in geometry order')
    canonical = {'schema': PLAN_SCHEMA, 'mode': mode,
                 'custom_records': list(customs),
                 'regions': [{'region_index': e['region_index'],
                              'top_md': e['top_md'],
                              'bottom_md': e['bottom_md'],
                              'product': e['product'], 'target': e['target']}
                             for e in entries]}
    row_digests = {}
    for e in entries:
        rec = e['product_record']
        if rec.engine_name not in row_digests:
            row_digests[rec.engine_name] = rec.row_digest
    derived_records = [{'engine_name': e['product_record'].engine_name,
                        'row_digest': e['product_record'].row_digest}
                       for e in entries]
    if prs is not None:
        if prs != derived_records:
            raise ContractError(['r6f_plan_product_records_forged'],
                                'supplied product_records do not exactly '
                                'match the independently derived records')
    canonical['product_records'] = derived_records
    entries_t = tuple(PlanEntry(e['region_index'], e['top_md'], e['bottom_md'],
                                e['target'], _frozen(e['product']),
                                e['product_record'])
                      for e in entries)
    return Plan(canonical, ctx, entries_t, row_digests, active_od)


# ---------------------------------------------------------------------------
# PlanCertContext — immutable binding to one context
# ---------------------------------------------------------------------------
class PlanCertContext(contract.CertContext):
    plan = None

    @classmethod
    def from_context(cls, ctx, plan):
        if not isinstance(plan, Plan) or not plan.integrity_ok():
            raise ContractError(['r6f_plan_mutated'],
                                'plan object failed its own integrity '
                                'rederivation (mutation after construction)')
        b = plan.context_binding
        if (b['case_sha256'] != ctx.case_sha256 or
                b['payload_sha256'] != ctx.payload_sha256 or
                b['contract_digest'] != ctx.contract_digest):
            raise ContractError(['r6f_plan_context_mismatch'],
                                'plan was created/validated under another '
                                'context (case/payload/contract identity '
                                'differs)')
        obj = object.__new__(cls)
        obj.__dict__.update(ctx.__dict__)
        obj.plan = plan
        obj.plan_digest = plan.digest
        return obj

    def reconstruct_effective(self, zones, density_vector):
        eff = self.physical_base()
        plan = self.plan
        prods = []
        seen = set()
        for e in plan.entries:
            name = e.product_record.engine_name
            if name in seen:
                continue
            seen.add(name)
            if e.product_record.kind == 'official':
                obj = catalog_product_obj(e.product_record.nr)
                prods.append({'name': obj.name, 'code': obj.code,
                              'kind': obj.kind, 'bows': obj.bows,
                              'max_od': obj.max_od, 'min_od': obj.min_od,
                              'starting_force': obj.starting_force,
                              'running_force': obj.running_force,
                              'restoring_force': obj.restoring_force,
                              'rated_hole': obj.rated_hole,
                              'manufacturer': obj.manufacturer,
                              'description': obj.description})
            else:
                rec = next(r for r in plan.custom_records
                           if r['custom_id'] ==
                           e.product_record.custom_product_id)
                si = adapter.to_engine_custom_product(dict(rec))
                prods.append(si)
        eff['products'] = prods
        name_by_region = {e.region_index: e.product_record.engine_name
                          for e in plan.entries}
        target_by_region = {e.region_index: e.target for e in plan.entries}
        eff['zones'] = []
        for (t, b), d in zip(zones, density_vector):
            mid = 0.5 * (float(t) + float(b))
            hits = [e.region_index for e in plan.entries
                    if e.top_md <= mid <= e.bottom_md]
            if len(hits) != 1:
                raise ContractError(['r6f_zone_midpoint_ambiguous'],
                                    f'zone midpoint {mid} not inside exactly '
                                    'one plan region')
            i = hits[0]
            eff['zones'].append({'top_md': t, 'bottom_md': b, 'density': d,
                                 'target_standoff': target_by_region[i],
                                 'product_name': name_by_region[i]})
        return eff


# ---------------------------------------------------------------------------
# real per-MD canonical typed resolution
# ---------------------------------------------------------------------------
def resolve_support_products(mds, plan, ctx, catalog_lookup_fn=catalog_lookup):
    vals = []
    for m in mds:
        v = _num_strict(m) if not isinstance(m, float) else \
            (None if not math.isfinite(m) else m)
        if v is None:
            raise ContractError(['r6f_support_nonfinite_or_nonnumeric'],
                                f'support md {m!r}')
        vals.append(float(v))
    if any(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)):
        raise ContractError(['input_order'],
                            'supports not strictly descending/unique')
    top, shoe = float(ctx.domain[0]), float(ctx.domain[1])
    for v in vals:
        if not (top - WINDOW <= v <= shoe + WINDOW):
            raise ContractError(['input_out_of_domain'],
                                f'support {v} outside the domain')
    canon = {}
    owners = []
    for v in vals:
        k = round(v, 6)
        if k in canon:
            raise ContractError(['r6f_canonical_md_conflict'],
                                f'two supports round to canonical MD {k}')
        i = plan.owner_region_index(v)
        if i is None:
            raise ContractError(['r6f_support_out_of_plan'],
                                f'support {v} inside no plan region')
        owners.append(i)
        canon[k] = _plan_product_obj(plan, i)
    names = {}
    for k in sorted(canon, reverse=True):
        names['%.6f' % float(k)] = canon[k].name
    return {'canon': canon, 'owners': owners, 'names': names,
            'row_digests': dict(plan.row_digests)}


def _plan_product_obj(plan, region_index):
    e = plan.entries[region_index]
    rec = e.product_record
    if rec.kind == 'official':
        return catalog_product_obj(rec.nr)
    cid = rec.custom_product_id
    r = next(x for x in plan.custom_records if x['custom_id'] == cid)
    return eng.CentralizerProduct(**adapter.to_engine_custom_product(dict(r)))


def resolved_pairs_for(mds, plan):
    """The plan-resolved per-MD pairs (the ONLY certified pair map)."""
    refs = []
    for v in sorted({round(float(m), 6) for m in mds}, reverse=True):
        ref = plan.product_ref_at_md(float(v))
        refs.append([float(v), ref['nr'] if ref['source'] == 'official'
                     else ref['custom_product_id']])
    return refs


# ---------------------------------------------------------------------------
# plan-mode certification entry (authoritative plan re-derivation)
# ---------------------------------------------------------------------------
def _rederive_authoritative_plan(plan, context, payload):
    """G2: the ONLY authoritative source is the plan's serialized bytes. The
    passed object must self-verify (r6f_plan_mutated); the re-derived plan
    must match its digest (r6f_plan_forged_digest); the binding must match
    THIS context (r6f_plan_context_mismatch)."""
    if not isinstance(plan, Plan):
        raise ContractError(['r6f_plan_type'],
                            'plan must be the immutable Plan object')
    if not plan.integrity_ok():
        raise ContractError(['r6f_plan_mutated'],
                            'plan object failed integrity rederivation '
                            '(mutation after construction)')
    c = json.loads(plan.authoritative_bytes().decode())
    red = validate_region_plan(c, context, payload)
    if red.digest != plan.digest:
        raise ContractError(['r6f_plan_forged_digest'],
                            're-derived plan digest differs from the '
                            'authoritative bytes digest')
    b = red.context_binding
    if (b['case_sha256'] != context.case_sha256 or
            b['payload_sha256'] != context.payload_sha256 or
            b['contract_digest'] != context.contract_digest):
        raise ContractError(['r6f_plan_context_mismatch'],
                            'plan binding does not match this context')
    if context.target_mode == contract.NATIVE_PLAN:
        descriptor = json.loads(context.case_bytes)
        actual = c
        if any(descriptor[k] != actual[k] for k in ("mode", "regions", "product_records")):
            raise ContractError(["native_plan_descriptor_mismatch"])
    return red


def _receipt_product_binding(context, plan):
    if context.target_mode == contract.NATIVE_PLAN:
        return {"native_plan_row_digests": dict(plan.row_digests)}
    return {"catalog_row_digest": verifier.sha_obj(
        {k: v for k, v in catalog_lookup(context.product_nr).items()})}


def plan_bind_and_verify(context, payload, partition_zones, mds,
                         product_raw_pairs, *, density='1/4', label='',
                         lane='certification', plan=None, _orig=None):
    if plan is None:
        return _orig(context, payload, partition_zones, mds, product_raw_pairs,
                     density=density, label=label, lane=lane)
    outcome = {'lane': lane, 'label': label, 'status': None, 'classes': [],
               'receipt': None, 'raw': None}
    try:
        if not (lane == 'certification' or lane.startswith('diagnostic:')):
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['lane_invalid']
            return outcome
        outcome['certifiable'] = lane == 'certification'
        diag = lane.startswith('diagnostic')
        if not isinstance(context, contract.CertContext):
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['context_invalid']
            return outcome
        import hashlib as _h
        if _h.sha256(context.case_bytes).hexdigest() != context.case_sha256 \
                or _h.sha256(context.payload_bytes).hexdigest() != \
                context.payload_sha256:
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['context_identity_stale']
            return outcome
        if context.identity not in contract.finalized_identities():
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['context_not_finalized']
            return outcome
        rederived = contract._spec_from_bytes(context.case_bytes)
        for name, got, want in (
                ('case_id', context.case_id, rederived['case_id']),
                ('domain', context.domain,
                 (rederived['domain']['string_top'],
                  rederived['domain']['string_shoe'])),
                ('required_regions', [list(r) for r in
                                      context.required_regions],
                 [list(r) for r in rederived['required_regions']]),
                ('targets', list(context.targets), list(rederived['targets'])),
                ('locked_boundaries', list(context.locked_boundaries),
                 list(rederived['locked_boundaries'])),
                ('product_nr', context.product_nr, rederived['product_nr']),
                ('mud_density', context.mud_density, rederived['mud_density']),
                ('job_type', context.job_type, rederived['job_type']),
                ('target_mode', context.target_mode,
                 rederived['target_mode'])):
            if got != want:
                outcome['status'] = 'INVALID_INPUT'
                outcome['classes'] = ['context_spec_mismatch']
                outcome['detail'] = f'context field {name} mismatch'
                return outcome
        if canonical_bytes(payload) != context.payload_bytes:
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['payload_mismatch']
            return outcome
        if len(mds) == 0:
            outcome['status'] = 'STRUCTURAL_EXCLUDED'
            outcome['note'] = ('no supports: not evaluable under the frozen '
                               'API (FC 2.2.5)')
            return outcome
        # G2: authoritative plan re-derivation BEFORE any scoring
        plan = _rederive_authoritative_plan(plan, context, payload)
        spec = {'domain': {'string_top': context.domain[0],
                           'string_shoe': context.domain[1]},
                'locked_boundaries': list(context.locked_boundaries)}
        try:
            zones = validate_partition(partition_zones, spec)
        except ContractError as ce:
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ce.classes
            outcome['detail'] = ce.detail
            return outcome
        reso = resolve_support_products(mds, plan, context)
        products = dict(reso['canon'])
        # G2: non-empty caller pairs must equal the plan-resolved map
        resolved_pairs = resolved_pairs_for(mds, plan)
        if product_raw_pairs not in (None, [], ()) and \
                list(product_raw_pairs) != resolved_pairs:
            outcome['status'] = 'INVALID_INPUT'
            outcome['classes'] = ['r6f_pair_map_mismatch']
            outcome['detail'] = ('supplied product pairs disagree with the '
                                 'plan-resolved per-MD map; wrong external '
                                 'pairs are never silently certified')
            return outcome
        dvec = validate_density_vector(density, len(zones))
        gen = None
        if not diag:
            gen = _generator_identity(payload, context, zones, mds, dvec)
            if not gen['identity']:
                outcome['status'] = 'INVALID_INPUT'
                outcome['classes'] = ['generator_identity']
                outcome['detail'] = ('supplied supports are not the canonical '
                                     'generator output for the declared '
                                     'partition/density')
                outcome['generator_receipt'] = {
                    k: gen[k] for k in ('per_zone_counts', 'anchors',
                                        'density')}
                return outcome
            if not gen['count_reconciliation'] or \
                    not gen['zones_membership_ok']:
                outcome['status'] = 'INVALID_INPUT'
                outcome['classes'] = ['zone_count_reconciliation']
                return outcome
        region_counts = {e.region_index: 0 for e in plan.entries}
        for i in reso['owners']:
            region_counts[i] += 1
        zone_binding = True
        eff = context.reconstruct_effective(zones, dvec)
        for z in eff['zones']:
            mid = 0.5 * (float(z['top_md']) + float(z['bottom_md']))
            hits = [e.region_index for e in plan.entries
                    if e.top_md <= mid <= e.bottom_md]
            if len(hits) != 1 or z['product_name'] != \
                    plan.entries[hits[0]].product_record.engine_name:
                zone_binding = False
        attempt0 = len(LEDGER.calls)
        try:
            res = LEDGER.profile(eff, sorted({round(float(m), 6)
                                              for m in mds}, reverse=True),
                                 products)
            last = LEDGER.calls[-1] if LEDGER.calls else None
            attempt_id = last['attempt'] if last else None
            attempt_rec = {k: last.get(k) for k in ('fn', 'outcome', 'nested',
                                                    'attempt')} if last \
                else None
        except Exception as exc:                          # noqa: BLE001
            outcome['status'] = 'EVALUATOR_FAILURE'
            outcome['classes'] = ['evaluator_exception']
            outcome['receipt'] = {'failure': True, 'exception': repr(exc),
                                  'lane': lane, 'label': label,
                                  'attempts': [c['attempt'] for c in
                                               LEDGER.calls[attempt0:]]}
            return outcome
        attempts = [c['attempt'] for c in LEDGER.calls[attempt0:]]
        classes, evidence = _validate_result(res, eff, mds, context)
        if classes:
            outcome['status'] = 'EVALUATOR_RESULT_INVALID'
            outcome['classes'] = classes
            outcome['receipt'] = {'failure': True, 'lane': lane, 'label': label,
                                  'attempts': attempts, 'evidence': evidence,
                                  'note': 'raw result retained locally; '
                                          'not hashed'}
            outcome['raw'] = res
            return outcome
        typed = ([('at', float(m), float(s)) for m, s in
                  zip(res['centralizer_md'], res['stdf_at'])] +
                 [('between', float(m), float(s)) for m, s in
                  zip(res['between_md'], res['between_stdf'])])
        plan_targets = list(plan.targets())
        rows = _score_regions(typed, [list(r) for r in
                                      context.required_regions], plan_targets)
        if not rows:
            outcome['status'] = 'EVALUATOR_RESULT_INVALID'
            outcome['classes'] = ['score_regions_empty']
            outcome['detail'] = 'no scored regions: feasible is never ' \
                                'vacuously True'
            outcome['raw'] = res
            return outcome
        feasible = all(r['verdict'] == 'PASS' for r in rows)
        dup = {}
        for typ, md, s in typed:
            dup.setdefault(md, []).append((typ, s))
        candidate = {'zones': [[t, b] for (t, b) in zones],
                     'density': list(dvec)}
        receipt = {
            'failure': False,
            'lane': lane, 'certifiable': lane == 'certification',
            'label': label, 'case_id': context.case_id,
            'contract_digest': context.contract_digest,
            'case_sha256': context.case_sha256,
            'payload_sha256': context.payload_sha256,
            'physical_base_sha256': context.physical_base_sha256,
            'identity': context.identity,
            'derivation': context.derivation,
            'effective_payload_digest': verifier.sha_obj(eff),
            'candidate_digest': verifier.sha_obj(candidate),
            'placement_sha256': verifier.sha_obj(
                sorted({round(float(m), 6) for m in mds}, reverse=True)),
            'product_map_digest': verifier.sha_obj(reso['names']),
            'generator': gen if gen else {'skipped': True,
                                          'reason': 'diagnostic lane'},
            'density_vector': list(dvec),
            **_receipt_product_binding(context, plan),
            'catalog_sha256': context.catalog_sha256,
            'product_binding_by_region_ok': zone_binding,
            'regions': [list(r) for r in context.required_regions],
            'targets': plan_targets,
            'result_digest': verifier.sha_obj({k: res[k] for k in
                                               verifier.RESULT_KEYS}),
            'evaluator': {'function': 'compute_standoff_profile',
                          'commit': context.pinned_commit,
                          'engine_sha256': context.engine_sha256},
            'attempt_id': attempt_id,
            'ledger_attempts': attempts,
            'fresh': True,
            # ---- plan extensions (explicitly identified) ----
            'r6f_plan': {
                'schema': PLAN_SCHEMA, 'mode': plan.mode,
                'plan_digest': plan.digest,
                'regions': [{'region_index': e.region_index,
                             'top_md': e.top_md, 'bottom_md': e.bottom_md,
                             'target': e.target, 'product': dict(e.product)}
                            for e in plan.entries],
                'product_records': [
                    {'engine_name': e.product_record.engine_name,
                     'row_digest': e.product_record.row_digest,
                     'kind': e.product_record.kind,
                     'nr': e.product_record.nr,
                     'custom_product_id': e.product_record.custom_product_id}
                    for e in plan.entries],
                'custom_records': [dict(r) for r in plan.custom_records],
                'per_md_product_name': reso['names'],
                'product_row_digests': reso['row_digests'],
                'region_product_counts': [
                    {'region_index': e.region_index,
                     'region': [e.top_md, e.bottom_md],
                     'product_name': e.product_record.engine_name,
                     'count': region_counts[e.region_index]}
                    for e in plan.entries],
                'resolved_pairs': resolved_pairs,
                'resolved_pairs_digest': verifier.sha_obj(resolved_pairs),
                'evaluation_binding': {
                    'attempt_id': attempt_id,
                    'single_fresh_attempt': len(attempts) == 1,
                    'attempt_record': attempt_rec,
                    'fn': AUTHORITY_FUNCTION},
                'context_binding': dict(plan.context_binding),
                'caller_pairs_plan_consistent': True,
                'zone_binding_by_region_ok': zone_binding,
                'lane_extension': 'r6f-region-plan-v1'},
        }
        # ---- H1: run-owned authoritative evaluation attestation captured
        # at the actual native call seam (outside frozen code); exactly one
        # fresh successful top-level attempt; never on failure. Compact
        # digests only; the receipt carries the ID, never the binding.
        sup_canon = sorted({round(float(m), 6) for m in mds}, reverse=True)
        # R6I I1: shared hardened capture (actual ledger delta verified by
        # the BEFORE snapshot `attempt0`; immutable record; duplicate
        # attempt ids refused)
        att_id, att_scope = attest.capture_attempt(
            attest.active_scope(), context=context, plan=plan, eff=eff,
            zones=zones, dvec=dvec, mds_canon=sup_canon,
            names=reso['names'], lane=lane, ledger_before=attempt0,
            raw=res, result_digest=receipt['result_digest'], rows=rows,
            feasible=feasible, generator=receipt['generator'],
            status='ADMITTED', expected_fn=AUTHORITY_FUNCTION)
        if att_id is not None:
            receipt['attestation_id'] = att_id
            receipt['attestation_scope'] = att_scope
        outcome['status'] = 'ADMITTED'
        outcome['classes'] = []
        outcome['receipt'] = receipt
        outcome['raw'] = res
        outcome['common'] = {'rows': rows, 'feasible': feasible,
                             'note': 'strict >= on plan regions; zero-sample '
                                     'region cannot PASS; ADMITTED never '
                                     'implies FEASIBLE'}
        outcome['native'] = {
            'rows_recomputed': _native_zone_minima(eff['zones'], typed),
            'zones_returned': len(res['zones_min']),
            'zone_status_recomputed_strict': [
                {'zone': [float(z['top_md']), float(z['bottom_md'])],
                 'min_stdf': rr[0], 'min_depth': rr[1],
                 'recomputed_strict_pass': (rr[0] != 2.0 and
                                            rr[0] >=
                                            float(z['target_standoff'])
                                            - 1e-9)}
                for rr, z in zip(_native_zone_minima(eff['zones'], typed),
                                 eff['zones'])],
            'label': 'recomputed from native arrays under the strict common '
                     'rule; NOT a native Direct Check verdict',
        }
        outcome['duplicates'] = {str(k): v for k, v in dup.items()
                                 if len(v) > 1}
        return outcome
    except ContractError as ce:
        outcome['status'] = 'INVALID_INPUT'
        outcome['classes'] = ce.classes
        outcome['detail'] = ce.detail
        return outcome
    except Exception as exc:                                  # noqa: BLE001
        import traceback
        outcome['status'] = 'VERIFIER_INTERNAL_ERROR'
        outcome['classes'] = ['verifier_internal']
        outcome['detail'] = repr(exc)
        outcome['traceback'] = traceback.format_exc()
        return outcome


# ---------------------------------------------------------------------------
# G3 — independent fail-closed receipt verifier
# ---------------------------------------------------------------------------
NON_AUTHORITATIVE_FIELDS = ('label', 'derivation', 'note')


def verify_plan_receipt(receipt, context, plan, *, payload=None, result=None,
                        zones=None, density=None, mds=None, common=None):
    """Fail-closed reconciliation of EVERY authoritative receipt field.
    full_result_verified is True ONLY when: no problems, no missing
    evidence, certification lane, and complete independent rederivation.
    Never raises; missing/malformed evidence is typed and fails closed."""
    report = attest.trusted_report(
        metadata_only=True, full_result_verified=False,
        non_authoritative_fields=list(NON_AUTHORITATIVE_FIELDS),
        verifier='r6g-fail-closed-v2 (H1: sidecar-bound)', checked=[])
    try:
        _verify_body(report, receipt, context, plan, payload=payload,
                     result=result, zones=zones, density=density, mds=mds,
                     common=common)
    except Exception as exc:                              # noqa: BLE001
        report['problems'].append('verifier_internal_error:%s:%s' %
                                  (type(exc).__name__, str(exc)[:120]))
    report['full_result_verified'] = bool(
        not report['problems'] and not report['missing_evidence'] and
        report.get('_full_checks_complete') is True)
    report['metadata_only'] = not report['full_result_verified']
    report.pop('_full_checks_complete', None)
    # R6I I1: a successful full verification issues a run-owned opaque
    # verification handle registered against this exact evaluation and the
    # complete verifier evidence; consumers resolve it in the live scope
    if report['full_result_verified']:
        scope = attest.active_scope()
        _aid = receipt.get('attempt_id')
        rec = scope._registry.get(_aid) if scope is not None and \
            isinstance(_aid, int) else None
        if rec is not None and \
                rec.attestation_id == receipt.get('attestation_id'):
            try:
                report['verification_handle'] = attest.issue_handle(
                    scope, report, rec, plan_digest=plan.digest)
            except ValueError as exc:                     # noqa: BLE001
                report['problems'].append('handle_issuance_refused:%s' %
                                          exc)
                report['full_result_verified'] = False
                report['metadata_only'] = True
    return report  # TrustedReport (manufactured dicts are never authority)


def _verify_body(report, receipt, context, plan, *, payload, result, zones,
                 density, mds, common):
    problems, missing, checked = (report['problems'],
                                  report['missing_evidence'],
                                  report['checked'])
    eff = None  # bound only when partition/density evidence is complete
    if not isinstance(receipt, dict) or not receipt:
        report['problems'] = ['receipt_missing_or_malformed']
        return
    # ---- mandatory authoritative fields: explicit presence, exact typed
    # values, no .get-default / truthiness acceptance (H1) ----
    _MISSING = object()

    def req(container, key, code):
        if not isinstance(container, dict) or key not in container:
            problems.append('missing_mandatory_field:%s' % code)
            return _MISSING
        return container[key]

    failure = req(receipt, 'failure', 'receipt.failure')
    if failure is not _MISSING and failure is not False:
        problems.append('failure_flag_not_false')
    lane = req(receipt, 'lane', 'receipt.lane')
    if lane is not _MISSING and not (lane == 'certification' or
                                     (isinstance(lane, str) and
                                      lane.startswith('diagnostic:'))):
        problems.append('lane_invalid')
    if lane is not _MISSING and             req(receipt, 'certifiable', 'receipt.certifiable') is not \
            _MISSING and             receipt['certifiable'] is not (lane == 'certification'):
        problems.append('lane_certifiable_inconsistent')
    checked.append('lane_consistency')
    for key in ('case_id', 'contract_digest', 'case_sha256',
                'payload_sha256', 'physical_base_sha256', 'identity',
                'effective_payload_digest', 'candidate_digest',
                'placement_sha256', 'product_map_digest', 'generator',
                'density_vector', 'catalog_sha256',
                'product_binding_by_region_ok', 'regions', 'targets',
                'result_digest', 'evaluator', 'attempt_id',
                'ledger_attempts', 'fresh', 'attestation_id',
                'attestation_scope'):
        req(receipt, key, 'receipt.' + key)
    for key in _receipt_product_binding(context, plan):
        req(receipt, key, 'receipt.' + key)
    checked.append('mandatory_top_level_fields')
    fresh = receipt.get('fresh')
    if fresh is not _MISSING and 'fresh' in receipt and fresh is not True:
        problems.append('freshness_flag_not_true')
    aid = receipt.get('attempt_id')
    if 'attempt_id' in receipt and (not isinstance(aid, int) or
                                    isinstance(aid, bool) or aid < 1):
        problems.append('attempt_id_type_invalid')
    aids = receipt.get('ledger_attempts')
    if 'ledger_attempts' in receipt and (not isinstance(aids, list) or
                                         not aids or
                                         any(not isinstance(a, int) or
                                             isinstance(a, bool)
                                             for a in aids)):
        problems.append('attempts_malformed')
    for dkey in ('contract_digest', 'case_sha256', 'payload_sha256',
                 'physical_base_sha256', 'effective_payload_digest',
                 'candidate_digest', 'placement_sha256', 'product_map_digest',
                 'catalog_row_digest', 'catalog_sha256', 'result_digest',
                 'attestation_id'):
        v = receipt.get(dkey)
        if 'attestation_id' == dkey and v is None:
            continue
        if dkey in receipt and (not isinstance(v, str) or len(v) != 64):
            problems.append('digest_field_type_invalid:%s' % dkey)
    checked.append('typed_value_checks')
    if not isinstance(context, contract.CertContext):
        report['problems'].append('context_invalid')
        return
    ext = receipt.get('r6f_plan')
    if not isinstance(ext, dict):
        report['problems'].append('plan_extension_missing_or_malformed')
        return
    allowed_ext = {'schema', 'mode', 'plan_digest', 'regions',
                   'product_records', 'custom_records', 'per_md_product_name',
                   'product_row_digests', 'region_product_counts',
                   'resolved_pairs', 'resolved_pairs_digest',
                   'evaluation_binding', 'context_binding',
                   'caller_pairs_plan_consistent', 'zone_binding_by_region_ok',
                   'lane_extension'}
    extra_ext = set(ext) - allowed_ext
    if extra_ext:
        problems.append('ext_unknown_field:%s' % sorted(extra_ext)[0])
    for key in ('schema', 'mode', 'plan_digest', 'regions',
                'product_records', 'custom_records', 'per_md_product_name',
                'product_row_digests', 'region_product_counts',
                'resolved_pairs', 'resolved_pairs_digest',
                'evaluation_binding', 'context_binding',
                'caller_pairs_plan_consistent', 'zone_binding_by_region_ok',
                'lane_extension'):
        req(ext, key, 'r6f_plan.' + key)
    checked.append('mandatory_extension_fields')
    if not isinstance(plan, Plan) or not plan.integrity_ok():
        report['problems'].append('plan_object_invalid_or_mutated')
        return
    if ext.get('plan_digest') != plan.digest:
        problems.append('plan_digest_stale')
    checked.append('plan_digest')
    if ext.get('mode') != plan.mode or ext.get('schema') != PLAN_SCHEMA:
        problems.append('plan_mode_or_schema_stale')
    checked.append('plan_mode_schema')
    want_regions = [{'region_index': e.region_index, 'top_md': e.top_md,
                     'bottom_md': e.bottom_md, 'target': e.target,
                     'product': dict(e.product)} for e in plan.entries]
    if ext.get('regions') != want_regions:
        problems.append('plan_regions_stale')
    checked.append('plan_regions')
    want_records = [{'engine_name': e.product_record.engine_name,
                     'row_digest': e.product_record.row_digest,
                     'kind': e.product_record.kind,
                     'nr': e.product_record.nr,
                     'custom_product_id': e.product_record.custom_product_id}
                    for e in plan.entries]
    if ext.get('product_records') != want_records:
        problems.append('product_records_stale')
    want_customs = [dict(r) for r in plan.custom_records]
    if ext.get('custom_records') != want_customs:
        problems.append('custom_records_stale')
    checked.extend(['product_records', 'custom_records'])
    cb = ext.get('context_binding')
    if (not isinstance(cb, dict) or
            cb.get('case_sha256') != context.case_sha256 or
            cb.get('payload_sha256') != context.payload_sha256 or
            cb.get('contract_digest') != context.contract_digest or
            cb.get('context_identity') != context.identity):
        problems.append('plan_context_binding_stale')
    checked.append('plan_context_binding')
    # identity/consistency reconciliation against the context
    if receipt.get('case_id') != context.case_id:
        problems.append('case_id_stale')
    if receipt.get('contract_digest') != context.contract_digest:
        problems.append('contract_digest_stale')
    if receipt.get('case_sha256') != context.case_sha256:
        problems.append('case_digest_stale')
    if receipt.get('payload_sha256') != context.payload_sha256:
        problems.append('payload_digest_stale')
    if receipt.get('physical_base_sha256') != context.physical_base_sha256:
        problems.append('physical_base_digest_stale')
    if receipt.get('identity') != context.identity:
        problems.append('context_identity_stale')
    checked.extend(['case_id', 'contract_digest', 'case_sha256',
                    'payload_sha256', 'physical_base_sha256', 'identity'])
    ev = receipt.get('evaluator')
    if not isinstance(ev, dict) or \
            ev.get('function') != AUTHORITY_FUNCTION or \
            ev.get('engine_sha256') != context.engine_sha256 or \
            ev.get('commit') != context.pinned_commit:
        problems.append('evaluator_identity_stale')
    checked.append('evaluator_identity')
    if receipt.get('catalog_sha256') != context.catalog_sha256:
        problems.append('catalog_digest_stale')
    checked.append('catalog_sha256')
    expected_binding = _receipt_product_binding(context, plan)
    for field, expected in expected_binding.items():
        if receipt.get(field) != expected:
            problems.append(field + '_tampered')
        checked.append(field)
    if context.target_mode == contract.NATIVE_PLAN and 'catalog_row_digest' in receipt:
        problems.append('native_receipt_has_legacy_catalog_row')
    want_rows = {}
    for e in plan.entries:
        rec = e.product_record
        if rec.kind == 'official':
            r = catalog_lookup(rec.nr)
            want_rows[rec.engine_name] = verifier.sha_obj(
                {k: v for k, v in r.items()})
        else:
            r = next(x for x in plan.custom_records
                     if x['custom_id'] == rec.custom_product_id)
            want_rows[rec.engine_name] = verifier.sha_obj(dict(r))
    if ext.get('product_row_digests') != want_rows:
        problems.append('product_row_digests_tampered')
    checked.append('product_row_digests')
    if receipt.get('product_binding_by_region_ok') is not True:
        problems.append('product_binding_unverified')
    if ext.get('caller_pairs_plan_consistent') is not True:
        problems.append('caller_pairs_flag_missing_or_false')
    if ext.get('zone_binding_by_region_ok') is not True:
        problems.append('zone_binding_flag_missing_or_false')
    checked.extend(['product_binding', 'caller_pairs_flag',
                    'zone_binding_flag'])
    # freshness: THIS actual evaluation — exactly one fresh top-level native
    # attempt, contiguous slice ending at attempt_id, real ledger record
    if isinstance(aids, list) and aids:
        if aids != sorted(set(aids)) or len(aids) != 1:
            problems.append('attempts_not_single_fresh_evaluation')
        elif aid != aids[-1]:
            problems.append('attempt_id_not_last_attempt')
        else:
            rec = LEDGER.calls[aid - 1] if isinstance(aid, int) and \
                1 <= aid <= len(LEDGER.calls) else None
            if not rec or rec.get('fn') != AUTHORITY_FUNCTION or \
                    rec.get('outcome') != 'ok' or \
                    rec.get('nested') is not False:
                problems.append('freshness_unproven')
    checked.append('freshness_ledger_binding')
    if receipt.get('regions') != [list(r) for r in context.required_regions]:
        problems.append('regions_stale')
    if receipt.get('targets') != list(plan.targets()):
        problems.append('plan_targets_stale')
    checked.append('regions_plan_targets')
    eb = ext.get('evaluation_binding')
    if not isinstance(eb, dict):
        problems.append('evaluation_binding_missing_or_malformed')
    else:
        allowed_eb = {'attempt_id', 'single_fresh_attempt', 'attempt_record',
                      'fn'}
        extra_eb = set(eb) - allowed_eb
        if extra_eb:
            problems.append('evaluation_binding_unknown_field:%s' %
                            sorted(extra_eb)[0])
        if eb.get('single_fresh_attempt') is not True:
            problems.append('evaluation_binding_single_fresh_missing')
        if eb.get('fn') != AUTHORITY_FUNCTION:
            problems.append('evaluation_binding_fn_stale')
        if eb.get('attempt_id') != aid:
            problems.append('evaluation_binding_attempt_mismatch')
        # the embedded attempt record must match the ACTUAL ledger record
        if not isinstance(aid, int) or not (1 <= aid <= len(LEDGER.calls)):
            problems.append('evaluation_binding_attempt_unresolvable')
        else:
            live_rec = {k: LEDGER.calls[aid - 1].get(k)
                        for k in ('fn', 'outcome', 'nested', 'attempt')}
            if not attest.bit_exact(eb.get('attempt_record'), live_rec):
                problems.append('attempt_record_mismatch_vs_ledger')
    checked.append('evaluation_binding')
    # ---- H1 core: verify against the INDEPENDENTLY HELD run-owned
    # attestation sidecar (never a receipt copy); stale/closed/foreign
    # scopes and cross-candidate/cross-plan attempt swaps are typed
    # failures; a receipt alone can never certify
    if payload is None:
        missing.append('payload')
    elif canonical_bytes(payload) != context.payload_bytes:
        problems.append('payload_mismatch')
    checked.append('payload_equality')
    att_expected = None
    if result is None:
        missing.append('result')
    else:
        # required RESULT_KEYS with exact typed values (no defaults)
        for k in attest.RESULT_KEYS:
            if k not in result:
                problems.append('missing_result_key:%s' % k)
        c_md = result.get('centralizer_md')
        s_at = result.get('stdf_at')
        b_md = result.get('between_md')
        b_s = result.get('between_stdf')
        zmin = result.get('zones_min')
        if not isinstance(c_md, list) or not isinstance(s_at, list) or \
                len(c_md) != len(s_at) or not c_md:
            problems.append('result_shape_supports')
        if not isinstance(b_md, list) or not isinstance(b_s, list) or \
                len(b_md) != len(b_s):
            problems.append('result_shape_between')
        if not isinstance(zmin, list) or not zmin:
            problems.append('result_shape_zones_min')
        else:
            for zr in zmin:
                if not isinstance(zr, dict) or \
                        set(zr) != {'top_md', 'bottom_md', 'min_stdf',
                                    'min_depth', 'density', 'target'}:
                    problems.append('zones_min_row_shape_invalid')
                    break
                if any(not isinstance(zr[k], (int, float)) or
                       isinstance(zr[k], bool) or
                       not math.isfinite(float(zr[k]))
                       for k in ('top_md', 'bottom_md', 'min_stdf',
                                 'min_depth', 'target')) or \
                        not isinstance(zr['density'], str):
                    problems.append('zones_min_row_value_invalid')
                    break
        for arr in (c_md, s_at, b_md, b_s):
            if isinstance(arr, list) and any(
                    v is None or isinstance(v, bool) or
                    not isinstance(v, (int, float)) or
                    not math.isfinite(float(v)) for v in arr):
                problems.append('result_nonfinite')
        checked.extend(['result_keys', 'result_shapes', 'result_nonfinite',
                        'zones_min_shape'])
        want = verifier.sha_obj({k: result[k] for k in verifier.RESULT_KEYS
                                 if k in result})
        if receipt.get('result_digest') != want:
            problems.append('result_digest_tampered')
        checked.append('result_digest')
    if zones is None:
        missing.append('partition')
    if density is None:
        missing.append('density_vector')
    if mds is None:
        missing.append('canonical_placement')
    if common is None:
        missing.append('region_rows')
    map_evidence = None not in (zones, density, mds, payload)
    if map_evidence:
        try:
            dvec = validate_density_vector(density, len(zones))
        except ContractError:
            problems.append('density_vector_invalid')
            dvec = None
        if dvec is not None:
            if receipt.get('density_vector') != list(dvec):
                problems.append('density_vector_stale')
            cand = {'zones': [[t, b] for (t, b) in zones],
                    'density': list(dvec)}
            if receipt.get('candidate_digest') != verifier.sha_obj(cand):
                problems.append('candidate_digest_tampered')
            pctx = context if isinstance(context, PlanCertContext) else \
                PlanCertContext.from_context(context, plan)
            eff = pctx.reconstruct_effective(zones, dvec)
            if receipt.get('effective_payload_digest') != \
                    verifier.sha_obj(eff):
                problems.append('effective_payload_digest_tampered')
            checked.extend(['candidate_digest', 'effective_payload_digest',
                            'density_vector'])
            from .r2a_common import place_zones as _pz
            want_place = None
            try:
                derived, gen_recs = _pz(payload, list(zones),
                                        density=list(dvec))
                want_place = sorted(derived, reverse=True)
            except ContractError as ce:
                problems.append('generator_rederivation_refused:' +
                                ce.classes[0])
                gen_recs = None
            sup_canon = sorted({round(float(m), 6) for m in mds},
                               reverse=True)
            if want_place is not None and want_place != sup_canon:
                problems.append('placement_rederivation_mismatch')
            if receipt.get('placement_sha256') != verifier.sha_obj(sup_canon):
                problems.append('placement_sha256_tampered')
            checked.extend(['placement_rederivation', 'placement_sha256'])
            # generator evidence independently regenerated and reconciled
            gen_ev = receipt.get('generator')
            if isinstance(lane, str) and lane == 'certification':
                gen2 = _generator_identity(payload, context, zones,
                                           sup_canon, dvec)
                if not gen2.get('identity'):
                    problems.append('generator_identity_regenerated_false')
                if not attest.bit_exact(gen_ev, gen2):
                    problems.append('generator_evidence_mismatch')
            elif isinstance(lane, str) and lane.startswith('diagnostic'):
                if not attest.bit_exact(
                        gen_ev, {'skipped': True,
                                 'reason': 'diagnostic lane'}):
                    problems.append('generator_evidence_mismatch')
            checked.append('generator_regenerated')
            # result support MDs must BE the actual canonical placement
            if isinstance(c_md, list) and want_place is not None:
                if not attest.bit_exact(list(c_md), sup_canon):
                    problems.append('result_support_mds_not_actual_placement')
                checked.append('result_supports_vs_placement')
            reso = resolve_support_products(mds, plan, context)
            if ext.get('per_md_product_name') != reso['names']:
                problems.append('per_md_product_map_tampered')
            if receipt.get('product_map_digest') != verifier.sha_obj(
                    reso['names']):
                problems.append('product_map_digest_tampered')
            if ext.get('resolved_pairs') is not None:
                refs = resolved_pairs_for(mds, plan)
                if ext.get('resolved_pairs') != refs or \
                        ext.get('resolved_pairs_digest') != \
                        verifier.sha_obj(refs):
                    problems.append('resolved_pairs_tampered')
            else:
                problems.append('resolved_pairs_missing')
            checked.extend(['per_md_product_map', 'product_map_digest',
                            'resolved_pairs'])
            region_counts = {e.region_index: 0 for e in plan.entries}
            for i in reso['owners']:
                region_counts[i] += 1
            want_counts = [{'region_index': e.region_index,
                            'region': [e.top_md, e.bottom_md],
                            'product_name': e.product_record.engine_name,
                            'count': region_counts[e.region_index]}
                           for e in plan.entries]
            if ext.get('region_product_counts') != want_counts:
                problems.append('region_product_counts_tampered')
            checked.append('region_product_counts')
            # region bindings recomputed (both flags independently)
            zb_ok = True
            for z in eff['zones']:
                mid = 0.5 * (float(z['top_md']) + float(z['bottom_md']))
                hits = [e.region_index for e in plan.entries
                        if e.top_md <= mid <= e.bottom_md]
                if len(hits) != 1 or z['product_name'] != \
                        plan.entries[hits[0]].product_record.engine_name:
                    zb_ok = False
            if ext.get('zone_binding_by_region_ok') is True and not zb_ok:
                problems.append('zone_binding_claim_false_on_recompute')
            if receipt.get('product_binding_by_region_ok') is True and \
                    not zb_ok:
                problems.append('product_binding_claim_false_on_recompute')
            checked.append('region_bindings_recomputed')
            # ---- H1 sidecar reconciliation (independent registry) ----
            att_expected = {
                'attempt_record': None,   # compared against the LIVE ledger
                'context': {'case_sha256': context.case_sha256,
                            'payload_sha256': context.payload_sha256,
                            'contract_digest': context.contract_digest,
                            'identity': context.identity,
                            'engine_sha256': context.engine_sha256,
                            'pinned_commit': context.pinned_commit},
                'effective_payload_digest': verifier.sha_obj(eff),
                'placement': sup_canon,
                'per_md_product_name': reso['names'],
                'candidate': cand,
                'candidate_digest': verifier.sha_obj(cand),
                'result_digest': verifier.sha_obj(
                    {k: result[k] for k in verifier.RESULT_KEYS
                     if k in result}) if result is not None else None,
            }
            if isinstance(aid, int) and 1 <= aid <= len(LEDGER.calls):
                att_expected['attempt_record'] = {
                    k: LEDGER.calls[aid - 1].get(k)
                    for k in ('fn', 'outcome', 'nested', 'attempt')}
            if result is not None:
                att_expected['raw_field_digests'] = {
                    k: attest.sha_obj(result.get(k)) for k in attest.FIVE
                    if k in result}
        else:
            att_expected = None
    else:
        att_expected = None
    # rows/feasibility/zone minima additionally require result and the
    # outcome rows (missing -> missing_evidence, never full)
    if result is None or common is None:
        pass
    elif 'result_nonfinite' in problems or \
            'result_shape_supports' in problems or \
            'result_shape_between' in problems:
        problems.append('zone_checks_skipped_invalid_arrays')
    else:
        c_md = result['centralizer_md']
        s_at = result['stdf_at']
        b_md = result['between_md']
        b_s = result['between_stdf']
        if (not isinstance(c_md, list) or not isinstance(s_at, list) or
                len(c_md) != len(s_at) or not isinstance(b_md, list) or
                not isinstance(b_s, list) or len(b_md) != len(b_s)):
            problems.append('result_shape_zip_guard')
        else:
            typed = ([('at', float(m), float(s)) for m, s in
                      zip(c_md, s_at)] +
                     [('between', float(m), float(s)) for m, s in
                      zip(b_md, b_s)])
            rows = _score_regions(typed,
                                  [list(r) for r in
                                   context.required_regions],
                                  list(plan.targets()))
            want_feasible = all(r['verdict'] == 'PASS' for r in rows)
            if (common or {}).get('rows') != rows:
                problems.append('region_rows_tampered')
            if (common or {}).get('feasible') is not want_feasible:
                problems.append('feasibility_rederivation_mismatch')
            if eff is None:
                problems.append('zone_checks_skipped_missing_partition_'
                                'evidence')
            else:
                zmins = _native_zone_minima(eff['zones'], typed)
                zc_ok = True
                for z, (nmin, _d) in zip(eff['zones'], zmins):
                    cnt = sum(1 for m in c_md
                              if float(z['top_md']) - WINDOW <= float(m) <=
                              float(z['bottom_md']) + WINDOW)
                    nmin_check = None if nmin == 2.0 else nmin
                    okz, _d = zc.check_zone({'count': cnt,
                                             'min_stdf': nmin_check},
                                            result,
                                            (float(z['top_md']),
                                             float(z['bottom_md'])))
                    zc_ok &= okz
                if not zc_ok:
                    problems.append('zone_minima_or_zero_count_mismatch')
            cov_ok = all(r['samples'] > 0 for r in rows)
            if (common or {}).get('feasible') is True and not cov_ok:
                problems.append('feasible_with_missing_region_coverage')
            checked.extend(['region_rows', 'feasibility',
                            'zone_minima_zero_count', 'sample_coverage'])
    # sidecar verification LAST so every expected field is available
    if att_expected is not None:
        attest.verify_against_sidecar(report, receipt, aid, att_expected)
        checked.append('attestation_sidecar')
    if isinstance(lane, str) and lane.startswith('diagnostic'):
        report['diagnostic_lane'] = True
        report['note'] = ('diagnostic-lane receipts are never certified '
                          'designs; full_result_verified stays False')
        problems.append('diagnostic_lane_not_certifiable')
    report['_full_checks_complete'] = True


# ---------------------------------------------------------------------------
# run-scoped ownership guard (G2)
# ---------------------------------------------------------------------------
_HOLDER = {'plan': None, 'orig': None, 'installed': False, 'scope': None}


class PlanRunScope:
    """Deterministic run-scoped ownership: ONE active scope; the plan is
    frozen for the whole run; switching is prohibited; cleanup on exit even
    on exception/cancel. SearchRun caches are legitimate only inside."""

    def __init__(self, search_module, plan):
        self._module = search_module
        self._plan = plan

    def __enter__(self):
        if _HOLDER['scope'] is not None:
            raise RuntimeError('another plan run scope is already active; '
                               'no concurrent or reentrant cross-plan '
                               'binding')
        install_plan_evaluator(self._module)
        # H1: the run owns its attestation registry (nested/concurrent
        # scopes refused; cleanup on exit; no stale cross-run map)
        self._attest_scope = attest.AttestationScope(
            owner='PlanRunScope(plan=%r)' % (self._plan is not None))
        attest.enter_scope(self._attest_scope)
        _HOLDER['scope'] = self
        _HOLDER['plan'] = self._plan
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            attest.exit_scope(self._attest_scope)
        finally:
            _HOLDER['plan'] = None
            _HOLDER['scope'] = None
            uninstall_plan_evaluator(self._module)
        return False


def active_scope():
    return _HOLDER['scope']


def install_plan_evaluator(search_module):
    if _HOLDER['installed']:
        raise RuntimeError('r6f plan evaluator already installed')
    _HOLDER['orig'] = search_module.bind_and_verify

    def plan_aware_bav(context, payload, partition_zones, mds,
                       product_raw_pairs, *, density='1/4', label='',
                       lane='certification'):
        plan = _HOLDER['plan']
        if plan is None:
            # R6I I1: the legacy path captures at the SAME unified seam
            # (actual ledger delta before/after; immutable record) — the
            # frozen call itself is byte-identical
            before = len(common.LEDGER.calls)
            out = _HOLDER['orig'](context, payload, partition_zones, mds,
                                  product_raw_pairs, density=density,
                                  label=label, lane=lane)
            if out.get('status') == 'ADMITTED' and \
                    isinstance(out.get('raw'), dict):
                sup_c = sorted({round(float(x), 6) for x in mds},
                               reverse=True)
                dvec = list(density) if isinstance(density, (list, tuple)) \
                    else [density]
                names = {'%.6f' % float(m): common.catalog_product_obj(
                    context.product_nr).name for m in sup_c}
                raw_o = out['raw']
                attest.capture_attempt(
                    attest.active_scope(), context=context, plan=None,
                    eff={'legacy_delegation': True, 'label': label},
                    zones=partition_zones, dvec=dvec, mds_canon=sup_c,
                    names=names, lane=lane, ledger_before=before,
                    raw=raw_o,
                    result_digest=out['receipt']['result_digest'],
                    rows=(out.get('common') or {}).get('rows'),
                    feasible=(out.get('common') or {}).get('feasible'),
                    generator=None, status='ADMITTED')
            return out
        if not isinstance(context, PlanCertContext):
            context = PlanCertContext.from_context(context, plan)
        # the frozen search hands the legacy single-product placeholder
        # pairs; the approved "necessary region binding" replaces them with
        # the plan-resolved per-MD map at this seam (documented; direct
        # callers with wrong pairs are refused by plan_bind_and_verify)
        if product_raw_pairs not in (None, [], ()):
            product_raw_pairs = resolved_pairs_for(mds, plan)
        return plan_bind_and_verify(context, payload, partition_zones, mds,
                                    product_raw_pairs, density=density,
                                    label=label, lane=lane, plan=plan,
                                    _orig=_HOLDER['orig'])

    search_module.bind_and_verify = plan_aware_bav
    _HOLDER['installed'] = True
    return plan_aware_bav


def get_active_plan():
    """The locked plan of the currently live run scope (None on the
    legacy lane); consumers derive the scoring domain from it."""
    _scope = _HOLDER['scope']
    if _scope is None:
        return None
    return _HOLDER['plan']


def set_active_plan(plan):
    """Only legal inside an active PlanRunScope; switching plans mid-run is
    prohibited (the same frozen plan object is idempotent)."""
    if _HOLDER['scope'] is None:
        raise RuntimeError('set_active_plan requires an active PlanRunScope '
                           '(run-scoped ownership; no free switching)')
    current = _HOLDER['plan']
    if current is not None and plan is not None and current is not plan:
        raise RuntimeError('plan switching mid-run is prohibited')
    if current is None and plan is not None:
        raise RuntimeError('cannot switch a legacy run (plan=None) to a '
                           'plan mid-run')
    _HOLDER['plan'] = plan


def uninstall_plan_evaluator(search_module):
    if not _HOLDER['installed']:
        return False
    search_module.bind_and_verify = _HOLDER['orig']
    _HOLDER.update({'plan': None, 'orig': None, 'installed': False,
                    'scope': None})
    return True
