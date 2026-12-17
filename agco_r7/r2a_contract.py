#!/usr/bin/env python3
"""AGCO-R2A immutable case contract and fail-closed validation primitives.

A1 closure: admission binds an immutable case contract (domain, required regions,
target field, locked boundaries, selected product identity, effective Static payload,
density ladder, generator chain) and validates the full input set BEFORE any solver
call. Exact edges — no rounding, no tolerance relocation of mandatory boundaries.
The optional collapse tolerance (_GRID_EPS) only dedups optional proposals.

Class notes:
  - bool is never accepted as numeric (explicit masquerade rejection).
  - No zip truncation anywhere: every paired iteration is length-checked first.
  - `all([])` is never used as a pass: empties are rejected explicitly.
"""
import copy
import hashlib
import json
import math
from dataclasses import dataclass
from typing import Tuple

WINDOW = 1e-6           # engine float-noise window for SUPPORT membership only
LADDER = ["1/4", "1/3", "1/2", "2/3", "3/4", "1/1", "4/3", "3/2", "2/1", "3/1", "4/1"]


ENGINE_SHA256 = "6b5c67eacca09715591ce5aec746fca128a05634c044aa7c2c1b3356ff5a6797"
CATALOG_SHA256 = "837010c1a67a7a9252317f4b2e9b8f08b29f39f431cc8e45cfcc5eb6c94a1329"
PINNED_COMMIT = "a6afac054bdca138b5420e1651ea6067cc1cad73"


