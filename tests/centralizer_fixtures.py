"""Explicit current Phase-IX prerequisite for tests of unrelated Word behavior."""
from contextlib import ExitStack
from copy import deepcopy
from unittest.mock import patch

import pytest
import centralizer_adapter as adapter
import phase_9_centralizer as phase9
from cement_chart_model import resolve_chart_geometry


def execute_centralizer(state, *, zones=2, physics="static", mode="direct", custom=False, target=70.):
    original = state
    state = state.to_dict() if hasattr(state, "to_dict") else state
    if not adapter.centralizer_applicable(state.get("job_type")):
        return None
    geometry = adapter.to_engine_geometry(state)
    resolved = resolve_chart_geometry(state)
    description = {"casing":"Casing", "liner":"Liner Shoe", "tieback":"Tie Back Liner Shoe"}[geometry["job_type"]]
    pipe = next(s["od_in"] for s in resolved["active_string"] if s["description"] == description)
    catalog = adapter.load_official_catalog()
    candidates = [p for p in adapter.filter_official_products(catalog, pipe) if p["kind"] == "rigid"]
    config = phase9.new_config()
    config['aux_rheology'] = deepcopy(state.get('centralizer_config', {}).get('aux_rheology', {}))
    config.update(placement_mode=mode, physics_mode=physics)
    nr, custom_id = None, None
    if custom or not candidates:
        custom_id = "explicit-word-fixture-product"
        hole = geometry["wellbore"]["hole_size"] / adapter.INCH_TO_M
        config["custom_products"] = [dict(custom_id=custom_id, identification="Word Fixture",
            manufacturer="Test Owner", description="Explicit project-owned fixture",
            pipe_size_in=pipe, hole_size_in=hole, kind="rigid", bows=0, max_od_in=hole,
            min_od_in=hole, starting_force_lbf=0., running_force_lbf=0., restoring_force_lbf=0.)]
    else:
        nr = candidates[0]["nr"]
    top, bottom = geometry["wellbore"]["string_top"], geometry["wellbore"]["string_shoe"]
    config["zones"] = [dict(top_md=top+(bottom-top)*i/zones, bottom_md=top+(bottom-top)*(i+1)/zones,
        density="1/3", target_standoff_pct=target, product_nr=nr, custom_product_id=custom_id)
        for i in range(zones)]
    state["centralizer_config"] = config
    result = phase9.execute(state, catalog)
    if state is not original:
        _copy_execution(state, original)
    return result


def ensure_current_centralizer(state):
    """Explicit fresh design for unrelated export fixtures after an upstream edit/restore."""
    original = state
    state = state.to_dict() if hasattr(state, "to_dict") else state
    if adapter.centralizer_applicable(state.get("job_type")) and not phase9.result_is_current(state):
        execute_centralizer(state)
        if state is not original:
            _copy_execution(state, original)


def _copy_execution(calculated, state):
    for key in ("centralizer_config", "_centralizer_result", "_centralizer_signature", "_centralizer_error"):
        if key in calculated:
            state[key] = calculated[key]
        elif key in state:
            del state[key]


def assert_operational_dynamic_rejected(state, catalog=None):
    """Check admission with the actual configuration and without altering the caller's fixture."""
    rejected = deepcopy(state)
    rejected["centralizer_config"]["physics_mode"] = "dynamic"
    rejected["_centralizer_result"] = {"zones": []}
    rejected["_centralizer_signature"] = "prior-success"
    with ExitStack() as sentinels:
        for name in ("solve_static", "solve_dynamic", "build_dynamic_payload", "require_dynamic_geometry"):
            sentinels.enter_context(patch.object(adapter, name, side_effect=AssertionError(name)))
        assert not phase9.result_is_current(rejected, catalog)
        with pytest.raises(ValueError, match="physics_mode 'static'"):
            phase9.source_signature(rejected, catalog)
        with pytest.raises(ValueError, match="physics_mode 'static'"):
            phase9.execute(rejected, catalog)
    assert "_centralizer_result" not in rejected
    assert "_centralizer_signature" not in rejected
    assert rejected["centralizer_config"]["physics_mode"] == "dynamic"


def standalone_dynamic(state, catalog, *, prepare=False):
    """Use the retained adapter directly, without writing operational receipts."""
    config = state["centralizer_config"]
    operation = adapter.build_dynamic_payload if prepare else adapter.solve_dynamic
    return operation(state, config["zones"], catalog, mode=config["placement_mode"],
                     aux_rheology=config["aux_rheology"], custom_products=config["custom_products"])


def confirm_measured_export_lab(state, fluid):
    """Confirm existing synthetic measurements through the actual App authority."""
    from engineering_tools import lab_review_signature, validate_lab_rheology
    from materials_db import MUD_LAB_FLUID
    from project_state import (confirm_operational_lab_review, mud_lab_readings,
                               mud_lab_source_signature, require_measured_lab_review)

    if fluid == MUD_LAB_FLUID:
        mud_lab_readings(state)
        qc = state["lab_qc_params"][fluid]
        validate_lab_rheology(qc, fluid)
        state.setdefault("lab_source_signatures", {})[fluid] = mud_lab_source_signature(state)
        qc["review_signature"] = lab_review_signature(qc, None)
        qc["reviewed"] = True
    else:
        confirm_operational_lab_review(state, fluid)
    require_measured_lab_review(state, fluid)


def reconfirm_edited_export_lab(state, fluid):
    """Prove the old review is stale before granting a new synthetic review."""
    from project_state import refresh_lab_payloads

    assert any(issue.startswith(f"{fluid}: Phase VII Confirm measured lab results")
               for issue in refresh_lab_payloads(state)), fluid
    assert "_compiled_doc_bytes" not in state
    confirm_measured_export_lab(state, fluid)


def confirm_synthetic_export_lab(state, *, only=None):
    """Provide explicit measured readings for positive detached Word fixtures."""
    from materials_db import MUD_LAB_FLUID, RHEOLOGY_ONLY_FLUIDS
    from project_state import phase7_lab_fluids

    for fluid in phase7_lab_fluids(state, include_mud=True):
        if fluid not in (*RHEOLOGY_ONLY_FLUIDS, MUD_LAB_FLUID) or (only is not None and fluid != only):
            continue
        state.setdefault("lab_qc_params", {}).setdefault(fluid, {"rheology": {"bhct_down": {
            "selected": True,
            "readings": dict(zip(("300", "200", "100", "60", "30", "6", "3"),
                                 ("168", "116", "64", "41", "24", "8", "6"))),
            "gel_10_sec": "8", "gel_10_min": "12",
        }}})
        confirm_measured_export_lab(state, fluid)
