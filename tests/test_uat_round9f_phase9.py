from tests.hpna03c_compatibility import before_uat29_a
from tests.hpna03c_compatibility import before_uat28_i
from test_audit_regressions import lab_widget_key, keyed_lab_widget
"""Round 9F project-owned Phase IX inputs; Word readiness remains advisory."""
from copy import deepcopy
import importlib.util
import json
import pickle
from unittest.mock import patch

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from streamlit.runtime.state.session_state import SessionState

from centralizer_fixtures import assert_operational_dynamic_rejected, standalone_dynamic

import centralizer_adapter as adapter
import engineering_tools as tools
import materials_db
from project_io import decode_project, replace_project_state
from project_state import is_project_key
import test_audit_regressions as audit
from test_uat_round9d_static_solver import zones_for
from test_uat_round9e_dynamic_solver import dynamic_state, auxiliary
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")


def phase9():
    assert importlib.util.find_spec("phase_9_centralizer"), "Phase IX UI/state module is missing"
    import phase_9_centralizer
    return phase_9_centralizer


def custom(custom_id="opaque-one", **changes):
    return {**dict(custom_id=custom_id, identification="Project Centralizer", manufacturer="Owner",
                description="Project product", pipe_size_in=9.625, hole_size_in=12.25,
                kind="rigid", bows=0, max_od_in=12., min_od_in=12.,
                starting_force_lbf=0., running_force_lbf=0., restoring_force_lbf=0.), **changes}


@pytest.fixture(scope="module")
def catalog():
    return adapter.load_official_catalog()


def configured(catalog, kind="casing", physics="static", mode="direct", use_custom=False):
    state = dynamic_state(kind)
    config = phase9().new_config()
    config.update(physics_mode=physics, placement_mode=mode, zones=zones_for(catalog, kind),
                  aux_rheology=auxiliary())
    for zone in config["zones"]:
        zone["custom_product_id"] = None
    if use_custom:
        product = custom()
        if kind != "casing":
            product["pipe_size_in"] = 7.
        config["custom_products"] = [product]
        config["zones"][0].update(product_nr=None, custom_product_id=product["custom_id"])
    state["centralizer_config"] = config
    return state


def historical_optimize(state, catalog):
    config = state["centralizer_config"]
    return adapter.solve_static(state, config["zones"], catalog, mode="optimize",
                                custom_products=config["custom_products"])


def test_custom_engine_mapping_is_pure_and_explicit():
    assert callable(getattr(adapter, "to_engine_custom_product", None)), "Custom product mapper is absent"
    product = custom()
    before = deepcopy(product)
    mapped = adapter.to_engine_custom_product(product)
    assert product == before
    assert mapped["kind"] == "rigid" and mapped["name"] != "OFFICIAL-CENT-opaque-one"
    assert mapped["code"] == "opaque-one"
    assert mapped["max_od"] == 12. * adapter.INCH_TO_M
    assert mapped["rated_hole"] == 12.25 * adapter.INCH_TO_M
    product.update(kind="spring", restoring_force_lbf=100., min_od_in=10.)
    assert adapter.to_engine_custom_product(product)["restoring_force"] == 100. * adapter.LBF_TO_N
    product["restoring_force_lbf"] = 0.
    assert adapter.to_engine_custom_product(product)["kind"] == "spring"


@pytest.mark.parametrize("field,value", [("identification", " "), ("manufacturer", ""),
    ("description", None), ("custom_id", ""), ("pipe_size_in", 0.), ("hole_size_in", -1.),
    ("max_od_in", float("inf")), ("min_od_in", 13.), ("bows", True), ("bows", 1.5),
    ("bows", -1), ("kind", "RIGID"), ("starting_force_lbf", -1.),
    ("running_force_lbf", True), ("restoring_force_lbf", float("nan"))])
def test_custom_saved_records_are_validated(field, value):
    assert callable(getattr(adapter, "validate_custom_products", None)), "Custom record validation is absent"
    record = custom(); record[field] = value
    with pytest.raises(ValueError):
        adapter.validate_custom_products([record])


@pytest.mark.parametrize("physics", ["static", "dynamic"])
@pytest.mark.parametrize("mode", ["direct", "optimize"])
@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
@pytest.mark.parametrize("use_custom", [False, True])
def test_all_routes_execute_once_and_report_current(catalog, physics, mode, kind, use_custom):
    state = configured(catalog, kind, "static", mode, use_custom)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    before = pickle.dumps({k:v for k,v in state.items() if is_project_key(k)})
    result = historical_optimize(state, catalog) if mode == "optimize" else phase9().execute(state, catalog)
    assert result["zones"] and result["mode"] == mode
    if mode == "optimize":
        assert "_centralizer_result" not in state
    else:
        assert result is state["_centralizer_result"]
    assert before == pickle.dumps({k:v for k,v in state.items() if is_project_key(k)})
    if mode == "optimize":
        state["centralizer_config"]["placement_mode"] = "direct"
        phase9().execute(state, catalog)
    assert tools.compute_phase_status(state)["phase9"]["level"] == "ok"
    with patch.object(adapter, "solve_static", side_effect=AssertionError("Rerun executed solver")), \
         patch.object(adapter, "solve_dynamic", side_effect=AssertionError("Rerun executed solver")):
        assert phase9().result_is_current(state, catalog)
        assert tools.compute_phase_status(state)["phase9"]["level"] == "ok"
    if use_custom:
        assert result["zones"][0]["custom_product_id"] == "opaque-one"
        assert result["zones"][0]["product_nr"] is None


def test_custom_management_identity_maximum_and_selected_deletion(catalog):
    state = configured(catalog, use_custom=True)
    phase9().execute(state, catalog)
    saved = phase9().save_custom_product(state, {k:v for k,v in custom().items() if k != "custom_id"})
    assert saved["custom_id"] != "opaque-one"
    assert phase9().result_is_current(state, catalog)  # Unused product addition.
    phase9().save_custom_product(state, {**saved, "description":"Unused edited"}, custom_id=saved["custom_id"])
    assert phase9().result_is_current(state, catalog)
    phase9().save_custom_product(state, {**custom(), "description":"Selected edited"}, custom_id="opaque-one")
    assert not phase9().result_is_current(state, catalog)
    phase9().execute(state, catalog)
    phase9().delete_custom_product(state, "opaque-one")
    assert state["centralizer_config"]["zones"][0]["custom_product_id"] == "opaque-one"
    assert not phase9().result_is_current(state, catalog)
    with pytest.raises(ValueError): phase9().execute(state, catalog)
    while len(state["centralizer_config"]["custom_products"]) < 5:
        phase9().save_custom_product(state, {k:v for k,v in custom().items() if k != "custom_id"})
    before = deepcopy(state["centralizer_config"])
    with pytest.raises(ValueError): phase9().save_custom_product(state, custom())
    assert state["centralizer_config"] == before


@pytest.mark.parametrize("job", materials_db.JOB_TYPES)
def test_phase9_job_applicability(job):
    result = tools.compute_phase_status({"job_type":job})
    assert "phase9" in result, "Phase IX status is missing"
    if job in ("CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB,
               'CSG 30"', 'CSG 24"', 'CSG 20"', 'CSG 18 5/8"'):
        assert result["phase9"]["level"] == "ok"
        assert "Not applicable" in result["phase9"]["message"]
    else:
        assert result["phase9"]["level"] in ("empty", "warning")


def test_current_json_custom_roundtrip_requires_fresh_execution(catalog):
    state = configured(catalog, use_custom=True)
    state["hardware_table"] = state["hardware_table"].assign(**{"Collapse (psi)":None, "Burst (psi)":None})
    phase9().execute(state, catalog)
    project = audit.round_trip(state)
    assert project["centralizer_config"] == state["centralizer_config"]
    assert not any(key.startswith("_centralizer") for key in project)
    restored = {"job_type":"CMT PLUG", "_centralizer_result":state["_centralizer_result"]}
    replace_project_state(restored, project, "current-project")
    assert not phase9().result_is_current(restored, catalog)
    assert tools.compute_phase_status(restored)["phase9"]["level"] == "warning"
    phase9().execute(restored, catalog)
    assert phase9().result_is_current(restored, catalog)


def test_malformed_custom_json_rejected_before_replacement():
    project = {"job_type":"CMT PLUG", "centralizer_config": {
        "version":1, "placement_mode":"direct", "physics_mode":"static", "zones":[],
        "custom_products":[{**custom(), "bows":True}], "aux_rheology":{}}}
    with pytest.raises(ValueError):
        decode_project(json.dumps(project).encode(), audit.namespace["deserialize_item"])


def test_phase9_navigation_and_help_no_automatic_solver(catalog):
    state = configured(catalog)
    app = AppTest.from_file(str(audit.ROOT / "main.py"), default_timeout=30)
    for key,value in state.items(): app.session_state[key] = value
    app.run()
    assert "Phase IX: Centralizer" in app.radio(key="_app_mode_key").options, "Phase IX navigation is absent"
    with patch.object(adapter, "solve_static", side_effect=AssertionError("Implicit execution")), \
         patch.object(adapter, "solve_dynamic", side_effect=AssertionError("Implicit execution")):
        app.radio(key="_app_mode_key").set_value("phase9").run()
        assert not app.exception
        assert not any(r.label == "Physics" for r in app.radio)
        assert not any(e.label == "Calculation sources" for e in app.expander)
        assert app.radio(key="_centralizer_placement").options == ["Direct Check", "Optimize"]


def test_phase9_required_readiness_deep_link_and_current_word_retention():
    case = audit.AuditRegressions()
    app = case.configured_app('CSG 9 5/8"')
    del app.session_state["_centralizer_result"]
    del app.session_state["_centralizer_signature"]
    case.phase(app, "phase10")
    assert any("Phase IX" in item.value for item in app.warning), "Advisory Phase IX is missing from readiness"
    deep_link = next((button for button in app.button if button.label == "→ Phase IX"), None)
    assert deep_link is not None, "Phase IX readiness deep-link is missing"
    from test_pre_checkpoint_b3_report_word_e2e import advisory_build
    advisory_build(app)
    app.button(key="_rescue_phase9").click().run()
    assert not app.exception and app.radio(key="_app_mode_key").value == "phase9"
    audit.ensure_current_centralizer(app.session_state)
    case.export(app)  # Existing export helper and fixture stay unchanged.
    assert "_compiled_doc_bytes" in app.session_state


@pytest.mark.parametrize("field", ["pipe_size_in", "hole_size_in", "max_od_in", "min_od_in",
                                   "starting_force_lbf", "running_force_lbf", "restoring_force_lbf"])
@pytest.mark.parametrize("value", [True, "12", None, float("inf"), float("nan")])
def test_every_saved_custom_numeric_field_rejects_malformed(field, value):
    with pytest.raises(ValueError): adapter.validate_custom_products([custom(**{field:value})])


