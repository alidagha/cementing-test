"""Round 9G consumes current calculations; the frozen Companion owns presentation."""
from tests.hpna03c_compatibility import uat26_a_accepted_source

from copy import deepcopy
from io import BytesIO
import hashlib
import importlib
import importlib.util
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pandas as pd
import pytest
from docx import Document
from docx.oxml.ns import qn
from docxtpl import DocxTemplate

import centralizer_adapter as adapter
import engineering_tools
import materials_db
import phase_9_centralizer as phase9
import phase_10_procedure as report
import well_report
import test_audit_regressions as audit
from test_uat_round9f_phase9 import configured, historical_optimize
from centralizer_fixtures import assert_operational_dynamic_rejected, execute_centralizer
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")

BODY = "Recommended Centralizer Performance Data is Based on API 10D Specifications."
IX = "IX. Centralizer Placement Recommendation"
X = "X. Cementing Procedure"
TEMPLATE_SHA = "30c3591d6b07e9e68be6e0e9d5bcda5a4831d90a78ede4e5759402d58bdab99d"


def bridge():
    assert importlib.util.find_spec("centralizer_report"), "Current-result Word bridge is missing"
    return importlib.import_module("centralizer_report")


@pytest.fixture(scope="module")
def catalog():
    return adapter.load_official_catalog()


@pytest.fixture(scope="module")
def word_state():
    return audit.AuditRegressions().configured_app('CSG 9 5/8"').session_state.to_dict()


def context(state):
    with patch.object(report.st, "session_state", deepcopy(state)):
        return report.build_master_context(calculations_prepared=True)


def render(ctx):
    doc = DocxTemplate(report.TEMPLATE_PATH)
    doc.render(report._word_quantity_context(ctx))
    output = BytesIO(); doc.save(output)
    return well_report.postprocess_well_report(output.getvalue(), ctx["well_profile_report"],
        ctx["note_vertical"], ctx["cement_chart_report"], ctx["centralizer_report"])


def ix_region(doc):
    elements = list(doc._element.body)
    text = lambda element: "".join(
        t.text or "" for t in element.iter(qn("w:t")))
    start = next(i for i,e in enumerate(elements) if text(e) == IX)
    end = next(i for i,e in enumerate(elements) if text(e) == X)
    return elements[start:end]


@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
def test_direct_counts_consume_exact_frozen_placement(catalog, kind):
    state = configured(catalog, kind)
    payload = adapter.build_static_payload(state, state["centralizer_config"]["zones"], catalog)
    frozen = adapter.centralizer_engine
    expected = frozen.place_zone_centralizers(payload["zones"][0], payload["casing"]["joint_length"],
        anchor=frozen._zone_anchor(payload["job_type"], payload["zones"], 0, []),
        shoe_md=payload["wellbore"]["string_shoe"])["count"]
    result = phase9.execute(state, catalog)
    assert result["zones"][0].get("count") == expected, "Direct count is absent or inferred"


def test_phase9_is_no_longer_word_advisory():
    assert engineering_tools.WORD_ADVISORY_PHASES == frozenset({"phase9"})


@pytest.mark.parametrize("condition", ["never", "stale", "failed"])
def test_direct_context_cannot_bypass_current_result(word_state, catalog, condition):
    state = deepcopy(word_state)
    state.pop("_centralizer_result", None); state.pop("_centralizer_signature", None)
    if condition != "never":
        geometry = adapter.to_engine_geometry(state)
        config = phase9.new_config()
        config["placement_mode"] = "direct"
        product = adapter.filter_official_products(catalog, geometry["casing"]["od"] / .0254)[0]
        config["zones"] = [dict(top_md=0., bottom_md=3000., density="1/3", target_standoff_pct=70.,
            product_nr=product["nr"], custom_product_id=None)]
        state["centralizer_config"] = config
        result = phase9.execute(state, catalog)
        assert result["mode"] == "direct" and phase9.result_is_current(state, catalog)
        if condition == "stale":
            state["centralizer_config"]["zones"][0]["target_standoff_pct"] = 71.
        else:
            with patch.object(adapter, "solve_static", side_effect=ValueError("failed")):
                with pytest.raises(ValueError, match="failed"):
                    phase9.execute(state, catalog)
            assert "_centralizer_result" not in state and "_centralizer_signature" not in state
    prepared = context(state)["centralizer_report"]
    assert prepared["current"] is False and prepared["view"] is None
    assert not phase9.result_is_current(state)


