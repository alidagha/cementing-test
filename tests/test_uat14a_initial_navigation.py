"""Sidebar presentation is neutral only for actual pristine project sources."""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest
import test_audit_regressions as audit
from engineering_tools import compute_phase_status
from phase_9_centralizer import new_config
import phase_10_procedure as report
import project_state as ps
from test_pre_round14_ui02_navigation_persistence import upload


CASE = audit.AuditRegressions()
PHASES = ("phase1", "phase2_3", "phase4", "phase5", "phase6", "phase7", "phase9", "phase10")


def caption(app, phase):
    return app.radio(key="_app_mode_key").proto.captions[PHASES.index(phase)]


def assert_pristine_captions(app):
    status = compute_phase_status(app.session_state)
    assert status["phase2_3"]["level"] == "warning"
    assert caption(app, "phase2_3") == "⚪ Not Started"
    # The actual fresh default is CSG20: Round16 makes only its simulations N/A.
    assert app.session_state["job_type"] == 'CSG 20"'
    assert status["phase9"] == {"level": "ok", "message": "Not applicable (shallow casing)."}
    assert caption(app, "phase9") == "➖ Not Applicable"


def test_actual_fresh_launch_has_neutral_sidebar_only(tmp_path):
    app = CASE.app()
    state = app.session_state.to_dict()
    (tmp_path / "initialized.json").write_text(json.dumps(audit.namespace["serialize_item"](
        {k: v for k, v in state.items() if not k.startswith("_")}), ensure_ascii=False, indent=2))
    assert app.radio(key="_app_mode_key").value == "phase1"
    assert_pristine_captions(app)
    before = deepcopy(compute_phase_status(app.session_state))
    app.run()
    CASE.healthy(app)
    assert compute_phase_status(app.session_state) == before
    assert_pristine_captions(app)
    assert not any("unsaved changes" in w.value for w in app.warning)


def test_start_new_recreates_neutral_sidebar_without_completed_engineering():
    app = CASE.app()
    app.text_input(key="_w_well_name").set_value("Synthetic previous project").run()
    next(b for b in app.button if "Start New / Clear All Data" in b.label).click().run()
    app.button(key="_confirm_clear_yes").click().run()
    CASE.healthy(app)
    assert app.session_state["well_name"] == ""
    assert app.radio(key="_app_mode_key").value == "phase1"
    assert_pristine_captions(app)


def test_default_navigation_keeps_neutral_captions_and_selection(tmp_path):
    app = CASE.app()
    snapshots = {}
    observed = []
    for phase in ("phase2_3", "phase9", "phase1", "phase4", "phase5", "phase6", "phase7", "phase10", "phase1"):
        CASE.phase(app, phase)
        assert app.radio(key="_app_mode_key").value == phase
        snapshots[phase] = audit.namespace["serialize_item"](
            {k: v for k, v in app.session_state.to_dict().items() if not k.startswith("_")})
        observed.append((caption(app, "phase2_3"), caption(app, "phase9")))
        assert not any("unsaved changes" in w.value for w in app.warning)
    (tmp_path / "navigation.json").write_text(json.dumps(snapshots, ensure_ascii=False, indent=2))
    assert all(pair == ("⚪ Not Started", "➖ Not Applicable") for pair in observed)
    # The same real predicate must reject edits and malformed/partial Mud
    # records; recognizing a lazy mount never grants engineering admission.
    import ast
    from placement import EXCESS_FIELDS
    namespace = {**audit.namespace, "json": json, "materials_db": audit.materials_db,
                 "DOC_CONTROL_DEFAULTS": ps.DOC_CONTROL_DEFAULTS,
                 "WELL_DATA_DEFAULTS": ps.WELL_DATA_DEFAULTS, "EXCESS_FIELDS": EXCESS_FIELDS}
    node = next(n for n in audit.tree.body if isinstance(n, ast.FunctionDef)
                and n.name == "_navigation_sources_not_started")
    exec(compile(ast.Module(body=[node], type_ignores=[]), "main.py", "exec"), namespace)
    pristine = namespace["_navigation_sources_not_started"]
    state = {k: deepcopy(v) for k, v in app.session_state.to_dict().items() if ps.is_project_key(k)}
    assert pristine(state)
    assert "Displacement Fluid" not in state.get("lab_qc_params", {})
    hydraulic = CASE.app({"job_type": 'CSG 9 5/8"'})
    for phase in ("phase4", "phase7"):
        CASE.phase(hydraulic, phase)
    assert 'Displacement Fluid' not in hydraulic.session_state.get('lab_qc_params', {})
    from rheology import new_rheology_dataset
    # Explicit unchanged legacy empty record, not a fabricated measured/reviewed source.
    blank = {'rheology': {'bhct_down': {**new_rheology_dataset(), 'gel_10_sec': '-', 'gel_10_min': '-'}}}
    state.setdefault("lab_qc_params", {})["Displacement Fluid"] = blank
    assert pristine(state)
    mutations = []
    for field, value in (("selected", True), ("selected", 0), ("gel_10_sec", ""), ("unknown", None)):
        changed = deepcopy(state)
        changed["lab_qc_params"]["Displacement Fluid"]["rheology"]["bhct_down"][field] = value
        mutations.append(changed)
    for value in (None, 0, False, "0", " "):
        changed = deepcopy(state)
        changed["lab_qc_params"]["Displacement Fluid"]["rheology"]["bhct_down"]["readings"]["300"] = value
        mutations.append(changed)
    changed = deepcopy(state)
    del changed["lab_qc_params"]["Displacement Fluid"]["rheology"]["bhct_down"]["readings"]["300"]
    mutations.append(changed)
    changed = deepcopy(state); changed["lab_qc_params"]["Displacement Fluid"]["reviewed"] = False
    mutations.append(changed)
    for changed in mutations:
        before = audit.namespace["serialize_item"](changed)
        assert not pristine(changed)
        assert audit.namespace["serialize_item"](changed) == before


