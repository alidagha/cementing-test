"""Round 10B uses real Build operations and the existing Word pipeline."""
from tests.hpna03c_compatibility import uat26_a_accepted_source

from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import hashlib
import pickle

from docx import Document
from docx.oxml.ns import qn
import pytest

import pumping_simulation as pumping
import phase_10_procedure as report
import project_state
import well_report
import test_audit_regressions as audit
from test_audit_regressions import legacy_word_fixture
from centralizer_fixtures import execute_centralizer
from test_uat_round10a_pumping_simulation import program_state
from test_uat_round9e_dynamic_solver import auxiliary

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")

ANCHOR = "Pumping simulation charts: Not provided."
NA = "Pumping simulation charts: Not applicable."
DESCRIPTION = "Pumping Simulation Charts"
OMITTED = "Pumping simulation charts: Not included."
JOBS = {"casing": 'CSG 9 5/8"', "liner": 'LNR 7"', "tieback": 'TIE BACK LNR 7"'}


def test_optional_simulation_off_bypasses_all_hydraulic_boundaries():
    state = {"job_type": 'CSG 9 5/8"', "_include_cfw128_simulation": False}
    with patch.object(pumping, '_prediction_enabled', side_effect=AssertionError('Prediction policy entered')), \
         patch.object(pumping, '_prediction_request', side_effect=AssertionError('Prediction source entered')), \
         patch.object(pumping.fcm, 'build_three_charts', side_effect=AssertionError('Legacy solver entered')):
        prepared = pumping.prepare_pumping_simulation(state)
        result = pumping.run_pumping_simulation(state)
        signature = pumping.source_signature(state)
        pumping.validate_pumping_report(state, result)
    assert prepared['omitted'] is True and result['message'] == OMITTED
    assert result['figure'] is result['result'] is None
    assert result['source_signature'] == signature
    state['_include_cfw128_simulation'] = True
    with pytest.raises(ValueError):
        pumping.validate_pumping_report(state, result)


@pytest.mark.parametrize('job', [j for j in pumping.chart_model.CHART_JOBS if pumping.centralizer_applicable(j)])
def test_optional_simulation_supported_modes_and_forged_omissions(job):
    state = {'job_type': job, pumping.SIMULATION_PREFERENCE: False}
    result = pumping.run_pumping_simulation(state)
    pumping.validate_pumping_report(state, result)
    for edit in ({'prediction': True}, {'figure': object()}, {'result': object()},
                 {'source_signature': 'forged'}, {'omitted': False}, {'end_state': object()}):
        with pytest.raises(ValueError):
            pumping.validate_pumping_report(state, {**result, **edit})
    state['well_data'] = {'mud_density': '120'}
    with pytest.raises(ValueError):
        pumping.validate_pumping_report(state, result)
    state[pumping.SIMULATION_PREFERENCE] = True
    with patch.object(pumping, '_prediction_enabled', return_value=True), \
         patch.object(pumping, '_prepare_prediction', side_effect=ValueError('Current simulation admission')):
        with pytest.raises(ValueError, match='Current simulation admission'):
            pumping.prepare_pumping_simulation(state)


@pytest.mark.parametrize('job', ['CSG 30"', 'CSG 24"', 'CSG 20"', 'CSG 18 5/8"',
                                 'CMT PLUG', 'CMT SQUEEZE', 'CMT PLUG WITH CT'])
def test_optional_simulation_na_retains_existing_shape(job):
    state = {'job_type': job, pumping.SIMULATION_PREFERENCE: False}
    result = pumping.run_pumping_simulation(state)
    expected = dict(applicable=False, inputs=None, warnings=[], figure=None, result=None)
    if job in ('CMT PLUG', 'CMT SQUEEZE', 'CMT PLUG WITH CT'):
        expected['message'] = 'Not applicable (Plug/Squeeze).'
        signature = project_state.fingerprint({'job': job})
    else:
        signature = project_state.fingerprint(['PUMPING_EXPORT_OMITTED_V1', {'job_type': job}])
        expected.update(omitted=True, message=OMITTED, source_signature=signature)
    assert result == expected
    assert pumping.source_signature(state) == signature
    pumping.validate_pumping_report(state, result)