@pytest.mark.parametrize("physics", ["static", "dynamic"])
@pytest.mark.parametrize("mode", ["direct", "optimize"])
@pytest.mark.parametrize("custom", [False, True])
def test_companion_view_owns_report_without_solver_rerun(catalog, physics, mode, custom):
    import agco_runtime
    import cement_charts_engine as companion

    state = configured(catalog, mode=mode, use_custom=custom)
    if physics == "dynamic":
        assert_operational_dynamic_rejected(state, catalog)
    if mode == "optimize":
        config = state["centralizer_config"]
        selected = config["zones"][0]
        legacy = historical_optimize(state, catalog)
        assert legacy["profile"]["centralizer_md"] and legacy["mode"] == "optimize"
        assert legacy["zones"][0]["product_name"] == adapter.resolve_zone_product(
            selected, catalog, config["custom_products"])["name"]
        product = ({"source": "custom", "custom_product_id": selected["custom_product_id"]} if custom
                   else {"source": "official", "nr": selected["product_nr"]})
        # A low target establishes an achieved receipt for this consumer test.
        config["optimize_plan"]["regions"][0].update(product=product, target_standoff_pct=1.)
        config["zones"] = []
        with patch.object(adapter, "solve_static", side_effect=AssertionError("Legacy Optimize used")):
            result = phase9.execute(state, catalog)
        assert result["status"] == "ACHIEVED"
        assert all(zone["product_name"] == legacy["zones"][0]["product_name"] for zone in result["zones"])
    else:
        result = phase9.execute(state, catalog)
    assert result["mode"] == mode and phase9.result_is_current(state, catalog)
    before = deepcopy(state)
    with patch.object(adapter, "solve_static", side_effect=AssertionError("report ran Static")), \
         patch.object(adapter, "solve_dynamic", side_effect=AssertionError("report ran Dynamic")), \
         patch.object(adapter.centralizer_engine, "compute_standoff_profile", side_effect=AssertionError("report ran physics")), \
         patch.object(adapter.centralizer_engine, "optimize_placement", side_effect=AssertionError("report optimized")), \
         patch.object(agco_runtime, "run_optimize", side_effect=AssertionError("report ran AGCO")):
        prepared = bridge().prepare_report(state)
    assert prepared["view"] == companion.build_view(prepared["analysis"])
    view = prepared["view"]
    assert view["n_rigid"] + view["n_spring"] == view["n_cent"]
    assert len(view["zone_rows"]) == len(state["_centralizer_result"]["zones"])
    assert prepared["analysis"]["between_md"] == state["_centralizer_result"]["profile"]["between_md"]
    assert prepared["analysis"]["between_stdf"] == state["_centralizer_result"]["profile"]["between_stdf"]
    pd.testing.assert_frame_equal(state["hardware_table"], before["hardware_table"])
    assert state["centralizer_config"] == before["centralizer_config"]
    assert state["_centralizer_result"] == before["_centralizer_result"]


@pytest.mark.parametrize("job", materials_db.JOB_TYPES)
def test_centralizer_note_is_sequential_and_applicable(job):
    notes = report.build_ordered_notes(job, {}, 40., [], False, is_vertical=True)
    assert [int(n.split(":")[0].split()[1]) for n in notes["all_notes"]] == list(range(1,len(notes["all_notes"])+1))
    if adapter.centralizer_applicable(job):
        assert notes["all_notes"][-1].endswith(BODY)
        assert notes["all_notes"][-2].endswith("The Well is Considered Vertical")
    else:
        assert not any(BODY in n for n in notes["all_notes"])


def test_template_is_byte_frozen():
    assert hashlib.sha256(uat26_a_accepted_source("master_template.docx")).hexdigest() == TEMPLATE_SHA


def test_companion_renderer_is_real_and_temp_is_removed(catalog):
    import cement_charts_engine as companion
    state = configured(catalog); phase9.execute(state, catalog)
    prepared = bridge().prepare_report(state)
    paths = []
    original = companion.render_pipe_standoff_chart
    def render_chart(analysis, path, **kwargs):
        paths.append(Path(path)); return original(analysis, path, **kwargs)
    with patch.object(companion, "render_pipe_standoff_chart", side_effect=render_chart):
        png = bridge().render_chart_png(prepared)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(paths) == 1 and not paths[0].parent.exists()


@pytest.mark.parametrize("job", ['CSG 9 5/8"','LNR 7"','TIE BACK LNR 7"','CMT PLUG','CMT SQUEEZE'])
def test_actual_docx_tables_chart_note_and_page_transition(word_state, job):
    import cement_charts_engine as companion
    from project_state import prepare_calculations
    state = audit.AuditRegressions().configured_app(job).session_state.to_dict()
    assert prepare_calculations(state) == []
    execute_centralizer(state, zones=3, custom=job.startswith("LNR"))
    ctx = context(state)
    before = hashlib.sha256(uat26_a_accepted_source("master_template.docx")).hexdigest()
    png = None
    if adapter.centralizer_applicable(job):
        png = bridge().render_chart_png(ctx["centralizer_report"])
        with patch.object(bridge(), "render_chart_png", return_value=png) as call:
            result = render(ctx)
        assert call.call_count == 1
    else:
        with patch.object(companion, "render_pipe_standoff_chart", side_effect=AssertionError("N/A chart")):
            result = render(ctx)
    doc = Document(BytesIO(result))
    region = ix_region(doc)
    text = "\n".join("".join(t.text or "" for t in element.iter(qn("w:t"))) for element in region)
    tables = [table for table in doc.tables if table._tbl in region]
    drawings = [element for element in region if element.xpath('.//w:drawing')]
    assert len(region[-1].xpath('.//w:br[@w:type="page"]')) == 1
    assert '{{' not in text and '{%' not in text
    if png is None:
        assert not tables and not drawings and BODY not in text
        assert text.count("Not applicable (Plug/Squeeze).") == 1
    else:
        assert len(tables) == 2 and len(drawings) == 1
        view = companion.build_view(ctx["centralizer_report"]["analysis"])
        assert tables[0].cell(1,1).text == f"{view['top_cent_md']:.1f} m"
        assert tables[0].cell(1,3).text == str(view['n_cent'])
        assert tables[0].cell(2,1).text == f"{view['bottom_cent_md']:.1f} m"
        assert tables[0].cell(2,3).text == str(view['n_rigid'])
        assert tables[0].cell(3,1).text == f"{view['shoe']:.1f} m"
        assert tables[0].cell(3,3).text == str(view['n_spring'])
        assert len(tables[1].rows) == 2+len(view['zone_rows']) == 5
        for row, values in zip(tables[1].rows[2:],view['zone_rows']):
            assert [cell.text for cell in row.cells] == [f"{values['bottom_md']:.1f}",str(values['number']),
                values['cent_per_joint'],values['kind_display'],f"{values['min_stdf_pct']:.1f}",f"{values['min_depth']:.1f}"]
        assert text.count(ctx['note_centralizer']) == 1
        assert ctx['all_notes'][-1] == ctx['note_centralizer']
        blip=drawings[0].xpath('.//a:blip')[0]
        part=doc.part.related_parts[blip.get(qn('r:embed'))]
        assert part.blob == png
        inline=drawings[0].xpath('.//wp:inline')[0]
        assert inline.find(qn('wp:docPr')).get('descr')=='Pipe Standoff'
        extent=inline.find(qn('wp:extent'))
        assert int(extent.get('cx'))<=3381375 and int(extent.get('cy'))<=5000625
        assert int(extent.get('cx'))/int(extent.get('cy')) == pytest.approx(3.2/6.,abs=1e-6)
    assert hashlib.sha256(uat26_a_accepted_source("master_template.docx")).hexdigest() == before == TEMPLATE_SHA


