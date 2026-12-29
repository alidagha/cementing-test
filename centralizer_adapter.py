"""Pure Centralizer projections and frozen-engine solver execution; no UI or state writes."""
import json
import math
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from collections.abc import Sequence
from copy import deepcopy
from numbers import Real
from pathlib import Path

import materials_db
import cement_chart_model
import well_profile
import rheology
import centralizer_optimizer_engine as centralizer_engine
from centralizer_optimizer_engine import Gravity
from engineering_tools import (parse_fractional_size, require_positive_density,
                               parse_effective_numeric, require_positive_pump_rate)


# Exact international inch/pound definitions, also used by the existing
# cement_chart_model pressure conversion; gravity comes from the frozen engine.
INCH_TO_M = 0.0254
LBF_TO_N = 0.45359237 * Gravity
CATALOG_PATH = Path(__file__).with_name("ds_cent_products.json")
_official_catalog_validation_digest = None
# Owner-locked Round 9E adapter-boundary conversions.
BPM_TO_M3_S = 0.00264979
CP_TO_PA_S = 0.001
LBF_100FT2_TO_PA = 0.4788026


def _number(value, field):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"{field} must be a finite number.")
    return float(value)


def _nr(product):
    nr = product.get("nr")
    if not isinstance(nr, int) or isinstance(nr, bool):
        raise ValueError("Official product nr must be an integer.")
    return nr


def official_product_kind(product):
    """Owner Rule R*: official force fields only, including missing/None/zero."""
    forces = [product.get(field) for field in ("restoring_force_lbf", "api_rf_lbf")]
    for field, force in zip(("restoring_force_lbf", "api_rf_lbf"), forces):
        if force is not None:
            _number(force, field)
    return "rigid" if all(force is None or force == 0 for force in forces) else "spring"


def to_engine_product(product):
    """New SI dictionary matching the frozen CentralizerProduct contract."""
    nr = _nr(product)
    kind = official_product_kind(product)
    if product.get("kind") != kind:
        raise ValueError(f"Official product nr {nr}: kind does not match Rule R*.")
    bows = product.get("bows")
    if not isinstance(bows, int) or isinstance(bows, bool):
        raise ValueError(f"Official product nr {nr}: bows must be an integer.")
    for field in ("manufacturer", "description"):
        if not isinstance(product.get(field), str):
            raise ValueError(f"Official product nr {nr}: {field} must be text.")
    return {
        "name": f"OFFICIAL-CENT-{nr}", "code": str(nr), "kind": kind, "bows": bows,
        "max_od": _number(product.get("max_od_in"), "max_od_in") * INCH_TO_M,
        "min_od": _number(product.get("min_od_in"), "min_od_in") * INCH_TO_M,
        "starting_force": _number(product.get("starting_force_lbf"), "starting_force_lbf") * LBF_TO_N,
        "running_force": _number(product.get("running_force_lbf"), "running_force_lbf") * LBF_TO_N,
        "restoring_force": _number(product.get("restoring_force_lbf") if product.get("restoring_force_lbf") is not None else 0.0,
                                    "restoring_force_lbf") * LBF_TO_N,
        "rated_hole": _number(product.get("hole_size_in"), "hole_size_in") * INCH_TO_M,
        "manufacturer": product["manufacturer"], "description": product["description"],
    }


def load_official_catalog(path=CATALOG_PATH):
    """Load the certified official catalog and validate count, identity and fields."""
    global _official_catalog_validation_digest
    path = Path(path)
    raw = path.read_bytes()
    digest = sha256(raw).digest() if path == CATALOG_PATH else None
    # Preserve read_text's UTF-8/universal-newline behavior on this exact snapshot.
    with TextIOWrapper(BytesIO(raw), encoding="utf-8") as text:
        document = json.loads(text.read())
    if digest is not None and digest == _official_catalog_validation_digest:
        return document["products"]
    if not isinstance(document, dict) or not isinstance(document.get("products"), list):
        raise ValueError("Official catalog must contain a products list.")
    products = document["products"]
    if type(document.get("n_products")) is not int or document["n_products"] != len(products) or len(products) != 4692:
        raise ValueError("Official catalog product count must be 4692.")
    seen = set()
    for product in products:
        if not isinstance(product, dict):
            raise ValueError("Official catalog products must be objects.")
        nr = _nr(product)
        if nr in seen:
            raise ValueError(f"Duplicate official product nr {nr}.")
        seen.add(nr)
        to_engine_product(product)
    if digest is not None:
        _official_catalog_validation_digest = digest
    return products


def resolve_official_product(products, nr):
    """Resolve one stable nr; Identification is display metadata, never identity."""
    _nr({"nr": nr})
    matches = [product for product in products if product["nr"] == nr]
    if len(matches) != 1:
        raise ValueError(f"Official product nr {nr} is missing or ambiguous.")
    return matches[0]


def _positive_pipe_size(pipe_size_in):
    if isinstance(pipe_size_in, str) and pipe_size_in.replace('"', "").strip().startswith("-"):
        raise ValueError("Pipe size must be greater than zero.")
    size = parse_fractional_size(pipe_size_in) if isinstance(pipe_size_in, str) else pipe_size_in
    size = _number(size, "Pipe size")
    if size <= 0:
        raise ValueError("Pipe size must be greater than zero.")
    return size