def test_optional_simulation_cold_off_imports_and_unknown_job():
    import subprocess, sys
    r = subprocess.run([sys.executable, '-B', '-c', '''import sys
import pumping_simulation as p
s={'job_type':'LNR 7"',p.SIMULATION_PREFERENCE:False}
p.prepare_pumping_simulation(s);p.source_signature(s);r=p.run_pumping_simulation(s);p.validate_pumping_report(s,r)
assert not any(n.startswith(('cfw128','p2_kernels','numba','llvmlite')) for n in sys.modules)
'''], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with pytest.raises(ValueError, match='Unsupported chart job'):
        pumping.run_pumping_simulation({'job_type':'unknown',pumping.SIMULATION_PREFERENCE:False})


@pytest.mark.parametrize('selected', [True, False])
@pytest.mark.parametrize('fault', ['hardware', 'lab'])
def test_optional_simulation_retains_independent_export_admission(project, selected, fault):
    state = deepcopy(project)
    state[pumping.SIMULATION_PREFERENCE] = selected
    if fault == 'hardware':
        state['hardware_editor_draft'] = state['hardware_table'].copy(deep=True)
        state['hardware_editor_draft'].loc[0, 'MD (m)'] = 'unfinished'
    else:
        state['lab_qc_params']['Main']['reviewed'] = False
        state['lab_qc_params']['Main'].pop('review_signature', None)
    app = audit.AuditRegressions().app(state)
    audit.AuditRegressions().phase(app, 'phase10')
    assert next(b for b in app.button if b.label == 'Build Word Document').disabled
    assert '_compiled_doc_bytes' not in app.session_state


def test_optional_simulation_off_keeps_standalone_spacer_admission(project):
    state = deepcopy(project)
    state[pumping.SIMULATION_PREFERENCE] = False
    state['fluids_config']['active'].append('Spacer')
    state['fluids_config']['params']['Spacer'] = {'volume': 5., 'density': '80', 'pump_rate': '5'}
    state.update(_compiled_doc_bytes=b'old', _compiled_doc_filename='old.docx', _compiled_doc_signature='old')
    with patch.object(pumping, '_prediction_enabled', side_effect=AssertionError('OFF simulation entered')):
        issues = project_state.prepare_calculations(state)
        assert any('Spacer' in issue for issue in issues)
        assert '_compiled_doc_bytes' not in state
        with patch.object(report.st, 'session_state', state):
            with pytest.raises(ValueError, match='Spacer'):
                report.build_master_context(calculations_prepared=True)


@pytest.fixture(scope="module", params=JOBS)
def project(request):
    kind = request.param
    case = audit.AuditRegressions()
    app = case.configured_app(JOBS[kind])
    geometry = program_state(kind)
    for column in ("Collapse (psi)", "Burst (psi)"):
        geometry["hardware_table"][column] = app.session_state["hardware_table"].iloc[0][column]
    for key in ("hardware_table", "placement_config"):
        app.session_state[key] = deepcopy(geometry[key])
    assert not app.exception and not app.error
    execute_centralizer(app.session_state)
    app.session_state["centralizer_config"]["aux_rheology"] = auxiliary()
    state = app.session_state.to_dict()
    assert project_state.prepare_calculations(state) == []
    pumping.prepare_pumping_simulation(state)
    return state


def run_build(state, *, processor=None, renderer=None, on_execute=None):
    case = audit.AuditRegressions()
    app = case.app(deepcopy(state))
    calls = []
    original = pumping.run_pumping_simulation
    def execute(current):
        result = original(current)
        if on_execute is not None:
            on_execute(result)
        calls.append((deepcopy(current.to_dict()), result))
        return result
    with patch.object(pumping, "run_pumping_simulation", side_effect=execute):
        case.phase(app, "phase10")
        assert not calls, "Simulation ran before Build"
        build = next(button for button in app.button if button.label == "Build Word Document")
        assert not build.disabled, [error.value for error in app.error]
        if processor is not None:
            with patch.object(report, "postprocess_well_report", side_effect=processor):
                build.click().run(timeout=120)
        elif renderer is not None:
            with patch.object(report.DocxTemplate, "render", side_effect=renderer):
                build.click().run(timeout=120)
        else:
            build.click().run(timeout=120)
    assert not app.exception
    return app, calls


def drawing_paragraph(doc, description):
    matches = [p for p in doc.paragraphs if p._p.xpath(f'.//wp:docPr[@descr="{description}"]')]
    assert len(matches) == 1
    return matches[0]


def image_bytes(doc, paragraph):
    rid = paragraph._p.xpath('.//a:blip/@r:embed')
    assert len(rid) == 1
    return doc.part.related_parts[rid[0]].blob


def test_source_signature_is_pure_and_has_no_simulation_or_result_dependency():
    signature = getattr(pumping, "source_signature", None)
    assert callable(signature), "Round 10B has no authoritative pumping source signature"
    state = program_state(fluids={"Main": 2., "Displacement Fluid": 2.})
    before = pickle.dumps(state)
    with patch.object(pumping.fcm, "build_three_charts", side_effect=AssertionError("Signature ran solver")):
        first = signature(state)
        state["yield_point"] = "2"
        assert signature(state) != first
        state["yield_point"] = "1"
        state.update(_unrelated_widget="draft", unrelated_report_text="presentation")
        assert signature(state) == first
        state.pop("_unrelated_widget"); state.pop("unrelated_report_text")
    assert pickle.dumps(state) == before


def test_preparation_failure_blocks_export_and_removes_old_document(project):
    state = deepcopy(project)
    state.update(yield_point="0", _compiled_doc_bytes=b"old", _compiled_doc_filename="old.docx",
                 _compiled_doc_signature="old")
    issues = project_state.prepare_calculations(state)
    assert any("Pumping Simulation" in issue and "YP > 0" in issue for issue in issues), issues
    assert not any(key.startswith("_compiled_doc_") for key in state)


def test_real_build_inserts_actual_three_chart_figure_in_section_iv(project):
    from cement_chart_report import render_chart_png
    baseline = pumping.fcm.plt.get_fignums()
    app, calls = run_build(project)
    assert not app.error, [error.value for error in app.error]
    assert len(calls) == 1, "Build did not execute a fresh Pumping Simulation"
    result = calls[0][1]
    assert len(result["figure"].axes) == 3
    doc = Document(BytesIO(app.session_state["_compiled_doc_bytes"]))
    pumping_paragraph = drawing_paragraph(doc, DESCRIPTION)
    diagnostic = drawing_paragraph(doc, "Static Well Security and Fluid Sequence")
    elements = list(doc._element.body)
    iv = next(p for p in doc.paragraphs if p.text.strip() == "IV. Fluids Sequence")
    v = next(p for p in doc.paragraphs if p.text.strip() == "V. Cementing Program")
    assert elements.index(iv._p) < elements.index(diagnostic._p) < elements.index(pumping_paragraph._p) < elements.index(v._p)
    assert ANCHOR not in [p.text for p in doc.paragraphs]
    png = BytesIO(); result["figure"].savefig(png, format="png", dpi=200, facecolor="white")
    assert image_bytes(doc, pumping_paragraph) == png.getvalue()
    assert image_bytes(doc, diagnostic) == render_chart_png(calls[0][0]["_cement_chart_model"])
    assert any(p._p.xpath('.//wp:docPr[@descr="Pipe Standoff"]') for p in doc.paragraphs)
    word_text = "\n".join(p.text for p in doc.paragraphs)
    assert all(warning not in word_text for warning in result["warnings"])
    assert len(pumping_paragraph._p.xpath('.//w:drawing')) == 1
    original = next(p for p in Document(report.TEMPLATE_PATH).paragraphs if p.text == ANCHOR)
    assert pumping_paragraph._p.pPr.xml == original._p.pPr.xml
    assert len(pumping_paragraph._p.xpath('.//w:lastRenderedPageBreak')) == len(original._p.xpath('.//w:lastRenderedPageBreak'))
    assert pumping.fcm.plt.get_fignums() == baseline
    assert not any(isinstance(value, pumping.fcm.SimResult) for value in app.session_state.to_dict().values())
    saved = audit.round_trip(app.session_state.to_dict())
    assert not any(key.startswith("_pumping") for key in saved)


@pytest.mark.parametrize("job", ["CMT PLUG", "CMT SQUEEZE"])
def test_special_jobs_do_not_execute_and_replace_only_the_pumping_anchor(job):
    case = audit.AuditRegressions()
    app = case.configured_app(job)
    with patch.object(pumping.fcm, "build_three_charts", side_effect=AssertionError("N/A executed solver")):
        case.export(app)
    doc = Document(BytesIO(app.session_state["_compiled_doc_bytes"]))
    text = [p.text for p in doc.paragraphs]
    assert text.count(NA) == 1 and ANCHOR not in text
    assert not any(p._p.xpath(f'.//wp:docPr[@descr="{DESCRIPTION}"]') for p in doc.paragraphs)


def test_protected_template_and_frozen_engine_remain_exact():
    assert hashlib.sha256(uat26_a_accepted_source("master_template.docx")).hexdigest() == "30c3591d6b07e9e68be6e0e9d5bcda5a4831d90a78ede4e5759402d58bdab99d"
    assert hashlib.sha256(Path(pumping.fcm.__file__).read_bytes()).hexdigest() == "ceaaff1311b241c8793fc65b0004a8ca28bef463d93db0957d9b650522bdc5ea"


@pytest.mark.parametrize("failure", ["postprocess", "template", "success"])
def test_owned_figure_is_closed_on_later_failure_without_closing_other_figures(project, failure):
    from streamlit.runtime.scriptrunner import script_runner
    original_cleanup = script_runner._clean_problem_modules
    figures, observed = {}, []
    def after_execute(result):
        figures.update(owned=result["figure"], other=pumping.fcm.plt.figure())
    def before_native_cleanup():
        if figures and not observed:
            active = pumping.fcm.plt.get_fignums()
            observed.append((figures["owned"].number in active, figures["other"].number in active))
        original_cleanup()
    try:
        error = ValueError("deliberate later Word failure")
        with patch.object(script_runner, "_clean_problem_modules", side_effect=before_native_cleanup):
            app, calls = run_build(project, on_execute=after_execute,
                **({"processor": error} if failure == "postprocess" else {"renderer": error} if failure == "template" else {}))
        assert len(calls) == 1
        if failure == "success":
            assert not app.error and "_compiled_doc_bytes" in app.session_state
        else:
            assert any("deliberate later Word failure" in item.value for item in app.error)
            assert "_compiled_doc_bytes" not in app.session_state
        assert observed == [(False, True)], "Build must close only its own figure before native Streamlit cleanup"
    finally:
        for figure in figures.values():
            pumping.fcm.plt.close(figure)


@pytest.mark.parametrize("field", ["plastic_viscosity", "yield_point", "bhsp", "mud_density"])
def test_canonical_mud_and_pressure_sources_change_signature(field):
    state = program_state(fluids={"Main": 2., "Displacement Fluid": 2.})
    old = pumping.source_signature(state)
    state[field] = "17"
    assert pumping.source_signature(state) != old


@pytest.mark.parametrize("edit", ["density", "volume", "pump_rate", "lab", "gel", "aux", "hardware", "target", "host"])
def test_other_consumed_sources_change_signature_without_execution(edit):
    state = program_state("tieback", fluids={"Main": 2., "Spacer Ahead": 1., "Displacement Fluid": 2.})
    old = pumping.source_signature(state)
    if edit in ("density", "volume", "pump_rate"):
        state["fluids_config"]["params"]["Main"][edit] = "117" if edit == "density" else 3.
    elif edit in ("lab", "gel"):
        row = state["lab_qc_params"]["Main"]["rheology"]["bhct_down"]
        if edit == "lab": row["readings"]["300"] = "169"
        else: row["gel_10_min"] = "11"
    elif edit == "aux":
        state["centralizer_config"]["aux_rheology"]["Spacer Ahead"]["300"] = "169"
        assert pumping.source_signature(state) == old  # unused legacy draft
        state["lab_qc_params"]["Spacer Ahead"]["rheology"]["bhct_down"]["readings"]["300"] = "169"
    elif edit == "hardware": state["hardware_table"].at[0, "ID (in)"] = 6.1
    else: state["placement_config"][edit + "_row"] = "changed selection"
    with patch.object(pumping.fcm, "build_three_charts", side_effect=AssertionError("Signature ran solver")):
        assert pumping.source_signature(state) != old


def test_signature_ignores_unused_and_cached_values():
    state = program_state(fluids={"Main": 2., "Displacement Fluid": 2.})
    old = pumping.source_signature(state)
    state["effective_pv"] = state["effective_yp"] = 123.
    state["fluid_data"] = {"Main": {"min_rate": 999., "effective_density": 999.}}
    state["hardware_table"]["Grade"] = "informational"
    state["centralizer_config"]["aux_rheology"]["Spacer"]["300"] = 999.
    state["cement_params"] = {"Main": {"top_mode": "Depth (m MD)", "top_depth": 111., "report_bottom_depth": 222.}}
    state["lab_qc_params"]["Main"]["rheology"]["surface_down"] = {"selected": False}
    assert pumping.source_signature(state) == old


def test_two_builds_execute_twice_from_current_state_and_source_changes_remove_old_doc(project):
    case = audit.AuditRegressions()
    app = case.app(deepcopy(project))
    original = pumping.run_pumping_simulation
    values, figures = [], []
    def execute(current):
        values.append(current["yield_point"])
        result = original(current)
        figures.append(result["figure"])
        return result
    baseline = pumping.fcm.plt.get_fignums()
    with patch.object(pumping, "run_pumping_simulation", side_effect=execute):
        case.phase(app, "phase10")
        assert values == []
        next(button for button in app.button if button.label == "Build Word Document").click().run(timeout=120)
        assert len(values) == 1 and "_compiled_doc_bytes" in app.session_state
        app.session_state["yield_point"] = "16"
        app.session_state["well_data"]["yield_point"] = "16"
        app.run()
        assert len(values) == 1, "Source edit implicitly executed simulation"
        assert "_compiled_doc_bytes" not in app.session_state
        next(button for button in app.button if button.label == "Build Word Document").click().run(timeout=120)
        assert len(values) == 2 and values[-1] == "16"
        assert figures[0] is not figures[1]
        assert not app.exception and not app.error
        assert "_compiled_doc_bytes" in app.session_state
    assert pumping.fcm.plt.get_fignums() == baseline


def test_current_context_contains_only_pumping_source_signature(project):
    state = deepcopy(project)
    with patch.object(report.st, "session_state", state), \
         patch.object(pumping.fcm, "build_three_charts", side_effect=AssertionError("Context ran solver")):
        context = report.build_master_context()
    assert context["pumping_simulation_source"] == pumping.source_signature(state)
    changed = deepcopy(context)
    changed["pumping_simulation_source"] = "different current sources"
    assert report.document_signature(context, report.TEMPLATE_PATH) != report.document_signature(changed, report.TEMPLATE_PATH)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "outside_iv"])
