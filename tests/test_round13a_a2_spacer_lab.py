from test_audit_regressions import presentation_widget, phase5_owner_key, lab_widget_key
from test_audit_regressions import lab_widget_key, keyed_lab_widget
"""Gate A2: finished-Spacer cup, shared measured rheology and review lifecycle."""
from copy import deepcopy
from types import SimpleNamespace
import json
import math
import pytest

import engineering_tools as et
import project_state as ps
import standalone_spacer as sp
import materials_db as db
import rheology
import test_audit_regressions as audit
from project_io import decode_project, replace_project_state
from test_round13a_a1_standalone_spacer import state as a1_state, mix_oracle
from test_uat_round10c_integration import save_project, restore_project

CASE = audit.AuditRegressions()


def state(mode="Limestone + Barite", dead=0., *, job="CMT PLUG"):
    result = a1_state(mode, dead, job=job)
    result.update(audit.well_profile_fixture(100., bhst=200.))
    result["bhct"] = 150.
    result["well_data"] = {"bhct": 150., "bhst": 200.}
    ps.refresh_fluids(result)
    return result


def hydraulic_lab_state(mode="Limestone + Barite"):
    return state(mode, job='CSG 9 5/8"')


def test_mix_a_finished_cup_benchmark():
    recipe = sp.formulation_from_state(state())
    sample = sp.lab_sample(recipe)
    assert sample["mass_g"] == pytest.approx(1057.2185827, abs=5e-8)
    assert sample["volume_ml"] == pytest.approx(600., abs=1e-9)
    assert sample["density_pcf"] == pytest.approx(110., abs=1e-9)
    assert [r["Material"] for r in sample["rows"]] == [
        "Fresh Water", "Salt", "O-Spacer", "Surfactant", "Defoamer", "Limestone", "Barite"]


def test_spacer_tab_and_only_applicable_sections():
    app = CASE.app(hydraulic_lab_state())
    CASE.phase(app, "phase7")
    assert [tab.label for tab in app.tabs] == ["Spacer"]
    text = "\n".join(item.value for item in app.markdown)
    assert not app.subheader
    assert sum("Well References</h3>" in m.value for m in app.markdown) == 1
    assert "Blend &amp; Additives (600 mL Cup)" in text  # shared heading (html.escape)
    assert "Rheology Test</h3>" in text  # shared attached panel heading
    forbidden = ("Thickening Time &amp; Surface Sample", "Compressive Strength Test",
                 "Fluid Loss &amp; Free Water")
    assert not any(word in text for word in forbidden)
    # Real existing Main fixture proves these current cement-only headings are detected.
    control = CASE.configured_app('CSG 9 5/8"', include_standalone_spacer=False)
    CASE.phase(control, 'phase7')
    control_text = "\n".join(item.value for item in control.markdown)
    assert all(word in control_text for word in forbidden)
    assert len(app.dataframe) == 1


def test_unreviewed_spacer_is_not_ready():
    result = et.compute_phase_status(hydraulic_lab_state())["phase7"]
    assert result["level"] == "warning" and "Spacer" in result["message"]


def test_composition_source_signature_is_not_cement_signature():
    source = state("Barite")
    before = ps.lab_source_signature(source, "Spacer")
    source[sp.CONFIG_KEY]["mode"] = "Ferro Bar"
    assert ps.lab_source_signature(source, "Spacer") != before


def test_source_signature_uses_full_precision_not_rounded_table():
    source = state("Barite")
    before = ps.lab_source_signature(source, "Spacer")
    grid = ps.spacer_lab_grid(source)
    source["fluids_config"]["params"]["Spacer"]["density"] = "110.000000000001"
    assert ps.spacer_lab_grid(source).equals(grid)
    assert ps.lab_source_signature(source, "Spacer") != before


def measured(source):
    ps.refresh_spacer_lab(source)
    qc = source["lab_qc_params"]["Spacer"]
    qc["rheology"] = audit.valid_export_rheology_fixture()
    qc["reviewed"] = True
    qc["review_signature"] = et.lab_review_signature(qc, source["lab_grid_dfs"]["Spacer"])
    return source


@pytest.mark.parametrize("mode,density", [("Limestone", 75), ("Limestone", 100),
    ("Barite", 75), ("Barite", 125), ("Ferro Bar", 75), ("Ferro Bar", 160),
    ("Limestone + Barite", 100), ("Limestone + Barite", 110), ("Limestone + Barite", 125)])