def filter_official_products(products, pipe_size_in):
    """Return candidates in catalog order; no Hole Size rule or automatic choice."""
    size = _positive_pipe_size(pipe_size_in)
    return [product for product in products if product["pipe_size_in"] == size]


def validate_custom_products(products):
    """Saved project products have explicit kind; official Rule R* never applies."""
    fields = {"custom_id", "identification", "manufacturer", "description", "pipe_size_in",
              "hole_size_in", "kind", "bows", "max_od_in", "min_od_in",
              "starting_force_lbf", "running_force_lbf", "restoring_force_lbf"}
    if not isinstance(products, Sequence) or isinstance(products, (str, bytes)) or len(products) > 5:
        raise ValueError("A project may save at most five Custom Centralizers.")
    seen = set()
    for product in products:
        if not isinstance(product, dict) or set(product) != fields:
            raise ValueError("Custom Centralizer requires all saved product fields, and no derived fields.")
        for field in ("custom_id", "identification", "manufacturer", "description"):
            if not isinstance(product[field], str) or not product[field].strip():
                raise ValueError(f"Custom Centralizer {field} must be nonblank text.")
        if product["custom_id"] in seen:
            raise ValueError("Custom Centralizer identities must be unique within the project.")
        seen.add(product["custom_id"])
        if product["kind"] not in ("rigid", "spring"):
            raise ValueError("Custom Centralizer kind must be rigid or spring.")
        if type(product["bows"]) is not int or product["bows"] < 0:
            raise ValueError("Custom Centralizer bows must be an integer >= 0.")
        for field in ("pipe_size_in", "hole_size_in", "max_od_in", "min_od_in"):
            if _number(product[field], field) <= 0:
                raise ValueError(f"Custom Centralizer {field} must be greater than zero.")
        if product["min_od_in"] > product["max_od_in"]:
            raise ValueError("Custom Centralizer Min OD cannot exceed Max OD.")
        for field in ("starting_force_lbf", "running_force_lbf", "restoring_force_lbf"):
            if _number(product[field], field) < 0:
                raise ValueError(f"Custom Centralizer {field} must be nonnegative.")


def to_engine_custom_product(product):
    """Fresh SI contract with a source-distinct, project-owned opaque identity."""
    validate_custom_products([product])
    mapped = {"name": f"CUSTOM-CENT-{product['custom_id']}", "code": product["custom_id"],
              **{field: product[field] for field in ("kind", "bows", "manufacturer", "description")}}
    for source, target, factor in (("max_od_in", "max_od", INCH_TO_M),
            ("min_od_in", "min_od", INCH_TO_M), ("hole_size_in", "rated_hole", INCH_TO_M),
            ("starting_force_lbf", "starting_force", LBF_TO_N),
            ("running_force_lbf", "running_force", LBF_TO_N),
            ("restoring_force_lbf", "restoring_force", LBF_TO_N)):
        mapped[target] = _number(product[source] * factor, target)
    return mapped


def resolve_zone_product(zone, products, custom_products=()):
    """One explicit source-aware binding; never infer identity from display text."""
    nr, custom_id = zone.get("product_nr"), zone.get("custom_product_id")
    if (nr is None) == (custom_id is None):
        raise ValueError("Each zone must select exactly one Official or Custom Centralizer.")
    if nr is not None:
        return to_engine_product(resolve_official_product(products, nr))
    validate_custom_products(custom_products)
    matches = [product for product in custom_products if product["custom_id"] == custom_id]
    if len(matches) != 1:
        raise ValueError(f"Custom Centralizer {custom_id!r} is missing or ambiguous; reselect the zone product.")
    return to_engine_custom_product(matches[0])


SHALLOW_CASING_JOBS = frozenset(('CSG 30"', 'CSG 24"', 'CSG 20"', 'CSG 18 5/8"'))
SHALLOW_CASING_NOT_APPLICABLE = "Not applicable (shallow casing)."


