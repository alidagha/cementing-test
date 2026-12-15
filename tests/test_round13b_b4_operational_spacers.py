"""All fifteen jobs use Ahead/Behind as Phase-IV operational fluids."""
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile
import pickle
import pandas as pd
import pytest
from docxtpl import DocxTemplate
import materials_db as db
import engineering_tools as eng
import project_state as ps
import phase_10_procedure as report
import test_audit_regressions as audit
from test_round13b_b3_ct_schematic import state as ct_state

CASE=audit.AuditRegressions()


def operational(job):
    s=ct_state()
    if job!=db.CT_JOB:
        s.update(job_type=job,**audit.valid_export_chart_fixture(job))
        s['cement_params']['Main']['top_job_type']=job
        s['cement_params']['Main']['top_depth']=2000.
    cfg=s['fluids_config'];cfg['active']=['Spacer Ahead','Main','Spacer Behind','Displacement Fluid']
    for name,volume in [('Spacer Ahead',7.),('Spacer Behind',3.)]:
        cfg['params'][name]={'volume':volume,'density':'80','pump_rate':'0.7-1.2','material_name':name+' operational material'}
    ps.refresh_fluids(s)
    return s


@pytest.mark.parametrize('job',db.JOB_TYPES)
def test_all_jobs_operational_ahead_behind_need_no_chemical_rows(job):
    s=operational(job)
    status=eng.compute_phase_status(s)['phase6']
    assert status['level']!='warning',status


@pytest.mark.parametrize('job',['CMT PLUG',db.CT_JOB])
def test_phase6_does_not_mount_ahead_behind_chemical_editors(job):
    app=CASE.app(operational(job));CASE.phase(app,'phase6')
    editors=[x.proto.id for x in app.dataframe if '_editor_spacer_' in x.proto.id]
    assert editors==[],editors


def test_phase4_preserves_inactive_historical_ahead_behind_drafts():
    s=ct_state();s['spacer_dfs']={name:pd.DataFrame([{'Chemical':'Hematite','User Input (% or gal)':5.,'Weighting Agent Type':'Hematite'}]) for name in ['Spacer Ahead','Spacer Behind']}
    s['spacer_initialized_names']=['Spacer Ahead','Spacer Behind']
    before=pickle.dumps(s['spacer_dfs'])
    app=CASE.app(s);CASE.phase(app,'phase4')
    assert pickle.dumps(app.session_state['spacer_dfs'])==before


@pytest.fixture(scope='module')
def existing_guard_context():
    import test_regression_guardrails as guard
    with patch.object(report.st,'session_state',{}):
        state=guard._seed_session()
        # This valid-report fixture supplies current measured Lead/Tail labs.
        from phase_7_lab import build_lab_df_from_phase5
        from centralizer_fixtures import ensure_current_centralizer
        state['bhct']=state['well_data']['bhct']=150.
        if not eng.lab_temperature_valid(state['well_data']['bhct'],state['well_data']['bhst']):
            raise ValueError('Synthetic lab fixture requires valid BHCT/BHST')
        for slurry in ('Lead','Tail'):
            params=state['cement_params'][slurry]
            grid=build_lab_df_from_phase5(
                state.get('cement_additives_dfs',{}).get(slurry,pd.DataFrame()),
                base_cement=params['base_cement'],
                slurry_weight_pcf=state['fluid_data'][slurry]['density'],
                cmt_sg=eng.resolve_cement_sg(params),recalculate_mass=True)
            qc={'rheology':audit.valid_export_rheology_fixture(),
                **audit.thickening_fixture(),**audit.compressive_fixture(),
                'thickening_time':'03:30',
                'api_fl':0.,'free_water':0.,'free_water_45':0.,'surface_hardened_hours':8.}
            eng.validate_lab_masses(grid)
            eng.validate_lab_rheology(qc,slurry)
            eng.validate_lab_collection_results(qc)
            eng.validate_thickening_test(qc)
            eng.validate_compressive_test(qc)
            state.setdefault('lab_grid_dfs',{})[slurry]=grid
            state.setdefault('lab_qc_params',{})[slurry]=qc
            state.setdefault('lab_source_signatures',{})[slurry]=ps.lab_source_signature(state,slurry)
            qc['reviewed']=True
            qc['review_signature']=eng.lab_review_signature(qc,grid)
        ensure_current_centralizer(state)
        from tests.centralizer_fixtures import confirm_synthetic_export_lab
        confirm_synthetic_export_lab(state)
        ctx=report.build_master_context(calculations_prepared=True)
        return deepcopy(state),ctx