@pytest.mark.parametrize("project", [
    {"well_name": "Operator work"},
    {"well_geometry": {"version": 1, "type": "Vertical", "td_m": 100.0}},
    {"well_geometry": {"version": 1, "type": "Vertical", "td_m": -1.0}},
    {"mud_density": "unreadable"},
    {"centralizer_config": {**new_config(), "physics_mode": "dynamic"}},
    {"centralizer_config": {**new_config(), "zones": [{"top_md": 100.0}]}},
    {"placement_config": {"job_type": 'CSG 9 5/8"', "excess_csg_oh_pct": 0.0}},
    {"fluids_config": {"active": ["Displacement Fluid"], "params": {"Main": {"volume": 1.0}}}},
])
def test_meaningful_or_invalid_sources_keep_actionable_computed_warnings(project):
    # Keep these actionable negatives on a genuinely applicable job.
    app = CASE.app({"job_type": 'CSG 9 5/8"', **deepcopy(project)})
    before = deepcopy(compute_phase_status(app.session_state))
    for phase in ("phase2_3", "phase9"):
        assert before[phase]["level"] == "warning"
        assert caption(app, phase) == "⚠️ Needs Review"
    app.run()
    CASE.healthy(app)
    assert compute_phase_status(app.session_state) == before
    for phase in PHASES:
        if phase == "phase10":
            assert caption(app, phase) == ""
        else:
            expected = {"ok": "✅ Complete", "warning": "⚠️ Needs Review", "empty": "⚪ Not Started"}
            assert caption(app, phase) == ("➖ Not Applicable" if phase == "phase9" and before[phase]["level"] == "ok" and before[phase]["message"].startswith("Not applicable (") else expected[before[phase]["level"]])


def test_real_job_change_does_not_hide_unexecuted_centralizer():
    app = CASE.app()
    options = list(app.radio(key="_app_mode_key").options)
    app.selectbox(key="_w_job_type").set_value('CSG 9 5/8"').run()
    CASE.healthy(app)
    assert caption(app, "phase9") == "⚠️ Needs Review"
    assert caption(app, "phase2_3") == "⚠️ Needs Review"
    assert list(app.radio(key="_app_mode_key").options) == options
    assert app.radio(key="_app_mode_key").value == "phase1"


@pytest.mark.parametrize("project", [{"job_type": 'CSG 20"'}, {"well_name": "Loaded unfinished project"},
                                     {"job_type": 'CSG 9 5/8"'}])
def test_actual_loaded_checkpoint_keeps_warning_and_exact_receipt(project):
    app = CASE.app()
    with upload(app, json.dumps(project).encode()):
        app.run()
        CASE.healthy(app)
        receipt = app.session_state["_saved_sig"]
        assert app.session_state["last_loaded_hash"]
        assert caption(app, "phase2_3") == "⚠️ Needs Review"
        if app.session_state["job_type"] == 'CSG 20"':
            assert compute_phase_status(app.session_state)["phase9"] == {
                "level": "ok", "message": "Not applicable (shallow casing)."}
            assert caption(app, "phase9") == "➖ Not Applicable"
        else:
            assert caption(app, "phase9") == "⚠️ Needs Review"
        app.run()
        CASE.healthy(app)
        assert app.session_state["_saved_sig"] == receipt
        assert not any("unsaved changes" in w.value for w in app.warning)


def test_neutral_caption_does_not_authorize_word_or_change_engineering_status():
    app = CASE.app()
    before = deepcopy(compute_phase_status(app.session_state))
    state = app.session_state.to_dict()
    assert ps.prepare_calculations(deepcopy(state))
    for prepared in (False, True):
        independent = deepcopy(state)
        with patch.object(report.st, "session_state", independent):
            with pytest.raises(ValueError):
                report.build_master_context(calculations_prepared=prepared)
        assert "_compiled_doc_bytes" not in independent
    CASE.phase(app, "phase10")
    assert not [b for b in app.button if b.label == "Build Word Document" and not b.disabled]
    assert compute_phase_status(app.session_state) == before
    assert "_compiled_doc_bytes" not in app.session_state


