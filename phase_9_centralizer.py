"""Phase IX inputs and transient execution. Word readiness is advisory in 9F."""
from bisect import bisect_right
from collections import Counter
from copy import deepcopy
from uuid import uuid4

import pandas as pd
import streamlit as st

import centralizer_adapter as adapter
import materials_db
import rheology
from project_state import fingerprint, invalidate_document
import ui_sections
from engineering_tools import round_half_up


AUX_FLUIDS = ("Pre Flush", "Spacer", "Spacer Ahead", "Spacer Behind")


DENSITIES = tuple(f"{p}/{q}" for p, q in adapter.centralizer_engine._DENSITY_LADDER)
ZONE_FIELDS = {"top_md", "bottom_md", "density", "target_standoff_pct", "product_nr", "custom_product_id"}


def _empty_plan(mode="single"):
    return {"mode": mode, "regions": [{"product": None, "target_standoff_pct": None}
                                      for _ in range(1 if mode == "single" else 2)]}


def new_config():
    return {"version": 2, "placement_mode": "optimize", "physics_mode": "static",
            "zones": [], "custom_products": [], "aux_rheology": {},
            "optimize_plan": _empty_plan(), "legacy_optimize_zones": []}


def _validate_plan(plan):
    if (not isinstance(plan, dict) or set(plan) != {"mode", "regions"}
            or plan["mode"] not in ("single", "dual") or not isinstance(plan["regions"], list)
            or len(plan["regions"]) != (1 if plan["mode"] == "single" else 2)):
        raise ValueError("Optimize requires a Single or ordered two-region Dual draft.")
    for row in plan["regions"]:
        if not isinstance(row, dict) or set(row) != {"product", "target_standoff_pct"}:
            raise ValueError("Invalid Optimize region draft.")
        ref = row["product"]
        if ref is not None:
            if isinstance(ref, dict) and set(ref) == {"source", "nr"} and ref["source"] == "official":
                adapter._nr(ref)
            elif not (isinstance(ref, dict) and set(ref) == {"source", "custom_product_id"}
                      and ref["source"] == "custom" and isinstance(ref["custom_product_id"], str)
                      and ref["custom_product_id"].strip()):
                raise ValueError("Optimize product requires an explicit Official or Custom identity.")
        if row["target_standoff_pct"] is not None:
            adapter._number(row["target_standoff_pct"], "Optimize Target Standoff %")


def validate_config(config):
    """Validate exact v1 and v2 inputs, including incomplete saved drafts."""
    if not isinstance(config, dict) or type(config.get("version")) is not int:
        raise ValueError("Centralizer configuration requires an integer version.")
    v2_fields = set(new_config())
    version = config["version"]
    if version not in (1, 2) or set(config) != (
            v2_fields if version == 2 else v2_fields - {"optimize_plan", "legacy_optimize_zones"}):
        raise ValueError("Centralizer configuration fields do not match its version.")
    if version == 2:
        _validate_plan(config["optimize_plan"])
        _validate_zones(config["legacy_optimize_zones"])
    if config["placement_mode"] not in ("direct", "optimize") or config["physics_mode"] != "static":
        raise ValueError("Centralizer requires Direct Check or Optimize and physics_mode 'static'.")
    _validate_zones(config["zones"])
    if not isinstance(config["custom_products"], list):
        raise ValueError("Custom Centralizers must be a saved product list.")
    adapter.validate_custom_products(config["custom_products"])
    aux = config["aux_rheology"]
    if not isinstance(aux, dict) or set(aux) - set(AUX_FLUIDS):
        raise ValueError("Centralizer auxiliary rheology must contain auxiliary fluid records only.")
    for fluid, readings in aux.items():
        if not isinstance(readings, dict) or set(readings) - {str(rpm) for rpm in rheology.RPM_ORDER}:
            raise ValueError(f"{fluid}: auxiliary rheology may contain only the seven RPM inputs.")
        for value in readings.values():
            if value is not None:
                adapter._number(value, f"{fluid} RPM reading")



def _validate_zones(zones):
    if not isinstance(zones, list):
        raise ValueError("Centralizer zones must be a list of draft records.")
    for zone in zones:
        if not isinstance(zone, dict) or set(zone) - ZONE_FIELDS:
            raise ValueError("Centralizer zone contains invalid draft fields.")
        for field in ("top_md", "bottom_md", "target_standoff_pct"):
            value = zone.get(field)
            if value is not None:
                adapter._number(value, f"Centralizer zone {field}")
        if zone.get("density") is not None and zone["density"] not in DENSITIES:
            raise ValueError("Centralizer Design Density must use the certified ladder.")
        if zone.get("product_nr") is not None:
            adapter._nr({"nr": zone["product_nr"]})
        if zone.get("custom_product_id") is not None and (
                not isinstance(zone["custom_product_id"], str) or not zone["custom_product_id"].strip()):
            raise ValueError("Centralizer custom_product_id must be nonblank text or null.")


def _effective_config(config):
    if config["version"] == 2:
        return config
    effective = {**deepcopy(config), "version": 2, "optimize_plan": _empty_plan(),
                 "legacy_optimize_zones": []}
    if config["placement_mode"] == "optimize":
        effective["legacy_optimize_zones"] = effective["zones"]
        effective["zones"] = []
    return effective


def _owned_config(state):
    config = _effective_config(state["centralizer_config"])
    state["centralizer_config"] = config
    return config


def _retire(state, *, document=True):
    for key in ("_centralizer_result", "_centralizer_signature", "_centralizer_diagnostic",
                "_centralizer_error"):
        state.pop(key, None)
    if document:
        invalidate_document(state)


def product_candidates(products, custom_products, pipe_size_in):
    """One candidate list; identity is explicit and Hole Size never filters it."""
    adapter.validate_custom_products(custom_products)
    size = adapter._positive_pipe_size(pipe_size_in)
    return ([{"product_nr": p["nr"], "custom_product_id": None, "product": p}
             for p in adapter.filter_official_products(products, size)] +
            [{"product_nr": None, "custom_product_id": p["custom_id"], "product": p}
             for p in custom_products if p["pipe_size_in"] == size])