@pytest.mark.parametrize("job", ['CSG 30"','CSG 24"','CSG 20"','CSG 18 5/8"'])
def test_shallow_csg_gets_centralizer_without_open_hole_notes(word_state,job):
    from project_state import prepare_calculations
    state=deepcopy(word_state); state.update(audit.valid_export_chart_fixture(job),job_type=job)
    execute_centralizer(state)
    assert prepare_calculations(state) == []
    ctx=context(state)
    assert ctx['centralizer_report']['applicable'] is False
    assert ctx['has_centralizer'] is False and not ctx['has_open_hole_notes']
    assert not ctx['note_hydrostatic'] and not ctx['note_porefrac']
    doc = Document(BytesIO(render(ctx)))
    region = ix_region(doc)
    assert not [table for table in doc.tables if table._tbl in region]
    assert not any(element.xpath('.//w:drawing') for element in region)
    text = "\n".join(p.text for p in doc.paragraphs)
    assert text.count("Not applicable (shallow casing).") == 1 and BODY not in text
    assert len(region[-1].xpath('.//w:br[@w:type="page"]')) == 1
    assert doc.element.body.xpath('.//wp:docPr[@descr="Static Well Security and Fluid Sequence"]')


@pytest.mark.parametrize("physics",["static","dynamic"])
@pytest.mark.parametrize("mode",["direct","optimize"])
def test_all_four_modes_actual_word_without_execution_during_export(word_state,physics,mode):
    from project_state import prepare_calculations
    state=deepcopy(word_state)
    assert prepare_calculations(state)==[]
    if physics=='dynamic':
        from test_uat_round9e_dynamic_solver import readings
        state['lab_qc_params']['Main']['rheology']['bhct_down'].update(selected=True,readings=readings())
        qc=state['lab_qc_params']['Main']
        engineering_tools.validate_lab_rheology(qc,'Main')
        qc['reviewed']=True
        qc['review_signature']=engineering_tools.lab_review_signature(qc,state['lab_grid_dfs']['Main'])
    execute_centralizer(state, mode="direct", custom=physics == "dynamic")
    if mode == "optimize":
        from test_uat_round9f_phase9 import custom, historical_optimize
        catalog = adapter.load_official_catalog()
        legacy = historical_optimize(state, catalog)
        assert legacy["profile"]["centralizer_md"] and legacy["mode"] == "optimize"
        geometry = adapter.to_engine_geometry(state)
        pipe = geometry["casing"]["od"] / adapter.INCH_TO_M
        hole = min(geometry["wellbore"]["hole_size"], geometry["wellbore"]["prev_casing_id"]) / adapter.INCH_TO_M
        cfg = state["centralizer_config"]
        product = custom("word-agco", pipe_size_in=pipe, hole_size_in=hole,
                         max_od_in=hole - .02, min_od_in=hole - .02)
        cfg["custom_products"].append(product)
        cfg["placement_mode"] = "optimize"
        cfg["optimize_plan"]["regions"][0].update(
            product={"source": "custom", "custom_product_id": "word-agco"}, target_standoff_pct=1.)
        assert phase9.execute(state)["status"] == "ACHIEVED"
    if physics == 'dynamic':
        invalid = deepcopy(state)
        invalid['centralizer_config']['physics_mode'] = 'dynamic'
        prepared = context(invalid)['centralizer_report']
        assert prepared['current'] is False and prepared['view'] is None
    with patch.object(adapter,'solve_static',side_effect=AssertionError('export executed Static')), \
         patch.object(adapter,'solve_dynamic',side_effect=AssertionError('export executed Dynamic')), \
         patch.object(adapter.centralizer_engine,'compute_standoff_profile',side_effect=AssertionError('export ran physics')), \
         patch.object(adapter.centralizer_engine,'optimize_placement',side_effect=AssertionError('export optimized')):
        ctx=context(state)
        result=render(ctx)
    assert len(ix_region(Document(BytesIO(result))))>4


def test_target_miss_exports_warning_once_before_sequential_note(word_state):
    from project_state import prepare_calculations
    state=deepcopy(word_state)
    state['well_auto_fields']['bhsp']=False
    state['well_geometry']={'version':1,'type':'Directional','survey':pd.DataFrame(
        [[0.,0.,0.],[1500.,65.,30.],[3300.,85.,80.]],columns=['MD','Deviation','Azimuth'])}
    assert prepare_calculations(state)==[]
    execute_centralizer(state,custom=True,target=100.)
    product=state['centralizer_config']['custom_products'][0]
    product.update(kind='spring',bows=6,min_od_in=9.625,restoring_force_lbf=50.,starting_force_lbf=10.,running_force_lbf=10.)
    phase9.execute(state)
    assert any(not z['meets_target'] for z in state['_centralizer_result']['zones'])
    assert engineering_tools.compute_phase_status(state)['phase9']['level']=='ok'
    ctx=context(state)
    doc=Document(BytesIO(render(ctx)))
    paragraphs=[p.text for p in doc.paragraphs]
    assert paragraphs.count(bridge().WARNING)==1
    assert paragraphs[paragraphs.index(ctx['note_centralizer'])-1]==bridge().WARNING