def test_custom_dimension_and_force_boundaries_explicit_kind():
    adapter.validate_custom_products([custom(bows=0, min_od_in=12., max_od_in=12., kind="spring")])
    with pytest.raises(ValueError): adapter.validate_custom_products([custom(), custom()])
    with pytest.raises(ValueError): adapter.validate_custom_products([custom(str(i)) for i in range(6)])
    assert adapter.to_engine_custom_product(custom(kind="rigid", min_od_in=10., bows=99))["kind"] == "rigid"


@pytest.mark.parametrize("nr,custom_id", [(None,None), (25,"opaque-one"), (None,"missing"),
                                         (True,None), ("25",None)])
def test_zone_bindings_cannot_be_ambiguous(catalog, nr, custom_id):
    state = configured(catalog, use_custom=True)
    state["centralizer_config"]["zones"][0].update(product_nr=nr, custom_product_id=custom_id)
    with pytest.raises(ValueError): phase9().execute(state, catalog)
    assert "_centralizer_result" not in state and "_centralizer_signature" not in state


def test_combined_candidates_use_only_pipe_size_and_never_display_api_rf(catalog):
    saved = [custom("one", hole_size_in=99.), custom("two", pipe_size_in=7.)]
    before = pickle.dumps([catalog, saved])
    candidates = phase9().product_candidates(catalog, saved, '9 5/8"')
    official = [row for row in candidates if row["product_nr"] is not None]
    user = [row for row in candidates if row["custom_product_id"] is not None]
    assert len(official) == len(adapter.filter_official_products(catalog, 9.625))
    assert [row["custom_product_id"] for row in user] == ["one"]
    assert all(row["product"]["pipe_size_in"] == 9.625 for row in candidates)
    assert phase9().product_candidates(catalog, saved, 999.) == []
    for candidate in candidates:
        assert set(phase9().product_view(candidate)) == {"Identification","Hole Size (in)","Kind","Restoring Force (lbf)"}
        assert "API" not in str(phase9().product_view(candidate))
    assert pickle.dumps([catalog,saved]) == before
    assert phase9().product_view(user[0])["Identification"].startswith("[Custom]")


def test_duplicate_display_names_keep_exact_source_identity(catalog):
    groups = {}
    for product in adapter.filter_official_products(catalog, 9.625):
        groups.setdefault(product["identification"], []).append(product)
    duplicates = next(rows for rows in groups.values() if len(rows) > 1)
    chosen = duplicates[:2]
    zones = [dict(top_md=i*500., bottom_md=(i+1)*500., density="1/3", target_standoff_pct=70.,
                  product_nr=product["nr"], custom_product_id=None) for i,product in enumerate(chosen)]
    payload = adapter.build_static_payload(dynamic_state(), zones, catalog)
    assert [zone["product_name"] for zone in payload["zones"]] == [f"OFFICIAL-CENT-{p['nr']}" for p in chosen]
    assert len(payload["products"]) == 2


@pytest.mark.parametrize("kind", ["casing","liner","tieback"])
def test_auto_populate_uses_measured_walls_instead_of_cement_boundaries(catalog, kind):
    state = configured(catalog, kind)
    top = 0. if kind != "liner" else 400.
    before = pickle.dumps(state)
    zones = phase9().auto_populate(state)
    assert pickle.dumps(state) == before
    expected = [(top, 1000., "1/4", None)] if kind == "tieback" else [
        (top, 500., "1/4", None), (500., 1000., "1/4", None)]
    assert [(z["top_md"], z["bottom_md"], z["density"], z["target_standoff_pct"]) for z in zones] == expected
    assert all(zone["product_nr"] is None and zone["custom_product_id"] is None for zone in zones)
    assert all(zone["top_md"] < zone["bottom_md"] for zone in zones)
    assert all(a["bottom_md"] == b["top_md"] for a,b in zip(zones,zones[1:]))
    state["fluids_config"]["params"]["Tail"]["volume"] = 20.
    state["cement_params"] = {"Tail": {"top_depth": 999., "report_bottom_depth": 1.}}
    state["placement_config"].update(chart_excess_mode="apply", excess_csg_oh_pct=50., excess_csg_csg_pct=20.)
    assert pickle.dumps(phase9().auto_populate(state)) == pickle.dumps(zones)


@pytest.mark.parametrize("kind,top", [("casing", 0.), ("liner", 400.)])
def test_uat22_auto_populate_does_not_require_cement_placement(catalog, kind, top):
    from cement_chart_model import interval_volume, resolve_cement_placement, resolve_chart_geometry

    state = configured(catalog, kind)
    geometry = resolve_chart_geometry(state)
    toc = 200.
    state["fluids_config"]["params"]["Tail"]["volume"] = (
        interval_volume(geometry["capacity_segments"], toc, 1000.) + geometry["shoe_track_bbl"])
    assert min(row["top_md"] for row in resolve_cement_placement(state)) == pytest.approx(toc)
    if kind == "casing":
        state["fluids_config"] = {"active": [], "params": {}}
    else:
        assert toc < top
    before = pickle.dumps(state)
    zones = phase9().auto_populate(state)
    assert [(z["top_md"], z["bottom_md"]) for z in zones] == [(top, 500.), (500., 1000.)]
    assert pickle.dumps(state) == before
    state["fluids_config"] = {"active": [], "params": {}}
    state["placement_config"].update(chart_excess_mode="apply", excess_csg_csg_pct=31.)
    state["pore_gradient_emw_pcf"] = -1.
    state["cement_params"] = {"Tail": {"top_depth": 1.}}
    assert pickle.dumps(phase9().auto_populate(state)) == pickle.dumps(zones)


def test_invalid_auto_populate_preserves_current_zones(catalog):
    state = configured(catalog, mode="optimize", use_custom=True)
    state["hardware_table"].loc[state["hardware_table"]["Description"].eq("Previous Casing"), "ID (in)"] = 9.
    existing = state["centralizer_config"]["zones"]
    state["_centralizer_zone_epoch"] = 6
    before = pickle.dumps(state["centralizer_config"])
    with pytest.raises(ValueError, match="pass|clearance|restriction"):
        phase9().auto_populate(state)
    with patch.object(phase9().st, "session_state", state): phase9()._zones_action("auto")
    assert state["centralizer_config"]["zones"] is existing
    assert pickle.dumps(state["centralizer_config"]) == before
    assert state["_centralizer_zone_epoch"] == 6
    assert "_centralizer_error" not in state  # Retired action cannot execute.


def test_uat22_equal_cased_sections_coalesce_and_measured_id_change_splits():
    from test_uat_round9b_geometry import state_for

    state = state_for()
    ranges = lambda: [(z["top_md"], z["bottom_md"]) for z in phase9().auto_populate(state)]
    assert ranges() == [(0., 500.), (500., 1000.)]  # Same diameter across steel and open hole.
    table = state["hardware_table"]
    inner = table.iloc[[1]].assign(**{"MD (m)": "250-500"})
    state["hardware_table"] = pd.concat([table.assign(**{"MD (m)": ["1000", "250", "1000"]}), inner],
                                        ignore_index=True)
    assert ranges() == [(0., 500.), (500., 1000.)]
    state["hardware_table"].at[3, "ID (in)"] = 12.2
    assert ranges() == [(0., 250.), (250., 500.), (500., 1000.)]
    with pytest.raises(ValueError, match="one identical scalar ID"):
        adapter.to_engine_geometry(state)
    state["hardware_table"].at[1, "MD (m)"] = "275"
    state["hardware_table"].at[3, "MD (m)"] = "275-600"
    assert ranges() == [(0., 275.), (275., 600.), (600., 1000.)]


@pytest.mark.parametrize("fault,match", [
    ("target", "target"), ("trajectory", "outside the canonical trajectory"),
    ("taper", "Tapered Centralizer string"), ("hole", "Size and ID/Bit Size"),
])
def test_uat22_draft_geometry_keeps_physical_validation(fault, match):
    from test_uat_round9b_geometry import split_active, state_for

    state = state_for()
    if fault == "target":
        state["placement_config"].pop("target_row")
    elif fault == "trajectory":
        state["well_geometry"]["td_m"] = 999.
    elif fault == "taper":
        split_active(state, **{"ID (in)": 8.4})
    else:
        state["hardware_table"].at[2, "ID (in)"] = 11.
    with pytest.raises(ValueError, match=match):
        phase9().auto_populate(state)


def test_uat22_phase9_can_draft_and_select_products_before_chart_or_fluids(catalog):
    state = configured(catalog, mode="optimize")
    state["fluids_config"] = {"active": [], "params": {}}
    state["placement_config"].pop("chart_excess_mode")
    case = audit.AuditRegressions()
    with patch.object(adapter, "solve_static", side_effect=AssertionError("Implicit solver")), \
         patch.object(adapter, "solve_dynamic", side_effect=AssertionError("Implicit solver")):
        app = case.app(state)
        case.phase(app, "phase9")
        assert any("Active String: **0–1000 m MD**" in cap.value for cap in app.markdown)
        assert not any("Active centralizer string:" in cap.value for cap in app.caption)
        button = app.button(key="_centralizer_optimize")
        assert button.disabled
        design = next(radio for radio in app.radio if radio.label == "Optimization Mode")
        design.set_value("dual").run()
        case.healthy(app)
        selectors = [box for box in app.selectbox if box.label in {"Centralizer", "Centralizer"}]
        assert len(selectors) == 2 and all(len(box.options) > 1 for box in selectors)
        assert all(box.value is None for box in selectors)
        plan = app.session_state["centralizer_config"]["optimize_plan"]
        assert [row["product"] for row in plan["regions"]] == [None, None]
        assert app.button(key="_centralizer_optimize").disabled
        app.radio(key="_centralizer_placement").set_value("direct").run()
        case.healthy(app)
        assert not any(button.key == "_centralizer_auto_zones" for button in app.button)
        assert not app.button(key="_centralizer_add_zone").disabled
        assert "_centralizer_result" not in app.session_state


@pytest.mark.parametrize("physics", ["static","dynamic"])
@pytest.mark.parametrize("edit", ["volume","density","survey","hardware","zone","mode","selected_custom"])