def product_view(candidate):
    product = candidate["product"]
    prefix = "[Custom] " if candidate["custom_product_id"] is not None else ""
    return {"Identification": prefix + product["identification"], "Hole Size (in)": product["hole_size_in"],
            "Kind": product["kind"], "Restoring Force (lbf)": product.get("restoring_force_lbf")}


def product_option_labels(candidates):
    """Project actual product fields while retaining every ordered selection token."""
    from collections import Counter

    options = {}
    for candidate in candidates:
        product = candidate["product"]
        token = (f"official:{candidate['product_nr']}" if candidate["product_nr"] is not None
                 else f"custom:{candidate['custom_product_id']}")
        force = product.get("restoring_force_lbf")
        force_text = "—" if force is None else f"{round_half_up(force, 0):.0f} lbf"
        kind = product["kind"].capitalize()
        custom = " [Custom]" if candidate["custom_product_id"] is not None else ""
        options[token] = f"{product['manufacturer']} – {kind} – {force_text}{custom}"
    duplicates = Counter(options.values())
    return {token: f"{label} [{token}]" if duplicates[label] > 1 else label
            for token, label in options.items()}


CATALOG_SELECTION_HELP = (
    "Manufacturer – Type – Restoring Force (lbf) – Pipe Size (in) – Hole Size (in) – "
    "Max OD (in) – Min OD (in). Dimensions have three decimal places. "
    "Duplicate labels add Product Identification, then Catalog No. only if still needed. "
    "Custom products are marked Custom; identical Custom entries use their list ordinal."
)


def catalog_option_labels(candidates):
    """Catalog-only projection; result and installation labels keep their authority."""
    from collections import Counter

    labels = {}
    entries = {}
    custom_ordinals = {}
    for candidate in candidates:
        product = candidate["product"]
        custom = candidate["custom_product_id"] is not None
        token = (f"custom:{candidate['custom_product_id']}" if custom
                 else f"official:{candidate['product_nr']}")
        force = product.get("restoring_force_lbf")
        force_text = "—" if force is None else f"{round_half_up(force, 0):.0f} lbf"
        dimensions = ["—" if product.get(field) is None else f"{round_half_up(product[field], 3):.3f}"
                      for field in ("pipe_size_in", "hole_size_in", "max_od_in", "min_od_in")]
        labels[token] = " – ".join([product["manufacturer"], product["kind"].capitalize(),
                                    force_text, *dimensions]) + (" [Custom]" if custom else "")
        entries[token] = candidate
        if custom:
            custom_ordinals[token] = len(custom_ordinals) + 1
    duplicates = Counter(labels.values())
    labels = {token: label + " – " + entries[token]["product"]["identification"]
              if duplicates[label] > 1 else label for token, label in labels.items()}
    remaining = Counter(labels.values())
    return {token: label + (f" – Custom {custom_ordinals[token]}" if token in custom_ordinals
                           else f" – Catalog No. {entries[token]['product_nr']}")
            if remaining[label] > 1 else label for token, label in labels.items()}


def save_custom_product(state, draft, *, custom_id=None):
    """Validate before committing; allocate an opaque identity once on first Save."""
    config = state["centralizer_config"]
    saved = config["custom_products"]
    if custom_id is None and len(saved) >= 5:
        raise ValueError("A project may save at most five Custom Centralizers.")
    if custom_id is not None and sum(p["custom_id"] == custom_id for p in saved) != 1:
        raise ValueError("Select an existing Custom Centralizer before editing it.")
    record = {**deepcopy(draft), "custom_id": custom_id or "unsaved-draft"}
    adapter.to_engine_custom_product(record)
    if custom_id is None:
        record["custom_id"] = uuid4().hex
    replacement = [record if p["custom_id"] == custom_id else p for p in saved]
    if custom_id is None:
        replacement.append(record)
    adapter.validate_custom_products(replacement)
    config = _owned_config(state)
    config["custom_products"] = replacement
    return record


def delete_custom_product(state, custom_id):
    """Keep selected zone references unresolved; never redirect a deleted identity."""
    products = state["centralizer_config"]["custom_products"]
    if sum(p["custom_id"] == custom_id for p in products) != 1:
        raise ValueError("Custom Centralizer to delete is missing or ambiguous.")
    _owned_config(state)["custom_products"] = [p for p in products if p["custom_id"] != custom_id]


def auto_populate(state):
    """Draft zones from measured walls along the active Centralizer body."""
    top, shoe, _, walls = adapter.geometry_for_zones(state)
    zones = []
    previous = None
    for wall in walls:
        start, end = max(top, wall["top_md"]), min(shoe, wall["bottom_md"])
        if start >= end:
            continue
        open_hole = wall["description"] == "Open Hole Size"
        identity = (open_hole, wall["id_in"])
        if identity == previous and zones[-1]["bottom_md"] == start:
            zones[-1]["bottom_md"] = end
        else:
            zones.append({"top_md": start, "bottom_md": end, "density": DENSITIES[0],
                          "target_standoff_pct": None, "product_nr": None, "custom_product_id": None})
        previous = identity
    return zones


def _optimize_source(state, config):
    import agco_runtime

    draft = config["optimize_plan"]
    regions = []
    for row in draft["regions"]:
        target = row["target_standoff_pct"]
        if row["product"] is None or target is None or not 0 < target <= 100:
            raise ValueError("Select each product and enter its target greater than zero and at most 100%.")
        regions.append({"product": row["product"], "target": target / 100})
    plan = {"mode": draft["mode"], "regions": regions}
    request = agco_runtime._request(state, plan, config["custom_products"])
    return plan, fingerprint([request["binding"], request["runtime"]])