def test_met_target_has_no_warning_and_full_note_sequence(word_state):
    import re
    from project_state import prepare_calculations
    state=deepcopy(word_state);assert prepare_calculations(state)==[]
    execute_centralizer(state)
    ctx=context(state);doc=Document(BytesIO(render(ctx)))
    assert not ctx['centralizer_report']['warning']
    assert bridge().WARNING not in '\n'.join(p.text for p in doc.paragraphs)
    from html import unescape
    texts=[''.join(t.text or '' for t in p.iter(qn('w:t'))) for p in doc._element.body.xpath('.//w:p')]
    notes=[text.strip() for text in texts if re.match(r'^NOTE \d+:',text.strip())]
    assert notes==[unescape(n) for n in ctx['all_notes']]
    assert [int(n.split(':')[0].split()[1]) for n in notes]==list(range(1,len(notes)+1))


def test_manual_collision_uses_generated_numbers_not_permanent_twenty():
    specs={'exec_summary_text':{'generated':''},'procedure_text':{'generated':''}}
    report.validate_manual_numbering({'exec_summary_text':'NOTE 20: Extra'},specs,['NOTE 1: First'])
    with pytest.raises(ValueError,match='conflicts'):
        report.validate_manual_numbering({'exec_summary_text':'NOTE 2: Extra'},specs,['NOTE 2: '+BODY])


def test_signature_changes_with_current_result_and_restore_requires_execute(word_state):
    from project_state import prepare_calculations
    state=deepcopy(word_state);assert prepare_calculations(state)==[]
    execute_centralizer(state)
    before=report.document_signature(context(state),report.TEMPLATE_PATH)
    state['centralizer_config']['zones'][0]['density']='1/2'
    assert context(state)['centralizer_report']['current'] is False
    phase9.execute(state)
    assert report.document_signature(context(state),report.TEMPLATE_PATH)!=before
    restored=audit.round_trip(state)
    assert not any(k.startswith('_centralizer') for k in restored)
    assert context(restored)['centralizer_report']['current'] is False
    phase9.execute(restored)
    assert context(restored)['centralizer_report']['applicable']


def test_renderer_failure_cleans_temp_files_and_figures(catalog):
    import cement_charts_engine as companion
    state=configured(catalog);phase9.execute(state,catalog)
    prepared=bridge().prepare_report(state);paths=[]
    figures=companion.plt.get_fignums()
    def fail(analysis,path,**kwargs):
        paths.append(Path(path));Path(path).write_bytes(b'partial')
        companion.plt.figure()
        raise ValueError('controlled renderer failure')
    with patch.object(companion,'render_pipe_standoff_chart',side_effect=fail):
        with pytest.raises(ValueError,match='controlled'):bridge().render_chart_png(prepared)
    assert not paths[0].parent.exists()
    assert companion.plt.get_fignums()==figures


def test_concurrent_companion_renders_are_isolated(catalog):
    from concurrent.futures import ThreadPoolExecutor
    a=configured(catalog);b=deepcopy(a)
    b['centralizer_config']['zones'][0]['density']='1/1'
    phase9.execute(a,catalog);phase9.execute(b,catalog)
    reports=[bridge().prepare_report(s) for s in (a,b)]
    expected=[bridge().render_chart_png(p) for p in reports]
    with ThreadPoolExecutor(max_workers=2) as pool:
        actual=list(pool.map(bridge().render_chart_png,reports))
    assert actual==expected and actual[0]!=actual[1]


@pytest.mark.parametrize('condition',['never','stale','failed','restored'])
def test_phase_x_ui_blocks_noncurrent_result_and_keeps_phase9_deep_link(word_state,condition):
    state=deepcopy(word_state)
    if condition=='never':
        state.pop('_centralizer_result',None);state.pop('_centralizer_signature',None)
    elif condition=='stale':
        state['centralizer_config']['zones'][0]['density']='1/2'
    elif condition=='failed':
        with patch.object(adapter,'solve_static',side_effect=ValueError('Controlled failure')):
            with pytest.raises(ValueError):phase9.execute(state)
    else:
        state=audit.round_trip(state)
    case=audit.AuditRegressions();app=case.app(state);case.phase(app,'phase10')
    assert not app.exception
    assert not next(b for b in app.button if b.label=='Build Word Document').disabled
    assert engineering_tools.compute_phase_status(app.session_state)['phase9']['level'] == 'warning'
    assert '_compiled_doc_bytes' not in app.session_state
    app.button(key='_rescue_phase9').click().run()
    assert not app.exception and app.radio(key='_app_mode_key').value=='phase9'


def test_phase_ix_edit_removes_actual_compiled_download(word_state):
    case=audit.AuditRegressions();app=case.app(deepcopy(word_state))
    case.export(app)
    assert '_compiled_doc_bytes' in app.session_state
    app.session_state['centralizer_config']['zones'][0]['density']='1/2'
    case.phase(app,'phase10')
    assert not app.exception
    assert not next(b for b in app.button if b.label=='Build Word Document').disabled
    assert engineering_tools.compute_phase_status(app.session_state)['phase9']['level'] == 'warning'
    assert '_compiled_doc_bytes' not in app.session_state
    assert not app.get('download_button') or all(b.proto.label!='Download Word Document (.docx)' for b in app.get('download_button'))