def test_consumed_source_edits_stale_without_execution(catalog, physics, edit):
    state = configured(catalog, use_custom=True)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    phase9().execute(state, catalog)
    if edit == "volume": state["fluids_config"]["params"]["Tail"]["volume"] += 1.
    elif edit == "density": state["mud_density"] = "85"
    elif edit == "survey": state["well_geometry"]["td_m"] += 1.
    elif edit == "hardware": state["hardware_table"].loc[0,"Weight (ppf)"] += 1.
    elif edit == "zone": state["centralizer_config"]["zones"][0]["target_standoff_pct"] = 71.
    elif edit == "mode": state["centralizer_config"]["placement_mode"] = "optimize"
    else: state["centralizer_config"]["custom_products"][0]["running_force_lbf"] = 1.
    with patch.object(adapter, "solve_static", side_effect=AssertionError("Implicit solver")), \
         patch.object(adapter, "solve_dynamic", side_effect=AssertionError("Implicit solver")):
        assert not phase9().result_is_current(state, catalog)
        assert tools.compute_phase_status(state)["phase9"]["level"] == "warning"


@pytest.mark.parametrize("edit", ["report_text","report_top","grade","static_aux","static_pv",
                                 "static_pump_rate","spacer_behind","unused_custom","custom_order"])
def test_unconsumed_static_sources_do_not_stale(catalog, edit):
    state = configured(catalog, use_custom=True)
    state["centralizer_config"]["custom_products"].append(custom("unused"))
    phase9().execute(state, catalog)
    if edit == "report_text": state["procedure_text"] = "Report text changed"
    elif edit == "report_top": state["cement_params"] = {"Tail":{"top_depth":999., "report_bottom_depth":1.}}
    elif edit == "grade": state["hardware_table"].loc[0,"Grade"] = "L80"
    elif edit == "static_aux": state["centralizer_config"]["aux_rheology"]["Spacer"]["300"] = 10.
    elif edit == "static_pv": state["plastic_viscosity"] = "20"
    elif edit == "static_pump_rate": state["fluids_config"]["params"]["Displacement Fluid"]["pump_rate"] = "5"
    elif edit == "spacer_behind": state["fluids_config"]["active"].append("Spacer Behind")
    elif edit == "unused_custom": state["centralizer_config"]["custom_products"][1]["running_force_lbf"] = 111.
    else: state["centralizer_config"]["custom_products"].reverse()
    assert phase9().result_is_current(state, catalog)


@pytest.mark.parametrize("edit", ["pv","yp","q","lab","aux","behind","inside_only"])
def test_dynamic_consumed_sources_stale(catalog, edit):
    state = configured(catalog, physics="dynamic")
    if edit == "aux":
        state["fluids_config"]["active"].append("Spacer Ahead")
        state["fluids_config"]["params"]["Spacer Ahead"] = dict(state["fluids_config"]["params"]["Spacer"])
        state["lab_qc_params"]["Spacer Ahead"] = {"rheology": {"bhct_down": {
            "selected": True, "readings": auxiliary()["Spacer Ahead"], "gel_10_sec": "", "gel_10_min": ""}}}
    assert_operational_dynamic_rejected(state, catalog)
    before = standalone_dynamic(state, catalog, prepare=True)
    if edit == "pv": state["plastic_viscosity"] = "20"
    elif edit == "yp": state["yield_point"] = "11"
    elif edit == "q": state["fluids_config"]["params"]["Displacement Fluid"]["pump_rate"] = "5"
    elif edit == "lab": state["lab_qc_params"]["Tail"]["rheology"]["bhct_down"]["readings"]["300"] += 1.
    elif edit == "aux": state["lab_qc_params"]["Spacer Ahead"]["rheology"]["bhct_down"]["readings"]["300"] += 1.
    elif edit == "inside_only": state["fluids_config"]["params"]["Displacement Fluid"]["volume"] = 1.
    else:
        state["fluids_config"]["active"].append("Spacer Behind")
        with pytest.raises(ValueError, match="MissingRheology.*Spacer Behind"):
            standalone_dynamic(state, catalog, prepare=True)
        return
    assert standalone_dynamic(state, catalog, prepare=True) != before


def test_dynamic_unconsumed_caches_gels_and_inactive_readings_do_not_stale(catalog):
    state = configured(catalog, physics="dynamic")
    assert_operational_dynamic_rejected(state, catalog)
    before = standalone_dynamic(state, catalog, prepare=True)
    state.update(effective_pv=123., effective_yp=123., procedure_text="irrelevant")
    state["fluids_config"]["params"]["Displacement Fluid"].update(min_rate=123., density="999")
    state["lab_qc_params"]["Tail"]["rheology"]["bhct_down"]["gel_10_sec"] = "99"
    state["centralizer_config"]["aux_rheology"]["Pre Flush"]["300"] = 99.
    assert standalone_dynamic(state, catalog, prepare=True) == before


@pytest.mark.parametrize("physics", ["static","dynamic"])
@pytest.mark.parametrize("mode", ["direct","optimize"])
def test_low_target_result_is_success_not_export_requirement(catalog, physics, mode):
    state = configured(catalog, mode=mode)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    if mode == "optimize":
        result = historical_optimize(state, catalog)
        assert result["mode"] == "optimize" and result["zones"]
        assert not phase9().result_is_current(state, catalog)
        state["centralizer_config"]["placement_mode"] = "direct"
    result = {"zones":[{"meets_target":False}], "profile":{}}
    with patch.object(adapter, "solve_static", return_value=result) as call:
        assert phase9().execute(state,catalog) is result
        assert call.call_count == 1 and call.call_args.kwargs["mode"] == "direct"
    assert tools.compute_phase_status(state)["phase9"]["level"] == "ok"


@pytest.mark.parametrize("path,value", [
    (("version",),True), (("version",),2), (("physics_mode",),"fast"), (("placement_mode",),"mixed"),
    (("zones",),{}), (("zones",0,"top_md"),True), (("zones",0,"bottom_md"),"1000"),
    (("zones",0,"product_nr"),True), (("zones",0,"custom_product_id"),3),
    (("aux_rheology",),[]), (("aux_rheology","Spacer"),[]),
    (("aux_rheology","Spacer","300"),True), (("aux_rheology","Spacer","300"),"168"),
    (("custom_products",),{}), (("custom_products",0,"bows"),True),
    (("custom_products",0,"kind"),"auto"), (("custom_products",0,"hole_size_in"),-1.),
])
def test_project_input_types_rejected_transactionally(catalog, path, value):
    config = configured(catalog, use_custom=True)["centralizer_config"]
    if path == ("version",) and value == 2:
        # Keep the original negative: changing just the version of a v1 record
        # must not turn it into a valid v2 record.
        config.pop("optimize_plan")
        config.pop("legacy_optimize_zones")
        config["version"] = 1
        phase9().validate_config(config)
    cursor = config
    for part in path[:-1]: cursor = cursor[part]
    cursor[path[-1]] = value
    existing = {"job_type":"CMT PLUG", "well_name":"Existing project"}
    before = deepcopy(existing)
    with pytest.raises(ValueError):
        project = decode_project(json.dumps({"job_type":"CMT PLUG","centralizer_config":config}).encode(),
                                 audit.namespace["deserialize_item"])
        replace_project_state(existing, project, "bad-project")
    assert existing == before


def test_incomplete_current_phase9_draft_roundtrip_and_no_config_project(catalog):
    config = phase9().new_config()
    config["zones"] = [{"top_md":None,"bottom_md":None,"density":"1/4","target_standoff_pct":None,
                        "product_nr":None,"custom_product_id":None}]
    config["aux_rheology"] = {"Spacer":{"300":None,"200":0.}}
    project = audit.round_trip({"job_type":"CMT PLUG","centralizer_config":config})
    assert project["centralizer_config"] == config
    assert "centralizer_config" not in audit.round_trip({"job_type":"CMT PLUG"})
    assert not any(is_project_key(key) for key in ("_centralizer_result","_centralizer_signature","_centralizer_error"))


@pytest.mark.parametrize("extra", ["source_signature","result","payload","official_products","chart_bytes"])
def test_derived_data_not_permitted_in_canonical_config(extra):
    config = phase9().new_config(); config[extra] = "not a user input"
    with pytest.raises(ValueError): phase9().validate_config(config)


def test_failed_custom_draft_does_not_mutate_saved_record_or_identity(catalog):
    state = configured(catalog, use_custom=True)
    before = deepcopy(state["centralizer_config"])
    with pytest.raises(ValueError): phase9().save_custom_product(state, custom(bows=-1),custom_id="opaque-one")
    assert state["centralizer_config"] == before
    record = phase9().save_custom_product(state, custom(custom_id="editable-display-id",description="Edited"),custom_id="opaque-one")
    assert record["custom_id"] == "opaque-one"


def test_solver_failure_retires_old_success(catalog):
    state = configured(catalog); phase9().execute(state,catalog)
    with patch.object(adapter,"solve_static",side_effect=ValueError("Controlled solver failure")):
        with pytest.raises(ValueError,match="Controlled"): phase9().execute(state,catalog)
    assert "_centralizer_result" not in state and "_centralizer_signature" not in state
    assert not phase9().result_is_current(state,catalog)


def test_manual_zone_add_delete_and_callbacks_preserve_unrelated_values(catalog):
    state = configured(catalog)
    original = deepcopy(state["centralizer_config"]["zones"][0])
    with patch.object(phase9().st,"session_state",state):
        phase9()._zones_action("add")
        assert state["centralizer_config"]["zones"][0] == original
        state["_edit"] = 500.
        phase9()._commit("top_md","_edit",1)
        assert state["centralizer_config"]["zones"][1]["top_md"] == 500.
        phase9()._zones_action("delete",1)
    assert state["centralizer_config"]["zones"] == [original]


def ui_app(state):
    app = AppTest.from_file(str(audit.ROOT / "main.py"),default_timeout=30)
    for key,value in state.items(): app.session_state[key] = value
    app.run()
    app.radio(key="_app_mode_key").set_value("phase9").run()
    assert not app.exception
    return app


def test_first_zone_edit_survives_immediate_navigation(catalog):
    app = ui_app(configured(catalog))
    app.number_input(key="_centralizer_zone_0_0_top_md").set_value(25.)
    app.radio(key="_app_mode_key").set_value("phase10").run()
    assert not app.exception and app.radio(key="_app_mode_key").value == "phase10"
    assert app.session_state["centralizer_config"]["zones"][0]["top_md"] == 25.
    app.radio(key="_app_mode_key").set_value("phase9").run()
    assert app.number_input(key="_centralizer_zone_0_0_top_md").value == 25.