@pytest.mark.parametrize("phase,widget,value", [
    ("phase2_3", "_w_geometry_type", "Vertical"),
    ("phase9", "_centralizer_placement", "direct"),
])
def test_first_real_phase_input_refreshes_caption_without_changing_status_level(phase, widget, value):
    # Phase IX has controls only on an applicable job; the fresh default is N/A.
    app = CASE.app({"job_type": 'CSG 9 5/8"'} if phase == "phase9" else None)
    CASE.phase(app, phase)
    if phase == "phase9":
        assert caption(app, phase) == "⚠️ Needs Review"
    else:
        assert_pristine_captions(app)
    before = deepcopy(compute_phase_status(app.session_state))
    control = app.selectbox(key=widget) if phase == "phase2_3" else app.radio(key=widget)
    control.set_value(value).run()
    CASE.healthy(app)
    assert app.radio(key="_app_mode_key").value == phase
    assert caption(app, phase) == "⚠️ Needs Review"
    assert compute_phase_status(app.session_state)[phase]["level"] == before[phase]["level"] == "warning"


@pytest.mark.parametrize("job", ["CMT PLUG", "CMT SQUEEZE", "CMT PLUG WITH CT"])
def test_nonapplicable_centralizer_caption_keeps_original_semantics(job):
    app = CASE.app({"job_type": job})
    assert compute_phase_status(app.session_state)["phase9"]["level"] == "ok"
    assert "Not applicable" in compute_phase_status(app.session_state)["phase9"]["message"]
    assert caption(app, "phase9") == "➖ Not Applicable"


@pytest.mark.parametrize('phase',PHASES)
def test_b6_one_application_title_and_same_interaction_well_identity(phase):
    app=CASE.app()
    app.text_input(key='_w_well_name').set_value('B6 current identity').run()
    CASE.phase(app,phase)
    assert sum(x.value=='Cementing Design Program' for x in app.title)==1
    assert any('B6 current identity' in x.value for x in app.caption)
    assert list(app.radio(key='_app_mode_key').options)==['Phase I: Document Control','Phase II & III: Well Data','Phase IV: Fluids Sequence','Phase V: Cement Program','Phase VI: Pre-flush & Spacer','Phase VII: Lab Report','Phase IX: Centralizer','Phase X: Procedure & Export']


def test_b10_compact_shell_keeps_unique_doc_facts_and_no_autosave():
    app = CASE.app()
    assert 'NIDC program metadata.' not in [x.value for x in app.caption]
    assert 'No autosave. Download your project before closing.' in [x.value for x in app.caption]
    for key,value in [('_w_well_name','B10 Well'),('_w_rig_name','B10 Rig')]:
        app.text_input(key=key).set_value(value).run()
    summaries = [x.value for x in app.info if x.value.startswith('**Summary:**')]
    assert summaries == []
    assert app.text_input(key='_w_rig_name').value == 'B10 Rig'
    assert app.text_input(key='_w_well_name').value == 'B10 Well'
    assert app.session_state['hole_size'] == next(x for x in app.text_input if x.label == 'Hole Size (in)').value
    assert app.session_state['cementing_method'] == next(x for x in app.selectbox if x.label == 'Cementing Method').value
    assert any('B10 Well' in x.value for x in app.caption)
    assert [x.value for x in app.warning if 'unsaved changes' in x.value] == ['You have unsaved changes. Prepare, then download to save.']
    assert 'Prepare, then download to save.' not in [x.value for x in app.caption]


@pytest.mark.parametrize("active,rate,expected", [
    ([], "4", "⚪ Not Started"),
    (["Main"], "", "⚪ Not Started"),
    (["Main", "Displacement Fluid"], "4", "➖ Not Applicable"),
    (["Main", "Pre Flush"], "4", "⚠️ Needs Review"),
])
def test_uat28_h_phase6_display_depends_on_actual_fluid_selection(active, rate, expected):
    project = {
        "job_type": "CMT PLUG",
        "mud_density": "90",
        "fluids_config": {"active": active, "params": {
            name: {"volume": 10.0, "density": "118" if name == "Main" else "90",
                   "pump_rate": rate}
            for name in active
        }},
    }
    app = CASE.app(project)
    assert caption(app, "phase6") == expected
    baseline = compute_phase_status(app.session_state)
    CASE.phase(app, "phase6")
    CASE.healthy(app)
    assert compute_phase_status(app.session_state)["phase4"] == baseline["phase4"]
    if expected == "➖ Not Applicable":
        assert any(i.value == "Not Applicable: No Pre-flush or Spacer is selected in Phase IV." for i in app.info)
        assert not any("determine whether" in w.value for w in app.warning)
    elif "Pre Flush" not in active:
        assert any("Complete Fluid Selection in Phase IV" in w.value for w in app.warning)
        assert not any(i.value.startswith("Not Applicable:") for i in app.info)