@pytest.mark.parametrize('change',['table','note','drawing','header','page_break'])
def test_section_ix_unknown_structure_is_controlled_before_chart_render(word_state,change):
    from project_state import prepare_calculations
    state=deepcopy(word_state);assert prepare_calculations(state)==[]
    execute_centralizer(state);ctx=context(state)
    tpl=DocxTemplate(report.TEMPLATE_PATH);tpl.render(report._word_quantity_context(ctx))
    buf=BytesIO();tpl.save(buf);doc=Document(BytesIO(buf.getvalue()))
    region=ix_region(doc)
    tables=[table for table in doc.tables if table._tbl in region]
    note=next(p for p in doc.paragraphs if BODY in p.text)
    if change=='table':tables[0]._tbl.getparent().remove(tables[0]._tbl)
    elif change=='note':note._p.addnext(deepcopy(note._p))
    elif change=='drawing':
        drawing=region[-1].xpath('.//w:drawing')[0];drawing.addnext(deepcopy(drawing))
    elif change=='header':tables[1].cell(1,0).text='Unexpected column'
    else:
        br=region[-1].xpath('.//w:br[@w:type="page"]')[0];br.getparent().remove(br)
    with patch.object(bridge(),'render_chart_png',side_effect=AssertionError('unknown structure rendered a chart')):
        with pytest.raises(ValueError):well_report._postprocess_centralizer(doc,ctx['centralizer_report'])


def test_rendered_copy_outside_ix_and_row_properties_remain_identical(word_state):
    from lxml import etree
    from project_state import prepare_calculations
    state=deepcopy(word_state);assert prepare_calculations(state)==[]
    execute_centralizer(state,zones=4)
    ctx=context(state);tpl=DocxTemplate(report.TEMPLATE_PATH);tpl.render(report._word_quantity_context(ctx))
    buf=BytesIO();tpl.save(buf)
    base=well_report.postprocess_well_report(buf.getvalue(),ctx['well_profile_report'],ctx['note_vertical'],ctx['cement_chart_report'])
    doc=Document(BytesIO(base));before=deepcopy(doc._element)
    region=ix_region(doc);placement=next(t for t in doc.tables if t._tbl in region and t.cell(0,0).text.strip()=='Centralizer Placement')
    sample=deepcopy(placement.rows[2]._tr)
    well_report._postprocess_centralizer(doc,ctx['centralizer_report'])
    after=deepcopy(doc._element)
    def outside(root):
        body=root.find(qn('w:body'));elements=list(body)
        text=lambda e:''.join(t.text or '' for t in e.iter(qn('w:t')))
        start=next(i for i,e in enumerate(elements) if text(e)==IX)
        end=next(i for i,e in enumerate(elements) if text(e)==X)
        for element in elements[start+1:end]:body.remove(element)
        return etree.tostring(root,method='c14n')
    assert outside(before)==outside(after)
    def style(row):
        row=deepcopy(row)
        for node in row.iter(qn('w:t')):node.text=''
        return etree.tostring(row,method='c14n')
    placement=next(t for t in doc.tables if t._tbl in ix_region(doc) and t.cell(0,0).text.strip()=='Centralizer Placement')
    assert len(placement.rows)==6
    assert all(style(row._tr)==style(sample) for row in placement.rows[2:])
    output=BytesIO();doc.save(output)
    with ZipFile(BytesIO(base)) as old,ZipFile(BytesIO(output.getvalue())) as new:
        for name in old.namelist():
            if name.startswith(('word/styles','word/header','word/footer')):
                assert old.read(name)==new.read(name),name


@pytest.mark.parametrize('mode',['direct','optimize'])
def test_mixed_official_custom_kinds_bind_by_identity_and_counts(catalog,mode):
    state=configured(catalog,mode=mode,use_custom=True)
    spring=next(p for p in adapter.filter_official_products(catalog,9.625)
                if p['kind']=='spring' and p.get('restoring_force_lbf'))
    rigid=next(p for p in adapter.filter_official_products(catalog,9.625) if p['kind']=='rigid')
    state['centralizer_config']['custom_products'][0]['identification']=spring['identification']
    state['centralizer_config']['zones']=[
        dict(top_md=0.,bottom_md=300.,density='1/3',target_standoff_pct=70.,product_nr=spring['nr'],custom_product_id=None),
        dict(top_md=300.,bottom_md=600.,density='1/3',target_standoff_pct=70.,product_nr=None,custom_product_id='opaque-one'),
        dict(top_md=600.,bottom_md=1000.,density='1/3',target_standoff_pct=70.,product_nr=rigid['nr'],custom_product_id=None)]
    if mode == "optimize":
        from test_uat_round9f_phase9 import historical_optimize
        legacy = historical_optimize(state, catalog)
        assert [row["product_kind"] for row in legacy["zones"]] == ["spring", "rigid", "rigid"]
        assert sum(row["count"] for row in legacy["zones"]) == len(legacy["profile"]["centralizer_md"])
        assert bridge().prepare_report(state)["current"] is False
        state["centralizer_config"]["placement_mode"] = "direct"
    phase9.execute(state,catalog)
    prepared=bridge().prepare_report(state);view=prepared['view']
    assert view['n_rigid']>0 and view['n_spring']>0
    assert view['n_rigid']+view['n_spring']==view['n_cent']
    assert [r['kind_display'] for r in view['zone_rows']]==['Spring','Rigid','Rigid']
    assert [z['product_name'] for z in prepared['analysis']['zones']]==[
        f"OFFICIAL-CENT-{spring['nr']}",'CUSTOM-CENT-opaque-one',f"OFFICIAL-CENT-{rigid['nr']}"]