def test_pumping_anchor_guards_are_controlled_and_do_not_run_simulation(project, fault):
    from docxtpl import DocxTemplate
    state = deepcopy(project)
    with patch.object(report.st, "session_state", state):
        context = report.build_master_context()
    template = DocxTemplate(report.TEMPLATE_PATH)
    template.render(report._word_quantity_context(context))
    raw = BytesIO(); template.save(raw)
    doc = Document(BytesIO(raw.getvalue()))
    anchor = next(p for p in doc.paragraphs if p.text == ANCHOR)
    if fault == "missing": anchor._p.getparent().remove(anchor._p)
    elif fault == "duplicate": doc.add_paragraph(ANCHOR)
    else: doc._element.body.insert(len(doc._element.body)-1, anchor._p)
    changed = BytesIO(); doc.save(changed)
    with patch.object(pumping.fcm, "build_three_charts", side_effect=AssertionError("Postprocess ran solver")):
        with pytest.raises(ValueError, match="anchor"):
            well_report.postprocess_well_report(changed.getvalue(), context["well_profile_report"], context["note_vertical"],
                context["cement_chart_report"], context["centralizer_report"], pumping_report={"applicable": False})


def test_arial_assets_file_faces_freeze_geometry_and_fail_closed(tmp_path, monkeypatch):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib import rcParams
    from matplotlib.ft2font import FT2Font
    import chart_fonts
    fig = Figure(figsize=(4, 3), constrained_layout=True)
    FigureCanvasAgg(fig)
    ax = fig.subplots(); ax.plot([0, 1], [0, 1]); ax.set_xlabel('Time (min)')
    fig.canvas.draw(); expected = ax.get_position().bounds
    global_before = dict(rcParams)
    chart_fonts.apply_arial(fig, dpi=fig.dpi)
    fig.canvas.draw()
    assert ax.get_position().bounds == expected
    assert dict(rcParams) == global_before
    from matplotlib.text import Text
    for text in fig.findobj(Text):
        assert FT2Font(text.get_fontproperties().get_file()).family_name == 'Arial'
    assert list(ax.lines[0].get_ydata()) == [0, 1]
    # Even a previously rendered figure must reject changed assets on reuse.
    from copy import deepcopy
    assets = deepcopy(chart_fonts._ASSETS)
    altered = dict(assets)
    key = next(iter(altered)); name, digest = altered[key]
    altered[key] = (name, '0' * 64)
    monkeypatch.setattr(chart_fonts, '_ASSETS', altered)
    with pytest.raises(ValueError, match='asset missing or changed'):
        chart_fonts.apply_arial(fig, dpi=fig.dpi)
    monkeypatch.setattr(chart_fonts, '_ASSETS', assets)
    # A valid existing drawing cannot bypass replacement/missing asset checks.
    monkeypatch.setattr(chart_fonts, '__file__', str(tmp_path / 'chart_fonts.py'))
    with pytest.raises(ValueError, match='asset missing or changed'):
        chart_fonts.apply_arial(fig, dpi=fig.dpi)