def test_mounted_bottom_md_does_not_publish_stale_blank_and_can_be_cleared(catalog):
    state = configured(catalog)
    state["hardware_table"] = state["hardware_table"].assign(**{"Collapse (psi)": None, "Burst (psi)": None})
    state["centralizer_config"]["zones"][0]["bottom_md"] = None
    app = ui_app(state)
    key = "_centralizer_zone_0_0_bottom_md"
    top_key = "_centralizer_zone_0_0_top_md"
    target_key = "_centralizer_zone_0_0_target_standoff_pct"
    app.run()

    # The intervening rerun must not send the old blank to the mounted browser.
    for number_key in (key, top_key, target_key):
        assert not app.number_input(key=number_key).proto.set_value
    app.number_input(key=top_key).set_value(0.)
    app.number_input(key=key).set_value(100.)
    app.number_input(key=target_key).set_value(70.)
    widget_changed = SessionState._widget_changed

    def interrupted(state, widget_id):
        return not widget_id.endswith((key, top_key, target_key)) and widget_changed(state, widget_id)

    with patch.object(SessionState, "_widget_changed", interrupted):
        app.radio(key="_app_mode_key").set_value("phase1").run()
    saved = audit.round_trip(app.session_state.to_dict())
    saved_zone = saved["centralizer_config"]["zones"][0]
    assert (saved_zone["top_md"], saved_zone["bottom_md"], saved_zone["target_standoff_pct"]) == (0., 100., 70.)

    restored = ui_app(saved)
    assert restored.number_input(key=key).value == 100.
    restored.number_input(key=key).set_value(None)
    with patch.object(SessionState, "_widget_changed", interrupted):
        restored.radio(key="_app_mode_key").set_value("phase1").run()
    assert not restored.exception
    cleared = audit.round_trip(restored.session_state.to_dict())
    assert cleared["centralizer_config"]["zones"][0]["bottom_md"] is None
    assert cleared["centralizer_config"]["zones"][0]["target_standoff_pct"] == 70.

    import centralizer_report

    current = ui_app(configured(catalog))
    current.button(key="_centralizer_execute").click().run()
    assert phase9().result_is_current(current.session_state, catalog)
    end_md = current.number_input(key=key).value - 1.
    current.number_input(key=key).set_value(end_md).run()
    assert current.session_state["centralizer_config"]["zones"][0]["bottom_md"] == end_md
    assert not phase9().result_is_current(current.session_state, catalog)
    assert centralizer_report.prepare_report(current.session_state.to_dict())["current"] is False


def test_fresh_phase9_defaults_and_products_are_not_auto_selected(catalog):
    state = configured(catalog); state.pop("centralizer_config")
    app = ui_app(state)
    assert app.session_state["centralizer_config"] == phase9().new_config()
    assert next(widget for widget in app.selectbox if widget.label=="Centralizer Type").value is None
    assert app.button(key="_centralizer_optimize").disabled
    assert next(box for box in app.selectbox if box.label == "Centralizer").value is None
    app.radio(key="_centralizer_placement").set_value("direct").run()
    app.button(key="_centralizer_add_zone").click().run()
    assert app.selectbox(key="_centralizer_zone_2_0_product").value is None
    assert app.number_input(key="_centralizer_zone_2_0_top_md").value is None
    assert app.session_state["centralizer_config"]["zones"][0]["product_nr"] is None


@pytest.mark.parametrize("job", ["CMT PLUG", "CMT SQUEEZE",
    'CSG 30"', 'CSG 24"', 'CSG 20"', 'CSG 18 5/8"'])
def test_na_ui_has_no_centralizer_controls_or_solver(catalog, job):
    state = configured(catalog);state["job_type"] = job;state.pop("centralizer_config")
    with patch.object(adapter,"solve_static",side_effect=AssertionError("N/A solver")), \
         patch.object(adapter,"solve_dynamic",side_effect=AssertionError("N/A solver")):
        app = ui_app(state)
    assert any("Not Applicable" in item.value for item in app.info)
    assert not any(button.key == "_centralizer_execute" for button in app.button)
    assert "centralizer_config" not in app.session_state


def test_auxiliary_widgets_are_single_phase7_inputs_in_both_modes_and_persist(catalog):
    state = configured(catalog)
    state["fluids_config"]["active"] = ["Spacer Ahead" if name == "Spacer" else name
                                         for name in state["fluids_config"]["active"]]
    state["fluids_config"]["params"]["Spacer Ahead"] = dict(state["fluids_config"]["params"]["Spacer"])
    app = ui_app(state)
    assert not any(r.label == "Physics" for r in app.radio)
    readings = [widget for widget in app.number_input if (widget.key or "").startswith("_centralizer_aux_")]
    assert not readings
    app.radio(key="_app_mode_key").set_value("phase7").run()
    next(w for w in app.checkbox if w.key == lab_widget_key(app, '_rheo_spacer_ahead_bhct_down_selected_') and w.label == 'BHCT — Ramp-Down').check().run()
    for rpm,value in zip(phase9().rheology.RPM_ORDER,(169,116,64,41,24,8,6)):
        next(w for w in app.text_input if w.key == lab_widget_key(app, f'_rheo_spacer_ahead_bhct_down_{rpm}_') and w.label == f'{rpm} RPM').set_value(str(value)).run()
    assert not app.exception
    assert app.session_state["lab_qc_params"]["Spacer Ahead"]["rheology"]["bhct_down"]["readings"]["300"] == "169"
    app.radio(key="_app_mode_key").set_value("phase9").run()
    assert not any(r.label == "Physics" for r in app.radio)
    assert not any((widget.key or "").startswith("_centralizer_aux_") for widget in app.number_input)
    assert app.session_state["lab_qc_params"]["Spacer Ahead"]["rheology"]["bhct_down"]["readings"]["300"] == "169"
    assert app.session_state["centralizer_config"]["aux_rheology"]["Spacer Ahead"]["300"] == 168.


def test_custom_manager_ui_invalid_save_valid_save_edit_delete(catalog):
    app = ui_app(configured(catalog))
    next(button for button in app.button if button.label == "Save Custom Centralizer").click().run()
    assert not app.exception and not app.session_state["centralizer_config"]["custom_products"]
    assert app.error
    for label,value in (("Identification","UI Custom"),("Manufacturer","Owner"),("Description","Saved UI product")):
        next(widget for widget in app.text_input if widget.label == label).set_value(value)
    next(widget for widget in app.selectbox if widget.label=="Centralizer Type").set_value("rigid")
    for label,value in (("Pipe Size (in)",9.625),("Hole Size (in)",12.25),("Max OD (in)",12.),("Min OD (in)",12.),
                        ("Starting Force (lbf)",0.),("Running Force (lbf)",0.),("Restoring Force (lbf)",0.),("Number of Bows",0)):
        next(widget for widget in app.number_input if widget.label == label).set_value(value)
    next(button for button in app.button if button.label == "Save Custom Centralizer").click().run()
    assert not app.exception
    saved = app.session_state["centralizer_config"]["custom_products"][0]
    assert saved["custom_id"] and saved["identification"] == "UI Custom"
    token = "custom:" + saved["custom_id"]
    app.selectbox(key="_centralizer_zone_0_0_product").set_value(token).run()
    app.button(key="_centralizer_execute").click().run()
    assert not app.exception and phase9().result_is_current(app.session_state.to_dict(),catalog)
    app.selectbox(key="_centralizer_custom_choice").set_value(saved["custom_id"]).run()
    next(widget for widget in app.text_input if widget.label == "Description").set_value("Edited UI product")
    next(button for button in app.button if button.label == "Save Custom Centralizer").click().run()
    assert not app.exception
    assert app.session_state["centralizer_config"]["custom_products"][0]["custom_id"] == saved["custom_id"]
    assert not phase9().result_is_current(app.session_state.to_dict(),catalog)
    app.button(key="_centralizer_delete_custom").click().run()
    assert not app.exception
    assert not app.session_state["centralizer_config"]["custom_products"]
    assert app.session_state["centralizer_config"]["zones"][0]["custom_product_id"] == saved["custom_id"]
    assert app.selectbox(key="_centralizer_zone_0_0_product").value == token


def test_custom_manager_duplicate_labels_keep_selected_id(catalog):
    state = configured(catalog,use_custom=True)
    state["centralizer_config"]["custom_products"].append(custom("second",description="Second record"))
    app = ui_app(state)
    app.selectbox(key="_centralizer_custom_choice").set_value("second").run()
    assert app.selectbox(key="_centralizer_custom_choice").value == "second"
    assert next(widget for widget in app.text_input if widget.label == "Description").value == "Second record"


def test_selected_custom_record_list_order_is_not_a_source_change(catalog):
    state = configured(catalog,use_custom=True)
    state["centralizer_config"]["custom_products"].append(custom("second"))
    first = state["centralizer_config"]["zones"][0];first["bottom_md"] = 500.
    state["centralizer_config"]["zones"].append({**first,"top_md":500.,"bottom_md":1000.,"custom_product_id":"second"})
    phase9().execute(state,catalog)
    state["centralizer_config"]["custom_products"].reverse()
    assert phase9().result_is_current(state,catalog)


@pytest.mark.parametrize("job", [job for job in materials_db.JOB_TYPES if adapter.centralizer_applicable(job)])
def test_current_execution_supports_every_applicable_job(catalog,job):
    from cement_chart_model import chart_job_kind
    from placement import hardware_choices, HOST_DESCRIPTIONS
    state = dynamic_state();state.update(audit.chart_fixture(job),job_type=job)
    state["well_geometry"]["td_m"] = 3500.
    if chart_job_kind(job) == "tieback":
        state["placement_config"]["host_row"] = next(iter(hardware_choices(state["hardware_table"],HOST_DESCRIPTIONS)))
    geometry = adapter.to_engine_geometry(state)
    description = {"casing":"Casing","liner":"Liner Shoe","tieback":"Tie Back Liner Shoe"}[geometry["job_type"]]
    row = next(row for row in state["hardware_table"].to_dict("records") if row["Description"] == description)
    record = custom(pipe_size_in=tools.parse_fractional_size(row["Size (in)"]),
                    hole_size_in=geometry["wellbore"]["hole_size"]/adapter.INCH_TO_M,
                    max_od_in=geometry["wellbore"]["hole_size"]/adapter.INCH_TO_M,
                    min_od_in=geometry["wellbore"]["hole_size"]/adapter.INCH_TO_M)
    config = phase9().new_config();config.update(placement_mode="direct",custom_products=[record],
        zones=[dict(top_md=geometry["wellbore"]["string_top"],bottom_md=3000.,density="1/3",
                    target_standoff_pct=70.,product_nr=None,custom_product_id="opaque-one")])
    state["centralizer_config"] = config
    assert phase9().execute(state,catalog)["zones"]
    assert tools.compute_phase_status(state)["phase9"]["level"] == "ok"


@pytest.mark.parametrize("physics",["static","dynamic"])
@pytest.mark.parametrize("mode",["direct","optimize"])
def test_saved_spring_custom_product_executes_through_frozen_engine(catalog,physics,mode):
    state = configured(catalog,physics=physics,mode=mode,use_custom=True)
    state["centralizer_config"]["custom_products"][0].update(kind="spring",bows=6,
        min_od_in=10.,max_od_in=12.25,restoring_force_lbf=1000.,starting_force_lbf=100.,running_force_lbf=50.)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    if physics == "dynamic":
        result = standalone_dynamic(state, catalog)
    elif mode == "optimize":
        result = historical_optimize(state, catalog)
    else:
        result = phase9().execute(state, catalog)
    assert result["zones"][0]["product_kind"] == "spring"