def test_all_modes_independent_cup_closure_and_concentration_bases(mode, density):
    source = state(mode)
    source["fluids_config"]["params"]["Spacer"]["density"] = str(density)
    source[sp.CONFIG_KEY]["barite_available_lb"] = 20000.
    recipe = sp.formulation_from_state(source)
    before = deepcopy(recipe)
    sample = sp.lab_sample(recipe)
    assert recipe == before
    rows = {row["Material"]: row for row in sample["rows"]}
    grams = {name: row["Mass"] for name, row in rows.items()}
    # Independent reconstruction: dissolved salt shares brine solution volume.
    ml = (grams["Fresh Water"] + grams["Salt"]) / 1.20113
    ml += grams["O-Spacer"] / 1.62 + grams["Surfactant"] / .94 + grams["Defoamer"]
    for material, sg in (("Limestone", 2.70), ("Barite", 4.20), ("Ferro Bar", 4.80)):
        if material in grams:
            ml += grams[material] / sg
    total = math.fsum(grams.values())
    assert ml == pytest.approx(600., abs=1e-9)
    assert total == pytest.approx(density * (42 / 7.48051948051948) * 600 / 158987.294928 * 453.59237, rel=1e-12)
    assert sample["mass_g"] == total
    assert rows["Salt"]["Concentration"] == 126.
    assert rows["Salt"]["Unit"] == "lb/bbl freshwater"
    assert rows["Surfactant"]["Unit"] == "gal/bbl freshwater"
    assert rows["Defoamer"]["Unit"] == "lb/bbl freshwater"
    assert grams["Defoamer"] == pytest.approx(600 * .5 * 453.59237 * recipe["water_base_bbl"] / (158987.294928 * recipe["volume_bbl"]), rel=1e-13)
    assert set(grams) == {"Fresh Water", *[row["name"] for row in recipe["materials"]]}


@pytest.mark.parametrize("change", ["tank", "dead", "volume", "unused_inventory"])
def test_solo_independent_sources_do_not_drift_lab_or_erase_review(change):
    source = measured(state("Barite"))
    before = ps.lab_source_signature(source, "Spacer")
    original = deepcopy(source["lab_qc_params"]["Spacer"])
    if change == "tank":
        source[sp.CONFIG_KEY]["tank_name"] = "Cement Unit Tanks"
    elif change == "dead":
        source[sp.CONFIG_KEY]["dead_vol"] = 5.
    elif change == "volume":
        source["fluids_config"]["params"]["Spacer"]["volume"] = 32.
    else:
        source[sp.CONFIG_KEY]["limestone_available_lb"] = 9000.
    assert ps.lab_source_signature(source, "Spacer") == before
    ps.spacer_lab_payload(source)
    assert source["lab_qc_params"]["Spacer"] == original


@pytest.mark.parametrize("change", ["density", "mode", "mix_dead", "inventory", "mix_volume", "bhct", "bhst"])
def test_consumed_changes_rebuild_masses_preserve_manual_data_and_retire_review(change):
    source = measured(hydraulic_lab_state())
    source["lab_grid_dfs"]["Spacer"].loc[0, "Lot No"] = "FW lot 01"
    source["lab_qc_params"]["Spacer"]["review_signature"] = et.lab_review_signature(
        source["lab_qc_params"]["Spacer"], source["lab_grid_dfs"]["Spacer"])
    before = ps.lab_source_signature(source, "Spacer")
    manual = deepcopy(source["lab_qc_params"]["Spacer"]["rheology"])
    source["_compiled_doc_bytes"] = b"old document"
    source["lab_payload_Spacer"] = {"stale": True}
    if change == "density":
        source["fluids_config"]["params"]["Spacer"]["density"] = "111"
    elif change == "mode":
        source[sp.CONFIG_KEY]["mode"] = "Barite"
    elif change == "mix_dead":
        source[sp.CONFIG_KEY]["dead_vol"] = 1.
    elif change == "inventory":
        source[sp.CONFIG_KEY]["limestone_available_lb"] = 1400.
    elif change == "mix_volume":
        source["fluids_config"]["params"]["Spacer"]["volume"] = 19.
    else:
        source["well_data"][change] += 1.
    assert ps.lab_source_signature(source, "Spacer") != before
    ps.refresh_spacer_lab(source)
    assert source["lab_grid_dfs"]["Spacer"].iloc[0]["Lot No"] == "FW lot 01"
    assert source["lab_qc_params"]["Spacer"]["rheology"] == manual
    assert source["lab_qc_params"]["Spacer"]["reviewed"] is False
    assert "_compiled_doc_bytes" not in source and "lab_payload_Spacer" not in source
    with pytest.raises(ValueError, match="Confirm measured"):
        ps.spacer_lab_payload(source)
    assert et.compute_phase_status(source)["phase7"]["level"] == "warning"