def _project_achieved(reply, descriptor, payload):
    """Project the certified placement and reconcile its partitions, owners and samples."""
    regions = descriptor["regions"]
    profile = reply["profile"]
    supports = profile["centralizer_md"]
    pairs = reply["per_md_product"]
    zones, densities = reply["zones"], reply["density_vector"]
    top, shoe = descriptor["domain"]
    if (not supports or [md for md, _ in pairs] != supports
            or sorted(set(supports), reverse=True) != supports
            or any(round(adapter._number(md, "Installation MD"), 6) != md or not top <= md <= shoe
                   for md in supports)
            or not zones or len(zones) != len(densities)
            or zones[0][0] != top or zones[-1][1] != shoe
            or any(a >= b for a, b in zones)
            or any(left[1] != right[0] for left, right in zip(zones, zones[1:]))):
        raise ValueError("Optimize placement and design zones do not reconcile.")

    points = []
    for kind, depths, values in (("at", supports, profile["stdf_at"]),
                                ("between", profile["between_md"], profile["between_stdf"])):
        points.extend((kind, adapter._number(md, "Sample depth"), adapter._number(v, "Standoff"))
                      for md, v in zip(depths, values, strict=True))
    region_rows = reply["region_rows"]
    region_starts = [r["top_md"] for r in regions]
    products = {p["name"]: p for p in payload["products"]}
    product_names = [r["engine_name"] for r in descriptor["product_records"]]
    region_counts, product_counts = Counter(), Counter()
    grouped = [[] for _ in zones]
    zone_starts = [a for a, _ in zones]
    for md, identity in pairs:
        owner = bisect_right(region_starts, md) - 1
        ref = regions[owner]["product"]
        expected = ref.get("nr", ref.get("custom_product_id"))
        if type(identity) is not type(expected) or identity != expected:
            raise ValueError("Optimize support product does not match the selected region.")
        grouped[bisect_right(zone_starts, md) - 1].append(md)
        region_counts[owner] += 1
        product_counts[product_names[owner]] += 1
    for region, row in zip(regions, region_rows, strict=True):
        a, b, target = region["top_md"], region["bottom_md"], region["target"]
        samples = [v for v in points if a - 1e-6 <= v[1] <= b + 1e-6]
        if not samples:
            raise ValueError("Optimize has a region without sampled standoff.")
        kind, md, value = min(samples, key=lambda x: (x[2], -x[1], 0 if x[0] == "at" else 1))
        if row != {"region": [a, b], "target": target, "samples": len(samples),
                   "min": value, "critical_md": md, "critical_type": kind, "verdict": "PASS"} or value < target:
            raise ValueError("Optimize regional standoff evidence does not reconcile.")

    rows = []
    for (a, b), density, minimum, mds in zip(zones, densities, profile["zones_min"], grouped, strict=True):
        owner = bisect_right(region_starts, a) - 1
        region, name = regions[owner], product_names[owner]
        target = region["target"]
        if (b > region["bottom_md"] or density not in DENSITIES
                or (minimum["top_md"], minimum["bottom_md"], minimum["density"], minimum["target"])
                != (a, b, density, target)):
            raise ValueError("Optimize generated zone does not match its region and native profile.")
        achieved = None if minimum["min_stdf"] == 2.0 else adapter._number(minimum["min_stdf"], "Zone minimum")
        depth = None if achieved is None else adapter._number(minimum["min_depth"], "Zone critical MD")
        if achieved is not None and not any(md == depth and v == achieved and a - 1e-6 <= md <= b + 1e-6
                                            for _, md, v in points):
            raise ValueError("Optimize zone minimum is missing from native samples.")
        p, q = map(int, density.split("/"))
        ref = region["product"]
        rows.append({"top_md": a, "bottom_md": b, "density_computed": density,
                     "density_design": density, "target": target, "product_name": name,
                     "product_kind": products[name]["kind"], "product_nr": ref.get("nr"),
                     "custom_product_id": ref.get("custom_product_id"), "centralizer_md": mds,
                     "count": len(mds), "spacing_m": q / p * payload["casing"]["joint_length"] if mds else None,
                     "min_stdf": achieved, "min_depth": depth, "achieved_min_stdf": achieved,
                     "meets_target": None if achieved is None else achieved >= target})
    return {"mode": "optimize", "status": "ACHIEVED", "zones": rows, "profile": profile,
            "region_rows": region_rows, "region_counts": [region_counts[i] for i in range(len(regions))],
            "product_counts": dict(product_counts)}


def _validated_diagnostic(reply, descriptor):
    status = reply["status"]
    if status == "NO_ELIGIBLE_DIAGNOSTIC":
        return {"status": status}
    if status != "TARGET_NOT_ACHIEVED":
        raise ValueError("Unknown Optimize result status.")
    diagnostic = reply["diagnostic"]
    best = diagnostic["best_observed"]
    positions = best["diagnostic_positions"]
    pairs = positions["per_md_product"]
    mds = positions["positions_md"]
    regions = descriptor["regions"]
    rows = best["regions"]
    starts = [r["top_md"] for r in regions]
    names = [r["engine_name"] for r in descriptor["product_records"]]
    top, shoe = descriptor["domain"]
    if (diagnostic["classification"] != status or diagnostic["not_approved"] is not True
            or diagnostic["consumption"]["ok"] is not True or positions["positions_verified"] is not True
            or best["search_provenance_verified"] is not True or best["per_product_counts_reconciled"] is not True
            or not mds or len(mds) != best["unique_supports"] or [p["md"] for p in pairs] != mds
            or sorted(set(mds), reverse=True) != mds):
        raise ValueError("Optimize diagnostic evidence does not reconcile.")
    for md, pair in zip(mds, pairs, strict=True):
        if (round(adapter._number(md, "Diagnostic MD"), 6) != md or not top <= md <= shoe
                or pair["product_name"] != names[bisect_right(starts, md) - 1]):
            raise ValueError("Optimize diagnostic product ownership does not reconcile.")
    counts = Counter(pair["product_name"] for pair in pairs)
    if best["per_product_counts"] != [{"product_name": k, "count": counts[k]} for k in sorted(counts)]:
        raise ValueError("Optimize diagnostic product counts do not reconcile.")
    for row, region in zip(rows, regions, strict=True):
        a, b, target = region["top_md"], region["bottom_md"], region["target"]
        low = adapter._number(row["achieved_min"], "Diagnostic minimum")
        md = adapter._number(row["critical_md"], "Diagnostic critical MD")
        if (row["region"] != [a, b] or row["target"] != target or not a - 1e-6 <= md <= b + 1e-6
                or type(row["samples"]) is not int or row["samples"] <= 0
                or row["deficit"] != max(0., target - low)):
            raise ValueError("Optimize diagnostic regional standoff does not reconcile.")
    if not any(row["deficit"] > 0 for row in rows):
        raise ValueError("Optimize diagnostic has no target shortfall.")
    return {"status": status, "regions": rows, "positions": pairs, "product_counts": dict(counts)}