def test_retired_zone_callback_cannot_overwrite_a_surviving_zone(catalog):
    state = configured(catalog)
    state["centralizer_config"]["zones"].append({**state["centralizer_config"]["zones"][0],"top_md":500.})
    old_key = "_centralizer_zone_0_0_top_md"
    state[old_key] = 99.
    with patch.object(phase9().st,"session_state",state):
        phase9()._zones_action("delete",0)
        phase9()._commit("top_md",old_key,0,epoch=0)
    assert state["centralizer_config"]["zones"][0]["top_md"] == 500.


def test_ui_results_show_named_percent_units_not_internal_payload(catalog):
    app = ui_app(configured(catalog))
    app.button(key="_centralizer_execute").click().run()
    assert not app.exception
    frame = app.dataframe[-1].value
    assert list(frame.columns) == ["Zone #", "Computed Density", "Count", "Spacing (m)", "Min Standoff (%)", "Status"]
    zone = app.session_state["_centralizer_result"]["zones"][0]
    assert frame.iloc[0]["Min Standoff (%)"] == zone["achieved_min_stdf"] * 100
    assert frame.iloc[0]["Count"] == len(zone["centralizer_md"])
    assert frame.iloc[0]["Spacing (m)"] == zone["spacing_m"]


def test_deleted_custom_reference_in_one_zone_does_not_break_other_zone_callbacks(catalog):
    state = configured(catalog,use_custom=True)
    state["centralizer_config"]["zones"][0]["bottom_md"] = 500.
    state["centralizer_config"]["zones"].append({**zones_for(catalog)[0],"top_md":500.,"custom_product_id":None})
    state["centralizer_config"]["custom_products"] = []
    app = ui_app(state)
    app.selectbox(key="_centralizer_zone_0_1_product").set_value("official:"+str(zones_for(catalog)[0]["product_nr"])).run()
    assert not app.exception
    assert app.session_state["centralizer_config"]["zones"][0]["custom_product_id"] == "opaque-one"


def test_execute_button_runs_solver_once_and_rerun_never_reexecutes(catalog):
    app = ui_app(configured(catalog))
    with patch.object(adapter,"solve_static",wraps=adapter.solve_static) as call:
        app.button(key="_centralizer_execute").click().run()
        assert not app.exception and call.call_count == 1
        app.run()
        assert not app.exception and call.call_count == 1


@pytest.mark.parametrize("field,value",[("top_md",-1.),("bottom_md",-1.),("target_standoff_pct",101.),("aux",-1.)])
def test_restored_finite_out_of_widget_bounds_draft_remains_editable(catalog,field,value):
    state = configured(catalog)
    state["hardware_table"] = state["hardware_table"].assign(**{"Collapse (psi)":None,"Burst (psi)":None})
    if field=="aux":
        state["fluids_config"]["active"].append("Spacer Ahead")
        state["fluids_config"]["params"]["Spacer Ahead"] = dict(state["fluids_config"]["params"]["Spacer"])
        state["centralizer_config"]["aux_rheology"]["Spacer Ahead"]["300"] = value
        state["lab_qc_params"]["Spacer Ahead"] = {"rheology": {"bhct_down": {
            "selected": True, "readings": {**auxiliary()["Spacer Ahead"], "300": value},
            "gel_10_sec": "", "gel_10_min": ""}}}
    else: state["centralizer_config"]["zones"][0][field] = value
    restored = audit.round_trip(state)
    app = ui_app(restored)
    assert not app.exception
    assert app.session_state["centralizer_config"] == restored["centralizer_config"]
    if field=="aux":
        app.radio(key="_app_mode_key").set_value("phase7").run()
        next(w for w in app.text_input if w.key == lab_widget_key(app, '_rheo_spacer_ahead_bhct_down_300_') and w.label == '300 RPM').set_value("10").run()
        assert not app.exception
        assert app.session_state["lab_qc_params"]["Spacer Ahead"]["rheology"]["bhct_down"]["readings"]["300"] == "10"
        assert app.session_state["centralizer_config"]["aux_rheology"]["Spacer Ahead"]["300"] == value
        return
    app.number_input(key=f"_centralizer_zone_0_0_{field}").set_value(10.).run()
    assert not app.exception and app.radio(key="_app_mode_key").value=="phase9"
    config = app.session_state["centralizer_config"]
    assert config["zones"][0][field] == 10.


@pytest.mark.parametrize('physics', ['static', 'dynamic'])
def test_uat22b_direct_without_target_uses_real_solver_and_never_compares(catalog, physics):
    import centralizer_report as report

    state = configured(catalog, physics=physics, mode='direct')
    config = state['centralizer_config']
    if physics == 'dynamic':
        assert_operational_dynamic_rejected(state, catalog)
    solve = standalone_dynamic if physics == 'dynamic' else phase9().execute
    with_target = solve(state, catalog)
    config['zones'][0]['target_standoff_pct'] = None
    assert not phase9().result_is_current(state, catalog)
    result = solve(state, catalog)
    row = result['zones'][0]
    assert row['target'] is None and row['meets_target'] is None
    assert row['min_stdf'] == with_target['zones'][0]['min_stdf']
    for name in ('centralizer_md', 'tension_force', 'normal_force', 'stdf_at', 'between_stdf'):
        assert result['profile'][name] == with_target['profile'][name]
    if physics == 'static':
        assert report.prepare_report(state)['warning'] is False
    else:
        assert report.prepare_report(state)['current'] is False


def test_uat22b_auto_open_hole_seed_permits_sparser_design(catalog):
    state = configured(catalog, mode='optimize')
    config = state['centralizer_config']
    product = config['zones'][0]['product_nr']
    generated = phase9().auto_populate(state)
    assert generated[-1]['top_md'] == 500.
    for zone in generated:
        zone.update(product_nr=product, target_standoff_pct=0.1)
    config['zones'] = generated
    result = historical_optimize(state, catalog)
    sparse = result['zones'][-1]
    assert sparse['meets_target'] is True
    assert sparse['density_computed'] == '1/4'
    generated[-1]['density'] = '1/1'
    dense = historical_optimize(state, catalog)['zones'][-1]
    assert dense['meets_target'] is True and dense['count'] > sparse['count']


@pytest.mark.parametrize('kind', ['casing', 'liner', 'tieback'])
@pytest.mark.parametrize('physics', ['static', 'dynamic'])
@pytest.mark.parametrize('mode', ['direct', 'optimize'])
def test_uat22b_placed_mds_counts_spacing_and_minimum_are_engine_results(catalog, kind, physics, mode):
    state = configured(catalog, kind, physics, mode, use_custom=True)
    config = state['centralizer_config']
    original = config['zones'][0]
    config['zones'] = [{**original, 'top_md': a, 'bottom_md': b} for a, b in
                       [(original['top_md'], 600.), (600., 764.), (801., original['bottom_md'])]]
    # Use different user densities without altering physical fixtures.
    for zone, density in zip(config['zones'], ['1/4', '1/3', '1/1']):
        zone['density'] = density
        if mode == 'direct':
            zone['target_standoff_pct'] = None
    before = pickle.dumps(config)
    if physics == 'dynamic':
        assert_operational_dynamic_rejected(state, catalog)
    solve = (standalone_dynamic if physics == 'dynamic' else
             historical_optimize if mode == 'optimize' else phase9().execute)
    result = solve(state, catalog)
    profile = result['profile']
    rows = result['zones']
    joint = adapter.to_engine_geometry(state)['casing']['joint_length']
    assert sum(row['count'] for row in rows) == len(profile['centralizer_md'])
    assert sorted((md for row in rows for md in row['centralizer_md']), reverse=True) == profile['centralizer_md']
    for i, (zone, row) in enumerate(zip(config['zones'], rows)):
        assert row['custom_product_id'] == original['custom_product_id']
        assert row['count'] == len(row['centralizer_md'])
        assert row['achieved_min_stdf'] == profile['zones_min'][i]['min_stdf']
        if mode == 'direct':
            from fractions import Fraction
            assert row['density_computed'] == zone['density']
            assert row['spacing_m'] == (1 / Fraction(zone['density'])) * joint
            assert row['meets_target'] is None
        else:
            assert row['spacing_m'] == profile['zones'][i]['spacing_m']
            assert row['centralizer_md'] == [round(md, 6) for md in profile['zones'][i]['centralizer_md']]
    assert pickle.dumps(config) == before


@pytest.mark.parametrize('physics', ['static', 'dynamic'])
def test_uat22b_auto_draft_needs_user_target_and_failed_execute_is_stale(catalog, physics):
    state = configured(catalog)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    phase9().execute(state, catalog)
    config = state['centralizer_config']
    product = config['zones'][0]['product_nr']
    generated = phase9().auto_populate(state)
    assert all(z['density'] == '1/4' and z['target_standoff_pct'] is None for z in generated)
    config['placement_mode'] = 'optimize'
    assert not phase9().result_is_current(state, catalog)
    plan = config['optimize_plan']['regions'][0]
    with patch('agco_runtime.run_optimize', side_effect=AssertionError('Engine called on unfinished design')):
        plan['product'] = {'source': 'official', 'nr': product}
        with pytest.raises(ValueError, match='target'):
            phase9().execute(state, catalog)
        plan.update(product=None, target_standoff_pct=25.)
        with pytest.raises(ValueError, match='Select each product'):
            phase9().execute(state, catalog)
    assert '_centralizer_result' not in state and '_centralizer_signature' not in state
    for zone in generated:
        zone.update(product_nr=product, target_standoff_pct=25.)
    config['zones'] = generated
    result = historical_optimize(state, catalog)
    assert result['mode'] == 'optimize' and result['zones']