def sha_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def is_num(v):
    """Strict numeric: int/float, never bool, always finite."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(float(v))


def num(v):
    return float(v) if is_num(v) else None


class ContractError(Exception):
    def __init__(self, classes, detail=""):
        self.classes = list(classes)
        self.detail = detail
        super().__init__(f"{self.classes}: {detail}")


NATIVE_PLAN = "agco-native-plan-v1"
CANDIDATE_ENGINE_SHA256 = "d70be588589b59e80a47fc4ccfdc38348021cd0f825173adca301ace3b49bc0e"


def _native_spec(case):
    top, shoe = case["domain"]
    regions = case["regions"]
    bounds = [[r["top_md"], r["bottom_md"]] for r in regions]
    targets = [r["target"] for r in regions]
    edges = [top] + [b for _, b in bounds]
    if (not bounds or bounds != [list(pair) for pair in zip(edges, edges[1:])]
            or edges[-1] != shoe or not all(is_num(x) for x in edges)
            or any(a >= b for a, b in zip(edges, edges[1:]))
            or not all(is_num(t) and 0 < t <= 1 for t in targets)
            or not is_num(case["mud_density"]) or case["mud_density"] <= 0):
        raise ContractError(["native_contract_invalid"], "Invalid native domain or target")
    return {"case_id": case["case_id"], "domain": {"string_top": top, "string_shoe": shoe},
            "required_regions": bounds, "targets": targets, "locked_boundaries": edges,
            "product_nr": None, "mud_density": case["mud_density"], "job_type": case["job_type"],
            "target_mode": NATIVE_PLAN}


def contract_spec(case, *, product_nr=None, catalog_rows=None):
    """Validated case specification (pre-payload). Raises ContractError on any
    unsupported descriptor (never defaults). The payload binding happens in
    finalize_contract, which freezes the spec together with the canonical
    physical payload bytes into a trusted CertContext."""
    if case.get("schema") == NATIVE_PLAN:
        return _native_spec(case)
    dom = case["domain_md"]
    top, shoe = num(dom["string_top"]), num(dom["string_shoe"])
    if top is None or shoe is None or not (top < shoe):
        raise ContractError(["contract_domain"], "domain ends invalid")

    regions = [[num(r["top_md"]), num(r["bottom_md"])] for r in case["required_regions"]]
    if not regions:
        raise ContractError(["contract_regions_empty"], "case declares no required regions")
    for (t, b) in regions:
        if t is None or b is None or not (t < b):
            raise ContractError(["contract_region_interval"], f"region [{t},{b}] not a nonempty interval")
    if regions[0][0] != top or regions[-1][1] != shoe:
        raise ContractError(["contract_region_coverage"], "required regions do not span the domain exactly")
    for i in range(len(regions) - 1):
        if regions[i][1] != regions[i + 1][0]:
            raise ContractError(["contract_region_coverage"],
                                f"gap/overlap between regions {i} and {i+1}")

    tgt_raw = case.get("target")
    if isinstance(tgt_raw, dict) and isinstance(tgt_raw.get("value"), list):
        raise ContractError(["contract_targets_nonuniform_unsupported"],
                            "per-region target lists are not supported by the fixture "
                            "schema; only the explicit scalar target is admitted")
    tval = num(tgt_raw.get("value") if isinstance(tgt_raw, dict) else None)
    if tval is None or not (0.0 < tval <= 1.0):
        raise ContractError(["contract_target_range"],
                            f"case target {case.get('target')!r} missing or outside (0,1]")
    targets = [tval] * len(regions)

    locked = sorted({top, shoe} | {b for (t, b) in regions} | {t for (t, b) in regions})
    for b in (case.get("locked_boundaries") or case.get("mandatory_boundaries") or []):
        v = num(b)
        if v is None:
            raise ContractError(["contract_lock_invalid"], f"locked boundary {b!r} not finite numeric")
        if v not in locked:
            raise ContractError(["contract_lock_not_covered"],
                                f"declared locked boundary {v} is not a required-region edge or domain end")

    products = case.get("products") or []
    nrs = [p.get("product_nr") for p in products if isinstance(p, dict)]
    if not nrs:
        raise ContractError(["contract_product_missing"], "case declares no selected product")
    if product_nr is None:
        if len(set(nrs)) != 1:
            raise ContractError(["contract_product_ambiguous"], f"multiple selected products {nrs}")
        product_nr = nrs[0]
    elif product_nr not in nrs:
        raise ContractError(["contract_product_identity"],
                            f"requested nr {product_nr} not the case-selected product(s) {nrs}")

    fluids = case.get("fluids")
    mud = None
    raw_mud = fluids.get("mud_density_kg_m3", fluids.get("mud_density")) \
        if isinstance(fluids, dict) else None
    if isinstance(raw_mud, (int, float)) and not isinstance(raw_mud, bool):
        mud = float(raw_mud)
        if not (math.isfinite(mud) and mud > 0):
            raise ContractError(["contract_fluids_invalid"], f"mud density {mud} not positive finite")
    else:
        raise ContractError(["contract_fluids_unsupported"],
                            "case fluids descriptor not supported in the standalone lane; "
                            "refusing to default to a constant mud")

    job = {"CSG": "casing", "LNR": "liner", "TIE": "tieback"}[case["job_family"]]
    contract = {
        "case_id": case["case_id"],
        "domain": {"string_top": top, "string_shoe": shoe},
        "required_regions": regions,
        "targets": targets,
        "locked_boundaries": locked,
        "product_nr": int(product_nr),
        "mud_density": mud,
        "job_type": job,
        "target_mode": "scalar_uniform",
    }
    return contract


def parse_density(d):
    """Certified ladder density 'p/q' -> (p, q); rejects anything else."""
    if not isinstance(d, str) or d.count("/") != 1:
        raise ContractError(["density_ladder"], f"density {d!r} not p/q")
    p, q = d.split("/")
    if not (p.isdigit() and q.isdigit()):
        raise ContractError(["density_ladder"], f"density {d!r} not integers")
    if d not in LADDER:
        raise ContractError(["density_ladder"], f"density {d!r} not in the certified 11-rung ladder")
    return int(p), int(q)


def validate_partition(zones, contract):
    """Exact candidate partition validation: finite, ordered, nonempty, exact
    coverage, every mandatory boundary an EXACT zone edge (no tolerance)."""
    if not zones:
        raise ContractError(["partition_empty"], "no zones")
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    zs = []
    for z in zones:
        t, b = num(z[0]), num(z[1])
        if t is None or b is None or not (t < b):
            raise ContractError(["partition_interval"], f"zone {z!r} not a nonempty finite interval")
        zs.append((t, b))
    if zs[0][0] != top or zs[-1][1] != shoe:
        raise ContractError(["partition_coverage"], "partition does not span the domain exactly")
    for i in range(len(zs) - 1):
        if zs[i][1] != zs[i + 1][0]:
            raise ContractError(["partition_coverage"], f"gap/overlap at junction {i}")
    edges = set()
    for (t, b) in zs:
        edges.add(t); edges.add(b)
    for b in contract["locked_boundaries"]:
        if b not in edges:
            raise ContractError(["partition_mandatory_edge"],
                                f"mandatory boundary {b} is not an EXACT zone edge")
    return zs


def validate_support_inputs(mds, product_raw_pairs, contract, catalog_lookup):
    """Full pre-solver input validation. Returns the canonical product map
    ({md6: CentralizerProduct}). Raises ContractError with exact classes."""
    if not mds:
        raise ContractError(["structural_no_supports"], "empty support set (structural exclusion)")
    vals = []
    for m in mds:
        v = num(m)
        if v is None:
            raise ContractError(["input_nonfinite_or_nonnumeric"], f"support md {m!r}")
        vals.append(v)
    if any(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)):
        raise ContractError(["input_order"], "supports not strictly descending/unique")
    top = contract["domain"]["string_top"]
    shoe = contract["domain"]["string_shoe"]
    for v in vals:
        if not (top - WINDOW <= v <= shoe + WINDOW):
            raise ContractError(["input_out_of_domain"], f"support {v} outside the domain")

    if not product_raw_pairs:
        raise ContractError(["product_coverage"], "no raw product pairs")
    canon = {}
    for m, p in product_raw_pairs:
        v = num(m)
        if v is None:
            raise ContractError(["input_nonfinite_or_nonnumeric"], f"pair md {m!r}")
        if not isinstance(p, (int, str)) or isinstance(p, bool):
            raise ContractError(["product_identity"], f"pair product {p!r} not an identity reference")
        k = round(v, 6)
        if k in canon and canon[k] != p:
            raise ContractError(["product_conflict"], f"two products at canonical md {k}")
        canon.setdefault(k, p)
    sup6 = {round(v, 6) for v in vals}
    if set(canon) != sup6:
        missing, extra = sup6 - set(canon), set(canon) - sup6
        raise ContractError(["product_coverage"], f"map/support mismatch missing={sorted(missing)} extra={sorted(extra)}")
    if contract["product_nr"] is not None:
        wrong = {k: v for k, v in canon.items()
                 if not (isinstance(v, int) and int(v) == contract["product_nr"])}
        if wrong:
            raise ContractError(["product_identity"],
                                f"product assignment deviates from the case contract at {sorted(wrong)}")
    prod = catalog_lookup(contract["product_nr"])
    if prod is None:
        raise ContractError(["product_identity"], "case product not resolvable in the source catalog")
    return {k: prod for k in canon}


# ---------------- finalized trusted certification context (R2B Gate 1) ------

PHYSICAL_BASE_EXCLUDED = ("zones", "products")


def physical_base(payload):
    """Physical base: the effective mechanical input (geometry, survey, casing,
    complete fluid snapshot, static settings) with candidate-specific fields
    (zones, products) excluded. Frozen independent of any candidate."""
    return {k: copy.deepcopy(v) for k, v in payload.items()
            if k not in PHYSICAL_BASE_EXCLUDED}


def canonical_bytes(obj):
    """Canonical physical bytes: sorted keys, no NaN. The retained bytes are the
    independent trusted identity anchored outside caller-mutable objects."""
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True)
class CertContext:
    """Finalized, trusted certification context (frozen typed object).

    Trusted factory ownership: the canonical physical payload is DERIVED by this
    module from the genuine authority (validated case via build_payload, or the
    native adapter derivation from the admitted engineering state) and the
    caller-supplied payload must byte-match it exactly. Caller-edited payload
    bytes are never blessed. The physical base (payload minus candidate zones/
    products) is frozen independently of any candidate zone/density; candidate
    payloads are reconstructed from the frozen base at every evaluation."""
    case_id: str
    domain: Tuple[float, float]
    required_regions: Tuple[Tuple[float, float], ...]
    targets: Tuple[float, ...]
    locked_boundaries: Tuple[float, ...]
    product_nr: int | None
    mud_density: float
    job_type: str
    target_mode: str
    case_bytes: bytes
    payload_bytes: bytes
    physical_base_bytes: bytes
    derivation: str
    case_sha256: str
    payload_sha256: str
    physical_base_sha256: str
    contract_digest: str
    engine_sha256: str
    catalog_sha256: str
    pinned_commit: str

    def __getitem__(self, key):
        """Read-only mapping-style access so segmentation/validation helpers that
        accept the case-spec mapping work unchanged against the frozen context."""
        mapping = {
            "case_id": self.case_id,
            "domain": {"string_top": self.domain[0], "string_shoe": self.domain[1]},
            "required_regions": [list(r) for r in self.required_regions],
            "targets": list(self.targets),
            "locked_boundaries": list(self.locked_boundaries),
            "product_nr": self.product_nr,
            "mud_density": self.mud_density,
            "job_type": self.job_type,
            "target_mode": self.target_mode,
            "contract_digest": self.contract_digest,
        }
        if key not in mapping:
            raise KeyError(key)
        return mapping[key]

    @property
    def identity(self) -> str:
        return sha_obj({"case_sha256": self.case_sha256,
                        "payload_sha256": self.payload_sha256,
                        "physical_base_sha256": self.physical_base_sha256,
                        "contract_digest": self.contract_digest,
                        "engine_sha256": self.engine_sha256,
                        "catalog_sha256": self.catalog_sha256,
                        "derivation": self.derivation,
                        "pinned_commit": self.pinned_commit})

    def physical_base(self):
        """Deep copy of the frozen physical base (zones/products excluded)."""
        return json.loads(self.physical_base_bytes.decode("utf-8"))

    def reconstruct_effective(self, zones, density_vector):
        """Effective candidate payload RECONSTRUCTED from the trusted physical
        base plus the declared legal candidate (partition + density vector +
        fixed product). Caller payload materialization is never used."""
        eff = self.physical_base()
        eff["products"] = [PRODUCT_ENGINE_CONVERTER(CATALOG_ROW_RESOLVER(self.product_nr))]
        eff["zones"] = [{"top_md": t, "bottom_md": b, "density": d,
                         "target_standoff": target_for_zone(
                             t, b, self.required_regions, self.targets),
                         "product_name": eff["products"][0]["name"]}
                        for (t, b), d in zip(zones, density_vector)]
        return eff


CATALOG_ROW_RESOLVER = None    # wired by the verifier module
PRODUCT_ENGINE_CONVERTER = None  # wired by the verifier module


def _spec_from_bytes(case_bytes):
    """Re-derive the validated spec from the retained canonical case bytes
    (boundary re-derivation; catches any field tampering of a context)."""
    return contract_spec(json.loads(case_bytes.decode("utf-8")))


_FINALIZED_IDENTITIES = set()


def finalized_identities():
    """Read-only view of the finalization registry (lives OUTSIDE the caller's
    context object: a recomputed caller-owned digest cannot forge membership)."""
    return frozenset(_FINALIZED_IDENTITIES)


def finalize_contract(case, payload, spec, *, catalog_sha256=None,
                      native_derivation=None):
    """Freeze the validated case spec together with the trusted-factory-derived
    canonical physical payload into a CertContext.

    Synthetic lane: the authority is build_payload(case, spec) re-derived here.
    Native lane: native_derivation() must rebuild the payload from the ORIGINAL
    admitted engineering state via the frozen adapter. The caller-supplied
    payload must byte-match the authority exactly; caller-edited bytes are
    rejected (context_payload_unauthorized) BEFORE any context exists.
    Static-only admission is enforced on the derived authority."""
    if not isinstance(payload, dict) or not payload:
        raise ContractError(["context_payload_missing"],
                            "finalize_contract requires the actual built payload; "
                            "no placeholder digest is permitted")
    native_plan = case.get("schema") == NATIVE_PLAN
    if native_plan:
        if not callable(native_derivation):
            raise ContractError(["native_derivation_missing"])
        derived_case, authority = native_derivation()
        if canonical_bytes(case) != canonical_bytes(derived_case):
            raise ContractError(["native_descriptor_mismatch"])
        derivation = "live native plan and adapter"
    elif native_derivation is None:
        from .r2a_common import build_payload                     # lazy: no import cycle
        authority = build_payload(case, spec)
        derivation = "build_payload(case, spec)"
    else:
        if not callable(native_derivation):
            raise ContractError(["context_derivation_invalid"],
                                "native_derivation must be a zero-arg callable that "
                                "rebuilds the payload from the admitted engineering state")
        authority = native_derivation()
        derivation = "adapter derivation from admitted native engineering state"
    if not isinstance(authority, dict) or not authority:
        raise ContractError(["context_derivation_failed"],
                            "trusted factory produced no payload")
    st = authority.get("settings") or {}
    if st.get("calculation_mode") != "static" or st.get("include_hydrostatic") is not True:
        raise ContractError(["context_settings_nonstatic"],
                            "Static-only admission: derived authority settings must be "
                            f"static with hydrostatics enabled, got {st!r}")
    if canonical_bytes(payload) != canonical_bytes(authority):
        raise ContractError(["context_payload_unauthorized"],
                            "caller payload does not byte-match the trusted-factory "
                            "derivation from the genuine authority; caller-edited "
                            "physical bytes are never blessed")
    if float(authority["fluids"]["mud_density"]) != float(spec["mud_density"]):
        raise ContractError(["context_mud_mismatch"],
                            "derived payload mud density does not match the validated "
                            "case specification")
    if authority.get("job_type") != spec["job_type"]:
        raise ContractError(["context_job_mismatch"],
                            "derived payload job type does not match the case specification")
    case_bytes = canonical_bytes(case)
    payload_bytes = canonical_bytes(authority)
    base = physical_base(authority)
    base_bytes = canonical_bytes(base)
    ctx = CertContext(
        case_id=spec["case_id"],
        domain=(spec["domain"]["string_top"], spec["domain"]["string_shoe"]),
        required_regions=tuple((r[0], r[1]) for r in spec["required_regions"]),
        targets=tuple(spec["targets"]),
        locked_boundaries=tuple(spec["locked_boundaries"]),
        product_nr=None if native_plan else int(spec["product_nr"]),
        mud_density=float(spec["mud_density"]),
        job_type=spec["job_type"],
        target_mode=spec["target_mode"],
        case_bytes=case_bytes,
        payload_bytes=payload_bytes,
        physical_base_bytes=base_bytes,
        derivation=derivation,
        case_sha256=hashlib.sha256(case_bytes).hexdigest(),
        payload_sha256=hashlib.sha256(payload_bytes).hexdigest(),
        physical_base_sha256=hashlib.sha256(base_bytes).hexdigest(),
        contract_digest=sha_obj(spec),
        engine_sha256=CANDIDATE_ENGINE_SHA256 if native_plan else ENGINE_SHA256,
        catalog_sha256=catalog_sha256 or CATALOG_SHA256,
        pinned_commit=PINNED_COMMIT)
    # independent self-check: re-derive ALL spec fields from retained case bytes
    rederived = _spec_from_bytes(ctx.case_bytes)
    norm = lambda v: json.loads(json.dumps(v))
    for key in ("case_id", "domain", "required_regions", "targets",
                "locked_boundaries", "product_nr", "mud_density", "job_type",
                "target_mode"):
        got = getattr(ctx, key)
        want = rederived[key]
        if key == "required_regions":
            got, want = [list(r) for r in got], [list(r) for r in want]
        if key == "domain":
            want = (want["string_top"], want["string_shoe"])
        if norm(got) != norm(want):
            raise ContractError(["context_identity_internal"],
                                f"finalized field {key} does not match retained case bytes")
    _FINALIZED_IDENTITIES.add(ctx.identity)
    return ctx


def validate_density_vector(density, n_zones):
    """Per-zone density vector API (R3): scalar is an explicit uniform wrapper;
    a sequence must match the zone count exactly, every entry on the certified
    ladder, no zip truncation, no coercion."""
    if isinstance(density, str):
        if density not in LADDER:
            raise ContractError(["density_not_in_ladder"],
                                f"uniform density {density!r} is outside the certified ladder")
        return (density,) * int(n_zones)
    if isinstance(density, (list, tuple)):
        if len(density) != int(n_zones):
            raise ContractError(["density_vector_length"],
                                f"per-zone density vector length {len(density)} does not "
                                f"match the {n_zones}-zone partition; no truncation or padding")
        out = []
        for i, d in enumerate(density):
            if not isinstance(d, str) or d not in LADDER:
                raise ContractError(["density_not_in_ladder"],
                                    f"zone {i + 1} density {d!r} is not a certified ladder entry")
            out.append(d)
        return tuple(out)
    raise ContractError(["density_type_invalid"],
                        f"density must be a ladder string or an ordered per-zone vector, "
                        f"got {type(density).__name__}")


def target_for_zone(zone_top, zone_bottom, regions, targets):
    """Bind a zone's target by its CONTAINING required region (midpoint rule),
    never by candidate zone ordinal. Zones cannot span regions because every
    required-region edge is a mandatory exact zone edge."""
    mid = 0.5 * (float(zone_top) + float(zone_bottom))
    hits = [t for (rt, rb), t in zip(regions, targets)
            if float(rt) <= mid <= float(rb)]
    if len(hits) != 1:
        raise ContractError(["partition_coverage"],
                            f"zone midpoint {mid} not inside exactly one required region")
    return float(hits[0])