def source_signature(state, products=None):
    """Pure fingerprint of sources consumed by the selected solver; no solver call."""
    config = state.get("centralizer_config")
    validate_config(config)
    if config["placement_mode"] == "optimize":
        return _optimize_source(state, _effective_config(config))[1]
    products = adapter.load_official_catalog() if products is None else products
    geometry = adapter.to_engine_geometry(state)
    snapshot = adapter.build_fluid_snapshot(state)
    if geometry is None:
        raise ValueError("Centralizer is not applicable to this job.")
    selected_custom = {zone.get("custom_product_id") for zone in config["zones"]
                       if zone.get("custom_product_id") is not None}
    mapped = [adapter.resolve_zone_product(zone, products, config["custom_products"]) for zone in config["zones"]]
    cfg = state.get("fluids_config", {})
    active = cfg.get("active", [])
    sources = {name: cfg.get("params", {}).get(name, state.get("fluid_data", {}).get(name, {})) for name in active}
    body = {"job": state.get("job_type"), "geometry": geometry,
            "measured_hardware": state["hardware_table"].reindex(columns=[
                "Description", "MD (m)", "Size (in)", "ID (in)"]),
            "geometry_selection": {key: state.get("placement_config", {}).get(key)
                                   for key in ("target_row", "host_row", "tie_back_liner_lap_m")},
            "snapshot": snapshot, "placement_mode": config["placement_mode"], "physics_mode": config["physics_mode"],
            "zones": config["zones"], "products": mapped,
            "custom_products": {p["custom_id"]:p for p in config["custom_products"] if p["custom_id"] in selected_custom},
            "fluids": {name: {"volume": source.get("volume"),
                               **({"density": source.get("density")} if name != "Displacement Fluid" else {})}
                       for name, source in sources.items() if name != "Spacer Behind"}}
    return fingerprint(body)


def result_is_current(state, products=None):
    result = state.get("_centralizer_result")
    if result is None or not state.get("_centralizer_signature"):
        return False
    config = state.get("centralizer_config")
    optimized = isinstance(result, dict) and result.get("mode") == "optimize"
    try:
        current = state["_centralizer_signature"] == source_signature(state, products)
        if current and isinstance(config, dict) and config.get("placement_mode") == "optimize":
            current = (optimized and result["status"] == "ACHIEVED"
                       and result["integrity"] == fingerprint({k: v for k, v in result.items() if k != "integrity"}))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
        current = False
    if not current and optimized:
        _retire(state)
    return current


def execute(state, products=None):
    """Execute one current design and retire previous output even on failure."""
    config = state.get("centralizer_config")
    _retire(state, document=isinstance(config, dict) and config.get("placement_mode") == "optimize")
    if not adapter.centralizer_applicable(state.get("job_type")):
        return None
    try:
        validate_config(config)
        config = _owned_config(state)
        if config["placement_mode"] == "direct":
            products = adapter.load_official_catalog() if products is None else products
            signature = source_signature(state, products)
            result = adapter.solve_static(state, config["zones"], products, mode="direct",
                                          custom_products=config["custom_products"])
        else:
            import agco_runtime

            plan, signature = _optimize_source(state, config)
            reply = agco_runtime.run_optimize(state, plan, custom_products=config["custom_products"])
            if fingerprint([reply["source_identity"], reply["runtime_identity"]]) != signature:
                raise ValueError("Optimize result belongs to a different source or runtime.")
            if signature != source_signature(state):
                raise ValueError("Optimize inputs changed during execution.")
            descriptor, payload = agco_runtime._derive(state, plan, config["custom_products"])
            if reply["status"] != "ACHIEVED":
                diagnostic = _validated_diagnostic(reply, descriptor)
                state["_centralizer_diagnostic"] = (signature, diagnostic)
                return diagnostic
            result = _project_achieved(reply, descriptor, payload)
            result["integrity"] = fingerprint(result)
        state["_centralizer_result"] = result
        state["_centralizer_signature"] = signature
        return result
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, OSError) as exc:
        code = getattr(exc, "code", None)
        message = f"{code}: {exc}" if code else str(exc)
        state["_centralizer_error"] = message
        raise ValueError(message) from None


def _commit(field, key, index=None, *, epoch=None):
    """Commit shadow values before navigation unmounts the widget."""
    if key not in st.session_state:
        return
    if index is not None and epoch is not None and epoch != st.session_state.get("_centralizer_zone_epoch", 0):
        return  # Add/delete/Auto-Populate retired this zone's widget generation.
    if field == "placement_mode":
        _commit_optimize_pending(st.session_state)
    config = _owned_config(st.session_state)
    value = st.session_state[key]
    if index is not None and index < len(config["zones"]):
        if field == "product":
            zone = config["zones"][index]
            zone.update(product_nr=None, custom_product_id=None)
            if value is not None:
                source, identity = value.split(":", 1)
                zone["product_nr" if source == "official" else "custom_product_id"] = int(identity) if source == "official" else identity
        else:
            config["zones"][index][field] = value
    elif index is None:
        if config[field] != value:
            _retire(st.session_state)
            st.session_state.pop("_centralizer_opt_owner", None)
            st.session_state["_centralizer_zone_epoch"] = st.session_state.get("_centralizer_zone_epoch", 0) + 1
        config[field] = value
    st.session_state.pop("_centralizer_error", None)


_ZONE_NUMERIC_FIELDS = ("top_md", "bottom_md", "target_standoff_pct")


def _zone_numeric_owner(state):
    return state.get("last_loaded_hash"), state.get("job_type"), state.get("_centralizer_zone_epoch", 0)