def test_readiness_is_pure_and_repeated_rebuild_is_stable():
    source = measured(hydraulic_lab_state())
    before = ps.fingerprint(source)
    for _ in range(3):
        assert et.compute_phase_status(source)["phase7"]["level"] == "ok"
        assert ps.fingerprint(source) == before
        ps.spacer_lab_payload(source)
        assert ps.fingerprint(source) == before
    blank = hydraulic_lab_state()
    before = ps.fingerprint(blank)
    et.compute_phase_status(blank)
    assert ps.fingerprint(blank) == before


@pytest.mark.parametrize("defect", ["empty", "one_point", "gel", "invalid_fit", "selected_incomplete", "bhct", "review"])
def test_incomplete_or_invalid_measurements_never_ready(defect):
    source = measured(hydraulic_lab_state())
    qc = source["lab_qc_params"]["Spacer"]
    if defect == "empty":
        qc["rheology"] = {}
    elif defect == "one_point":
        qc["rheology"]["bhct_down"]["readings"] = {"300": "168"}
    elif defect == "gel":
        qc["rheology"]["bhct_down"]["gel_10_sec"] = ""
    elif defect == "invalid_fit":
        qc["rheology"]["bhct_down"]["readings"] = dict(zip(map(str, rheology.RPM_ORDER), map(str, (150,100,50,30,15,2,1))))
    elif defect == "selected_incomplete":
        qc["rheology"]["bhct_up"] = {**rheology.new_rheology_dataset(), "selected": True}
    elif defect == "bhct":
        source["well_data"]["bhct"] = 201.
    else:
        qc["reviewed"] = False
    assert et.compute_phase_status(source)["phase7"]["level"] == "warning"
    assert any("Spacer" in issue for issue in ps.refresh_lab_payloads(source))
    assert "lab_payload_Spacer" not in source


def test_bingham_authority_unchanged_with_no_cement_qc_requirement():
    source = measured(hydraulic_lab_state())
    actual = ps.spacer_lab_payload(source)
    expected, issues = rheology.build_rheology(source["lab_qc_params"]["Spacer"])
    assert not issues and actual["rheology"] == expected
    assert set(actual) == {"grid", "rheology", "bhct", "bhst"}
    assert set(source["lab_qc_params"]["Spacer"]) == {"rheology", "reviewed", "review_signature"}
    assert "Spacer" not in db.PHASE7_LAB_FLUIDS  # A3 routing not implemented by A2.


