from test_audit_regressions import legacy_lab_button
from test_audit_regressions import lab_widget_key, keyed_lab_widget
"""Round 12A-2: Diesel uses shared rheology, never the cement-lab pipeline."""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

import engineering_tools as et
import materials_db as db
import phase_7_lab as lab
import project_state as ps
import rheology
from project_io import decode_project, replace_project_state
import test_audit_regressions as audit
from test_uat_round12a1_diesel_foundation import project as operational_project, mark_document, assert_no_document


CASE = audit.AuditRegressions()


def qc_source():
    rows = {key: rheology.new_rheology_dataset() for key, _ in rheology.RHEOLOGY_DATASETS}
    for key in ("surface_down", "bhct_down"):
        rows[key] = deepcopy(audit.rheology_fixture()["surface_down"])
    return {"rheology": rows}


def project(mud="OBM", active=True):
    state = operational_project(mud, active)
    state["bhct"] = 150.
    state["lab_qc_params"]["Diesel"] = qc_source()
    return state


def status(state):
    return et.compute_phase_status(state)["phase7"]


def element(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


def assert_no_cement_diesel(state):
    for key in ("cement_params", "cement_additives_dfs", "lab_grid_dfs", "lab_source_signatures",
                "inactive_slurry_drafts"):
        assert "Diesel" not in state.get(key, {})
    for key in ("lab_initialized_slurries", "cement_initialized_slurries"):
        assert "Diesel" not in state.get(key, [])
    assert "lab_payload_Diesel" not in state
    # An intentionally absent rheology draft must not be populated by status.
    assert set(state["lab_qc_params"]["Diesel"]) <= {"rheology"}


def test_phase7_composition_does_not_widen_downstream_taxonomy():
    assert db.PHASE7_LAB_FLUIDS == (*db.CEMENT_FORMULATION_FLUIDS, *db.RHEOLOGY_ONLY_FLUIDS)
    assert db.RHEOLOGY_LAB_FLUIDS == db.CEMENT_FORMULATION_FLUIDS
    assert "Diesel" not in db.RHEOLOGY_LAB_FLUIDS
    assert "Diesel" not in db.CEMENT_FORMULATION_FLUIDS
    assert "Diesel" not in db.PLACEMENT_SLURRIES


@pytest.mark.parametrize("job", audit.BATCH1_JOBS)
def test_active_diesel_tab_reuses_renderer_without_any_cement_lab_path(job):
    state = project()
    state["job_type"] = job
    cement_only = job in ("CMT PLUG", "CMT SQUEEZE")
    readings_before = deepcopy(state["lab_qc_params"]["Diesel"])
    with patch.object(lab, "_render_rheology", wraps=lab._render_rheology) as render:
        app = CASE.app(state)
        CASE.phase(app, "phase7")
        assert "Displacement Fluid" in state["fluids_config"]["active"]
        expected_tabs = [] if cement_only else ["Diesel", "Displacement Fluid (Mud)"]
        assert [tab.label for tab in app.tabs] == expected_tabs
        assert [call.args[0] for call in render.call_args_list] == ([] if cement_only else ["Diesel"])
    assert not app.error and not app.exception
    labels = [item.label for group in (app.checkbox, app.number_input, app.text_input, app.selectbox, app.button)
              for item in group]
    forbidden = ("Cement SG", "Base cement", "Mix water", "Filtrate", "Free water collected", "Thickening",
                 "UCA", "Crush", "Sync With Phase V", "Keep Existing Lab Entries")
    # Predicate controls only: current forbidden wording cannot slip through the exclusion.
    assert all(any(word in current for word in forbidden) for current in
               ("Base cement", "Free water collected (90° angle) (mL)", "Filtrate at 30 min (mL)"))
    assert not any(word in label for label in labels for word in forbidden)
    assert not app.dataframe
    assert_no_cement_diesel(app.session_state.to_dict())
    if cement_only:
        assert not any((b.label == "Confirm Measured Lab Results" and (b.key or "").startswith("_confirm_lab_btn_")) for b in app.button)
        assert any('No applicable Lab fluids were selected in Phase IV.' in warning.value for warning in app.warning)
        assert not any(word in item.value for item in app.markdown
                       for word in ("Blend & additives", "Rheology test"))
        assert app.session_state["lab_qc_params"]["Diesel"] == readings_before
        assert status(app.session_state)["level"] == "empty"
    else:
        assert not any(word in item.value for item in app.markdown
                       for word in ("Blend & additives", "600 mL", "cement lab"))
        assert status(app.session_state)["level"] == "warning"
        confirm = legacy_lab_button(app)
        assert not confirm.disabled
        confirm.click().run()
        ps.require_measured_lab_review(app.session_state, "Diesel")


def test_existing_renderer_and_fresh_bingham_authority_are_working_controls():
    # GREEN baseline controls: these authorities work already and must be reused.
    source = qc_source()
    before = deepcopy(source)
    expected, issues = rheology.build_rheology(source)
    assert not issues
    for fluid in ("Scavenger", "Diesel"):
        result, issues = et.build_lab_rheology(source, fluid)
        assert not issues and result == expected
    assert source == before
    app = AppTest.from_string('''
import streamlit as st
from phase_7_lab import _render_rheology
_render_rheology("Scavenger", st.session_state["lab_qc_params"]["Scavenger"], "control")
''', default_timeout=30)
    app.session_state["lab_qc_params"] = {"Scavenger": deepcopy(source)}
    app.run()
    assert not app.exception and not app.warning
    assert len(app.metric) == 4
    assert [metric.label for metric in app.metric] == ["PV (cP)", "Ty (lbf/100 ft²)"] * 2
    assert app.session_state["lab_qc_params"]["Scavenger"] == before
    from phase_10_procedure import _word_rheology
    for key in ("surface_down", "bhct_down"):
        assert expected[key]["iod"] is not None
        assert _word_rheology(expected)[key]["iod"] == f"{expected[key]['iod']:.3f}"
    assert [metric.value for metric in app.metric] == [
        text for key in ("surface_down", "bhct_down")
        for text in (f"{expected[key]['pv_cp']:.3f}", f"{expected[key]['ty_lbf_100ft2']:.2f}")]


def test_exact_existing_datasets_rpms_gels_and_math_are_used():
    app = CASE.app(project())
    observed = []
    original = rheology.calculate_cemcade_bingham
    def capture(points):
        points = list(points)
        observed.append(points)
        return original(points)
    with patch.object(rheology, "calculate_cemcade_bingham", side_effect=capture):
        CASE.phase(app, "phase7")
    for key, label in rheology.RHEOLOGY_DATASETS:
        assert keyed_lab_widget(app, 'checkbox', f'_rheo_diesel_{key}_selected_', f'{label}').value == (key != "bhct_up")
        if key == "bhct_up":
            continue
        assert [int(w.label.split(" RPM")[0]) for w in app.text_input
                if w.key in {lab_widget_key(app, f'_rheo_diesel_{key}_{rpm}_') for rpm in rheology.RPM_ORDER}] == list(rheology.RPM_ORDER)
        for field, gel in (("gel_10_sec", "10 Sec Gel"), ("gel_10_min", "10 Min Gel")):
            assert keyed_lab_widget(app, 'text_input', f'_rheo_diesel_{key}_{field}_', f'{gel}')
    expected = [(rpm, float(qc_source()["rheology"]["bhct_down"]["readings"][str(rpm)]))
                for rpm in rheology.RPM_ORDER]
    assert observed and all(points == expected for points in observed)
    diesel_tabs = [tab for tab in app.tabs if tab.label == "Diesel"]
    assert len(diesel_tabs) == 1
    metrics = diesel_tabs[0].metric
    assert len(metrics) == 4
    assert len(app.metric) == len(metrics) + 2
    assert [metric.label for metric in app.metric if metric.label not in ("PV (cP)", "Ty (lbf/100 ft²)")] == ["BHCT (°F)", "BHST (°F)"]
    assert [metric.label for metric in metrics] == ["PV (cP)", "Ty (lbf/100 ft²)"] * 2
    assert app.session_state["lab_qc_params"]["Diesel"] == qc_source()
    result = et.validate_lab_rheology(app.session_state["lab_qc_params"]["Diesel"], "Diesel")
    from phase_10_procedure import _word_rheology
    for key in ("surface_down", "bhct_down"):
        assert result[key]["iod"] is not None
        assert _word_rheology(result)[key]["iod"] == f"{result[key]['iod']:.3f}"
    assert [metric.value for metric in metrics] == [
        text for key in ("surface_down", "bhct_down")
        for text in (f"{result[key]['pv_cp']:.3f}", f"{result[key]['ty_lbf_100ft2']:.2f}")]
    assert_no_cement_diesel(app.session_state.to_dict())


@pytest.mark.parametrize("defect", ["absent", "surface_only", "partial", "gel", "bad_fit", "optional_selected"])
def test_active_missing_or_invalid_diesel_blocks_phase7_without_fake_lab_data(defect):
    state = project()
    qc = state["lab_qc_params"]["Diesel"]
    if defect == "absent":
        qc.clear()
    elif defect == "surface_only":
        qc["rheology"]["bhct_down"]["selected"] = False
    elif defect == "partial":
        qc["rheology"]["bhct_down"]["readings"] = {"300": "168"}
    elif defect == "gel":
        qc["rheology"]["bhct_down"]["gel_10_min"] = ""
    elif defect == "bad_fit":
        qc["rheology"]["bhct_down"]["readings"] = dict(zip(
            map(str, rheology.RPM_ORDER), map(str, (150, 100, 50, 30, 15, 2, 1))))
    else:
        qc["rheology"]["bhct_up"]["selected"] = True
    result = status(state)
    assert result["level"] == "warning" and "Diesel" in result["message"]
    assert_no_cement_diesel(state)


def test_required_and_optional_dataset_policy_matches_scavenger():
    source = qc_source()
    source["rheology"]["bhct_up"]["readings"] = {"300": "168"}
    for fluid in ("Scavenger", "Diesel"):
        assert et.validate_lab_rheology(source, fluid)["bhct_down"]["is_valid_bingham"]
        broken = deepcopy(source)
        broken["rheology"]["bhct_down"]["selected"] = False
        with pytest.raises(ValueError, match="BHCT.*Ramp-Down"):
            et.validate_lab_rheology(broken, fluid)
        broken = deepcopy(source)
        broken["rheology"]["bhct_up"]["selected"] = True
        with pytest.raises(ValueError, match="BHCT.*Ramp-Up"):
            et.validate_lab_rheology(broken, fluid)
    # Preserve the shared fitter's own point-count validity, without adding
    # a Diesel-only seven-complete-readings rule or another Bingham formula.
    source["rheology"]["bhct_down"]["readings"] = {"300": "168", "200": "116"}
    assert et.validate_lab_rheology(source, "Diesel") == et.validate_lab_rheology(source, "Scavenger")


def test_valid_cement_does_not_hide_missing_active_diesel_rheology():
    app = CASE.configured_app('CSG 9 5/8"')
    state = deepcopy(app.session_state.to_dict())
    assert status(state)["level"] == "ok"
    state["mud_type"] = "OBM"
    state["fluids_config"]["active"].insert(0, "Diesel")
    state["fluids_config"]["params"]["Diesel"] = operational_project()["fluids_config"]["params"]["Diesel"]
    result = status(state)
    assert result["level"] == "warning" and "Diesel" in result["message"]
    state.setdefault("lab_qc_params", {})["Diesel"] = qc_source()
    assert status(state)["level"] == "warning"
    from tests.centralizer_fixtures import confirm_synthetic_export_lab
    confirm_synthetic_export_lab(state)  # Mud changed from WBM to OBM in this fixture.
    assert status(state)["level"] == "ok"
    state["fluids_config"]["active"].remove("Diesel")
    assert not ps.prepare_calculations(state)
    mark_document(state)
    state["lab_qc_params"]["Diesel"]["rheology"]["bhct_down"]["readings"] = {"300": "1"}
    assert status(state)["level"] == "ok"
    assert not ps.prepare_calculations(state)
    assert state["_compiled_doc_bytes"] == b"old document"


def test_mixed_diesel_scavenger_and_main_keep_separate_ui_and_source_paths():
    from test_uat_round6_scavenger_bhct import state_for
    state = state_for("Scavenger", "Main")
    state["mud_type"] = "OBM"
    state["fluids_config"]["active"].insert(0, "Diesel")
    state["fluids_config"]["params"]["Diesel"] = operational_project()["fluids_config"]["params"]["Diesel"]
    state["lab_qc_params"]["Diesel"] = qc_source()
    ps.refresh_fluids(state)
    # Supply the same dormant source rows the existing renderer initializes,
    # then review the legacy fluids through their normal signature authority.
    for name in ("Scavenger", "Main"):
        qc = state["lab_qc_params"][name]
        for key, _ in rheology.RHEOLOGY_DATASETS:
            qc["rheology"].setdefault(key, rheology.new_rheology_dataset())
        qc["review_signature"] = et.lab_review_signature(qc, state["lab_grid_dfs"][name])
    app = CASE.app(state)
    CASE.phase(app, "phase7")
    assert [tab.label for tab in app.tabs] == ["Diesel", "Scavenger", "Main"]
    diesel, scavenger, main = app.tabs
    assert not diesel.dataframe and not diesel.number_input
    assert [button.label for button in diesel.button] == ["Confirm Measured Lab Results"]
    diesel.button[0].click().run()
    assert not any("600 mL" in item.value for item in diesel.markdown)
    assert scavenger.dataframe and main.dataframe
    assert any("Filtrate" in item.label for item in main.number_input)
    assert not any("Filtrate" in item.label for item in scavenger.number_input)
    assert status(app.session_state)["level"] == "ok"
    assert_no_cement_diesel(app.session_state.to_dict())


@pytest.mark.parametrize("field,dataset", [("selected", "bhct_up"), ("readings", "bhct_down"),
                                          ("gel_10_min", "bhct_down")])
def test_active_first_edit_navigation_invalidates_and_survives_roundtrip(field, dataset):
    app = CASE.app(project())
    CASE.phase(app, "phase7")
    label = dict(rheology.RHEOLOGY_DATASETS)[dataset]
    if field == "selected":
        widget, value = keyed_lab_widget(app, 'checkbox', f'_rheo_diesel_{dataset}_selected_', f'{label}'), True
    elif field == "readings":
        widget, value = keyed_lab_widget(app, 'text_input', f'_rheo_diesel_{dataset}_300_', '300 RPM'), "170"
    else:
        widget, value = keyed_lab_widget(app, 'text_input', f'_rheo_diesel_{dataset}_gel_10_min_', '10 min Gel'), "14"
    mark_document(app.session_state)
    widget.set_value(value)
    CASE.phase(app, "phase1")
    row = app.session_state["lab_qc_params"]["Diesel"]["rheology"][dataset]
    assert (row["readings"]["300"] if field == "readings" else row[field]) == value
    assert_no_document(app.session_state)
    saved = audit.round_trip(app.session_state.to_dict())
    restored = CASE.app(saved)
    CASE.phase(restored, "phase7")
    cell = "300" if field == "readings" else field
    assert keyed_lab_widget(restored, "checkbox" if field == "selected" else "text_input",
                            f"_rheo_diesel_{dataset}_{cell}_", widget.label).value == value
    assert_no_cement_diesel(saved)


def test_obm_wbm_roundtrip_preserves_exact_draft_and_does_not_reactivate():
    app = CASE.app(project())
    CASE.phase(app, "phase7")
    before = deepcopy(app.session_state["lab_qc_params"]["Diesel"])
    CASE.phase(app, "phase2_3")
    element(app, "selectbox", "Mud Type").set_value("WBM")
    CASE.phase(app, "phase1")
    saved = audit.round_trip(app.session_state.to_dict())
    assert saved["lab_qc_params"]["Diesel"] == before
    assert "Diesel" not in saved["fluids_config"]["active"]
    restored = CASE.app(saved)
    CASE.phase(restored, "phase7")
    assert "Displacement Fluid" in saved["fluids_config"]["active"]
    assert [tab.label for tab in restored.tabs] == ["Displacement Fluid (Mud)"]
    CASE.phase(restored, "phase2_3")
    element(restored, "selectbox", "Mud Type").set_value("OBM").run()
    CASE.phase(restored, "phase4")
    assert not restored.checkbox(key="chk_fluid_Diesel").value
    restored.checkbox(key="chk_fluid_Diesel").check().run()
    CASE.phase(restored, "phase7")
    assert [tab.label for tab in restored.tabs] == ["Diesel", "Displacement Fluid (Mud)"]
    assert restored.session_state["lab_qc_params"]["Diesel"] == before
    assert status(restored.session_state)["level"] == "warning"
    assert any((b.label == "Confirm Measured Lab Results" and (b.key or "").startswith("_confirm_lab_btn_")) and not b.disabled for b in restored.button)
    assert_no_cement_diesel(restored.session_state.to_dict())


def test_inactive_draft_and_stale_callback_do_not_invalidate_current_document():
    state = project(active=False)
    state["_stale_diesel_rpm"] = "170"
    mark_document(state)
    before = deepcopy(state)
    with patch.object(lab.st, "session_state", state):
        lab._commit_rheology("Diesel", "bhct_down", "readings", "_stale_diesel_rpm", 300)
    assert state == before
    assert state["lab_qc_params"]["Diesel"]["rheology"]["bhct_down"]["readings"]["300"] == before["lab_qc_params"]["Diesel"]["rheology"]["bhct_down"]["readings"]["300"]
    assert state["_compiled_doc_bytes"] == b"old document"
    assert status(state)["level"] == "warning"
    assert "Displacement Fluid" in status(state)["message"] and "Diesel" not in status(state)["message"]


@pytest.mark.parametrize("active,mud", [(True, "OBM"), (False, "WBM")])
def test_source_schema_roundtrip_rebuilds_fits_and_never_creates_payload(active, mud):
    state = project(mud, active)
    before = deepcopy(state["lab_qc_params"]["Diesel"])
    expected = et.validate_lab_rheology(before, "Scavenger")
    restored = audit.round_trip(state)
    assert restored["lab_qc_params"]["Diesel"] == before
    assert et.validate_lab_rheology(restored["lab_qc_params"]["Diesel"], "Diesel") == expected
    issues = ps.refresh_lab_payloads(restored)
    assert any("Displacement Fluid" in issue for issue in issues)
    assert any("Diesel" in issue for issue in issues) is active
    assert_no_cement_diesel(restored)
    for row in restored["lab_qc_params"]["Diesel"]["rheology"].values():
        assert set(row) == {"selected", "readings", "gel_10_sec", "gel_10_min"}


@pytest.mark.parametrize("bad", [{"pv_cp": 10}, {"bhct_down": {"selected": "yes"}},
    {"bhct_down": {"selected": True, "readings": {"900": "10"}}},
    {"bhct_down": {"selected": True, "gel_10_min": True}}])
def test_malformed_saved_rheology_still_rejects_transactionally(bad):
    state = project()
    state["lab_qc_params"]["Diesel"]["rheology"] = bad
    raw = json.dumps({key: audit.namespace["serialize_item"](value) for key, value in state.items()}).encode()
    current = {"well_name": "Keep current", "_compiled_doc_bytes": b"current"}
    before = deepcopy(current)
    with pytest.raises(ValueError):
        replace_project_state(current, decode_project(raw, audit.namespace["deserialize_item"]), "bad")
    assert current == before


def test_r16a_fresh_diesel_gels_default_to_dash_in_every_dataset():
    state = project()
    state['lab_qc_params'].pop('Diesel')
    app = CASE.app(state)
    CASE.phase(app, 'phase7')
    for dataset, label in rheology.RHEOLOGY_DATASETS:
        keyed_lab_widget(app, 'checkbox', f'_rheo_diesel_{dataset}_selected_', f'{label}').set_value(True).run()
        for field, title in (('gel_10_sec', '10 Sec Gel'), ('gel_10_min', '10 Min Gel')):
            assert keyed_lab_widget(app, 'text_input', f'_rheo_diesel_{dataset}_{field}_', f'{title}').value == ''
            assert app.session_state['lab_qc_params']['Diesel']['rheology'][dataset][field] == ''


@pytest.mark.parametrize('value', ['-', '2.75', '0', '', 'bad', 'inf'])
def test_r16a_existing_gel_text_survives_navigation_restore_and_validation(value):
    app = CASE.app(project())
    CASE.phase(app, 'phase7')
    # Use the live dataset label from the registered renderer, never guessed keys.
    label = '10 Min Gel - ' + dict(rheology.RHEOLOGY_DATASETS)['bhct_down'] + ' - Diesel'
    keyed_lab_widget(app, 'text_input', '_rheo_diesel_bhct_down_gel_10_min_', '10 min Gel').set_value(value).run()
    assert app.session_state['lab_qc_params']['Diesel']['rheology']['bhct_down']['gel_10_min'] == value
    CASE.phase(app, 'phase1')
    if value in ('bad', 'inf'):
        with pytest.raises(ValueError, match='Rheology readings must be finite'):
            audit.round_trip(app.session_state.to_dict())
        CASE.phase(app, 'phase7')
        assert keyed_lab_widget(app, 'text_input', '_rheo_diesel_bhct_down_gel_10_min_', '10 min Gel').value == value
        with pytest.raises(ValueError, match='Rheology readings must be finite'):
            et.validate_lab_rheology(app.session_state['lab_qc_params']['Diesel'], 'Diesel')
        return
    app = CASE.app(audit.round_trip(app.session_state.to_dict()))
    CASE.phase(app, 'phase7')
    assert keyed_lab_widget(app, 'text_input', '_rheo_diesel_bhct_down_gel_10_min_', '10 min Gel').value == ('' if value == '-' else value)
    row = app.session_state['lab_qc_params']['Diesel']['rheology']['bhct_down']
    assert row['gel_10_min'] == value
    if value in ('2.75', '0'):
        assert et.validate_lab_rheology(app.session_state['lab_qc_params']['Diesel'], 'Diesel')['bhct_down']['is_valid_bingham']
    else:
        with pytest.raises(ValueError, match='Gel'):
            et.validate_lab_rheology(app.session_state['lab_qc_params']['Diesel'], 'Diesel')


def test_uat24_operational_review_ignores_drafts_and_retires_on_deselection():
    state = project()
    state["bhst"] = 200.0
    ps.confirm_operational_lab_review(state, "Diesel")
    key = ps.OPERATIONAL_LAB_REVIEWS
    original = deepcopy(state[key])
    assert audit.round_trip(state)[key] == original
    state["fluids_config"]["params"]["Diesel"].update(volume=123.0, pump_rate="4.0")
    state["lab_qc_params"]["Diesel"]["rheology"]["bhct_up"]["readings"]["300"] = "190"
    ps.require_measured_lab_review(state, "Diesel")
    state["lab_qc_params"]["Diesel"]["rheology"]["bhct_down"]["readings"]["300"] = "170"
    with pytest.raises(ValueError, match="Confirm measured lab results"):
        ps.require_measured_lab_review(state, "Diesel")
    state["fluids_config"]["active"].remove("Diesel")
    ps.reconcile_fluid_applicability(state)
    assert state[key]["receipts"] == {}
    state["fluids_config"]["active"].append("Diesel")
    with pytest.raises(ValueError, match="Confirm measured lab results"):
        ps.require_measured_lab_review(state, "Diesel")
    assert set(state["lab_qc_params"]["Diesel"]) == {"rheology"}


def test_uat24_malformed_review_envelope_rejects_before_replacement():
    key = ps.OPERATIONAL_LAB_REVIEWS
    for record in (None, {"version": True, "receipts": {}}, {"version": 2, "receipts": {}},
                   {"version": 1, "receipts": {"Mud": "a" * 64}},
                   {"version": 1, "receipts": {"Diesel": 4}},
                   {"version": 1, "receipts": {"Diesel": "g" * 64}},
                   {"version": 1, "receipts": {}, "unexpected": True}):
        with pytest.raises(ValueError, match=key):
            audit.round_trip({"job_type": 'LNR 7"', key: record})