def commit_pending_zone_numbers():
    """Preserve received numeric edits and clears at the mounted zone epoch."""
    state = st.session_state
    owner = state.get("_centralizer_zone_numeric_owner")
    if (owner == _zone_numeric_owner(state)
            and state["centralizer_config"]["placement_mode"] == "direct"):
        epoch = owner[2]
        for index, zone in enumerate(state["centralizer_config"]["zones"]):
            for field in _ZONE_NUMERIC_FIELDS:
                key = f"_centralizer_zone_{epoch}_{index}_{field}"
                if key in state and state[key] != zone.get(field):
                    _commit(field, key, index, epoch=epoch)
    _commit_optimize_pending(state)
    if state.get("_app_mode_key") != "phase9":
        state.pop("_centralizer_zone_numeric_owner", None)
        state.pop("_centralizer_opt_owner", None)


def _zones_action(action, index=None):
    commit_pending_zone_numbers()
    config = _owned_config(st.session_state)
    if config["placement_mode"] != "direct":
        return
    if action == "add":
        config["zones"].append(dict.fromkeys(ZONE_FIELDS))
    elif action == "delete":
        del config["zones"][index]
    st.session_state["_centralizer_zone_epoch"] = st.session_state.get("_centralizer_zone_epoch", 0) + 1
    st.session_state.pop("_centralizer_error", None)


def _render_custom_manager(config):
    with st.expander("Custom Centralizers", expanded=False):
        saved = {p["custom_id"]: p for p in config["custom_products"]}
        st.caption(f"{len(saved)} of 5 saved.")
        duplicates = Counter(p["identification"] for p in saved.values())
        choice = st.selectbox("Custom Centralizer", [None, *saved],
            format_func=lambda value: "Add New Centralizer" if value is None else
                saved[value]["identification"] + (f" [{value}]" if duplicates[saved[value]["identification"]] > 1 else ""),
            key="_centralizer_custom_choice")
        record = saved.get(choice, {})
        revision = fingerprint([choice, record])[:16]
        with st.form(f"_centralizer_custom_form_{revision}"):
            draft = {}
            ui_sections.subsection_heading("Product Information")
            columns = st.columns(2)
            for i, (field, label) in enumerate((("identification", "Identification"), ("manufacturer", "Manufacturer"), ("description", "Description"))):
                draft[field] = columns[i % 2].text_input(label, value=record.get(field, ""), key=f"_centralizer_custom_{revision}_{field}")
            draft["kind"] = columns[1].selectbox("Centralizer Type", ["rigid", "spring"], format_func=str.capitalize,
                index=["rigid", "spring"].index(record["kind"]) if record.get("kind") is not None else None,
                key=f"_centralizer_custom_{revision}_kind")
            ui_sections.subsection_heading("Dimensions")
            dimensions = st.columns(4)
            ui_sections.subsection_heading("Mechanical Properties")
            mechanical = st.columns(4)
            for i, (field, label) in enumerate((("pipe_size_in", "Pipe Size (in)"), ("hole_size_in", "Hole Size (in)"),
                    ("max_od_in", "Max OD (in)"), ("min_od_in", "Min OD (in)"),
                    ("starting_force_lbf", "Starting Force (lbf)"), ("running_force_lbf", "Running Force (lbf)"),
                    ("restoring_force_lbf", "Restoring Force (lbf)"))):
                column = dimensions[i] if i < 4 else mechanical[i - 4]
                draft[field] = column.number_input(label, min_value=0., value=record.get(field),
                                               key=f"_centralizer_custom_{revision}_{field}",
                                               **({"format": "%.0f"} if field.endswith("_force_lbf") else {}))
            draft["bows"] = mechanical[3].number_input("Number of Bows", min_value=0, step=1, value=record.get("bows"),
                                             key=f"_centralizer_custom_{revision}_bows")
            if st.form_submit_button("Save Custom Centralizer"):
                try:
                    save_custom_product(st.session_state, draft, custom_id=choice)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if choice is not None and st.button("Delete Custom Centralizer", key="_centralizer_delete_custom"):
            delete_custom_product(st.session_state, choice)
            st.session_state.pop("_centralizer_custom_choice", None)
            st.rerun()


def _render_zones(config, candidates, geometry_ready):
    options = catalog_option_labels(candidates)
    epoch = st.session_state.get("_centralizer_zone_epoch", 0)
    st.session_state["_centralizer_zone_numeric_owner"] = _zone_numeric_owner(st.session_state)
    direct = config["placement_mode"] == "direct"
    for index, zone in enumerate(config["zones"]):
        ui_sections.subsection_heading(f"Zone {index + 1}")
        prefix = f"_centralizer_zone_{epoch}_{index}"
        columns = st.columns(4)
        for column, field, label in ((columns[0], "top_md", "Top MD (m)"), (columns[1], "bottom_md", "Bottom MD (m)"),
                                    (columns[3], "target_standoff_pct", "Target Standoff (%)")):
            key = f"{prefix}_{field}"
            # Reseeding a mounted field can send an older value to the browser.
            if key not in st.session_state:
                st.session_state[key] = zone.get(field)
            column.number_input(label, min_value=0.,
                **({"max_value":100.} if field == "target_standoff_pct" else {}),
                value=None, key=key, on_change=_commit, args=(field, key, index),
                kwargs={"epoch":epoch},
                help=(("Optional for Direct Check. " if direct else "Required for Optimize. ")
                      + "Enter a target greater than zero and at most 100%.") if field == "target_standoff_pct" else None)
        if direct:
            key = f"{prefix}_density"
            st.session_state[key] = zone.get("density")
            columns[2].selectbox("Centralizer Density", DENSITIES, index=None, key=key,
                                on_change=_commit, args=("density", key, index), kwargs={"epoch":epoch})
        else:
            seed = zone.get("density")
            label = "Saved starting density" if seed != DENSITIES[0] else "Starting density"
            columns[2].caption(f"{label}: {seed or 'Not set'}")
        selected = (f"official:{zone['product_nr']}" if zone.get("product_nr") is not None
                    else f"custom:{zone['custom_product_id']}" if zone.get("custom_product_id") is not None else None)
        choices = dict(options)
        if selected is not None and selected not in choices:
            choices[selected] = "Unavailable product — Reselect"
            st.warning(f"Zone {index + 1}: saved product is not in the current pipe-size candidate list.")
        key = f"{prefix}_product"
        st.session_state[key] = selected
        st.selectbox("Centralizer", [None, *choices], key=key,
            format_func=lambda token, choices=choices: "Select Centralizer" if token is None else choices[token],
            help=CATALOG_SELECTION_HELP,
            on_change=_commit, args=("product", key, index), kwargs={"epoch":epoch})
        candidate = next((p for p in candidates if p["product_nr"] == zone.get("product_nr")
                          and p["custom_product_id"] == zone.get("custom_product_id")), None)
        if candidate is not None:
            with st.expander("Centralizer Specifications", expanded=False):
                p = candidate["product"]
                values = {label: ("—" if p[field] is None else f"{round_half_up(p[field], 0):.0f}")
                          if field.endswith("_force_lbf") else p[field]
                          for label, field in (("Starting Force (lbf)", "starting_force_lbf"),
                            ("Running Force (lbf)", "running_force_lbf"),
                            ("Max OD (in)", "max_od_in"), ("Min OD (in)", "min_od_in"))}
                st.dataframe(pd.DataFrame([values]), hide_index=True,
                             column_config={name: st.column_config.Column(alignment="center") for name in values})
        st.button(f"Delete Zone {index + 1}", key=f"{prefix}_delete", on_click=_zones_action, args=("delete", index))
    st.button("Add Zone", key="_centralizer_add_zone", on_click=_zones_action, args=("add",))