@pytest.mark.parametrize('condition', ['never', 'stale', 'failed', 'restored'])
def test_r16b_never_executed_word_preserves_frame_without_result_data(word_state, tmp_path, condition):
    state = deepcopy(word_state)
    if condition == 'never':
        state.pop('_centralizer_result', None)
        state.pop('_centralizer_signature', None)
    elif condition == 'stale':
        state['centralizer_config']['zones'][0]['density'] = '1/2'
    elif condition == 'failed':
        with patch.object(adapter, 'solve_static', side_effect=ValueError('controlled failure')):
            with pytest.raises(ValueError, match='controlled failure'):
                phase9.execute(state)
    else:
        state = audit.round_trip(state)
    state.update(_compiled_doc_bytes=b'obsolete current chart', _compiled_doc_signature='old')
    case = audit.AuditRegressions()
    app = case.app(state)
    case.phase(app, 'phase10')
    assert engineering_tools.compute_phase_status(app.session_state)['phase9']['level'] == 'warning'
    assert app.button(key='_rescue_phase9')
    assert '_compiled_doc_bytes' not in app.session_state
    button = next(b for b in app.button if b.label == 'Build Word Document')
    assert not button.disabled
    with patch.object(phase9, 'execute', side_effect=AssertionError('implicit Centralizer execution')):
        button.click().run(timeout=120)
    assert not app.error and not app.exception
    assert not phase9.result_is_current(app.session_state)
    data = app.session_state['_compiled_doc_bytes']
    (tmp_path/'centralizer-advisory.docx').write_bytes(data)
    doc = Document(BytesIO(data))
    region = ix_region(doc)
    tables = [t for t in doc.tables if t._tbl in region]
    assert [len(t.rows) for t in tables] == [4, 4]
    assert tables[0].cell(0, 0).text == 'Centralizer Data'
    assert tables[1].cell(0, 0).text.strip() == 'Centralizer Placement'
    assert [r.cells[0].text for r in tables[0].rows[1:]] == ['Top Cent. MD', 'Bottom Cent. MD', 'Casing Shoe']
    assert all(r.cells[i].text == '-' for r in tables[0].rows[1:] for i in (1, 3))
    assert all(c.text == '-' for r in tables[1].rows[2:] for c in r.cells)
    assert not any(e.xpath('.//w:drawing') for e in region)
    assert ''.join(t.text or '' for t in region[-1].iter(qn('w:t'))).strip() == '-'
    assert len(region[-1].xpath('.//w:br[@w:type="page"]')) == 1
    assert sum(BODY in p.text for p in doc.paragraphs) == 1


@pytest.mark.parametrize('change', ['table', 'note', 'drawing', 'header', 'page_break', 'result_payload'])
def test_r16b_noncurrent_template_and_payload_corruption_fail_closed(word_state, change):
    state = deepcopy(word_state)
    state.pop('_centralizer_result', None)
    ctx = context(state)
    tpl = DocxTemplate(report.TEMPLATE_PATH)
    tpl.render(report._word_quantity_context(ctx))
    buf = BytesIO(); tpl.save(buf)
    doc = Document(BytesIO(buf.getvalue()))
    region = ix_region(doc)
    tables = [t for t in doc.tables if t._tbl in region]
    note = next(p for p in doc.paragraphs if BODY in p.text)
    if change == 'table': tables[0]._tbl.getparent().remove(tables[0]._tbl)
    elif change == 'note': note._p.addnext(deepcopy(note._p))
    elif change == 'drawing':
        drawing = region[-1].xpath('.//w:drawing')[0]
        drawing.getparent().remove(drawing)
    elif change == 'header': tables[1].cell(1, 0).text = 'Unknown column'
    elif change == 'page_break':
        br = region[-1].xpath('.//w:br[@w:type="page"]')[0]
        br.getparent().remove(br)
    else: ctx['centralizer_report']['view'] = {'n_cent': 12}
    with pytest.raises(ValueError):
        well_report._postprocess_centralizer(doc, ctx['centralizer_report'])


@pytest.mark.parametrize('defect', ['lab', 'fluid', 'geometry'])
def test_r16b_advisory_does_not_bypass_independent_export_gates(word_state, defect):
    state = deepcopy(word_state)
    state.pop('_centralizer_result', None)
    state.update(_compiled_doc_bytes=b'old document', _compiled_doc_signature='old')
    if defect == 'lab': state['lab_qc_params']['Main']['reviewed'] = False
    elif defect == 'fluid': state['fluids_config']['params']['Main']['pump_rate'] = 'bad'
    else:
        index = state['hardware_table'].index[state['hardware_table']['Description'] == 'Casing'][0]
        state['hardware_table'].at[index, 'ID (in)'] = 0.
    case = audit.AuditRegressions(); app = case.app(state); case.phase(app, 'phase10')
    assert next(b for b in app.button if b.label == 'Build Word Document').disabled
    assert '_compiled_doc_bytes' not in app.session_state
    assert not phase9.result_is_current(app.session_state)