def centralizer_applicable(job_type):
    """Exact current supported jobs only; no guessed future-job applicability."""
    return (job_type in materials_db.JOB_TYPES and job_type not in SHALLOW_CASING_JOBS
            and job_type not in ("CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB))


def _active_casing(state, geometry, *, uniform_weight=False):
    description = {"casing": "Casing", "liner": "Liner Shoe", "tieback": "Tie Back Liner Shoe"}[geometry["kind"]]
    active = [s for s in geometry["active_string"] if s["description"] == description]
    rows = [r for r in state["hardware_table"].to_dict("records") if r["Description"] == description]
    # The measured resolver preserves source row order and clips a prefix at
    # the shoe. Pair that prefix with its source Weight/Joint fields only.
    properties = []
    for segment, row in zip(active, rows):
        _positive_pipe_size(row.get("Size (in)"))
        values = (segment["od_in"], segment["id_in"],
                  _number(row.get("Weight (ppf)"), "Active string Weight (ppf)"),
                  _number(row.get("Joint (m)"), "Active string Joint (m)"))
        if any(value <= 0 for value in values) or values[1] >= values[0]:
            raise ValueError("Active string requires OD > ID > 0, Weight > 0 and Joint Length > 0.")
        properties.append(values)
    if not properties or len(properties) != len(active):
        raise ValueError("Active Centralizer string Hardware is unresolved.")
    if uniform_weight and any(values != properties[0] for values in properties[1:]):
        raise ValueError("Tapered Centralizer string unsupported: OD, ID, Weight and Joint Length must be uniform.")
    od, inner, weight, joint = properties[0]
    if any((v[0], v[1], v[3]) != (od, inner, joint) for v in properties[1:]):
        raise ValueError("Tapered Centralizer string unsupported: OD, ID and Joint Length must be uniform.")
    if any(v[2] != weight for v in properties[1:]):
        # Owner-approved homogeneous equivalent: preserve total dry mass over
        # resolved active MD lengths, not sectional tension/standoff. This is
        # neither an exact segmented model nor a conservative-performance claim.
        lengths = [_number(s["bottom_md"] - s["top_md"], "Active string MD length") for s in active]
        if any(length <= 0 for length in lengths):
            raise ValueError("Active string MD lengths must be greater than zero.")
        try:
            total = _number(math.fsum(lengths), "Active string total MD length")
            weight = _number(math.fsum((length / total) * v[2]
                             for length, v in zip(lengths, properties)), "Active string equivalent Weight (ppf)")
        except OverflowError:
            raise ValueError("Active string equivalent Weight/MD length must be finite.") from None
    casing = {"od": od * INCH_TO_M, "id": inner * INCH_TO_M,
              "weight_kg_m": weight * 0.45359237 / 0.3048, "joint_length": joint}
    for field, value in casing.items():
        if _number(value, f"casing.{field}") <= 0:
            raise ValueError(f"casing.{field} must be greater than zero after SI conversion.")
    return active[0], casing


def geometry_for_zones(state):
    """Return the active body and measured walls for editing, without solver admission."""
    if not centralizer_applicable(state.get("job_type")):
        raise ValueError("Centralizer zones are not applicable to this job.")
    geometry = cement_chart_model.resolve_measured_geometry(state)
    shoe = geometry["shoe_md"]
    well_profile.tvd_at_md(state.get("well_geometry", {}), [shoe])
    active, _ = _active_casing(state, geometry)
    return active["top_md"], shoe, active["od_in"], geometry["enclosing_string"]


def to_engine_geometry(state, *, _uniform_weight=False):
    """Project canonical geometry/survey to v1.2.9, or None for an N/A job.

    The frozen engine consumes a homogeneous active body: OD/ID/joints stay
    uniform; Static weight-only sections use their MD length-weighted equivalent.
    Legacy Dynamic retains strict uniform weight. Scalar enclosing diameters and
    the original measured trajectory remain authoritative.
    """
    job = state.get("job_type")
    kind = cement_chart_model.chart_job_kind(job)  # Reject unknown/future jobs.
    if not centralizer_applicable(job):
        return None
    geometry = cement_chart_model.resolve_chart_geometry(state)
    shoe = geometry["shoe_md"]
    trajectory = state.get("well_geometry", {})
    # Reuse the trajectory completion/bounds authority; its TVD is not output.
    well_profile.tvd_at_md(trajectory, [shoe])
    if trajectory["type"] == "Vertical":
        survey = {"md": [0.0, float(trajectory["td_m"])],
                  "inc_deg": [0.0, 0.0], "azi_deg": [0.0, 0.0]}
    else:
        frame = trajectory["survey"]
        survey = {output: frame[column].tolist() for output, column in
                  zip(("md", "inc_deg", "azi_deg"), well_profile.SURVEY_COLUMNS)}

    # The resolver has already validated the complete measured running path.
    # Only the active mechanical body enters the frozen scalar force model;
    # build_fluid_snapshot retains the full original path for fluid volumes.
    active, casing = _active_casing(state, geometry, uniform_weight=_uniform_weight)
    top = active["top_md"]
    outer = [{**s, "top_md": max(top, s["top_md"]), "bottom_md": min(shoe, s["bottom_md"])}
             for s in geometry["enclosing_string"] if s["top_md"] < shoe and s["bottom_md"] > top]
    cased = [s for s in outer if s["description"] != "Open Hole Size"]
    holes = [s for s in outer if s["description"] == "Open Hole Size"]
    if not cased or len({s["id_in"] for s in cased}) != 1:
        raise ValueError("Centralizer enclosing cased geometry requires one identical scalar ID.")
    previous_id = cased[0]["id_in"]
    if not holes:
        previous_shoe, hole = shoe, previous_id
    else:
        if outer != cased + holes or len({s["od_in"] for s in holes}) != 1:
            raise ValueError("Centralizer requires one cased to open-hole transition and one scalar open-hole diameter.")
        previous_shoe, hole = cased[-1]["bottom_md"], holes[0]["od_in"]

    return {
        "job_type": kind, "survey": survey,
        "casing": casing,
        "wellbore": {"prev_casing_id": previous_id * INCH_TO_M, "hole_size": hole * INCH_TO_M,
                     "prev_shoe_depth": previous_shoe, "open_hole_top": previous_shoe,
                     "open_hole_bottom": shoe, "string_top": top, "string_shoe": shoe},
    }


def require_dynamic_geometry(state):
    """The frozen profile consumes local drag/tension from active Top to Shoe.

    Its surface cumulative-pressure integral is not consumed by this profile.
    Retain the original strictly uniform active body / scalar wall contract;
    Static's equivalent weight does not extend legacy Dynamic admission.
    Full-path fluid volumes and source identities retain measured workstring.
    """
    to_engine_geometry(state, _uniform_weight=True)


def _fluid_columns_override(override, shoe):
    fields = {"inside_fluids", "annulus_fluids"}
    if not isinstance(override, dict) or set(override) != fields:
        raise ValueError("Tier-2 requires both inside_fluids and annulus_fluids only.")
    for field, table in override.items():
        if not isinstance(table, Sequence) or isinstance(table, (str, bytes)):
            raise ValueError(f"{field} must be a sequence of [top_md, density] pairs.")
        seen = set()
        for pair in table:
            if not isinstance(pair, Sequence) or isinstance(pair, (str, bytes)) or len(pair) != 2:
                raise ValueError(f"{field} needs exact [top_md, density] pairs.")
            top, rho = (_number(value, field) for value in pair)
            if not 0 <= top <= shoe or rho <= 0 or top in seen:
                raise ValueError(f"{field}: depths must be unique and within 0–Shoe; density must be positive.")
            seen.add(top)
    return deepcopy(override)


def _displacement_path(geometry):
    """Volume coordinates along inside-down, then annulus-up; no capacity formula here."""
    inside = [{**s, "bbl_per_m": cement_chart_model._capacity(s["id_in"])}
              for s in geometry["active_string"]]
    columns = {"inside": inside, "annulus": geometry["capacity_segments"]}
    capacities = {name: cement_chart_model.interval_volume(rows, 0., geometry["shoe_md"])
                  for name, rows in columns.items()}
    path, volumes = [], []
    for column, rows in columns.items():
        for row in rows if column == "inside" else reversed(rows):
            volume = _number(cement_chart_model.interval_volume([row], row["top_md"], row["bottom_md"]),
                             "Displacement segment capacity")
            if volume <= 0:
                raise ValueError("Displacement segment capacity must be positive.")
            # ponytail: Hardware paths are small; full-prefix fsum avoids cumulative
            # drift at interfaces. A large-path implementation can use compensated sums.
            start = math.fsum(volumes)
            volumes.append(volume)
            end = _number(math.fsum(volumes), "Displacement path capacity")
            if end <= start:
                raise ValueError("Displacement capacity cannot be resolved at floating-point precision.")
            path.append({**row, "column": column, "start_bbl": start, "end_bbl": end})
    capacities["total"] = math.fsum(volumes)
    return path, capacities


def build_fluid_snapshot(state, *, override=None):
    """Transient Round-9 plug flow; never calls Round-8 final placement or a solver.

    Tier-2 forwards explicit columns unchanged and has no named/volume diagnostics.
    Tier-1 occupies one cumulative-volume path, newest fluid first. Geometry
    boundaries partition capacity, but do not create fluid interfaces.
    """
    engine_geometry = to_engine_geometry(state)
    if engine_geometry is None:
        return None
    shoe = engine_geometry["wellbore"]["string_shoe"]
    mud = require_positive_density(state.get("mud_density") or state.get("well_data", {}).get("mud_density"))
    mud_rho = _number(mud * cement_chart_model.PCF_TO_KG_M3, "Mud density kg/m³")
    result = {"fluids": {"mud_density": mud_rho}, "diagnostics_available": False,
              **dict.fromkeys(("inside_intervals", "annulus_intervals", "per_fluid", "capacity_bbl",
                               "totals", "original_mud", "overflow_kind"))}
    if override is not None:
        result["fluids"].update(_fluid_columns_override(override, shoe))
        return result

    config = state.get("fluids_config", {})
    if not isinstance(config, dict):
        raise ValueError("Phase IV fluid inputs must be a canonical record.")
    active, params = config.get("active", []), config.get("params", {})
    old = state.get("fluid_data", {})
    order = ("Displacement Fluid", "Tail", "Lead #2", "Lead #1", "Lead", "Main",
             "Scavenger", "Spacer", "Spacer Ahead", "Pre Flush", "Diesel")
    if (not isinstance(active, list) or any(not isinstance(name, str) for name in active)
            or len(set(active)) != len(active) or any(name not in (*order, "Spacer Behind") for name in active)):
        raise ValueError("Phase IV active fluids are missing, duplicate or unsupported.")
    if not isinstance(params, dict) or not isinstance(old, dict):
        raise ValueError("Phase IV fluid sources must be canonical records.")
    stages = []
    for name in order:
        if name not in active:
            continue
        source = params.get(name, old.get(name, {}))
        if not isinstance(source, dict):
            raise ValueError(f"Phase IV {name}: review the fluid inputs.")
        if name == "Displacement Fluid":
            volume = cement_chart_model._number(source.get("volume"), f"Phase IV {name} volume", positive=True)
            density = mud
        else:
            volume, density = cement_chart_model._fluid(state, name)
        _number(density * cement_chart_model.PCF_TO_KG_M3, f"{name} density kg/m³")
        stages.append((name, volume, density))
    try:
        path, capacities = _displacement_path(cement_chart_model.resolve_chart_geometry(state))
        entered = _number(math.fsum(v for _, v, _ in stages), "Total entered volume")
    except OverflowError as exc:
        raise ValueError("Displacement volumes/capacities exceed finite arithmetic.") from exc
    columns, per_fluid, cumulative = {"inside": [], "annulus": []}, {}, []
    for name, volume, density in [*stages, ("Mud", max(0., capacities["total"] - entered), mud)]:
        start = math.fsum(cumulative)
        cumulative.append(volume)
        end = capacities["total"] if name == "Mud" else min(math.fsum(cumulative), capacities["total"])
        contributions = []
        for segment in path:
            left, right = max(start, segment["start_bbl"]), min(end, segment["end_bbl"])
            if right <= left:
                continue
            down = segment["column"] == "inside"
            inlet = segment["top_md"] if down else segment["bottom_md"]
            outlet = segment["bottom_md"] if down else segment["top_md"]
            def depth(at):
                if at == segment["start_bbl"]:
                    return inlet
                if at == segment["end_bbl"]:
                    return outlet
                return inlet + (1 if down else -1) * (at - segment["start_bbl"]) / segment["bbl_per_m"]
            top, bottom = sorted((depth(left), depth(right)))
            if not top < bottom:
                raise ValueError("Fluid volume cannot be resolved at floating-point depth precision.")
            contribution = right - left
            contributions.append(contribution)
            columns[segment["column"]].append({"fluid": name, "top_md": top, "bottom_md": bottom,
                "density_pcf": density, "in_path_bbl": contribution})
        if name != "Mud":
            in_path = min(volume, max(0., capacities["total"] - start))
            # Global volume-coordinate subtraction can lose a few ULPs for a
            # small stage after a large one; this is arithmetic noise, not a bbl tolerance.
            if (in_path > 0 and not contributions or not math.isclose(math.fsum(contributions), in_path,
                    rel_tol=1e-12, abs_tol=4 * math.ulp(capacities["total"]))):
                raise ValueError(f"{name}: displacement volume conservation failed at floating-point precision.")
            per_fluid[name] = {"entered_bbl": volume, "in_path_bbl": in_path, "returned_bbl": volume - in_path}
    for column, parts in columns.items():
        rows = []
        for part in sorted(parts, key=lambda p: p["top_md"]):
            if rows and rows[-1]["fluid"] == part["fluid"] and rows[-1]["bottom_md"] == part["top_md"]:
                rows[-1]["bottom_md"] = part["bottom_md"]
                rows[-1]["in_path_bbl"] = math.fsum((rows[-1]["in_path_bbl"], part["in_path_bbl"]))
            else:
                rows.append(dict(part))
        if (not rows or rows[0]["top_md"] != 0. or rows[-1]["bottom_md"] != shoe
                or any(a["bottom_md"] != b["top_md"] for a, b in zip(rows, rows[1:]))):
            raise ValueError("Displacement column has an unexplained gap or overlap.")
        result[f"{column}_intervals"] = rows
        result["fluids"][f"{column}_fluids"] = [[p["top_md"], p["density_pcf"] * cement_chart_model.PCF_TO_KG_M3] for p in rows]
    in_path = math.fsum(row["in_path_bbl"] for row in per_fluid.values())
    returned = math.fsum(row["returned_bbl"] for row in per_fluid.values())
    result.update(diagnostics_available=True, per_fluid=per_fluid, capacity_bbl=capacities,
        totals={"entered_bbl": entered, "in_path_bbl": in_path, "returned_bbl": returned},
        original_mud={"initial_bbl": capacities["total"], "in_path_bbl": max(0., capacities["total"] - entered),
                      "displaced_bbl": min(entered, capacities["total"])},
        overflow_kind="surface_dump" if engine_geometry["job_type"] == "casing" else "overlap_excess")
    return result


def build_static_payload(state, zones, products, *, mode="optimize", override=None, custom_products=()):
    """Fresh v1.2.9 Static payload, or None for a Centralizer N/A job.

    Zones require measured bounds, certified density and a selected product.
    A missing target is supported only for an explicit Direct Check.
    """
    geometry = to_engine_geometry(state)
    if geometry is None:
        return None
    if not isinstance(zones, Sequence) or isinstance(zones, (str, bytes)) or not zones:
        raise ValueError("Explicit Centralizer zones must be a non-empty ordered sequence.")
    if not isinstance(products, Sequence) or isinstance(products, (str, bytes)):
        raise ValueError("Official products must be catalog records.")
    for product in products:
        if not isinstance(product, dict):
            raise ValueError("Official products must be catalog records.")
        _nr(product)
    validate_custom_products(custom_products)
    ladder = tuple(f"{p}/{q}" for p, q in centralizer_engine._DENSITY_LADDER)
    bounds = geometry["wellbore"]
    mapped_zones, mapped_products = [], {}
    previous_bottom = bounds["string_top"]
    for index, zone in enumerate(zones):
        if not isinstance(zone, dict):
            raise ValueError(f"Zone {index + 1} must be an explicit record.")
        top = _number(zone.get("top_md"), f"Zone {index + 1} Top MD")
        bottom = _number(zone.get("bottom_md"), f"Zone {index + 1} Bottom MD")
        if not bounds["string_top"] <= top < bottom <= bounds["string_shoe"]:
            raise ValueError(f"Zone {index + 1} requires Top < Bottom within the active Centralizer string.")
        if top < previous_bottom:
            raise ValueError("Centralizer zones must be shallow-to-deep and non-overlapping; gaps are allowed.")
        density = zone.get("density")
        if density not in ladder:
            raise ValueError(f"Zone {index + 1} Design Density must use the certified density ladder.")
        percent = zone.get("target_standoff_pct")
        if percent is None and mode != "direct":
            raise ValueError(f"Zone {index + 1} Target Standoff is required for Optimize.")
        target_field = {}
        if percent is not None:
            percent = _number(percent, f"Zone {index + 1} Target Standoff %")
            if not 0 < percent <= 100:
                raise ValueError(f"Zone {index + 1} Target Standoff must be > 0 and <= 100%.")
            target = percent / 100.
            if target == 0:
                raise ValueError("Target Standoff cannot be represented as a positive engine fraction.")
            target_field["target_standoff"] = target
        product = resolve_zone_product(zone, products, custom_products)
        mapped_products[product["name"]] = product
        mapped_zones.append({"top_md": top, "bottom_md": bottom, "density": density,
                             **target_field, "product_name": product["name"]})
        previous_bottom = bottom
    snapshot = build_fluid_snapshot(state, override=override)
    return deepcopy({**geometry, "fluids": snapshot["fluids"], "zones": mapped_zones,
                     "products": list(mapped_products.values()),
                     "settings": {"calculation_mode": "static", "include_hydrostatic": True}})


def solve_static(state, zones, products, *, mode, override=None, custom_products=()):
    """Execute only the chosen frozen API; target misses remain valid results.

    Fractions and profile arrays retain engine precision. Optimize's probe
    minimum has no corresponding depth in its contract: min_depth is None;
    the untouched final profile separately retains its official zones_min.
    """
    if mode not in ("direct", "optimize"):
        raise ValueError("Static placement mode must be 'direct' or 'optimize'.")
    payload = build_static_payload(state, zones, products, mode=mode, override=override, custom_products=custom_products)
    if payload is None:
        return None
    profile = (centralizer_engine.compute_standoff_profile(payload) if mode == "direct"
               else centralizer_engine.optimize_placement(payload))
    return _normalized_solver_result(payload, profile, mode, zone_sources=zones)


def _normalized_solver_result(payload, profile, mode, *, zone_sources=None):
    """Project placement and the final whole-string target assessment."""
    products_by_name = {product["name"]: product for product in payload["products"]}
    normalized = []
    for index, zone in enumerate(payload["zones"]):
        product = products_by_name[zone["product_name"]]
        target = zone.get("target_standoff")
        final_minimum = profile["zones_min"][index]
        # The frozen scan starts at 2.0 and leaves it there if the zone has no samples.
        achieved = final_minimum["min_stdf"] if final_minimum["min_stdf"] != 2.0 else None
        row = {"top_md": zone["top_md"], "bottom_md": zone["bottom_md"],
               "density_design": zone["density"], "target": target,
               "product_nr": (zone_sources[index].get("product_nr") if zone_sources is not None
                              else int(product["code"])), "product_name": product["name"],
               "product_kind": product["kind"]}
        if zone_sources is not None and zone_sources[index].get("custom_product_id") is not None:
            row["custom_product_id"] = zone_sources[index]["custom_product_id"]
        if mode == "direct":
            placement = _direct_zone_placement(payload, index)
            row.update(density_computed=zone["density"],
                       meets_target=(achieved is not None and achieved >= target
                                     if target is not None else None),
                       count=placement["count"])
            mds, spacing = placement["mds"], placement["spacing_m"]
        else:
            optimized = profile["zones"][index]
            row.update({field: optimized[field] for field in
                        ("density_computed", "count", "meets_target")})
            mds, spacing = optimized["centralizer_md"], optimized["spacing_m"]
        # Match the exact MD precision of the frozen final whole-string profile.
        row.update(centralizer_md=[round(md, 6) for md in mds], spacing_m=spacing,
                   min_stdf=achieved, min_depth=final_minimum["min_depth"] if achieved is not None else None,
                   achieved_min_stdf=achieved)
        normalized.append(row)
    return {"mode": mode, "zones": normalized, "profile": profile}


def _direct_zone_placement(payload, index):
    """Exact frozen placement/anchor calls from compute_standoff_profile, not MD inference."""
    settings = payload["settings"]
    defaults = centralizer_engine.OptimizationSettings()
    return centralizer_engine.place_zone_centralizers(
        payload["zones"][index], float(payload["casing"]["joint_length"]),
        anchor=centralizer_engine._zone_anchor(payload["job_type"], payload["zones"], index, []),
        joint_position=float(settings.get("joint_position", .5)),
        shoe_md=payload["wellbore"]["string_shoe"],
        min_zone_joints=int(settings.get("min_zone_joints", defaults.min_zone_joints)),
        shoe_buffer_m=float(settings.get("shoe_buffer_m", defaults.shoe_buffer_m) or 0.),
        collar_mds=payload["wellbore"].get("collar_mds") or None)


def _dynamic_fann(readings, fluid):
    """Require every fixed RPM, then consume the existing fresh Bingham fit."""
    try:
        if not isinstance(readings, dict) or set(readings) != {str(rpm) for rpm in rheology.RPM_ORDER}:
            raise ValueError("Exactly all seven RPM readings are required.")
        points = [(rpm, rheology._numeric(readings[str(rpm)])) for rpm in rheology.RPM_ORDER]
        if any(value is None or value <= 0 for _, value in points):
            raise ValueError("Every RPM reading must be finite and greater than zero.")
        fit = rheology.calculate_cemcade_bingham(points)
        if fit.get("is_valid_bingham") is not True:
            raise ValueError(fit.get("validation_message") or "Invalid Bingham result.")
        result = {field: _number(fit.get(field), f"{fluid} {field}") for field in
                  ("pv_cp", "ty_lbf_100ft2", "iod")}
        if result["pv_cp"] <= 0 or result["ty_lbf_100ft2"] <= 0:
            raise ValueError("Invalid Bingham PV/Ty.")
        return result
    except ValueError as exc:
        guidance = (f"Complete {fluid} rheology in Phase VII BHCT — Ramp-Down. " if fluid in ("Diesel", "Spacer", "Pre Flush", "Spacer Ahead", "Spacer Behind") else
                    "Complete fluid rheology in Phase IX/Lab Report or switch to Static Parity mode. ")
        raise ValueError(f"[MissingRheology] Missing Bingham parameters (PV/Ty) for fluid '{fluid}'. "
                         f"{guidance}{exc}") from None


def preflush_readings(state):
    """Current Lab owns Pre Flush once present; auxiliary data is legacy-only.

    No mutation, fit, gels or review metadata are manufactured here. An empty
    or unselected current record deliberately prevents historical fallback.
    """
    lab = state.get("lab_qc_params", {})
    if "Pre Flush" in lab:
        qc = lab["Pre Flush"]
        data = qc.get("rheology", {}) if isinstance(qc, dict) else {}
        row = data.get("bhct_down", {}) if isinstance(data, dict) else {}
        return row.get("readings") if isinstance(row, dict) and row.get("selected") is True else None
    return state.get("centralizer_config", {}).get("aux_rheology", {}).get("Pre Flush")


def spacer_bhct_down(state):
    """Pure A2 admission plus the existing strict seven-RPM hydraulic fit.

    Legacy Phase-IX Spacer drafts are deliberately never read. Review metadata
    gates admission, but only consumed readings enter hydraulic fingerprints.
    """
    from project_state import (spacer_lab_payload, measured_lab_qc, require_measured_lab_review,
                               operational_lab_review_digest)
    from standalone_spacer import mud_system_spacer_active
    try:
        if mud_system_spacer_active(state):
            require_measured_lab_review(state, "Spacer")
            readings = measured_lab_qc(state, "Spacer")["rheology"]["bhct_down"]["readings"]
            review = operational_lab_review_digest(state, "Spacer")
        else:
            lab = state.get("lab_qc_params", {})
            if not isinstance(lab, dict) or not isinstance(lab.get("Spacer"), dict):
                raise ValueError("Spacer lab data is missing or malformed.")
            payload = spacer_lab_payload(state, rebuild=False)
            row = payload["rheology"]["bhct_down"]
            if not row["selected"]:
                raise ValueError("Select BHCT — Ramp-Down.")
            readings = lab["Spacer"]["rheology"]["bhct_down"]["readings"]
            review = None
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError(f"[MissingRheology] Spacer: review current Phase VII BHCT — Ramp-Down. {exc}") from None
    fit = _dynamic_fann(readings, "Spacer")
    source = {"selected": True, "readings": {str(rpm): rheology._numeric(readings[str(rpm)])
                                             for rpm in rheology.RPM_ORDER}}
    if review is not None:
        source.update(system="Mud System", review=review)
    return {"source": source, "fit": fit}


def build_dynamic_payload(state, zones, products, *, mode="optimize", aux_rheology=None, override=None, custom_products=()):
    """Return fresh engine payload and transient diagnostics, or None for N/A.

    Completeness follows all active Phase-IV fluids, including inside-only or
    excluded Spacer Behind. Hydraulics stages follow named annulus intervals
    only. Tier-2 has no identity and is never accepted for Dynamic inference.
    """
    if override is not None:
        raise ValueError("Dynamic Tier-2 fluid columns are unsupported: they do not carry fluid identity.")
    require_dynamic_geometry(state)
    payload = build_static_payload(state, zones, products, mode=mode, custom_products=custom_products)
    if payload is None:
        return None
    config = state.get("fluids_config", {})
    active = config.get("active", [])
    if "Displacement Fluid" not in active:
        raise ValueError("Dynamic circulation requires Displacement Fluid to be active in Phase IV.")
    source = config.get("params", {}).get("Displacement Fluid", state.get("fluid_data", {}).get("Displacement Fluid", {}))
    rate = require_positive_pump_rate(source.get("pump_rate"))
    q = _number(rate * BPM_TO_M3_S, "Dynamic pump rate m³/s")
    if q <= 0:
        raise ValueError("Dynamic pump rate must remain positive after SI conversion.")
    well = state.get("well_data", {})
    if not isinstance(well, dict):
        raise ValueError("Phase II Well Data must be a canonical record.")
    mud = {"source": "phase_ii_mud",
           "pv_cp": _number(parse_effective_numeric(state.get("plastic_viscosity", well.get("plastic_viscosity")),
                                                    default=None), "Phase II Mud PV"),
           "ty_lbf_100ft2": _number(parse_effective_numeric(state.get("yield_point", well.get("yield_point")),
                                                          default=None), "Phase II Mud YP"), "iod": None}
    if mud["pv_cp"] <= 0 or mud["ty_lbf_100ft2"] < 0:
        raise ValueError("Phase II Mud rheology requires finite PV > 0 cP and YP >= 0 lbf/100ft².")
    per_active = {}
    for fluid in active:
        if fluid == "Displacement Fluid":
            per_active[fluid] = dict(mud)
        elif fluid == "Spacer":
            per_active[fluid] = {"source": "lab_bhct_down", **spacer_bhct_down(state)["fit"]}
        elif fluid == "Pre Flush":
            readings = preflush_readings(state)
            # The explicit auxiliary argument remains a supported legacy API.
            if "Pre Flush" not in state.get("lab_qc_params", {}):
                readings = aux_rheology.get(fluid) if isinstance(aux_rheology, dict) else readings
            source = "lab_bhct_down" if "Pre Flush" in state.get("lab_qc_params", {}) else "aux_rheology"
            per_active[fluid] = {"source": source, **_dynamic_fann(readings, fluid)}
        elif fluid in materials_db.PHASE7_LAB_FLUIDS:
            lab = state.get("lab_qc_params", {})
            qc = lab.get(fluid, {}) if isinstance(lab, dict) else {}
            data = qc.get("rheology", {}) if isinstance(qc, dict) else {}
            row = data.get("bhct_down", {}) if isinstance(data, dict) else {}
            readings = row.get("readings") if isinstance(row, dict) and row.get("selected") is True else None
            per_active[fluid] = {"source": "lab_bhct_down", **_dynamic_fann(readings, fluid)}
        else:
            readings = aux_rheology.get(fluid) if isinstance(aux_rheology, dict) else None
            per_active[fluid] = {"source": "aux_rheology", **_dynamic_fann(readings, fluid)}
    snapshot = build_fluid_snapshot(state)
    stages = [{"name": row["fluid"], "top_md": row["top_md"], "bottom_md": row["bottom_md"],
               "pv_pa_s": per_active[row["fluid"]]["pv_cp"] * CP_TO_PA_S,
               "ty_pa": per_active[row["fluid"]]["ty_lbf_100ft2"] * LBF_100FT2_TO_PA}
              for row in snapshot["annulus_intervals"] if row["fluid"] not in ("Mud", "Displacement Fluid")]
    payload["settings"] = {"calculation_mode": "dynamic_circulating", "include_hydrostatic": True}
    payload["fluids"]["circulation"] = {"pump_rate_m3_s": q, "stages_rheology": stages,
                                       "default_mud_pv_pa_s": mud["pv_cp"] * CP_TO_PA_S,
                                       "default_mud_ty_pa": mud["ty_lbf_100ft2"] * LBF_100FT2_TO_PA}
    return {"payload": payload, "diagnostics": {"pump_rate_bpm": rate, "pump_rate_m3_s": q,
            "rheology": per_active, "stages_rheology": deepcopy(stages)}}


def solve_dynamic(state, zones, products, *, mode, aux_rheology=None, override=None, custom_products=()):
    """Execute the chosen frozen Dynamic API; target misses remain valid."""
    if mode not in ("direct", "optimize"):
        raise ValueError("Dynamic placement mode must be 'direct' or 'optimize'.")
    prepared = build_dynamic_payload(state, zones, products, mode=mode, aux_rheology=aux_rheology, override=override,
                                     custom_products=custom_products)
    if prepared is None:
        return None
    payload = prepared["payload"]
    profile = (centralizer_engine.compute_standoff_profile(payload) if mode == "direct"
               else centralizer_engine.optimize_placement(payload))
    return {**_normalized_solver_result(payload, profile, mode, zone_sources=zones),
            "diagnostics": prepared["diagnostics"]}