def _optimize_owner(state):
    config = state.get("centralizer_config", {})
    if config.get("placement_mode") != "optimize":
        return None
    mode = config.get("optimize_plan", {}).get("mode", "single")
    return fingerprint([state.get("last_loaded_hash"), state.get("job_type"), mode,
                        state.get("placement_config"), state.get("hardware_table"),
                        state.get("well_geometry"), state.get("_centralizer_opt_epoch", 0)])


def _token(ref):
    if ref is None:
        return None
    return (f"official:{ref['nr']}" if ref["source"] == "official"
            else f"custom:{ref['custom_product_id']}")


def _commit_optimize_pending(state):
    owner = state.get("_centralizer_opt_owner")
    if owner is None or owner != _optimize_owner(state):
        return
    config = _effective_config(state["centralizer_config"])
    draft = config["optimize_plan"]
    changed = deepcopy(draft)
    mode_key = f"_centralizer_opt_{owner}_mode"
    for i, row in enumerate(changed["regions"]):
        product_key = f"_centralizer_opt_{owner}_{i}_product"
        target_key = f"_centralizer_opt_{owner}_{i}_target"
        if product_key in state:
            token = state[product_key]
            if token is None:
                row["product"] = None
            else:
                source, identity = token.split(":", 1)
                row["product"] = ({"source": source, "nr": int(identity)} if source == "official"
                                  else {"source": source, "custom_product_id": identity})
        if target_key in state:
            row["target_standoff_pct"] = state[target_key]
    selected_mode = state.get(mode_key, draft["mode"])
    if selected_mode != draft["mode"]:
        # A whole-string choice must never become an implied regional choice.
        changed = _empty_plan(selected_mode)
        state["_centralizer_opt_epoch"] = state.get("_centralizer_opt_epoch", 0) + 1
        state.pop("_centralizer_opt_owner", None)
    if changed != draft:
        _owned_config(state)["optimize_plan"] = changed
        _retire(state)


def _render_optimize(config, candidates, *, mode_slot=None, action_slot=None, geometry_error=None):
    state = st.session_state
    draft = config["optimize_plan"]
    if config["legacy_optimize_zones"]:
        with st.expander("Legacy Optimize Zones (Reference Only)"):
            st.dataframe(pd.DataFrame(config["legacy_optimize_zones"]), hide_index=True)
    try:
        top, shoe, _, walls = adapter.geometry_for_zones(state)
        measured = [wall for wall in walls if wall["top_md"] < shoe and wall["bottom_md"] > top]
        first_open = next((i for i, wall in enumerate(measured) if wall["description"] == "Open Hole Size"),
                          len(measured))
        seam = measured[first_open]["top_md"] if first_open < len(measured) else shoe
        dual = (top < seam < shoe and adapter.cement_chart_model.chart_job_kind(state["job_type"]) != "tieback"
                and all(wall["description"] == "Open Hole Size" for wall in measured[first_open:]))
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        if str(exc) != geometry_error:
            st.warning(f"Optimize geometry needs review: {exc}")
        return False

    owner = _optimize_owner(state)
    state["_centralizer_opt_owner"] = owner
    prefix = f"_centralizer_opt_{owner}"
    mode_key = f"{prefix}_mode"
    modes = ["single", "dual"] if dual or draft["mode"] == "dual" else ["single"]
    mode_labels = {"single": "Single", "dual": "Dual" if dual else "Saved Dual needs correction"}
    if mode_key not in state:
        state[mode_key] = draft["mode"]
    (mode_slot or st).radio("Optimization Mode", modes, format_func=mode_labels.get, key=mode_key, horizontal=True)
    unavailable = draft["mode"] == "dual" and not dual
    if unavailable:
        st.warning("Dual requires a cased and an open-hole region. Select Single for the current geometry.")
        return False
    options = catalog_option_labels(candidates)
    bounds = [(top, shoe, "Active string")] if draft["mode"] == "single" else [
        (top, seam, "Cased Hole"), (seam, shoe, "Open Hole")]
    ready = True
    for i, (row, (a, b, name)) in enumerate(zip(draft["regions"], bounds, strict=True)):
        if draft["mode"] == "dual":
            ui_sections.subsection_heading(name)
            st.caption(f"{a:g}–{b:g} m MD")
        chosen = _token(row["product"])
        choices = {None: "Select Centralizer", **options}
        if chosen is not None and chosen not in options:
            choices[chosen] = "Unavailable product — Reselect"
            st.warning(f"{name}: select a product compatible with the current pipe size.")
        product_key, target_key = f"{prefix}_{i}_product", f"{prefix}_{i}_target"
        if product_key not in state:
            state[product_key] = chosen
        if target_key not in state:
            state[target_key] = row["target_standoff_pct"]
        columns = st.columns(2)
        columns[0].selectbox("Centralizer", list(choices), format_func=choices.get, key=product_key, index=None,
                            help=CATALOG_SELECTION_HELP)
        columns[1].number_input("Target Standoff (%)", value=None, key=target_key)
        target = row["target_standoff_pct"]
        if target is not None and not 0 < target <= 100:
            st.warning(f"{name}: enter a target greater than zero and at most 100%.")
        ready &= chosen in options and target is not None and 0 < target <= 100
    return (action_slot or st).button("Optimize Placement", type="primary", key="_centralizer_optimize", disabled=not ready)