def test_uat22b_direct_and_optimize_ui_preserve_legacy_seed_and_optional_target(catalog):
    state = configured(catalog)
    zone = state['centralizer_config']['zones'][0]
    zone.update(density='1/1', target_standoff_pct=None)
    original = pickle.dumps(state['centralizer_config']['zones'])
    app = ui_app(state)
    assert app.selectbox(key='_centralizer_zone_0_0_density').value == '1/1'
    app.button(key='_centralizer_execute').click().run()
    assert not app.exception and app.dataframe[-1].value.iloc[0]['Status'] == 'Not Assessed'
    assert not any('Required target' in warning.value for warning in app.warning)
    app.radio(key='_centralizer_placement').set_value('optimize').run()
    assert not app.exception
    assert not [box for box in app.selectbox if box.label.startswith('Centralizer Density')]
    assert not any(m.value == '**Zone 1**' for m in app.markdown)
    assert app.button(key='_centralizer_optimize').disabled
    assert next(box for box in app.selectbox if box.label == "Centralizer").value is None
    assert pickle.dumps(app.session_state['centralizer_config']['zones']) == original
    assert not any(b.key == '_centralizer_execute' for b in app.button)
    assert '_centralizer_result' not in app.session_state
    app.radio(key='_centralizer_placement').set_value('direct').run()
    assert next(box for box in app.selectbox if box.label.startswith('Centralizer Density')).value == '1/1'
    assert not any(button.key == '_centralizer_auto_zones' for button in app.button)
    assert pickle.dumps(app.session_state['centralizer_config']['zones']) == original


def test_uat22b_short_unassessed_zone_does_not_report_engine_sentinel(catalog):
    import centralizer_report as report

    state = configured(catalog)
    zone = state['centralizer_config']['zones'][0]
    zone['target_standoff_pct'] = None
    state['centralizer_config']['zones'] = [{**zone, 'top_md': a, 'bottom_md': b} for a, b in
                                           [(0., 475.), (475., 475.01), (700., 1000.)]]
    result = phase9().execute(state, catalog)
    row = result['zones'][1]
    assert result['profile']['zones_min'][1]['min_stdf'] == 2.0  # The frozen empty-window sentinel.
    assert row['centralizer_md'] == [] and row['count'] == 0
    assert row['min_stdf'] is row['min_depth'] is row['achieved_min_stdf'] is row['meets_target'] is None
    with pytest.raises(ValueError, match='Word requires an evaluated minimum'):
        report.prepare_report(state)


@pytest.mark.parametrize('kind', ['casing', 'liner', 'tieback'])
@pytest.mark.parametrize('physics', ['static', 'dynamic'])
@pytest.mark.parametrize('mode', ['direct', 'optimize'])
def test_uat22c_installation_schedule_from_one_current_result(catalog, kind, physics, mode):
    state = configured(catalog, kind, "static", mode, use_custom=physics == 'dynamic')
    zones = state['centralizer_config']['zones']
    zone = zones[0]
    zones[:] = [{**zone, 'top_md': top, 'bottom_md': bottom}
                for top, bottom in ((zone['top_md'], 600.), (600., 764.), (801., zone['bottom_md']))]
    if mode == 'direct':
        for zone in zones:
            zone['target_standoff_pct'] = None
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    if mode == "optimize":
        legacy = historical_optimize(state, catalog)
        assert legacy["profile"]["centralizer_md"] and not phase9().result_is_current(state, catalog)
        plan_state = _agco_app_state()
        state["centralizer_config"]["custom_products"] = plan_state["centralizer_config"]["custom_products"]
        geometry = adapter.to_engine_geometry(state)
        od = geometry["casing"]["od"] / adapter.INCH_TO_M
        hole = min(geometry["wellbore"]["hole_size"], geometry["wellbore"]["prev_casing_id"]) / adapter.INCH_TO_M
        selected = state["centralizer_config"]["custom_products"][0]
        selected.update(pipe_size_in=od, hole_size_in=hole, max_od_in=hole - .02, min_od_in=hole - .02)
        state["centralizer_config"]["optimize_plan"] = plan_state["centralizer_config"]["optimize_plan"]
        state["centralizer_config"]["optimize_plan"]["regions"][0]["target_standoff_pct"] = 1.
    app = ui_app(state)
    assert not any(item.label == 'Installation Positions' for item in app.expander)
    app.button(key='_centralizer_execute' if mode == 'direct' else '_centralizer_optimize').click().run()
    assert not app.exception and not app.error
    result = app.session_state['_centralizer_result']
    assert phase9().result_is_current(app.session_state.to_dict(), catalog)
    whole_string = result['profile']['centralizer_md']
    assert whole_string
    if mode == 'direct':
        assert len(whole_string) > 10
    matching = [item for item in app.expander if item.label == 'Installation Positions']
    assert len(matching) == 1
    disclosure = matching[0]
    assert not disclosure.proto.expanded
    assert not disclosure.get('dataframe')
    installation = disclosure.get('table')[0].value
    expected = [(index, number, md) for index, zone in enumerate(result['zones'], 1)
                for number, md in enumerate(zone['centralizer_md'], 1)]
    assert list(installation.columns) == ['Zone #', 'Centralizer #', 'Installation MD (m)']
    assert list(installation.itertuples(index=False, name=None)) == expected
    for index, zone in enumerate(result['zones'], 1):
        assert len(installation.loc[installation['Zone #'] == index]) == zone['count']
    assert len(installation) == len(whole_string) == sum(zone['count'] for zone in result['zones'])
    assert sorted(installation['Installation MD (m)']) == sorted(whole_string)
    summary = next(table.value for table in app.dataframe if 'Computed Density' in table.value.columns)
    details = [] if mode == 'direct' else ['Top MD (m)', 'Bottom MD (m)', 'Product', 'Kind']
    assert list(summary.columns) == ['Zone #', *details, 'Computed Density', 'Count', 'Spacing (m)', 'Min Standoff (%)', 'Status']
    for index, zone in enumerate(result['zones']):
        row = summary.iloc[index]
        assert row['Count'] == zone['count'] and row['Computed Density'] == zone['density_computed']
        if zone['spacing_m'] is None:
            assert pd.isna(row['Spacing (m)']) and zone['count'] == 0
        else:
            assert row['Spacing (m)'] == zone['spacing_m']
        if zone['achieved_min_stdf'] is None:
            assert pd.isna(row['Min Standoff (%)']) and row['Status'] == 'Not Assessed'
        else:
            assert row['Min Standoff (%)'] == zone['achieved_min_stdf'] * 100
            if mode == 'direct':
                assert row['Status'] == 'Not Assessed'
            else:
                assert row['Status'] == ('Target Achieved' if zone['meets_target'] else 'Target Not Achieved')
    assert [(m.label, m.value) for m in app.metric if m.label == 'Total Centralizers'] == [('Total Centralizers',str(len(whole_string)))]


def test_uat22c_schedule_reruns_navigation_and_failed_execute(catalog):
    from contextlib import ExitStack
    import centralizer_report

    app = ui_app(configured(catalog))
    with patch.object(adapter, 'solve_static', wraps=adapter.solve_static) as explicit:
        app.button(key='_centralizer_execute').click().run()
        assert explicit.call_count == 1
    signature = app.session_state['_centralizer_signature']
    config = pickle.dumps(app.session_state['centralizer_config'])
    result = pickle.dumps(app.session_state['_centralizer_result'])
    with ExitStack() as guards:
        for module, names in ((adapter, ('solve_static', 'solve_dynamic')),
                              (adapter.centralizer_engine, ('compute_standoff_profile', 'optimize_placement', 'place_zone_centralizers')),
                              (centralizer_report, ('render_chart_png',))):
            for name in names:
                guards.enter_context(patch.object(module, name, side_effect=AssertionError(f'Implicit {name}')))
        app.run()
        assert any(item.label == 'Installation Positions' for item in app.expander)
        app.radio(key='_app_mode_key').set_value('phase1').run()
        assert not any(item.label == 'Installation Positions' for item in app.expander)
        app.radio(key='_app_mode_key').set_value('phase9').run()
        assert not app.exception
        assert any(item.label == 'Installation Positions' for item in app.expander)
        assert app.session_state['_centralizer_signature'] == signature
        assert pickle.dumps(app.session_state['_centralizer_result']) == result
        assert pickle.dumps(app.session_state['centralizer_config']) == config
        app.selectbox(key='_centralizer_zone_0_0_product').set_value(None).run()
        assert not any(item.label == 'Installation Positions' for item in app.expander)
        app.button(key='_centralizer_execute').click().run()
        assert not app.exception
        assert any('select exactly one' in item.value for item in app.error)
        assert not any(item.label == 'Installation Positions' for item in app.expander)
        assert '_centralizer_result' not in app.session_state and '_centralizer_signature' not in app.session_state


@pytest.mark.parametrize('edit', ['top', 'density', 'target', 'product', 'volume', 'trajectory', 'mode', 'restore'])
def test_uat22c_schedule_disappears_on_source_edit_or_restore(catalog, edit):
    state = configured(catalog, use_custom=True)
    state['hardware_table'] = state['hardware_table'].assign(**{'Collapse (psi)': None, 'Burst (psi)': None})
    app = ui_app(state)
    app.button(key='_centralizer_execute').click().run()
    assert any(item.label == 'Installation Positions' for item in app.expander)
    if edit == 'top':
        app.number_input(key='_centralizer_zone_0_0_top_md').set_value(10.).run()
    elif edit == 'density':
        app.selectbox(key='_centralizer_zone_0_0_density').set_value('1/1').run()
    elif edit == 'target':
        app.number_input(key='_centralizer_zone_0_0_target_standoff_pct').set_value(72.).run()
    elif edit == 'product':
        app.selectbox(key='_centralizer_zone_0_0_product').set_value('official:' + str(zones_for(catalog)[0]['product_nr'])).run()
    elif edit == 'volume':
        app.session_state['fluids_config']['params']['Tail']['volume'] += 1.
        app.run()
    elif edit == 'trajectory':
        app.session_state['well_geometry']['td_m'] += 1.
        app.run()
    elif edit == 'mode':
        app.radio(key='_centralizer_placement').set_value('optimize').run()
    else:
        restored = audit.round_trip(app.session_state.to_dict())
        assert '_centralizer_result' not in restored and '_centralizer_signature' not in restored
        app = ui_app(restored)
    assert not app.exception
    assert not any(item.label == 'Installation Positions' for item in app.expander)
    assert not any('Current Centralizer calculation complete' in item.value for item in app.success)


@pytest.mark.parametrize('fault', ['count', 'missing', 'same-set-different-multiset', 'nonfinite', 'profile'])
def test_uat22c_inconsistent_installation_receipt_fails_closed(catalog, fault):
    state = configured(catalog)
    result = phase9().execute(state, catalog)
    zone = result['zones'][0]
    if fault == 'count':
        zone['count'] += 1
    elif fault == 'missing':
        del zone['centralizer_md']
    elif fault == 'same-set-different-multiset':
        mds, whole = zone['centralizer_md'], result['profile']['centralizer_md']
        a, b = mds[:2]
        assert len(set(mds)) == len(mds) and set(mds) == set(whole)
        mds[-2:] = [a, a]
        whole[-2:] = [b, b]
        assert set(mds) == set(whole) and len(mds) == len(whole)
    elif fault == 'nonfinite':
        zone['centralizer_md'][0] = float('nan')
    else:
        del result['profile']['centralizer_md']
    assert phase9().result_is_current(state, catalog)
    saved = pickle.dumps(state['centralizer_config'])
    receipt = pickle.dumps(result)
    app = ui_app(state)
    assert not app.exception
    assert any('result could not be verified' in item.value for item in app.error)
    assert not any(item.label == 'Installation Positions' for item in app.expander)
    assert pickle.dumps(app.session_state['centralizer_config']) == saved
    assert pickle.dumps(app.session_state['_centralizer_result']) == receipt