def test_r16b_current_renderer_and_noncurrent_outside_ix_are_unchanged(word_state, tmp_path):
    import ast, subprocess
    from lxml import etree
    source = subprocess.check_output(['git', 'show', 'cf784a36f270275dcf97268e006ace9ab65f9651:well_report.py'])
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_postprocess_centralizer')
    namespace = dict(well_report.__dict__)
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'approved_current_renderer', 'exec'), namespace)
    ctx = context(word_state)
    tpl = DocxTemplate(report.TEMPLATE_PATH); tpl.render(report._word_quantity_context(ctx))
    buf = BytesIO(); tpl.save(buf); raw = buf.getvalue()
    old, new = Document(BytesIO(raw)), Document(BytesIO(raw))
    namespace['_postprocess_centralizer'](old, ctx['centralizer_report'])
    well_report._postprocess_centralizer(new, ctx['centralizer_report'])
    assert etree.tostring(old.element) == etree.tostring(new.element)
    outputs = []
    for d in (old, new):
        b = BytesIO(); d.save(b); outputs.append(b.getvalue())
    with ZipFile(BytesIO(outputs[0])) as a, ZipFile(BytesIO(outputs[1])) as b:
        assert a.namelist() == b.namelist()
        assert all(a.read(n) == b.read(n) for n in a.namelist())
    state = deepcopy(word_state); state.pop('_centralizer_result', None)
    pending = context(state)['centralizer_report']
    placeholder = Document(BytesIO(raw))
    well_report._postprocess_centralizer(placeholder, pending)
    def outside(d):
        root = deepcopy(d.element); body = root.find(qn('w:body'))
        elems = list(body); text = lambda e: ''.join(t.text or '' for t in e.iter(qn('w:t')))
        start = next(i for i, e in enumerate(elems) if text(e) == IX)
        end = next(i for i, e in enumerate(elems) if text(e) == X)
        for e in elems[start+1:end]: body.remove(e)
        return etree.tostring(root)
    assert outside(Document(BytesIO(raw))) == outside(placeholder)
    placeholder.save(tmp_path/'placeholder-comparison.docx')
    new.save(tmp_path/'current-comparison.docx')


def test_uat22b_direct_without_target_exports_the_same_actual_placement(word_state):
    from project_state import prepare_calculations

    state = deepcopy(word_state)
    assert prepare_calculations(state) == []
    execute_centralizer(state, mode='direct', target=65.)
    previous = context(state)
    previous_docx = render(previous)
    saved = state['centralizer_config']['zones'][0]
    saved['target_standoff_pct'] = None
    assert bridge().prepare_report(state)['current'] is False
    phase9.execute(state)
    prepared = context(state)
    assert prepared['centralizer_report']['warning'] is False
    assert prepared['centralizer_report']['view'] == previous['centralizer_report']['view']
    analysis = prepared['centralizer_report']['analysis']
    assert analysis['zones'][0]['target'] is analysis['zones'][0]['meets_target'] is None
    assert analysis['zones_min'][0]['target'] is None
    rendered = render(prepared)
    with ZipFile(BytesIO(previous_docx)) as before, ZipFile(BytesIO(rendered)) as after:
        assert before.namelist() == after.namelist()
        assert all(before.read(name) == after.read(name) for name in before.namelist())
    state['_centralizer_result']['zones'][0]['meets_target'] = True
    with pytest.raises(ValueError, match='without a target cannot report a target comparison'):
        bridge().prepare_report(state)


@pytest.mark.parametrize('physics', ['static', 'dynamic'])
@pytest.mark.parametrize('mode', ['direct', 'optimize'])
def test_uat22_integration_unsampled_zone_cannot_supply_numeric_word_row(catalog, mode, physics):
    state = configured(catalog, mode=mode)
    zone = state['centralizer_config']['zones'][0]
    state['centralizer_config']['zones'] = [{**zone, 'top_md': top, 'bottom_md': bottom}
                                           for top, bottom in ((0., 475.), (475., 475.01), (700., 1000.))]
    if physics == 'dynamic':
        assert_operational_dynamic_rejected(state, catalog)
        config = state['centralizer_config']
        dynamic = adapter.solve_dynamic(state, config['zones'], catalog, mode=mode,
                                        aux_rheology=config['aux_rheology'])
        assert dynamic['profile']['zones_min'][1]['min_stdf'] == 2.0
        assert dynamic['zones'][1]['achieved_min_stdf'] is None
        assert dynamic['zones'][1]['meets_target'] is False
    if mode == "optimize":
        from test_uat_round9f_phase9 import historical_optimize
        legacy = historical_optimize(state, catalog)
        assert legacy["profile"]["zones_min"][1]["min_stdf"] == 2.0
        assert legacy["zones"][1]["achieved_min_stdf"] is None
        assert legacy["zones"][1]["meets_target"] is False
        assert bridge().prepare_report(state)["current"] is False
        state["centralizer_config"]["placement_mode"] = "direct"
    result = phase9.execute(state, catalog)
    assert phase9.result_is_current(state, catalog)
    assert result['zones'][1]['target'] > 0.
    assert result['zones'][1]['count'] == 0 and result['zones'][1]['achieved_min_stdf'] is None
    assert result['profile']['zones_min'][1]['min_stdf'] == 2.0  # Native empty-window sentinel.
    assert result['zones'][1]['min_stdf'] is result['zones'][1]['min_depth'] is None
    assert result['zones'][1]['meets_target'] is False
    original = deepcopy(result)
    with patch.object(bridge()._companion(), 'build_view', side_effect=AssertionError('Unsampled zone reached Word')), \
         pytest.raises(ValueError, match='Word requires an evaluated minimum standoff for Zone 2'):
        bridge().prepare_report(state)
    assert state['_centralizer_result'] == original and phase9.result_is_current(state, catalog)