def _product_result_labels(candidates):
    options = product_option_labels(candidates)
    return {(f"OFFICIAL-CENT-{c['product_nr']}" if c["product_nr"] is not None else
             f"CUSTOM-CENT-{c['custom_product_id']}"):
            options[f"official:{c['product_nr']}" if c["product_nr"] is not None else f"custom:{c['custom_product_id']}"]
            for c in candidates}


def _render_diagnostic(state, candidates=()):
    stored = state.get("_centralizer_diagnostic")
    if stored is None:
        return False
    signature, diagnostic = stored
    try:
        current = signature == source_signature(state)
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        current = False
    if not current:
        state.pop("_centralizer_diagnostic", None)
        return False
    with ui_sections.section_panel("phase9_results", "Placement Results"):
        labels = _product_result_labels(candidates)
        if diagnostic["status"] == "NO_ELIGIBLE_DIAGNOSTIC":
            st.warning("Optimize completed without an eligible diagnostic design.")
        else:
            st.error("Target Not Achieved / Not Approved")
            st.caption("Best observed design. Counts and placements below are diagnostic only.")
            st.dataframe(pd.DataFrame([{"Region": f"{a:g}–{b:g} m MD", "Target (%)": row["target"] * 100,
                                        "Min Standoff (%)": row["achieved_min"] * 100,
                                        "Shortfall (pp)": row["deficit"] * 100, "Critical MD (m)": row["critical_md"]}
                                       for row in diagnostic["regions"] for a, b in [row["region"]]]), hide_index=True,
                         column_config={k:st.column_config.Column(alignment="center") for k in ("Region","Target (%)","Min Standoff (%)","Shortfall (pp)","Critical MD (m)")})
            st.dataframe(pd.DataFrame([{"Centralizer": labels.get(product, f"Unavailable identity [{product}]"), "Count": count}
                                       for product, count in diagnostic["product_counts"].items()]), hide_index=True,
                         column_config={k:st.column_config.Column(alignment="center") for k in ("Centralizer","Count")})
            with st.expander("Diagnostic Positions"):
                st.dataframe(pd.DataFrame([{"MD (m)": row["md"], "Centralizer": labels.get(row["product_name"], f"Unavailable identity [{row['product_name']}]")}
                                           for row in diagnostic["positions"]]), hide_index=True,
                             column_config={k:st.column_config.Column(alignment="center") for k in ("MD (m)","Centralizer")})
    return True