def test_uat22c_empty_zone_has_no_synthetic_installation_or_minimum(catalog):
    state = configured(catalog)
    zone = state['centralizer_config']['zones'][0]
    state['centralizer_config']['zones'] = [{**zone, 'top_md': top, 'bottom_md': bottom, 'target_standoff_pct': None}
                                           for top, bottom in ((0., 475.), (475., 475.01), (700., 1000.))]
    app = ui_app(state)
    app.button(key='_centralizer_execute').click().run()
    assert not app.exception and not app.error
    result = app.session_state['_centralizer_result']
    assert result['zones'][1]['count'] == 0 and result['zones'][1]['centralizer_md'] == []
    assert result['zones'][1]['achieved_min_stdf'] is None
    summary = next(table.value for table in app.dataframe if 'Computed Density' in table.value.columns)
    assert pd.isna(summary['Min Standoff (%)'].iloc[1]) and summary['Status'].iloc[1] == 'Not Assessed'
    schedule = next(item for item in app.expander if item.label == 'Installation Positions').get('table')[0].value
    assert set(schedule['Zone #']) == {1, 3}
    assert len(schedule) == len(result['profile']['centralizer_md'])


def test_uat22c_target_miss_warning_stays_outside_installation_disclosure(catalog):
    state = configured(catalog)
    state['well_geometry'] = {'version': 1, 'type': 'Directional', 'survey': pd.DataFrame(
        [[0., 0., 0.], [450., 65., 30.], [1200., 85., 80.]], columns=['MD', 'Deviation', 'Azimuth'])}
    state['centralizer_config']['zones'][0]['target_standoff_pct'] = 100.
    legacy = adapter.solve_static(state, state['centralizer_config']['zones'], catalog, mode='optimize')
    assert legacy['zones'][0]['meets_target'] is False
    app = ui_app(state)
    app.button(key='_centralizer_execute').click().run()
    assert not app.exception and not app.error
    disclosure = next(item for item in app.expander if item.label == 'Installation Positions')
    assert not disclosure.proto.expanded and not disclosure.get('warning')
    assert any('Required target standoff was not achieved' in warning.value for warning in app.warning)
    summary = next(table.value for table in app.dataframe if 'Computed Density' in table.value.columns)
    assert summary['Status'].iloc[0] == 'Target Not Achieved'


def test_typo02c_two_zone_control_keys_labels_and_source_isolation(catalog):
    state = configured(catalog)
    first = deepcopy(state['centralizer_config']['zones'][0])
    midpoint = (first['top_md'] + first['bottom_md']) / 2
    second = {**first, 'top_md': midpoint, 'density': '1/2', 'target_standoff_pct': 71.}
    second['product_nr'] = next(p['nr'] for p in adapter.filter_official_products(catalog, 9.625)
                                if p['nr'] != first['product_nr'])
    first.update(bottom_md=midpoint, target_standoff_pct=69.)
    state['centralizer_config']['zones'] = [first, second]
    app = ui_app(state)
    for index in (0, 1):
        assert sum(f'>Zone {index + 1}</h4>' in m.value for m in app.markdown) == 1
        for field, label in (('top_md', 'Top MD (m)'), ('bottom_md', 'Bottom MD (m)'),
                             ('target_standoff_pct', 'Target Standoff (%)')):
            widgets = [w for w in app.number_input if w.key == f'_centralizer_zone_0_{index}_{field}']
            assert len(widgets) == 1 and widgets[0].label == label
        assert app.selectbox(key=f'_centralizer_zone_0_{index}_density').label == 'Centralizer Density'
        assert app.selectbox(key=f'_centralizer_zone_0_{index}_product').label == 'Centralizer'
    assert len([e for e in app.expander if e.label == 'Centralizer Specifications']) == 2
    app.number_input(key='_centralizer_zone_0_0_bottom_md').set_value(midpoint - 1).run()
    assert not app.exception
    assert app.session_state['centralizer_config']['zones'][0]['bottom_md'] == midpoint - 1
    assert app.session_state['centralizer_config']['zones'][1] == second
    app.number_input(key='_centralizer_zone_0_1_target_standoff_pct').set_value(72.).run()
    assert app.session_state['centralizer_config']['zones'][0]['target_standoff_pct'] == 69.
    assert app.session_state['centralizer_config']['zones'][1]['target_standoff_pct'] == 72.


def test_b6_applicable_current_and_stale_caption_are_not_na(catalog):
    app=ui_app(configured(catalog))
    assert app.radio(key='_app_mode_key').proto.captions[6]=='⚠️ Needs Review'
    app.button(key='_centralizer_execute').click().run()
    assert tools.compute_phase_status(app.session_state)['phase9']['level']=='ok'
    assert app.radio(key='_app_mode_key').proto.captions[6]=='✅ Complete'
    next(w for w in app.number_input if w.label=='Bottom MD (m)').set_value(2999.).run()
    assert tools.compute_phase_status(app.session_state)['phase9']['level']=='warning'
    assert app.radio(key='_app_mode_key').proto.captions[6]=='⚠️ Needs Review'


def _agco_app_state(mode="single", target=25.):
    from test_uat_round9c_fluid_snapshot import fluid_state

    state = fluid_state(**{"Displacement Fluid": 50., "Tail": 20.})
    cfg = phase9().new_config()
    cfg["custom_products"] = [custom("shallow"), custom("deep", max_od_in=11.5, min_od_in=11.5)]
    entries = [{"product": {"source": "custom", "custom_product_id": "shallow"},
                "target_standoff_pct": target}]
    if mode == "dual":
        entries.append({"product": {"source": "custom", "custom_product_id": "deep"},
                        "target_standoff_pct": 30.})
    cfg["optimize_plan"] = {"mode": mode, "regions": entries}
    state["centralizer_config"] = cfg
    return state


@pytest.mark.parametrize("mode", ["single", "dual"])
def test_agco_phase9_executes_layered_native_design_and_reports(mode, monkeypatch):
    from centralizer_report import prepare_report, render_chart_png

    state = _agco_app_state(mode)
    def forbidden(*args, **kwargs):
        pytest.fail("Legacy Optimize used")
    monkeypatch.setattr(adapter, "solve_static", forbidden)
    result = phase9().execute(state)
    assert result["status"] == "ACHIEVED" and phase9().result_is_current(state)
    assert state["centralizer_config"]["zones"] == []
    ids = {zone["custom_product_id"] for zone in result["zones"]}
    assert ids == ({"shallow", "deep"} if mode == "dual" else {"shallow"})
    assert sum(result["region_counts"]) == len(result["profile"]["centralizer_md"])
    assert sorted(result["region_rows"][i]["target"] for i in range(2)) == [0.25, 0.30 if mode == "dual" else 0.25]
    prepared = prepare_report(state)
    assert prepared["view"]["n_rigid"] == prepared["view"]["n_cent"] == sum(result["product_counts"].values())
    assert render_chart_png(prepared).startswith(bytes.fromhex("89504e470d0a1a0a"))
    result["zones"][0]["count"] += 1
    assert not phase9().result_is_current(state)
    assert prepare_report(state) == {"applicable": True, "current": False, "analysis": None,
                                     "view": None, "source": None, "warning": True}


def test_agco_v1_restore_view_does_not_infer_selection():
    import test_audit_regressions as audit
    from copy import deepcopy

    state = _agco_app_state()
    cfg = state["centralizer_config"]
    cfg.pop("optimize_plan")
    cfg.pop("legacy_optimize_zones")
    cfg["version"] = 1
    cfg["zones"] = [{"top_md": 1., "bottom_md": 25., "density": "1/4",
                     "custom_product_id": "shallow", "target_standoff_pct": 55.}]
    for column in ("Grade", "Collapse (psi)", "Burst (psi)"):
        state["hardware_table"][column] = None
    restored = audit.round_trip(state)
    assert restored["centralizer_config"] == cfg
    app = ui_app(restored)
    assert not app.exception
    assert app.session_state["centralizer_config"] == cfg
    assert next(b for b in app.button if b.label == "Optimize Placement").disabled
    assert not any(b.label == "Add Zone" for b in app.button)
    assert next(x for x in app.selectbox if x.label == "Centralizer").value is None
    with pytest.raises(ValueError, match="Select each product"):
        phase9().execute(restored)
    migrated = restored["centralizer_config"]
    assert migrated["version"] == 2 and migrated["legacy_optimize_zones"] == cfg["zones"]
    assert migrated["zones"] == [] and migrated["custom_products"] == cfg["custom_products"]
    assert "_centralizer_result" not in restored
    mixed = deepcopy(state)
    mixed["centralizer_config"]["optimize_plan"] = migrated["optimize_plan"]
    with pytest.raises(ValueError, match="fields do not match"):
        audit.round_trip(mixed)


def test_agco_miss_is_advisory_and_source_edit_retires_diagnostic():
    import pandas as pd
    from centralizer_report import prepare_report

    state = _agco_app_state(target=100.)
    state["centralizer_config"]["custom_products"][0].update(max_od_in=9.9, min_od_in=9.9)
    state["well_geometry"] = {"type": "Directional", "survey": pd.DataFrame(
        {"MD": [0., 250., 800., 1200.], "Deviation": [0., 20., 60., 70.],
         "Azimuth": [0., 15., 30., 50.]})}
    result = phase9().execute(state)
    assert result["status"] == "TARGET_NOT_ACHIEVED"
    assert result["positions"] and any(row["deficit"] > 0 for row in result["regions"])
    assert not phase9().result_is_current(state) and prepare_report(state)["analysis"] is None
    assert "_centralizer_result" not in state
    state["centralizer_config"]["optimize_plan"]["regions"][0]["target_standoff_pct"] = None
    with pytest.raises(ValueError, match="Select each product"):
        phase9().execute(state)
    assert "_centralizer_diagnostic" not in state