def test_historical_behind_chemical_is_absent_from_active_report_context(existing_guard_context):
    state,ctx=existing_guard_context
    assert state['spacer_dfs']['Spacer Behind'].iloc[0]['Chemical']=='Hematite'
    assert not any(r.get('Name')=='Hematite' for r in ctx.get('spacers',[])),ctx['spacers']


def test_existing_template_already_hides_sibling_chemical_tables(existing_guard_context):
    _,ctx=existing_guard_context
    template=DocxTemplate('master_template.docx');template.render(ctx)
    out=BytesIO();template.save(out)
    with ZipFile(BytesIO(out.getvalue())) as z:xml=z.read('word/document.xml').decode()
    assert 'Hematite' not in xml
    assert 'Spacer Formulation Data' not in xml and 'Spacer Additives Data' not in xml
    assert 'Spacer Behind' in xml and 'Pre Flush Data' in xml

@pytest.mark.parametrize('fluid',['Spacer Ahead','Spacer Behind'])
@pytest.mark.parametrize('value',['', '   ', None])
def test_active_operational_spacer_requires_actual_phase_iv_name(fluid,value):
    s=operational('CMT PLUG');s['fluids_config']['params'][fluid]['material_name']=value
    with pytest.raises(ValueError,match='material name'):
        ps.refresh_fluids(s)
    assert eng.compute_phase_status(s)['phase4']['level']!='ok'

@pytest.mark.parametrize('fluid',['Spacer Ahead','Spacer Behind'])
def test_missing_operational_name_remains_unfinished_until_real_ui_edit(fluid):
    s=operational('CMT PLUG');s['fluids_config']['params'][fluid]['material_name']=None
    app=CASE.app(s);CASE.phase(app,'phase4')
    assert eng.compute_phase_status(app.session_state)['phase4']['level']=='warning'
    app.text_input(key='matname_'+fluid).set_value('Actual field & material').run()
    assert eng.compute_phase_status(app.session_state)['phase4']['level']=='ok'

@pytest.mark.parametrize('fluid',['Spacer Ahead','Spacer Behind'])
def test_operational_material_keeps_existing_catalog_default_if_unentered(fluid):
    s=operational('CMT PLUG');s['fluids_config']['params'][fluid].pop('material_name')
    s['fluid_data'].pop(fluid)
    app=CASE.app(s);CASE.phase(app,'phase4')
    assert app.text_input(key='matname_'+fluid).value==db.DEFAULT_MATERIAL_NAMES[fluid]
    assert eng.compute_phase_status(app.session_state)['phase4']['level']=='ok'


def test_uat24_preflush_word_changes_only_gross_fresh_water_label(existing_guard_context, tmp_path):
    import ast
    from subprocess import check_output
    from well_report import postprocess_well_report

    state, _ = existing_guard_context
    state = deepcopy(state)
    state["preflush_config"]["dead_vol"] = 5.0
    source = check_output(["git", "show", "d93720d03a32c0016d6dbdf8e2a3f86f175e5230:phase_10_procedure.py"])
    node = next(n for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == "build_master_context")
    namespace = vars(report).copy()
    exec(compile(ast.Module(body=[node], type_ignores=[]), "accepted-B1-context", "exec"), namespace)
    with patch.object(report.st, "session_state", deepcopy(state)):
        before = namespace["build_master_context"](calculations_prepared=True)
    with patch.object(report.st, "session_state", deepcopy(state)):
        after = report.build_master_context(calculations_prepared=True)
    assert before["preflush"]["rows"][0]["amount"] == "85.0 bbl (incl. 5.0 bbl Dead Volume)"
    assert after["preflush"]["rows"][0]["amount"] == "85.0 bbl"
    assert [row["amount"] for row in after["preflush"]["rows"][1:]] == ["10710.0 lb", "255.0 gal"]

    def render_artifact(context, path):
        template = DocxTemplate(report.TEMPLATE_PATH)
        template.render(report._word_quantity_context(context))
        stream = BytesIO()
        template.save(stream)
        path.write_bytes(postprocess_well_report(
            stream.getvalue(), context["well_profile_report"], context["note_vertical"],
            section_vi_programs={key: context[key] for key in ("has_preflush", "has_spacer", "has_scavenger")}))

    before_path, after_path = tmp_path / "before.docx", tmp_path / "after.docx"
    render_artifact(before, before_path)
    render_artifact(after, after_path)
    with ZipFile(before_path) as a, ZipFile(after_path) as b:
        assert set(a.namelist()) == set(b.namelist())
        assert b"85.0 bbl (incl. 5.0 bbl Dead Volume)" in a.read("word/document.xml")
        for path in a.namelist():
            assert b.read(path) == (a.read(path).replace(b"85.0 bbl (incl. 5.0 bbl Dead Volume)", b"85.0 bbl", 1)
                                    if path == "word/document.xml" else a.read(path))