def render():
    ui_sections.phase_heading("Phase IX: Centralizer")
    job = st.session_state.get("job_type")
    if job in ("CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB):
        st.info("Not Applicable: Centralizer calculation is not required for this CT job." if job == materials_db.CT_JOB else
                "Not Applicable: Centralizer calculation is not required for Plug or Squeeze.")
        return
    if job in adapter.SHALLOW_CASING_JOBS:
        st.info("Not Applicable: Centralizer calculation is not required for this shallow casing job.")
        return
    if not adapter.centralizer_applicable(job):
        st.warning("Select a supported Casing, Liner or Tie Back job in Phase I.")
        return
    # The native portal follows its product owner; other dropdowns retain native sizing.
    st.html("""<style>
    body:has(:is([class*="st-key-_centralizer_zone_"], [class*="st-key-_centralizer_opt_"])[class*="_product"] [role="combobox"][aria-expanded="true"])
      [data-testid="stSelectboxVirtualDropdown"] {
      width:min(64rem, calc(100vw - 2rem)) !important;
      max-width:calc(100vw - 2rem) !important;
    }
    </style>""")
    config = st.session_state.setdefault("centralizer_config", new_config())
    try:
        validate_config(config)
        config = _effective_config(config)
        products = adapter.load_official_catalog()
    except (ValueError, OSError) as exc:
        st.error(str(exc))
        return
    with ui_sections.section_panel("phase9_placement_products", "Placement Design"):
        reference_slot = st.container()
        key = "_centralizer_placement"
        st.session_state[key] = config["placement_mode"]
        st.radio("Placement Mode", ["direct", "optimize"], format_func={"direct": "Direct Check", "optimize": "Optimize"}.get,
                 key=key, horizontal=True,
                 help="Direct Check evaluates entered zones and densities. Optimize designs placement from the selected products and targets.",
                 on_change=_commit, args=("placement_mode", key))
        mode_slot = st.container()
    with ui_sections.section_panel("phase9_zones", "Zone Configuration" if config["placement_mode"] == "direct" else "Centralizer Selection"):
        selection_slot = st.container()
        _render_custom_manager(config)
        action_slot = st.container()
    geometry_ready = False
    geometry_error = None
    try:
        top, shoe, pipe_size, _ = adapter.geometry_for_zones(st.session_state)
        reference_slot.markdown(f"Active String: **{top:g}–{shoe:g} m MD**")
        candidates = product_candidates(products, config["custom_products"], pipe_size)
        geometry_ready = True
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        candidates = []
        geometry_error = str(exc)
        reference_slot.warning(f"Complete current geometry in Phase II & III: {exc}")
    with selection_slot:
        if config["placement_mode"] == "direct":
            _render_zones(config, candidates, geometry_ready)
            pressed = action_slot.button("Calculate Placement", type="primary", key="_centralizer_execute")
        else:
            pressed = _render_optimize(config, candidates, mode_slot=mode_slot,
                                       action_slot=action_slot, geometry_error=geometry_error)
    if pressed:
        commit_pending_zone_numbers()
        try:
            with st.spinner("Calculating centralizer placement…"):
                execute(st.session_state, products)
        except ValueError:
            pass  # Controlled error is displayed below; no old result remains current.
    if st.session_state.get("_centralizer_error"):
        st.error(st.session_state["_centralizer_error"])
    if result_is_current(st.session_state, products):
        result = st.session_state["_centralizer_result"]
        try:
            zones = result["zones"]
            profile_mds = result["profile"]["centralizer_md"]
            if not isinstance(zones, list) or not zones or not isinstance(profile_mds, list) or not profile_mds:
                raise ValueError("Incomplete placement result.")
            installations = []
            for index, zone in enumerate(zones, 1):
                mds, zone_count = zone["centralizer_md"], zone["count"]
                if not isinstance(mds, list) or type(zone_count) is not int or len(mds) != zone_count:
                    raise ValueError("Zone placement and count disagree.")
                installations.extend((index, number, md) for number, md in enumerate(mds, 1))
            # Compare at the frozen profile's six-decimal MD precision, without changing either list.
            zone_mds = sorted(round(adapter._number(md, "Installation MD"), 6) for _, _, md in installations)
            whole_mds = sorted(round(adapter._number(md, "Installation MD"), 6) for md in profile_mds)
            if zone_mds != whole_mds:
                raise ValueError("Zone and whole-string placement disagree.")
        except (KeyError, TypeError, ValueError, OverflowError):
            action = "Calculate Placement" if config["placement_mode"] == "direct" else "Optimize Placement"
            st.error(f"Installation MD is unavailable because the result could not be verified. Click {action} again.")
            return
        with ui_sections.section_panel("phase9_results", "Placement Results"):
            count = len(profile_mds)
            st.metric("Total Centralizers", count)
            labels = _product_result_labels(candidates)
            if result["mode"] == "optimize":
                st.caption("Standoff is evaluated at sampled depths. Installation-path clearance and field approval require separate verification.")
                ui_sections.subsection_heading("Standoff Summary")
                st.dataframe(pd.DataFrame([{"Region": f"{a:g}–{b:g} m MD", "Target (%)": row["target"] * 100,
                                            "Min Standoff (%)": row["min"] * 100, "Critical MD (m)": row["critical_md"],
                                            "Centralizers": result["region_counts"][i]}
                                           for i, row in enumerate(result["region_rows"])
                                           for a, b in [row["region"]]]), hide_index=True,
                             column_config={k: st.column_config.Column(label=v, alignment="center") for k,v in
                                            (("Region","Region"),("Target (%)","Target Standoff (%)"),
                                             ("Min Standoff (%)","Min Standoff (%)"),("Critical MD (m)","Critical MD (m)"),("Centralizers","Count"))})
                quantities = result["product_counts"]
                if not (len(quantities) == 1 and next(iter(quantities)) in labels and next(iter(quantities.values())) == count):
                    with st.expander("Centralizer Quantities", expanded=False):
                        st.dataframe(pd.DataFrame([{"Centralizer": labels.get(product, f"Unavailable identity [{product}]"), "Count": quantity}
                                                   for product, quantity in quantities.items()]), hide_index=True,
                                     column_config={k:st.column_config.Column(alignment="center") for k in ("Centralizer","Count")})
                from centralizer_report import prepare_report, render_chart_png
                with st.expander("Standoff Profile", expanded=False):
                    prepared = prepare_report(st.session_state)
                    if prepared["analysis"] is not None:
                        st.image(render_chart_png(prepared))
            rows = []
            for index, zone in enumerate(zones, 1):
                measured = zone["achieved_min_stdf"]
                assessed = zone["meets_target"]
                if measured is None or assessed is None:
                    status = "Not Assessed"
                else:
                    status = "Target Achieved" if assessed else "Target Not Achieved"
                rows.append({"Zone #": index, **({"Top MD (m)": zone["top_md"], "Bottom MD (m)": zone["bottom_md"],
                                                 "Product": labels.get(zone["product_name"], f"Unavailable identity [{zone['product_name']}]"), "Kind": zone["product_kind"]}
                                                if result["mode"] == "optimize" else {}), "Computed Density": zone["density_computed"],
                             "Count": zone["count"], "Spacing (m)": zone["spacing_m"],
                             "Min Standoff (%)": None if measured is None else measured * 100, "Status": status})
            with st.expander("Zone Results", expanded=False):
                st.dataframe(pd.DataFrame(rows), hide_index=True,
                             column_config={**{column: st.column_config.Column(label="Centralizer Density" if column == "Computed Density" else column, alignment="center")
                                               for column in ("Zone #", "Computed Density", "Count", "Spacing (m)", "Min Standoff (%)")},
                                            "Product": st.column_config.TextColumn("Centralizer", alignment="center"), "Kind": None,
                                            "Top MD (m)": st.column_config.NumberColumn(alignment="center"),
                                            "Bottom MD (m)": st.column_config.NumberColumn(alignment="center"),
                                            "Status": st.column_config.TextColumn(alignment="center", help=(
                                 ("Optimize assesses the selected target. " if result["mode"] == "optimize" else "Direct Check assesses an optional target. ") +
                                 "Minimum standoff comes from the final whole-string profile."))})
            if any(row["Status"] == "Target Not Achieved" for row in rows):
                st.warning("Required target standoff was not achieved in one or more zones. The calculation is valid.")
            with st.expander("Installation Positions", expanded=False):
                table = pd.DataFrame(installations, columns=["Zone #", "Centralizer #", "Installation MD (m)"])
                with st.container(key="b8_static_installation_md", border=False, gap=None):
                    st.table(table.style.format({"Installation MD (m)": str}), hide_index=True,
                             height=300 if len(installations) > 8 else "content")
    elif _render_diagnostic(st.session_state, candidates):
        pass
    elif not geometry_error and not st.session_state.get("_centralizer_error"):
        if config["placement_mode"] == "direct":
            st.info("Needs Review: Click Calculate Placement. Loaded projects require a fresh calculation.")
        else:
            st.info("Needs Review: Click Optimize Placement. Loaded projects require a fresh optimization.")