def test_uat27_a_labels_preserve_order_identity_and_distinguish_zero_missing_and_duplicates(catalog):
    import phase_9_centralizer as p9
    from copy import deepcopy
    for kind in ("casing", "liner", "tieback"):
        state = configured(catalog, kind=kind, use_custom=True)
        _, _, pipe, _ = adapter.geometry_for_zones(state)
        candidates = p9.product_candidates(catalog, state["centralizer_config"]["custom_products"], pipe)
        before = pickle.dumps(candidates)
        labels = p9.product_option_labels(candidates)
        expected = [(f"official:{c['product_nr']}" if c["product_nr"] is not None
                     else f"custom:{c['custom_product_id']}") for c in candidates]
        assert list(labels) == expected
        assert len(set(labels.values())) == len(labels)
        assert pickle.dumps(candidates) == before
    sample = deepcopy(candidates[0])
    rows = []
    for number, force in enumerate((0., None, 650.125, 650.125, 650.4), 1):
        row = deepcopy(sample)
        row.update(product_nr=number, custom_product_id=None)
        row["product"].update(manufacturer="Synthetic", kind="spring", restoring_force_lbf=force)
        rows.append(row)
    custom_row = deepcopy(rows[2])
    custom_row.update(product_nr=None, custom_product_id="custom-proof")
    rows.append(custom_row)
    labels = p9.product_option_labels(rows)
    assert labels["official:1"] == "Synthetic – Spring – 0 lbf"
    assert labels["official:2"] == "Synthetic – Spring – —"
    assert labels["official:3"] == "Synthetic – Spring – 650 lbf [official:3]"
    assert labels["official:4"] == "Synthetic – Spring – 650 lbf [official:4]"
    assert labels["official:5"] == "Synthetic – Spring – 650 lbf [official:5]"
    assert labels["custom:custom-proof"] == "Synthetic – Spring – 650 lbf [Custom]"


def test_uat28_f_strict_display_inverse_rejects_mutation_and_preserves_older_layers():
    import hashlib
    import subprocess
    from pathlib import Path
    from tests.hpna03c_compatibility import before_uat28_h, before_uat28_f, UAT28_F_PARENT, UAT28_F_PHASE9_PINS, before_gux_r4
    name='phase_9_centralizer.py';source=before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name);parent=subprocess.check_output(['git','show',f'{UAT28_F_PARENT}:{name}'])
    assert hashlib.sha256(parent).hexdigest()==UAT28_F_PHASE9_PINS[0]
    assert before_uat28_f(source,name)==parent
    assert before_gux_r4(parent,name)
    for bad in (parent,source[:-1],source+b'# unauthorized\n',bytes([source[0]^1])+source[1:]):
        assert bad!=source
        with pytest.raises(AssertionError):before_uat28_f(bad,name)
    with pytest.raises(AssertionError):before_gux_r4(parent+b'# unauthorized\n',name)
    raw=Path('phase_7_lab.py').read_bytes();assert before_uat28_f(raw,'phase_7_lab.py')==raw


@pytest.mark.parametrize('mode',['direct','single','dual'])
def test_uat28_f_native_fixture_and_exact_current_result_projection(mode,catalog,tmp_path):
    from pathlib import Path
    import os
    from test_uat_round10c_integration import save_project
    state=configured(catalog) if mode=='direct' else _agco_app_state(mode)
    for column in ('Grade','Collapse (psi)','Burst (psi)'):state['hardware_table'][column]=None
    app=ui_app(state)
    assert '_centralizer_result' not in app.session_state
    folder=Path(os.environ.get('UAT28_F_NATIVE_EVIDENCE',tmp_path));folder.mkdir(parents=True,exist_ok=True)
    (folder/f'native-{mode}.json').write_bytes(save_project(app))
    key='_centralizer_execute' if mode=='direct' else '_centralizer_optimize'
    app.button(key=key).click().run();assert not app.exception
    result=app.session_state['_centralizer_result'];assert phase9().result_is_current(app.session_state)
    assert next(m for m in app.metric if m.label=='Total Centralizers').value==str(len(result['profile']['centralizer_md']))
    frame=next(w for w in app.dataframe if 'Computed Density' in w.value.columns)
    for row,zone in zip(frame.value.to_dict('records'),result['zones']):
        assert row['Count']==zone['count'] and row['Computed Density']==zone['density_computed']
        assert row['Min Standoff (%)']==(None if zone['achieved_min_stdf'] is None else zone['achieved_min_stdf']*100)
    assert len(next(e for e in app.expander if e.label=='Installation Positions').get('table')[0].value)==len(result['profile']['centralizer_md'])


def test_uat29_a_full_catalog_labels_and_custom_identity(catalog):
    from collections import Counter
    from decimal import Decimal, ROUND_HALF_UP
    import phase_9_centralizer as p9
    rows = [{"product_nr": p["nr"], "custom_product_id": None, "product": p} for p in catalog]
    before = pickle.dumps(catalog)
    labels = p9.catalog_option_labels(rows)
    assert len(labels) == len(catalog) == 4692
    assert list(labels) == [f"official:{p['nr']}" for p in catalog]
    def fixed(value, places):
        return "—" if value is None else format(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP), f".{places}f")
    bases = {f"official:{p['nr']}": " – ".join([p['manufacturer'],p['kind'].capitalize(),
        "—" if p.get('restoring_force_lbf') is None else fixed(p['restoring_force_lbf'],0)+' lbf',
        *[fixed(p.get(k),3) for k in ('pipe_size_in','hole_size_in','max_od_in','min_od_in')]]) for p in catalog}
    counts = Counter(bases.values())
    identified = {f"official:{p['nr']}": bases[f"official:{p['nr']}"] + (' – '+p['identification'] if counts[bases[f"official:{p['nr']}"]]>1 else '') for p in catalog}
    remaining = Counter(identified.values())
    for p in catalog:
        token=f"official:{p['nr']}"
        assert labels[token] == identified[token] + (f" – Catalog No. {p['nr']}" if remaining[identified[token]]>1 else '')
    assert len(set(labels.values())) == 4692
    assert labels['official:3432'] == 'CaseTech – Rigid – 0 lbf – 9.625 – 11.500 – 11.250 – 9.875 – CT_3F09881125R508C'
    assert labels['official:850'].endswith(' – Catalog No. 850')
    assert labels['official:851'].endswith(' – Catalog No. 851')
    assert all('official:' not in v and 'OFFICIAL-CENT-' not in v for v in labels.values())
    assert pickle.dumps(catalog) == before
    for size in {p['pipe_size_in'] for p in catalog}:
        candidates=p9.product_candidates(catalog,[],size)
        subset=p9.catalog_option_labels(candidates)
        assert list(subset)==[f"official:{p['nr']}" for p in catalog if p['pipe_size_in']==size]
        assert len(set(subset.values()))==len(subset)
    custom=[]
    for i,force in enumerate((0.,None,650.125,650.125)):
        product=deepcopy(catalog[0]);product.update(manufacturer='Synthetic',kind='spring',restoring_force_lbf=force,identification='Same measured product')
        custom.append({'product_nr':None,'custom_product_id':f'opaque-{i}','product':product})
    projected=p9.catalog_option_labels(custom)
    assert '0 lbf' in projected['custom:opaque-0'] and ' – — – ' in projected['custom:opaque-1']
    assert projected['custom:opaque-2'].endswith(' – Custom 3') and projected['custom:opaque-3'].endswith(' – Custom 4')
    assert len(set(projected.values()))==4 and all('opaque-' not in v and '[Custom]' in v for v in projected.values())
    assert set(p9.catalog_option_labels(list(reversed(custom))))==set(projected)


def test_uat29_a_strict_outer_inverse_fixed_parent_and_mutation_negatives():
    from pathlib import Path
    import subprocess,hashlib
    from tests.hpna03c_compatibility import before_uat29_a,UAT29_A_REVERSE,UAT29_A_BASE
    for name,(parent_pin,candidate_pin,_) in UAT29_A_REVERSE.items():
        current=Path(name).read_bytes();parent=subprocess.check_output(['git','show',UAT29_A_BASE+':'+name])
        assert hashlib.sha256(parent).hexdigest()==parent_pin
        assert hashlib.sha256(current).hexdigest()==candidate_pin
        assert before_uat29_a(current,name)==parent
        for bad in (bytes([current[0]^1])+current[1:],current+b'\n# unapproved\n',current[:-1]):
            with pytest.raises(AssertionError):before_uat29_a(bad,name)
    untouched=Path('master_template.docx').read_bytes()
    assert before_uat29_a(untouched,'master_template.docx')==untouched


@pytest.mark.parametrize('mode',['direct','single','dual'])
def test_uat30_a_directional_real_routes_equivalent_payload_and_raw_snapshot(mode,catalog,tmp_path):
    import os
    from pathlib import Path
    import agco_runtime
    from test_uat_round9h_integration import directional
    from test_uat_round9b_geometry import split_active
    from test_uat_round10c_integration import save_project
    state=_agco_app_state('dual' if mode=='dual' else 'single');directional(state)
    split_active(state,**{'Weight (ppf)':52.});state['hardware_table'].at[0,'Weight (ppf)']=47.
    cfg=state['centralizer_config']
    if mode=='direct':
        cfg['placement_mode']='direct';cfg['zones']=[dict(top_md=0.,bottom_md=1000.,density='1/3',target_standoff_pct=25.,product_nr=None,custom_product_id='shallow')]
    for column in ('Grade','Collapse (psi)','Burst (psi)'):state['hardware_table'][column]=None
    original=state['hardware_table'].copy(deep=True)
    uniform=deepcopy(state);uniform['hardware_table'].loc[uniform['hardware_table']['Description']=='Casing','Weight (ppf)']=50.
    assert adapter.to_engine_geometry(state)==adapter.to_engine_geometry(uniform)
    folder=Path(os.environ.get('UAT30_NATIVE_EVIDENCE',tmp_path));folder.mkdir(parents=True,exist_ok=True)
    app=ui_app(state);(folder/f'native-{mode}.json').write_bytes(save_project(app))
    key='_centralizer_execute' if mode=='direct' else '_centralizer_optimize'
    app.button(key=key).click().run(timeout=120);assert not app.exception and not app.error
    live=app.session_state.to_dict();assert phase9().result_is_current(live)
    result=live['_centralizer_result'];control=phase9().execute(uniform,catalog)
    assert result['profile']==control['profile'] and result['zones']==control['zones']
    pd.testing.assert_frame_equal(live['hardware_table'],original)
    if mode!='direct':
        plan,_=phase9()._optimize_source(live,live['centralizer_config']);a=agco_runtime._request(live,plan,cfg['custom_products']);b=agco_runtime._request(uniform,plan,cfg['custom_products'])
        assert a['binding']==b['binding'] and a['native']['state']['hardware_table']!=b['native']['state']['hardware_table']
    else:assert phase9().source_signature(live,catalog)==phase9().source_signature(uniform,catalog)
    live['hardware_table'].at[1,'Weight (ppf)']=53.
    assert not phase9().result_is_current(live,catalog)
    (folder/f'{mode}-result.json').write_text(json.dumps(result,allow_nan=False,indent=2))