def test_uat24_operational_and_mud_review_gate_is_independent_of_simulation(project):
    state = deepcopy(project)
    from tests.centralizer_fixtures import confirm_synthetic_export_lab

    state["fluids_config"]["active"].insert(0, "Pre Flush")
    state["fluids_config"]["params"]["Pre Flush"] = {
        "volume": 5.0, "density": "75.0", "pump_rate": "3", "material_name": "Water"}
    state["preflush_config"] = {"type": "Fresh Water Only", "dead_vol": 0.0}
    project_state.refresh_fluids(state)
    confirm_synthetic_export_lab(state)
    complete = deepcopy(state)
    for selected in (False, True):
        for fluid in ("Pre Flush", "Displacement Fluid"):
            state = deepcopy(complete)
            state[pumping.SIMULATION_PREFERENCE] = selected
            if fluid == "Pre Flush":
                del state[project_state.OPERATIONAL_LAB_REVIEWS]["receipts"][fluid]
            else:
                state["lab_qc_params"][fluid]["reviewed"] = False
            state.update(_compiled_doc_bytes=b"old", _compiled_doc_filename="old.docx",
                         _compiled_doc_signature="old")
            for prepared in (False, True):
                with patch.object(report.st, "session_state", state):
                    with pytest.raises(ValueError, match=rf"{fluid}: Phase VII"):
                        report.build_master_context(calculations_prepared=prepared)
                assert "_compiled_doc_bytes" not in state