def widget(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


def edit_lot_with_navigation(app, index, value):
    editor = next(item for item in app.dataframe if "_editor_lab_tbl_spacer_" in item.proto.id)
    app.radio(key="_app_mode_key").set_value("phase1")
    widgets = app._tree.get_widget_states()
    event = widgets.widgets.add()
    event.id = editor.proto.id
    event.string_value = json.dumps({"edited_rows": {str(index): {"Lot No": value}}, "added_rows": [], "deleted_rows": []})
    app._run(widgets)
    CASE.healthy(app)


def test_first_manual_edits_navigation_confirmation_and_actual_project_restore():
    app = CASE.app(hydraulic_lab_state())
    CASE.phase(app, "phase7")
    editor = next(item for item in app.dataframe if "_editor_lab_tbl_spacer_" in item.proto.id)
    columns = json.loads(editor.proto.columns)
    assert all(columns[name]["disabled"] for name in ("Material", "Concentration", "Unit", "Mass"))
    assert not columns["Lot No"].get("disabled", False)
    assert widget(app, "button", "Confirm Measured Lab Results").disabled
    keyed_lab_widget(app, 'checkbox', '_rheo_spacer_bhct_down_selected_', 'BHCT — Ramp-Down').check().run()
    assert widget(app, "button", "Confirm Measured Lab Results").disabled
    readings = audit.valid_export_rheology_fixture()["bhct_down"]
    for rpm in rheology.RPM_ORDER:
        keyed_lab_widget(app, 'text_input', f'_rheo_spacer_bhct_down_{rpm}_', f'{rpm} RPM').set_value(readings["readings"][str(rpm)])
        CASE.phase(app, "phase1")
        CASE.phase(app, "phase7")
        assert keyed_lab_widget(app, 'text_input', f'_rheo_spacer_bhct_down_{rpm}_', f'{rpm} RPM').value == readings["readings"][str(rpm)]
    for field, label, value in (("gel_10_sec", "10 s Gel", "8"), ("gel_10_min", "10 min Gel", "12")):
        keyed_lab_widget(app, 'text_input', f'_rheo_spacer_bhct_down_{field}_', f'{label}').set_value(value).run()
    edit_lot_with_navigation(app, 0, "Water lot α & <1>")
    CASE.phase(app, "phase7")
    assert app.session_state["lab_grid_dfs"]["Spacer"].iloc[0]["Lot No"] == "Water lot α & <1>"
    widget(app, "button", "Confirm Measured Lab Results").click().run()
    assert et.compute_phase_status(app.session_state)["phase7"]["level"] == "ok"
    expected = deepcopy(app.session_state["lab_qc_params"]["Spacer"])
    # UI-01's real snapshot preparation remains available after lab edits.
    widget(app, "button", "Prepare project download").click().run()
    assert app.get("download_button")
    raw = save_project(app)
    restored = restore_project(raw)
    CASE.phase(restored, "phase7")
    assert restored.session_state["lab_qc_params"]["Spacer"] == expected
    assert restored.session_state["lab_grid_dfs"]["Spacer"].iloc[0]["Lot No"] == "Water lot α & <1>"
    assert et.compute_phase_status(restored.session_state)["phase7"]["level"] == "ok"
    keyed_lab_widget(restored, 'text_input', '_rheo_spacer_bhct_down_300_', '300 RPM').set_value("169")
    CASE.phase(restored, "phase1")
    assert restored.session_state["lab_qc_params"]["Spacer"]["rheology"]["bhct_down"]["readings"]["300"] == "169"
    assert not restored.session_state["lab_qc_params"]["Spacer"]["reviewed"]
    assert et.compute_phase_status(restored.session_state)["phase7"]["level"] == "warning"


def test_inactive_manual_draft_cannot_satisfy_reactivation_review():
    source = measured(hydraulic_lab_state())
    app = CASE.app(source)
    CASE.phase(app, "phase7")
    manual = deepcopy(app.session_state["lab_qc_params"]["Spacer"]["rheology"])
    edit_lot_with_navigation(app, 0, "retain")
    CASE.phase(app, "phase4")
    app.checkbox(key="chk_fluid_Spacer").uncheck().run()
    assert "Spacer" not in app.session_state["fluid_data"]
    assert sp.CONFIG_KEY not in app.session_state
    restored = restore_project(save_project(app))
    CASE.phase(restored, "phase4")
    restored.checkbox(key="chk_fluid_Spacer").check().run()
    CASE.phase(restored, "phase7")
    assert restored.error  # Phase VI cleared source, not an old lab recipe.
    CASE.phase(restored, "phase6")
    audit.configure_standalone_spacer(restored, mode="Barite", dead_vol=0.)
    CASE.phase(restored, "phase7")
    assert not restored.error
    assert restored.session_state["lab_grid_dfs"]["Spacer"].iloc[0]["Lot No"] == "retain"
    assert restored.session_state["lab_qc_params"]["Spacer"]["rheology"] == manual
    assert not restored.session_state["lab_qc_params"]["Spacer"]["reviewed"]


@pytest.mark.parametrize("change", ["mass", "unit", "concentration", "material", "source"])
def test_saved_computed_cache_cannot_override_canonical_recipe(change):
    source = measured(hydraulic_lab_state())
    source["lab_grid_dfs"]["Spacer"].loc[0, "Lot No"] = "keep"
    if change == "source":
        source[sp.CONFIG_KEY]["dead_vol"] = 1.
    else:
        field = {"mass": "Mass", "unit": "Unit", "concentration": "Concentration", "material": "Material"}[change]
        source["lab_grid_dfs"]["Spacer"].loc[1, field] = "99999"
    restored = CASE.app(audit.round_trip(source))
    CASE.phase(restored, "phase7")
    assert not restored.error
    grid = restored.session_state["lab_grid_dfs"]["Spacer"]
    assert grid.iloc[1]["Material"] == "Salt"
    assert grid.iloc[1]["Concentration"] == "126"
    assert grid.iloc[1]["Unit"] == "lb/bbl freshwater"
    assert grid.iloc[1]["Mass"] != "99999"
    assert grid.iloc[0]["Lot No"] == "keep"
    assert et.compute_phase_status(restored.session_state)["phase7"]["level"] == "warning"


@pytest.mark.parametrize("bad", [
    {"rheology": []}, {"rheology": {"foreign": {}}},
    {"rheology": {"bhct_down": {"selected": "true"}}},
    {"rheology": {"bhct_down": {"readings": {"600": 20}}}},
    {"rheology": {"bhct_down": {"readings": {"300": True}}}},
    {"rheology": {"bhct_down": {"gel_10_sec": "NaN"}}},
    {"reviewed": "true"}, {"review_signature": []}])
def test_malformed_lab_import_rejected_before_publication(bad):
    current = state()
    before = ps.fingerprint(current)
    project = state()
    project["lab_qc_params"] = {"Spacer": bad}
    raw = json.dumps(audit.namespace["serialize_item"](project), allow_nan=False).encode()
    with pytest.raises(ValueError):
        decoded = decode_project(raw, audit.namespace["deserialize_item"])
        replace_project_state(current, decoded, "unexpected")
    assert ps.fingerprint(current) == before


def test_compiled_document_retires_on_lot_edit_and_unreviewed_word_stays_blocked():
    app = CASE.app(measured(hydraulic_lab_state()))
    CASE.phase(app, "phase7")
    app.session_state["_compiled_doc_bytes"] = b"old"
    edit_lot_with_navigation(app, 1, "Salt lot updated")
    assert "_compiled_doc_bytes" not in app.session_state
    assert "lab_payload_Spacer" not in app.session_state
    CASE.phase(app, "phase10")
    assert widget(app, "button", "Build Word Document").disabled
    assert any("Confirm measured Spacer" in error.value for error in app.error)


def test_real_phase_iv_order_tabs_and_manual_sources_stay_independent():
    source = hydraulic_lab_state()
    cfg = source["fluids_config"]
    cfg["active"] = ["Diesel", "Spacer", "Spacer Ahead", "Main", "Spacer Behind"]
    for fluid, density in (("Diesel", "51"), ("Spacer Ahead", "90"), ("Main", "118"), ("Spacer Behind", "90")):
        cfg["params"][fluid] = {"volume": 5., "density": density, "pump_rate": "3-5"}
    source["mud_type"] = "OBM"
    source["well_data"]["mud_type"] = "OBM"
    source["lab_qc_params"] = {"Diesel": {"rheology": audit.valid_export_rheology_fixture()}}
    app = CASE.app(source)
    CASE.phase(app, "phase4")
    CASE.phase(app, "phase7")
    assert [tab.label for tab in app.tabs] == ["Diesel", "Spacer", "Spacer Ahead", "Main", "Spacer Behind"]
    for fluid in ("Spacer Ahead", "Spacer Behind"):
        keyed_lab_widget(app, 'checkbox', f"_rheo_{''.join(c if c.isalnum() else '_' for c in str(fluid)).lower()}_bhct_down_selected_", 'BHCT — Ramp-Down').check().run()
        assert keyed_lab_widget(app, 'text_input', f"_rheo_{''.join(c if c.isalnum() else '_' for c in str(fluid)).lower()}_bhct_down_300_", '300 RPM')
        assert keyed_lab_widget(app, 'text_input', f"_rheo_{''.join(c if c.isalnum() else '_' for c in str(fluid)).lower()}_bhct_down_gel_10_sec_", '10 s Gel')
        assert keyed_lab_widget(app, 'text_input', f"_rheo_{''.join(c if c.isalnum() else '_' for c in str(fluid)).lower()}_bhct_down_gel_10_min_", '10 min Gel')
    before = deepcopy(app.session_state["lab_qc_params"]["Diesel"])
    keyed_lab_widget(app, 'checkbox', '_rheo_spacer_surface_down_selected_', 'Surface — Ramp-Down').check().run()
    keyed_lab_widget(app, 'text_input', '_rheo_spacer_surface_down_300_', '300 RPM').set_value("168")
    CASE.phase(app, "phase6")
    assert app.session_state["lab_qc_params"]["Diesel"] == before
    CASE.phase(app, "phase7")
    assert keyed_lab_widget(app, 'text_input', '_rheo_spacer_surface_down_300_', '300 RPM').value == "168"


def test_mode_and_inventory_ui_changes_rebuild_current_cup_with_metadata():
    app = CASE.app(measured(hydraulic_lab_state()))
    CASE.phase(app, "phase7")
    manual = deepcopy(app.session_state["lab_qc_params"]["Spacer"]["rheology"])
    edit_lot_with_navigation(app, 0, "Water retained")
    CASE.phase(app, "phase6")
    presentation_widget(app, 'number_input', lab_widget_key(app, '_standalone_spacer_dead_vol_'), 'Dead Volume (bbl)', prefix=False).set_value(1.)
    CASE.phase(app, "phase7")
    grid_d = app.session_state["lab_grid_dfs"]["Spacer"].copy()
    assert grid_d.iloc[0]["Lot No"] == "Water retained"
    expected = mix_oracle(20, 110, 1, 1500)[1] * 453.59237 * 600 / (20 * 158987.294928)
    assert float(grid_d.loc[grid_d["Material"] == "Limestone", "Mass"].iloc[0]) == pytest.approx(expected, abs=6e-8)
    CASE.phase(app, "phase6")
    widget(app, "selectbox", "Weighting Agent").set_value("Barite")
    CASE.phase(app, "phase7")
    grid = app.session_state["lab_grid_dfs"]["Spacer"]
    assert "Limestone" not in set(grid["Material"])
    assert grid.iloc[0]["Lot No"] == "Water retained"
    assert app.session_state["lab_qc_params"]["Spacer"]["rheology"] == manual
    assert et.compute_phase_status(app.session_state)["phase7"]["level"] == "warning"


@pytest.mark.parametrize("defect", ["mode", "density", "volume", "inventory"])
def test_invalid_formulation_retires_payload_and_cannot_recover_old_review(defect):
    source = measured(hydraulic_lab_state())
    source["lab_payload_Spacer"] = ps.spacer_lab_payload(source)
    source["_compiled_doc_bytes"] = b"stale"
    original = deepcopy(source)
    if defect == "mode":
        source[sp.CONFIG_KEY]["mode"] = None
    elif defect == "density":
        source["fluids_config"]["params"]["Spacer"]["density"] = "110-111"
    elif defect == "volume":
        source["fluids_config"]["params"]["Spacer"]["volume"] = 0.
    else:
        source[sp.CONFIG_KEY]["barite_available_lb"] = 1.
    assert ps.refresh_lab_payloads(source)
    assert "lab_payload_Spacer" not in source and "_compiled_doc_bytes" not in source
    source[sp.CONFIG_KEY] = original[sp.CONFIG_KEY]
    source["fluids_config"] = original["fluids_config"]
    assert et.compute_phase_status(source)["phase7"]["level"] == "warning"
    with pytest.raises(ValueError, match="Confirm measured"):
        ps.spacer_lab_payload(source)


def test_publication_failure_rolls_back_spacer_manual_data():
    class FailOnce(dict):
        failed = False
        def __setitem__(self, key, value):
            if key == "last_loaded_hash" and not self.failed:
                self.failed = True
                raise RuntimeError("controlled publication failure")
            super().__setitem__(key, value)
    original = measured(state())
    original["lab_grid_dfs"]["Spacer"].loc[0, "Lot No"] = "rollback lot"
    current = FailOnce(deepcopy(original))
    before = ps.fingerprint(current)
    with pytest.raises(RuntimeError, match="controlled publication"):
        replace_project_state(current, state("Ferro Bar"), "new project")
    assert ps.fingerprint(current) == before


@pytest.fixture(scope="module")
def legacy_gal_spacer():
    """Execute the fixed accepted-parent formula solely to build historical input."""
    from hashlib import sha256
    from subprocess import check_output

    source = check_output(["git", "cat-file", "blob", "14e9b34a4f7b8eb38ec5afdbaf13d190f0e632ff"])
    assert sha256(source).hexdigest() == "14c6fc836f737912cdb57f9956c357789d4ac7e60f5ece03362228debc928662"
    authority = {}
    exec(compile(source, "accepted-parent/standalone_spacer.py", "exec"), authority)
    return authority["formulation_from_state"], authority["lab_sample"]


def install_gal_review(source, legacy_gal_spacer):
    """Build the real legacy grid and signed review without current projections."""
    import pandas as pd

    formulate, sample = legacy_gal_spacer
    recipe = formulate(source)
    antifoam = next(row for row in recipe["materials"] if row["name"] == "Defoamer")
    assert antifoam["unit"] == "gal" and antifoam["dose"] == .5 and antifoam["basis"] == "freshwater"
    grid = pd.DataFrame(sample(recipe)["rows"])
    grid.loc[grid["Material"] == "Fresh Water", "Lot No"] = "Lab Sample"
    grid.loc[grid["Material"] == "Defoamer", "Lot No"] = "retain lot"
    for column in ("Concentration", "Mass"):
        grid[column] = grid[column].map(lambda value: f"{value:.12g}")
    composition = {"mode": recipe["mode"], "density_pcf": recipe["density_pcf"],
                   "defoamer": {"dose": .5, "basis": "freshwater"}}
    if recipe["mode"] == "Limestone + Barite":
        composition["solids_lb_per_bbl"] = {name: mass / recipe["volume_bbl"]
                                          for name, mass in recipe["solids_lb"].items()}
    well = source.get("well_data", {})
    old_signature = ps.fingerprint({"composition": composition,
        "bhct": well.get("bhct", source.get("bhct")), "bhst": well.get("bhst", source.get("bhst"))})
    source.setdefault("lab_grid_dfs", {})["Spacer"] = grid
    source.setdefault("lab_source_signatures", {})["Spacer"] = old_signature
    qc = source.setdefault("lab_qc_params", {}).setdefault("Spacer", {})
    # The accepted Phase VII view mounts the unused ramp-up dataset before confirmation.
    qc.update(reviewed=True, rheology={**audit.valid_export_rheology_fixture(),
                                     "bhct_up": rheology.new_rheology_dataset()})
    qc["review_signature"] = et.lab_review_signature(qc, grid)
    return old_signature


@pytest.mark.parametrize("mode,density", [("Limestone", 95), ("Barite", 110),
                                        ("Ferro Bar", 140), ("Limestone + Barite", 110)])
def test_superseded_defoamer_review_cannot_authorize_new_composition(mode, density, legacy_gal_spacer, tmp_path):
    source = hydraulic_lab_state(mode)
    source["fluids_config"]["params"]["Spacer"]["density"] = str(density)
    old_signature = install_gal_review(source, legacy_gal_spacer)
    old_grid = source["lab_grid_dfs"]["Spacer"].set_index("Material")
    old_qc = deepcopy(source["lab_qc_params"]["Spacer"])
    assert old_grid.loc["Defoamer", "Unit"] == "gal/bbl freshwater"
    assert ps.lab_source_signature(source, "Spacer") != old_signature
    with pytest.raises(ValueError, match="Review|Confirm"):
        ps.spacer_lab_payload(source, rebuild=False)
    raw = save_project(SimpleNamespace(session_state=source))
    (tmp_path / "accepted-parent-gal-review.json").write_bytes(raw)
    restored = restore_project(raw)
    restored.session_state["_compiled_doc_bytes"] = b"stale Word"
    CASE.phase(restored, "phase7")
    state = restored.session_state
    qc = state["lab_qc_params"]["Spacer"]
    assert not qc["reviewed"]
    assert qc["rheology"] == old_qc["rheology"]
    new_grid = state["lab_grid_dfs"]["Spacer"].set_index("Material")
    assert new_grid.loc["Defoamer", "Lot No"] == "retain lot"
    assert new_grid.loc["Defoamer", "Unit"] == "lb/bbl freshwater"
    assert new_grid.loc["Defoamer", "Concentration"] == old_grid.loc["Defoamer", "Concentration"]
    assert float(new_grid.loc["Defoamer", "Mass"]) < float(old_grid.loc["Defoamer", "Mass"])
    assert "_compiled_doc_bytes" not in state
    with pytest.raises(ValueError, match="Confirm"):
        ps.spacer_lab_payload(state, rebuild=False)
    widget(restored, "button", "Confirm Measured Lab Results").click().run()
    CASE.healthy(restored)
    assert ps.spacer_lab_payload(restored.session_state, rebuild=False)["rheology"]
    current = save_project(restored)
    (tmp_path / "current-lb-review.json").write_bytes(current)
    reloaded = restore_project(current)
    CASE.phase(reloaded, "phase7")
    assert reloaded.session_state["lab_qc_params"]["Spacer"] == restored.session_state["lab_qc_params"]["Spacer"]
    assert ps.spacer_lab_payload(reloaded.session_state, rebuild=False)["grid"].equals(
        restored.session_state["lab_grid_dfs"]["Spacer"])


def test_uat25_b_default_review_and_dosage_identity():
    source = hydraulic_lab_state("Barite")
    signature = ps.lab_source_signature(source, "Spacer")
    # Accepted A browser receipt, Barite 110 pcf with BHCT/BHST 150/200 F.
    assert signature == "c9383b24a55143f6333773e1402b4da083480fc0db9d157d98b7a63cac1331be"
    baseline = measured(source)
    raw = save_project(SimpleNamespace(session_state=baseline))
    restored = restore_project(raw).session_state.to_dict()
    assert not (sp.DEFAULT_DOSES.keys() & restored[sp.CONFIG_KEY].keys())
    assert ps.spacer_lab_payload(restored, rebuild=False)["grid"].equals(baseline["lab_grid_dfs"]["Spacer"])
    for field, default in sp.DEFAULT_DOSES.items():
        trial = deepcopy(restored)
        trial[sp.CONFIG_KEY][field] = default
        assert ps.lab_source_signature(trial, "Spacer") == signature
        trial[sp.CONFIG_KEY][field] = 0.
        assert ps.lab_source_signature(trial, "Spacer") != signature
        with pytest.raises(ValueError, match="Review|Confirm"):
            ps.spacer_lab_payload(trial, rebuild=False)
        grid = ps.spacer_lab_grid(trial)
        name = {"o_spacer_dose": "O-Spacer", "surfactant_dose": "Surfactant",
                "defoamer_dose": "Defoamer"}[field]
        row = grid.loc[grid["Material"] == name].iloc[0]
        assert row["Mass"] == row["Concentration"] == "0"


def test_uat25_b_reset_keeps_other_inputs_and_cannot_reinstate_review():
    source = hydraulic_lab_state("Barite")
    ps.refresh_spacer_lab(source)
    source["lab_grid_dfs"]["Spacer"].loc[4, "Lot No"] = "D047-lot"
    source["lab_qc_params"]["Spacer"]["rheology"] = audit.valid_export_rheology_fixture()
    app = CASE.app(source)
    CASE.phase(app, "phase7")
    widget(app, "button", "Confirm Measured Lab Results").click().run()
    before = deepcopy(app.session_state["lab_qc_params"]["Spacer"])
    assert before["reviewed"]
    config = deepcopy(app.session_state[sp.CONFIG_KEY])
    CASE.phase(app, "phase6")
    widget(app, "button", "Reset to Defaults").click().run()
    assert app.session_state["lab_qc_params"]["Spacer"] == before
    assert app.session_state[sp.CONFIG_KEY] == config
    app.session_state["_compiled_doc_bytes"] = b"reviewed Word"
    dose = widget(app, "number_input", "Defoamer (lb/US bbl Fresh Water)")
    dose.set_value(.678)
    CASE.phase(app, "phase1")
    assert app.session_state[sp.CONFIG_KEY]["defoamer_dose"] == .678
    assert not app.session_state["lab_qc_params"]["Spacer"]["reviewed"]
    assert "Spacer" not in app.session_state["lab_source_signatures"]
    assert "lab_payload_Spacer" not in app.session_state and "_compiled_doc_bytes" not in app.session_state
    CASE.phase(app, "phase6")
    widget(app, "button", "Reset to Defaults").click().run()
    assert app.session_state[sp.CONFIG_KEY] == config
    CASE.phase(app, "phase7")
    assert not app.session_state["lab_qc_params"]["Spacer"]["reviewed"]
    assert app.session_state["lab_qc_params"]["Spacer"]["rheology"] == before["rheology"]
    assert app.session_state["lab_grid_dfs"]["Spacer"].loc[4, "Lot No"] == "D047-lot"
    with pytest.raises(ValueError, match="Confirm"):
        ps.spacer_lab_payload(app.session_state, rebuild=False)
    widget(app, "button", "Confirm Measured Lab Results").click().run()
    assert ps.spacer_lab_payload(app.session_state, rebuild=False)["rheology"]


def test_uat26_b_received_mud_gel_survives_navigation_without_touching_conventional_qc():
    from unittest.mock import patch
    from phase_7_lab import commit_pending_mud_rpm
    from project_state import MUD_SYSTEM_SPACER_QC
    from standalone_spacer import SYSTEM_CONFIG_KEY

    owner = ("default_project", "proof")
    key = "_rheo_spacer_mud_system_bhct_down_gel_10_min_default_project_proof"
    state = {
        "_spacer_system_lab_owner": owner, "_app_mode_key": "phase6", key: "9",
        "fluids_config": {"active": ["Spacer"], SYSTEM_CONFIG_KEY: {"system": "Mud System"}},
        MUD_SYSTEM_SPACER_QC: {"rheology": {"bhct_down": {"selected": True, "readings": {}}}},
        "lab_qc_params": {"Spacer": {"rheology": {"bhct_down": {"gel_10_min": "17"}}}},
    }
    import streamlit as st
    with patch.object(st, "session_state", state):
        commit_pending_mud_rpm()
        assert state[MUD_SYSTEM_SPACER_QC]["rheology"]["bhct_down"]["gel_10_min"] == "9"
        assert state["lab_qc_params"]["Spacer"]["rheology"]["bhct_down"]["gel_10_min"] == "17"
        assert "_spacer_system_lab_owner" not in state
        state[key] = "90"
        commit_pending_mud_rpm()
        assert state[MUD_SYSTEM_SPACER_QC]["rheology"]["bhct_down"]["gel_10_min"] == "9"