def test_arial_internal_save_faces_and_concurrent_schematic_isolation(catalog, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from matplotlib.figure import Figure
    from matplotlib.text import Text
    from matplotlib.ft2font import FT2Font
    from matplotlib import rcParams
    import well_schematic_engine as schematic
    captures = []
    original = Figure.savefig
    def capture(figure, *args, **kwargs):
        for text in figure.findobj(Text):
            assert FT2Font(text.get_fontproperties().get_file()).family_name == 'Arial'
        captures.append(len(figure.axes))
        return original(figure, *args, **kwargs)
    monkeypatch.setattr(Figure, 'savefig', capture)
    state = configured(catalog); phase9.execute(state, catalog)
    prepared = bridge().prepare_report(state)
    before = dict(rcParams)
    # Companion lock remains intact; schematic has no global font context.
    with ThreadPoolExecutor(max_workers=2) as pool:
        pipe = pool.submit(bridge().render_chart_png, prepared)
        well = pool.submit(schematic.render_well_schematic,
                           schematic.get_preset_schematic_data('tieback_7in'), str(tmp_path/'well.png'), dpi=90)
        assert pipe.result().startswith(b'\x89PNG')
        assert Path(well.result()).read_bytes().startswith(b'\x89PNG')
    assert len(captures) == 2 and dict(rcParams) == before


def test_cent_b2_static_word_equivalence(word_state, tmp_path):
    import json
    from project_state import prepare_calculations
    state = deepcopy(word_state)
    assert prepare_calculations(state) == []
    result = execute_centralizer(state)
    captures = (state['_centralizer_signature'], result)
    baseline_result_sha = "150f907c2939926682509c69058eeae8a3b39987158cc323f26a9ed2c5eed512"
    serialized = json.dumps(captures, sort_keys=True).encode()
    assert hashlib.sha256(serialized).hexdigest() == baseline_result_sha
    (tmp_path/'static.json').write_bytes(serialized)
    (tmp_path/'static.docx').write_bytes(render(context(state)))


def test_cent_b2_operational_dynamic_admission(catalog):
    import json
    import agco_runtime
    from project_io import decode_project
    from test_uat_round9f_phase9 import ui_app

    state = configured(catalog)
    assert_operational_dynamic_rejected(state, catalog)
    for mode in ('dynamic', 'unknown'):
        config = {**state['centralizer_config'], 'physics_mode': mode}
        raw = json.dumps({'job_type': state['job_type'], 'centralizer_config': config}).encode()
        with pytest.raises(ValueError, match="physics_mode 'static'"):
            decode_project(raw, audit.namespace['deserialize_item'])
    app = ui_app(state)
    assert not any(r.label == 'Physics' for r in app.radio)
    assert not any(e.label == 'Calculation sources' for e in app.expander)
    with patch.object(adapter, 'solve_dynamic', side_effect=AssertionError('Dynamic dispatched')), \
         patch.object(adapter, 'build_dynamic_payload', side_effect=AssertionError('Dynamic prepared')), \
         patch.object(adapter, 'solve_static', wraps=adapter.solve_static) as direct, \
         patch.object(agco_runtime, 'run_optimize', wraps=agco_runtime.run_optimize) as optimize:
        app.button(key='_centralizer_execute').click().run()
        assert not app.exception and not app.error
        assert app.session_state['_centralizer_result']['mode'] == 'direct'
        assert phase9.result_is_current(app.session_state.to_dict(), catalog)
        direct.assert_called_once()
        assert direct.call_args.kwargs['mode'] == 'direct'
        optimize.assert_not_called()

        app.radio(key='_centralizer_placement').set_value('optimize').run()
        assert '_centralizer_result' not in app.session_state
        assert app.button(key='_centralizer_optimize').disabled
        assert not any(b.key == '_centralizer_execute' for b in app.button)
        nr = state['centralizer_config']['zones'][0]['product_nr']
        choices = [box for box in app.selectbox if box.label == 'Centralizer' and (box.key or '').startswith('_centralizer_opt_') and box.key.endswith('_product')]
        assert len(choices) == 1
        choices[0].set_value(f'official:{nr}').run()
        assert app.button(key='_centralizer_optimize').disabled
        next(entry for entry in app.number_input if entry.label == 'Target Standoff (%)' and (entry.key or '').startswith('_centralizer_opt_')).set_value(1.).run()
        assert not app.button(key='_centralizer_optimize').disabled
        app.button(key='_centralizer_optimize').click().run()
        assert not app.exception and not app.error
        result = app.session_state['_centralizer_result']
        assert result['mode'] == 'optimize' and result['status'] == 'ACHIEVED'
        assert phase9.result_is_current(app.session_state.to_dict(), catalog)
        direct.assert_called_once()
        optimize.assert_called_once()
        assert optimize.call_args.args[1] == {
            'mode': 'single', 'regions': [{'product': {'source': 'official', 'nr': nr}, 'target': .01}]}


@pytest.mark.parametrize('mode',['direct','optimize'])
def test_uat28_f_actual_docx_and_result_parity_against_accepted_parent(word_state,catalog,tmp_path,mode):
    import subprocess,types
    from project_state import fingerprint
    from test_uat_round9f_phase9 import custom
    source=subprocess.check_output(['git','show','e1ab3645d7291ee0632708f195bc5dacb9baa54d:phase_9_centralizer.py'])
    parent=types.ModuleType('uat28_f_accepted_parent');exec(compile(source,'accepted_phase9','exec'),parent.__dict__)
    state=deepcopy(word_state);state['centralizer_config']['placement_mode']=mode
    if mode=='optimize':
        state['centralizer_config']['custom_products']=[custom('word-f-parity')]
        state['centralizer_config']['optimize_plan']={'mode':'single','regions':[{'product':{'source':'custom','custom_product_id':'word-f-parity'},'target_standoff_pct':25.}]}
    from project_state import prepare_calculations
    assert prepare_calculations(state) == []
    baseline=deepcopy(state);candidate=deepcopy(state)
    assert fingerprint(parent.execute(baseline,catalog))==fingerprint(phase9.execute(candidate,catalog))
    old=render(context(baseline));new=render(context(candidate))
    (tmp_path/f'{mode}-parent.docx').write_bytes(old);(tmp_path/f'{mode}-candidate.docx').write_bytes(new)
    with ZipFile(BytesIO(old)) as a,ZipFile(BytesIO(new)) as b:
        assert a.namelist()==b.namelist()
        assert all(a.read(n)==b.read(n) for n in a.namelist())
