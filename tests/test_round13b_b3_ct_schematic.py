from tests.hpna03c_compatibility import before_uat30_a
from tests.hpna03c_compatibility import before_uat29_a
from tests.hpna03c_compatibility import before_uat28_i
"""Truthful CT schematic presentation reuses the frozen Plug renderer."""

from tests.hpna03c_compatibility import before_uat28_h
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import hashlib
import importlib.util
import json
import pickle
import subprocess
from unittest.mock import patch
from zipfile import ZipFile

import pandas as pd
from tests.hpna03c_compatibility import uat24_b1_previous_source, ux_b1_historical_source
import pytest
from PIL import Image
from docx import Document
from docx.oxml.ns import qn
from lxml import etree

import materials_db as db
import placement
import project_state as ps
import engineering_tools as eng
import well_schematic_adapter as schematic
import well_schematic_engine as engine
import well_report
import phase_10_procedure as report
import test_audit_regressions as audit
from test_round13b_b2_ct_stages import state as stage_state
from test_round13b_b1_ct_foundation import hardware as ct_hardware
from phase_2_3_well_data import HARDWARE_COLUMNS

PLACEHOLDER = 'Well Schematic Not Available – Incomplete Well Geometry'
CASE = audit.AuditRegressions()


def row(description, md=None, size=None, inside=None):
    item = dict.fromkeys(HARDWARE_COLUMNS, None)
    item.update({'Description':description,'MD (m)':md,'Size (in)':size,'ID (in)':inside})
    return item


def state(kind='complete', bottom=3527., top=3470.):
    s = stage_state(20,2)
    history = [row('Previous Casing','3000','13 3/8',12.415),
               row('Previous Liner Shoe','2500-3800','7',6.276)]
    if kind == 'casing': history = [row('Previous Casing','3800','7',6.276)]
    if kind == 'hole': history = [row('Previous Casing','2500','13 3/8',12.415),
                                 row('Open Hole Size','2500-4000','12 1/4',12.25)]
    if kind == 'partial': history = [row('Previous Casing'),row('Previous Liner Shoe',size='7'),row('Previous Liner Shoe',size='5')]
    if kind == 'none': history = []
    s.update(well_name='B3 engineering UAT',hardware_table=pd.DataFrame(history+[ct_hardware(str(bottom)).iloc[0].to_dict()],columns=HARDWARE_COLUMNS))
    s['cement_params']['Main'].update(top_depth=top,top_job_type=db.CT_JOB,top_mode='Depth (m MD)')
    ps.refresh_well_derived(s)
    return s


def legacy_reference(s):
    """Test-only ordinary Plug operation using the same measured interval."""
    out = deepcopy(s)
    out['hardware_table'] = out['hardware_table'][out['hardware_table']['Description'] != 'CT'].copy()
    out['job_type'] = 'CMT PLUG'
    out['placement_config'] = {'job_type':'CMT PLUG','target_row':'__manual__',
                               'manual_depth_m':placement.ct_setting_depth(s['hardware_table'])}
    out['cement_params']['Main']['top_job_type'] = 'CMT PLUG'
    return out


@pytest.mark.parametrize('kind',['complete','casing','hole'])
def test_complete_geometry_is_exact_plug_payload_and_real_png(kind,tmp_path):
    s = state(kind); before=pickle.dumps(s)
    result = schematic.prepare_schematic(s)
    assert result['available'] is True and result['job_type'] == db.CT_JOB
    assert not result['missing_geometry']
    payload=result['payload']
    assert payload == schematic.prepare_schematic(legacy_reference(s))
    assert payload['cement_plugs'] == [{'top_md':3470.,'bottom_md':3527.}]
    assert payload['squeezes'] == [] and payload['current_job']['type'] == 'cmt_plug'
    assert set(payload) <= {'well_name','show_mid_depth','casings','open_holes','cement_plugs','squeezes','current_job','final_relevant_depth_m'}
    blob=well_report.render_schematic_png(result)
    image=Image.open(BytesIO(blob)); assert image.format == 'PNG' and min(image.size)>1000
    (tmp_path/f'ct-{kind}.png').write_bytes(blob)
    assert blob == well_report.render_schematic_png(payload)
    assert pickle.dumps(s) == before


@pytest.mark.parametrize('field',['MD (m)','Size (in)','ID (in)'])
def test_missing_history_is_valid_unavailable_without_fabricated_payload(field):
    s=state(); s['hardware_table'].loc[0,field]=None; before=pickle.dumps(s)
    result=schematic.prepare_schematic(s)
    assert result['available'] is False and result['message'] == PLACEHOLDER
    assert result['payload'] is None
    assert any(field in reason for reason in result['missing_geometry'])
    assert eng.compute_phase_status(s)['phase2_3']['level'] == 'ok'
    assert PLACEHOLDER in eng.compute_phase_status(s)['phase2_3']['message']
    assert pickle.dumps(s)==before


@pytest.mark.parametrize('kind',['none','partial'])
def test_unknown_rows_remain_separate_and_restore_deterministically(kind):
    s=state(kind); table=s['hardware_table'].copy(deep=True)
    result=schematic.prepare_schematic(s)
    assert not result['available'] and result['message']==PLACEHOLDER
    restored=audit.round_trip(s)
    assert schematic.prepare_schematic(restored)==result
    assert schematic.source_signature(restored)==schematic.source_signature(s)
    pd.testing.assert_frame_equal(restored['hardware_table'],table,check_dtype=False)
    assert len(restored['hardware_table'])==len(table)
    assert not any(k.startswith('_well_schematic') for k in restored)


@pytest.mark.parametrize('field,value,match',[
    ('ID (in)',14.,'ID'),('ID (in)',-1.,'ID'),('ID (in)',float('inf'),'finite'),
    ('Size (in)','bad','Size'),('Size (in)','-7','Size'),
    ('MD (m)','3100-3000','interval'),('MD (m)','-5','MD'),('MD (m)','4100','well'),
])
def test_known_invalid_geometry_is_not_hidden_by_another_missing_row(field,value,match):
    s=state(); s['hardware_table'].loc[0,field]=value
    s['hardware_table']=pd.DataFrame([*s['hardware_table'].to_dict('records'),row('Previous Casing')],columns=HARDWARE_COLUMNS)
    with pytest.raises(ValueError,match=match): schematic.prepare_schematic(s)
    assert eng.compute_phase_status(s)['phase2_3']['level']!='ok'


def test_known_casing_clearance_fails_even_if_other_history_is_missing():
    s=state('casing'); outer=row('Previous Casing',None,'9 5/8',6.5)
    s['hardware_table']=pd.concat([pd.DataFrame([outer]),s['hardware_table']],ignore_index=True)
    with pytest.raises(ValueError,match='fit|pass|ID'): schematic.prepare_schematic(s)


def test_missing_lap_is_advisory_but_supplied_lap_conflict_is_invalid():
    s=state();s['hardware_table'].loc[1,'MD (m)']='3800'
    assert schematic.prepare_schematic(s)['message']==PLACEHOLDER
    s['hardware_table'].loc[1,'MD (m)']='2500-3800'
    s['hardware_table']=pd.DataFrame([*s['hardware_table'].to_dict('records'),row('Previous Liner Lap','2600','7')],columns=HARDWARE_COLUMNS)
    with pytest.raises(ValueError,match='contradict|match'):schematic.prepare_schematic(s)


def test_missing_bore_never_consumes_legacy_manual_diameter():
    s=state('casing');s['hardware_table'].loc[0,'MD (m)']='3400'
    s['schematic_config']={'version':1,'plug_bore_sections':[{'top_md':3400.,'bottom_md':3527.,'diameter_in':8.5}]}
    result=schematic.prepare_schematic(s)
    assert not result['available'] and result['message']==PLACEHOLDER
    assert result['payload'] is None
    assert s['schematic_config']['plug_bore_sections'][0]['diameter_in']==8.5


@pytest.mark.parametrize('fault',['missing','duplicate','negative','interval','nonfinite','outside_well','top_missing','top_bottom','top_deeper','stale_top','no_main','extra_slurry'])
def test_operation_failures_cannot_become_missing_geometry_placeholder(fault):
    s=state('partial');table=s['hardware_table'];idx=table.index[table['Description']=='CT'][0]
    if fault=='missing':s['hardware_table']=table.drop(idx)
    elif fault=='duplicate':s['hardware_table']=pd.concat([table,table.loc[[idx]]],ignore_index=True)
    elif fault in ('negative','interval','nonfinite','outside_well'):
        table.loc[idx,'MD (m)']={'negative':-1,'interval':'3500-3527','nonfinite':float('inf'),'outside_well':4001}[fault]
    elif fault=='no_main':s['fluids_config']['active'].remove('Main')
    elif fault=='extra_slurry':s['fluids_config']['active'].append('Tail')
    else:
        s['cement_params']['Main']['top_depth']={'top_missing':None,'top_bottom':3527.,'top_deeper':3528.,'stale_top':3470.}[fault]
        if fault=='stale_top':s['cement_params']['Main']['top_job_type']='CMT PLUG'
    with pytest.raises(ValueError):schematic.prepare_schematic(s)
    assert eng.compute_phase_status(s)['phase2_3']['level']!='ok'


@pytest.mark.parametrize('bottom,top',[(3527,3470),(2750.25,2700.125)])
def test_dynamic_depth_authority_never_uses_manual_target_or_historical_shoe(bottom,top):
    s=state('casing',bottom,top)
    s['placement_config']={'job_type':db.CT_JOB,'target_row':'__manual__','manual_depth_m':123.}
    assert schematic.prepare_schematic(s)['payload']['cement_plugs']==[{'top_md':top,'bottom_md':bottom}]
    assert placement.ct_setting_depth(s['hardware_table'])==bottom


def test_explicit_surface_and_profile_requirements_remain():
    s=state('casing');s['cement_params']['Main'].update(top_mode='Surface',top_depth=0.)
    assert schematic.prepare_schematic(s)['payload']['cement_plugs']==[{'top_md':0.,'bottom_md':3527.}]
    s['geothermal_config']['value']=None
    assert eng.compute_phase_status(s)['phase2_3']['level']!='ok'


@pytest.mark.parametrize('change',['ct_md','top','row_count','row_order','size','id','well_name','well_bound'])
def test_consumed_sources_invalidate_image_signature_and_documents(change):
    s=state();ps.prepare_calculations(s);original=schematic.source_signature(s)
    s['_compiled_doc_bytes']=b'old'
    if change=='ct_md':s['hardware_table'].loc[2,'MD (m)']=3550.
    elif change=='top':s['cement_params']['Main']['top_depth']=3460.
    elif change=='row_count':s['hardware_table']=pd.DataFrame([*s['hardware_table'].to_dict('records'),row('Previous Casing')],columns=HARDWARE_COLUMNS)
    elif change=='row_order':s['hardware_table']=s['hardware_table'].iloc[::-1].reset_index(drop=True)
    elif change=='size':s['hardware_table'].loc[0,'Size (in)']='13.5'
    elif change=='id':s['hardware_table'].loc[0,'ID (in)']=12.4
    elif change=='well_name':s['well_name']='Changed & well'
    else:s['well_geometry']['td_m']=4100.
    assert schematic.source_signature(s)!=original
    issues=ps.prepare_calculations(s)
    assert '_compiled_doc_bytes' not in s
    assert any('Phase VII' in issue for issue in issues)
    assert s['_well_schematic_source']==schematic.source_signature(s)


def test_stage_choices_and_cement_quantities_are_not_schematic_sources():
    s=state();from ct_stages import ct_stage_projection
    stage=ct_stage_projection(s);before=pickle.dumps(s['cement_params']);sig=schematic.source_signature(s);result=schematic.prepare_schematic(s)
    s['ct_stage_config']['count']=3
    assert schematic.source_signature(s)==sig and schematic.prepare_schematic(s)==result
    assert ct_stage_projection(s)['cement_bbl']!=stage['cement_bbl']
    assert pickle.dumps(s['cement_params'])==before


@pytest.mark.parametrize('kind',['partial','complete'])
def test_phase2_navigation_preserves_raw_hardware_and_keeps_export_blocked(kind):
    import well_report as output
    s=state(kind);original=s['hardware_table'].copy(deep=True)
    app=CASE.app(s);CASE.phase(app,'phase2_3')
    pd.testing.assert_frame_equal(app.session_state['hardware_table'],original,check_dtype=False)
    assert f'CT Setting Depth / RIH / Circulation / Main Plug Bottom: {placement.ct_setting_depth(original):g} m MD' in [c.value for c in app.caption]
    assert eng.compute_phase_status(app.session_state)['phase2_3']['level']=='ok'
    if kind=='partial':assert any(PLACEHOLDER in x.value for x in app.info)
    else:
        button=next(b for b in app.button if b.label=='Preview Well Schematic')
        button.click().run();CASE.healthy(app)
    CASE.phase(app,'phase5');CASE.phase(app,'phase2_3')
    restored=CASE.app(audit.round_trip(app.session_state.to_dict()));CASE.phase(restored,'phase2_3')
    pd.testing.assert_frame_equal(restored.session_state['hardware_table'],original,check_dtype=False)
    CASE.phase(restored,'phase10')
    assert not any(b.label=='Build Word Document' for b in restored.button)
    assert any('Phase VII' in w.value for w in restored.warning)


@pytest.mark.parametrize('prepared',[False,True])
def test_direct_ct_word_gate_is_unchanged(prepared):
    s=state();s['_compiled_doc_bytes']=b'old'
    with patch.object(report.st,'session_state',s),pytest.raises(ValueError,match='Phase VII'):
        report.build_master_context(calculations_prepared=prepared)
    assert '_compiled_doc_bytes' not in s


@pytest.mark.parametrize('description', ['Liner Lap', 'Previous Liner Lap'])
def test_unknown_hanger_size_cannot_assign_a_measured_liner_relationship(description):
    s=state()
    s['hardware_table']=pd.DataFrame([*s['hardware_table'].to_dict('records'),row(description,'2500')],columns=HARDWARE_COLUMNS)
    result=schematic.prepare_schematic(s)
    assert not result['available'] and result['message']==PLACEHOLDER
    assert any(description in x and 'Size (in)' in x for x in result['missing_geometry'])
    s['hardware_table'].at[len(s['hardware_table'])-1, 'Size (in)'] = '7'
    s['hardware_table'].at[len(s['hardware_table'])-1, 'MD (m)'] = '2400-2500'
    with pytest.raises(ValueError, match='Lap MD must be one endpoint'):
        schematic.prepare_schematic(s)


def test_known_later_section_clearance_is_validated_before_missing_fallback():
    s=state()
    s['hardware_table']=pd.DataFrame([
        row('Previous Casing','2000','13 3/8',12.415),
        row('Previous Casing','3000','13 3/8',6.5),
        row('Previous Liner Shoe','2500-3800','7',6.276),
        row('Previous Casing'),*s['hardware_table'].tail(1).to_dict('records')],columns=HARDWARE_COLUMNS)
    with pytest.raises(ValueError,match='fit|ID'):
        schematic.prepare_schematic(s)


@pytest.fixture(scope='module')
def approved_adapter(tmp_path_factory):
    """Keep the fixed parent logic; project only its Hardware-name literals."""
    import sys
    path=tmp_path_factory.mktemp('approved-adapter')/'adapter.py'
    original=subprocess.check_output(['git','show','184cc888552f54df6a1d02fd0bdca16b77e358a4:well_schematic_adapter.py'])
    source=original
    names=[(b'"Previous Liner Hanger"',b'"Previous Liner Lap"',2),
           (b'"Previous Liner"',b'"Previous Liner Shoe"',6),
           (b'"Liner"',b'"Liner Shoe"',5),
           (b'"Liner Hanger"',b'"Liner Lap"',2),
           (b'"Tie Back"',b'"Tie Back Liner Shoe"',3)]
    for old,new,count in names:
        assert source.count(old)==count and source.count(new)==0
        source=source.replace(old,new)
    recovered=source
    for old,new,count in reversed(names):
        assert recovered.count(new)==count
        recovered=recovered.replace(new,old)
    assert recovered==original  # every non-name source byte stays archived
    path.write_bytes(source)
    spec=importlib.util.spec_from_file_location('round13b_b3_parent_adapter',path)
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('job',[job for job in db.JOB_TYPES if job!=db.CT_JOB])
def test_all_fourteen_original_payloads_signatures_and_pngs_equal_parent(job,approved_adapter,tmp_path):
    s={'job_type':job,**audit.valid_export_chart_fixture(job)}
    s['fluids_config']={'active':['Main','Displacement Fluid']}
    s['cement_params']={'Main':{'top_mode':'Depth (m MD)','top_depth':2000.,'top_job_type':job}}
    before=pickle.dumps(s)
    expected=approved_adapter.prepare_schematic(s);actual=schematic.prepare_schematic(s)
    assert actual==expected
    assert schematic.source_signature(s)==approved_adapter.source_signature(s)
    engine.render_well_schematic(expected,str(tmp_path/'before.png'),dpi=90,strict=True)
    engine.render_well_schematic(actual,str(tmp_path/'after.png'),dpi=90,strict=True)
    assert (tmp_path/'before.png').read_bytes()==(tmp_path/'after.png').read_bytes()
    assert pickle.dumps(s)==before


@pytest.fixture(scope='module')
def ordinary_render_context():
    # Controlled anchor harness uses an ordinary, normally admitted report.
    # No CT export gate is bypassed and this is not a final CT document.
    from test_uat_round7b_report import rendered
    app=CASE.configured_app('CMT PLUG')
    with patch.object(report.st,'session_state',app.session_state.to_dict()):
        context=report.build_master_context()
    return rendered(context),context['well_profile_report'],context['note_vertical']


@pytest.mark.parametrize('kind',['complete','partial'])
def test_section_ii_projection_changes_only_existing_anchor(ordinary_render_context,kind,tmp_path):
    args=ordinary_render_context
    projection=schematic.prepare_schematic(state(kind))
    baseline=well_report.postprocess_well_report(*args)
    result=well_report.postprocess_well_report(*args,schematic_report=projection)
    before,after=Document(BytesIO(baseline)),Document(BytesIO(result))
    old,new=list(before._element.body),list(after._element.body)
    assert len(old)==len(new)
    expected=next(i for i,e in enumerate(old) if ''.join(t.text or '' for t in e.iter(qn('w:t')))==well_report.SCHEMATIC_ANCHOR)
    assert [i for i,(a,b) in enumerate(zip(old,new)) if etree.tostring(a)!=etree.tostring(b)]==[expected]
    oldp=next(p for p in before.paragraphs if p.text==well_report.SCHEMATIC_ANCHOR)
    if kind=='partial':
        newp=next(p for p in after.paragraphs if p.text==PLACEHOLDER)
        assert not newp._p.xpath('.//pic:pic')
    else:
        from test_uat_round11a_schematic import schematic_picture
        newp,png=schematic_picture(after)
        assert png==well_report.render_schematic_png(projection)
        (tmp_path/'ct-anchor.png').write_bytes(png)
    assert oldp._p.pPr.xml==newp._p.pPr.xml
    assert oldp.runs[0]._r.rPr.xml==newp.runs[0]._r.rPr.xml
    body=list(after._element.body)
    assert body.index(next(p._p for p in after.paragraphs if p.text.strip()=='II. Well Data Summary'))<body.index(newp._p)<body.index(next(p._p for p in after.paragraphs if p.text.strip()=='III. Geothermal Temperature Profile'))
    with ZipFile(BytesIO(baseline)) as a,ZipFile(BytesIO(result)) as b:
        added=set(b.namelist())-set(a.namelist())
        assert not set(a.namelist())-set(b.namelist())
        if kind=='partial':
            assert not added
            allowed={'word/document.xml'}
        else:
            assert len(added)==1 and next(iter(added)).startswith('word/media/')
            allowed={'word/document.xml','word/_rels/document.xml.rels','[Content_Types].xml'}
        assert all(a.read(name)==b.read(name) for name in set(a.namelist())-allowed)
    (tmp_path/f'controlled-anchor-{kind}.docx').write_bytes(result)


def test_incomplete_schematic_is_advisory_but_procedure_gate_remains():
    s=state('partial')
    issues=ps.prepare_calculations(s)
    assert issues==['Main: open Phase VII to enter and review the internal Lab/Rheology data.',
                    'Phase VII: Lab QC or formulation rows incomplete for: Main.']
    assert s['_well_schematic_source']==schematic.source_signature(s)
    assert eng.compute_phase_status(s)['phase2_3']['level']=='ok'
    assert not any(isinstance(v,bytes) for k,v in s.items() if k.startswith('_well_schematic'))


UAT20_OPERATION_COLOR_CHANGES = (
    (
        '        top, bot = float(p["top_md"]), float(p["bottom_md"])\n'
        '        reqs.append({"depth": 0.5 * (top + bot),\n'
        '                     "text": f"CMT PLUG @ {_fmt_depth(top)}–{_fmt_depth(bot)} m"})\n',
        '        top, bot = float(p["top_md"]), float(p["bottom_md"])\n'
        '        reqs.append({"depth": 0.5 * (top + bot), "is_operation": True,\n'
        '                     "text": f"CMT PLUG @ {_fmt_depth(top)}–{_fmt_depth(bot)} m"})\n',
    ),
    (
        '                text = f"{size} {prefix} Squeeze @ {_fmt_depth(d)} m"\n'
        '        reqs.append({"depth": d, "text": text})\n'
        '\n',
        '                text = f"{size} {prefix} Squeeze @ {_fmt_depth(d)} m"\n'
        '        reqs.append({"depth": d, "text": text, "is_operation": True})\n'
        '\n',
    ),
    (
        '\n'
        '        # 8. Column 3 (or Column 2 in schematic_right): operation-neutral labels.\n'
        '        # Collision shifts are visual only. No leader lines are drawn.\n',
        '\n'
        '        # 8. Column 3 (or Column 2 in schematic_right): well schematic labels.\n'
        '        # Collision shifts are visual only. No leader lines are drawn.\n',
    ),
    (
        '            t = ax.text(lbl_center_x, y, r["text"], ha="center", va="center", fontsize=LABEL_PT,\n'
        '                        color="black", family=FONT_FAMILY, zorder=3.6)\n'
        '            w_px = t.get_window_extent(renderer=renderer).width\n',
        '            t = ax.text(lbl_center_x, y, r["text"], ha="center", va="center", fontsize=LABEL_PT,\n'
        '                        color="#008000" if r.get("is_operation") else "black", family=FONT_FAMILY, zorder=3.6)\n'
        '            w_px = t.get_window_extent(renderer=renderer).width\n',
    ),
)


def r18c_original_renderer_source(source):
    """Invert only exact approved section and label changes against the fixed reference."""
    # CHART-FONT-01: reverse only the Owner-approved final presentation call.
    font_call = (b'        from chart_fonts import apply_arial\n'
                 b'        apply_arial(fig, dpi=dpi)\n'
                 b'        fig.savefig(buf, format="png", facecolor="white")\n')
    assert source.count(font_call) == 1
    source = source.replace(font_call, b'        fig.savefig(buf, format="png", facecolor="white")\n', 1)
    reference = subprocess.check_output(['git','show','cdb58925886d4ee649d583052ea138286f1e6f79:well_schematic_engine.py'])
    edits = [['def validate_schematic_data(data: dict) -> dict:\n',
      'def _pipe_at(pipe: dict, depth: float) -> dict:\n'
      '    """Resolve an actual drawing section; never extrapolate a measured boundary."""\n'
      '    if "sections" not in pipe:\n'
      '        return pipe\n'
      '    for section in pipe["sections"]:\n'
      '        if section["top_md"] <= depth < section["shoe_md"] or depth == section["shoe_md"] == '
      'pipe["shoe_md"]:\n'
      '            return section\n'
      '    raise ValueError(f"Tie Back section is unresolved at {depth:g} m")\n'
      '\n'
      '\n'
      'def _validate_pipe_sections(pipe: dict, ctx: str) -> None:\n'
      '    if "sections" not in pipe:\n'
      '        return\n'
      '    sections = pipe["sections"]\n'
      '    if pipe["type"] != "tieback" or not isinstance(sections, list) or not sections:\n'
      '        raise ValueError(f"{ctx}.sections requires a nonempty measured Tie Back section list")\n'
      '    boundary = pipe["top_md"]\n'
      '    for section in sections:\n'
      '        if not isinstance(section, dict) or set(section) != {"top_md", "shoe_md", "size_in", "id_in"}:\n'
      '            raise ValueError(f"{ctx}.sections requires exact Top/Shoe/OD/ID fields")\n'
      '        top = _num(section["top_md"], f"{ctx}.section.top_md")\n'
      '        shoe = _num(section["shoe_md"], f"{ctx}.section.shoe_md")\n'
      '        od, inside = parse_api_size(section["size_in"]), parse_api_size(section["id_in"])\n'
      '        if top != boundary or shoe <= top or shoe > pipe["shoe_md"] or inside >= od:\n'
      '            raise ValueError(f"{ctx}: noncontinuous Tie Back section or invalid OD/ID")\n'
      '        section.update(top_md=top, shoe_md=shoe, size_in=od, id_in=inside)\n'
      '        boundary = shoe\n'
      '    if boundary != pipe["shoe_md"] or sections[0]["size_in"] != pipe["size_in"]:\n'
      '        raise ValueError(f"{ctx}: section Top/Shoe/OD contradicts its Tie Back string")\n'
      '    if pipe.get("id_in") is not None and any(s["id_in"] != pipe["id_in"] for s in sections):\n'
      '        raise ValueError(f"{ctx}: scalar ID contradicts the measured Tie Back sections")\n'
      '\n'
      '\n'
      'def validate_schematic_data(data: dict) -> dict:\n'],
     ['        c["type"] = stype\n', '        c["type"] = stype\n        _validate_pipe_sections(c, ctx)\n'],
     ['    for a, b in zip(holes, holes[1:]):\n',
      '    # Sectioned drawing inputs retain every measured nested ID/OD restriction.\n'
      '    if any("sections" in c for c in cas):\n'
      '        for i, left in enumerate(cas):\n'
      '            for right in cas[i+1:]:\n'
      '                if "sections" not in left and "sections" not in right:\n'
      '                    continue\n'
      '                for a in left.get("sections", [left]):\n'
      '                    for b in right.get("sections", [right]):\n'
      '                        if min(a["shoe_md"], b["shoe_md"]) <= max(a["top_md"], b["top_md"]):\n'
      '                            continue\n'
      '                        outer, inner = (a, b) if a["size_in"] > b["size_in"] else (b, a)\n'
      '                        if inner["size_in"] >= passable(outer):\n'
      '                            findings.append("Tie Back section overlaps an installed string without ID/OD '
      'clearance")\n'
      '\n'
      '    for a, b in zip(holes, holes[1:]):\n'],
     ['    pipe_sizes = {float(c["size_in"]) for c in data["casings"]}\n',
      '    pipe_sizes = {float(c["size_in"]) for c in data["casings"]}\n'
      '    pipe_sizes.update(float(s["size_in"]) for c in data["casings"] for s in c.get("sections", []))\n'],
     ['            reqs.append({"depth": shoe, "text": f"{size} TB LNR Shoe @ {_fmt_depth(shoe)} m"})\n',
      '            shoe_size = format_api_size(_pipe_at(c, shoe)["size_in"])\n'
      '            reqs.append({"depth": shoe, "text": f"{shoe_size} TB LNR Shoe @ {_fmt_depth(shoe)} m"})\n'
      '            for before, after in zip(c.get("sections", []), c.get("sections", [])[1:]):\n'
      '                if before["size_in"] != after["size_in"]:\n'
      '                    reqs.append({"depth": after["top_md"], "text":\n'
      '                                 f\'{format_api_size(before["size_in"])} → '
      '{format_api_size(after["size_in"])} TB LNR @ {_fmt_depth(after["top_md"])} m\'})\n'],
     ['            for sgn in (-1, 1):\n'
      '                xw = dx(0.5 + sgn * hw)\n'
      '                ax.add_patch(Rectangle((xw - bar_w if sgn > 0 else xw, yd(shoe)), bar_w,\n'
      '                                       yd(top) - yd(shoe), facecolor=C_TUBULAR_FILL,\n'
      '                                       edgecolor=C_TUBULAR_EDGE, linewidth=0.9, zorder=3.0))\n',
      '            if len({s["size_in"] for s in c.get("sections", [])}) > 1:\n'
      '                # One continuous wall per side; the measured OD step stays at its MD.\n'
      '                for sgn in (-1, 1):\n'
      '                    outer, inner = [], []\n'
      '                    for section in c["sections"]:\n'
      '                        xw = dx(0.5 + sgn * hw_pipe(section["size_in"]))\n'
      '                        outer.extend([(xw, yd(section["top_md"])), (xw, yd(section["shoe_md"]))])\n'
      '                        inner.extend([(xw - sgn * bar_w, yd(section["top_md"])),\n'
      '                                      (xw - sgn * bar_w, yd(section["shoe_md"]))])\n'
      '                    ax.add_patch(Polygon(outer + list(reversed(inner)), closed=True,\n'
      '                                         facecolor=C_TUBULAR_FILL, edgecolor=C_TUBULAR_EDGE,\n'
      '                                         linewidth=0.9, zorder=3.0))\n'
      '            else:\n'
      '                for sgn in (-1, 1):\n'
      '                    xw = dx(0.5 + sgn * hw)\n'
      '                    ax.add_patch(Rectangle((xw - bar_w if sgn > 0 else xw, yd(shoe)), bar_w,\n'
      '                                           yd(top) - yd(shoe), facecolor=C_TUBULAR_FILL,\n'
      '                                           edgecolor=C_TUBULAR_EDGE, linewidth=0.9, zorder=3.0))\n'],
     ['                innermost = min(covering_pipes, key=lambda c: float(c["size_in"]))\n'
      '                return (dx(0.5 + hw_pipe(float(innermost["size_in"]))) - bar_w) - dx(0.5)\n',
      '                innermost = min(covering_pipes, key=lambda c: float(_pipe_at(c, d_mid)["size_in"]))\n'
      '                return (dx(0.5 + hw_pipe(float(_pipe_at(innermost, d_mid)["size_in"]))) - bar_w) - '
      'dx(0.5)\n'],
     ['                float(c["top_md"]) for c in data.get("casings", []) if top < float(c["top_md"]) < bot\n'
      '            } | {\n',
      '                float(c["top_md"]) for c in data.get("casings", []) if top < float(c["top_md"]) < bot\n'
      '            } | {\n'
      '                float(s["shoe_md"]) for c in data.get("casings", []) for s in c.get("sections", [])\n'
      '                if top < float(s["shoe_md"]) < bot\n'
      '            } | {\n'],
     ['            target_hw = hw_pipe(float(target["size_in"]))\n',
      '            target_hw = hw_pipe(float(_pipe_at(target, d)["size_in"]))\n']]
    expected = reference
    for old, new in [*edits, *UAT20_OPERATION_COLOR_CHANGES]:
        old, new = old.encode(), new.encode()
        assert expected.count(old) == 1
        expected = expected.replace(old, new)
    exact_source_match = source == expected
    assert exact_source_match, "Unapproved schematic source change outside the exact R18-C and UAT20 deltas"
    return reference


def assert_authorized_radial_renderer(source):
    """Only the Owner-approved radial and axis functions differ from the frozen renderer.

    Fixed final-function identities protect depth code inside render too; the rest
    of the module remains byte-identical to the original independent reference.
    """
    import ast
    source = r18c_original_renderer_source(source)
    expected = {
        'calculate_dynamic_depth_axis': '70ca64564ae510a7c5f2b61e172227edf1d3b5e9b72898eca3d9ac5fff3e38f9',
        '_build_radial_maps': '5bb3e530061079b1092fbc8dc250c4812bd2d4b469ed0c99561e135739231773',
        'render_well_schematic': 'f584e7c575bdce5056969e56056a8a8551639561a7df8afa6db85d40ed5b0801',
    }
    def split(raw):
        lines = raw.splitlines(keepends=True)
        remaining, functions, start = [], {}, 0
        for node in ast.parse(raw).body:
            if isinstance(node, ast.FunctionDef) and node.name in expected:
                remaining.extend(lines[start:node.lineno-1])
                remaining.append(('APPROVED_RADIAL_FUNCTION:' + node.name).encode())
                functions[node.name] = b''.join(lines[node.lineno-1:node.end_lineno])
                start = node.end_lineno
        remaining.extend(lines[start:])
        return b''.join(remaining), functions
    reference = subprocess.check_output(['git', 'show', '184cc888552f54df6a1d02fd0bdca16b77e358a4:well_schematic_engine.py'])
    remainder, functions = split(source)
    assert remainder == split(reference)[0]
    assert {name: hashlib.sha256(raw).hexdigest() for name, raw in functions.items()} == expected


@pytest.mark.parametrize('old,new', [
    (b'radial_scale = 0.385', b'radial_scale = 0.386'),
    (b'1.0 - float(depth) / y_max', b'1.0 - float(depth) / (y_max + 1)'),
    (b'min(float(max_depth) * 0.10, 200.0)', b'min(float(max_depth) * 0.11, 200.0)'),
])
def test_authorized_radial_renderer_identity_rejects_radial_depth_and_module_mutations(old, new):
    original = Path('well_schematic_engine.py').read_bytes()
    assert original.count(old) == 1
    assert_authorized_radial_renderer(original)
    with pytest.raises(AssertionError):
        assert_authorized_radial_renderer(original.replace(old, new))


@pytest.mark.parametrize('old,new',[
    (b'shoe <= top or shoe > pipe["shoe_md"]',b'shoe < top or shoe > pipe["shoe_md"]'),
    (b'inside >= od',b'inside > od'),
    (b'top != boundary',b'top < boundary'),
    (b'outer + list(reversed(inner))',b'outer + inner'),
    (b'section["top_md"] <= depth < section["shoe_md"]',b'section["top_md"] <= depth <= section["shoe_md"]'),
    (b'if inner["size_in"] >= passable(outer):',b'if inner["size_in"] > passable(outer):'),
    (b'float(_pipe_at(target, d)["size_in"])',b'float(target["size_in"])'),
    (b'{format_api_size(after["size_in"])} TB LNR',b'{format_api_size(before["size_in"])} TB LNR'),
    (b'if "sections" not in left and "sections" not in right:',b'if False:'),
    (b'FONT_FAMILY = "DejaVu Sans"',b'FONT_FAMILY = "Arial"'),
    (b'if s.startswith("-"):',b'if False:'),
    (b'return f"{float(d):.1f}".rstrip("0").rstrip(".")',b'return f"{float(d):.2f}".rstrip("0").rstrip(".")'),
])
def test_r18c_section_identity_rejects_unapproved_geometry_and_rendering_mutations(old,new):
    source=Path('well_schematic_engine.py').read_bytes()
    assert source.count(old)==1
    assert_authorized_radial_renderer(source)
    with pytest.raises(AssertionError):assert_authorized_radial_renderer(source.replace(old,new))


@pytest.mark.parametrize("mutation", ("wrong green", "all labels", "missing plug flag", "relocated squeeze flag"))
def test_uat20_exact_renderer_lock_rejects_label_overlay_mutations(mutation):
    source = Path("well_schematic_engine.py").read_bytes()
    assert_authorized_radial_renderer(source)
    old, new = UAT20_OPERATION_COLOR_CHANGES[1]
    old, new = old.encode(), new.encode()
    bad = {
        "wrong green": source.replace(b"#008000", b"#00FF00", 1),
        "all labels": source.replace(b' if r.get("is_operation") else "black"', b"", 1),
        "missing plug flag": source.replace(b', "is_operation": True', b"", 1),
        "relocated squeeze flag": source.replace(new, old, 1) + b"\n" + new,
    }[mutation]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_authorized_radial_renderer(bad)


def test_r18c_section_identity_rejects_complete_feature_reversion():
    reference=subprocess.check_output(['git','show','cdb58925886d4ee649d583052ea138286f1e6f79:well_schematic_engine.py'])
    with pytest.raises(AssertionError):assert_authorized_radial_renderer(reference)




# UI-03: reverse only the eight approved native caption promotions. The fixed
# references below predate this display-only change and remain unchanged.
UI03_DISPLAY_PINS = {'phase_5_cement.py': '3422ef74b39d665d64dd7f5709be19e9314d75300ce55d272cdbeacda4a6dd14', 'phase_6_spacer.py': '9e5b9b946c4e4687c1b9559b32dceca08004bdfaa0ac37a85d96916c282492b7'}
UI03_DISPLAY_PAIRS = {'phase_5_cement.py': [(b'st.caption("**Mix Method Guide:** Choose **\'Dry Blend\'** for powders pre-blended dry with bulk cement (no dead volume penalty). Choose **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")', b'st.markdown("**Mix Method Guide:** Choose **\'Dry Blend\'** for powders pre-blended dry with bulk cement (no dead volume penalty). Choose **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")'), (b'st.caption("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")', b'st.markdown("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")'), (b'st.caption("**Name Guide:** Pick a listed commercial brand to auto-set its Material Type & Physical State. Pick **\'Other (Custom)\'** to enter a material not on the master list, then set Material Type/Physical State yourself.")', b'st.markdown("**Name Guide:** Pick a listed commercial brand to auto-set its Material Type & Physical State. Pick **\'Other (Custom)\'** to enter a material not on the master list, then set Material Type/Physical State yourself.")'), (b'st.caption("\xe2\x84\xb9\xef\xb8\x8f For a row with a *recognized brand* in Name, Material Type/Physical State are locked to that brand\'s correct values \xe2\x80\x94 if you edit them by hand on such a row, they\'ll snap back on the next edit. This is intentional (a known brand can\'t be miscategorized), not a bug. To set Material Type/Physical State freely, change Name to **\'Other (Custom)\'** first.")', b'st.markdown("\xe2\x84\xb9\xef\xb8\x8f For a row with a *recognized brand* in Name, Material Type/Physical State are locked to that brand\'s correct values \xe2\x80\x94 if you edit them by hand on such a row, they\'ll snap back on the next edit. This is intentional (a known brand can\'t be miscategorized), not a bug. To set Material Type/Physical State freely, change Name to **\'Other (Custom)\'** first.")'), (b'st.caption("Optional Word Top/Bottom overrides below affect presentation only. "\n                               "Engineering placement uses Phase IV volume and explicit Hardware capacity; "\n                               "it is theoretical, not measured field TOC.")', b'st.markdown("Optional Word Top/Bottom overrides below affect presentation only. "\n                               "Engineering placement uses Phase IV volume and explicit Hardware capacity; "\n                               "it is theoretical, not measured field TOC.")')], 'phase_6_spacer.py': [(b'st.caption("Doses are per bbl fresh water, including Defoamer. "\n               "The last column includes Dead Volume for every material.")', b'st.markdown("Doses are per bbl fresh water, including Defoamer. "\n               "The last column includes Dead Volume for every material.")'), (b'st.caption(f"Operational mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n               f"programmed pumped volume: {recipe[\'pumped_volume_bbl\']:.1f} bbl. "\n               f"Closure residuals \xe2\x80\x94 mass: {recipe[\'closure\'][\'mass_lb\']:.3g} lb; "\n               f"volume: {recipe[\'closure\'][\'volume_bbl\']:.3g} bbl; "\n               f"density: {recipe[\'closure\'][\'density_pcf\']:.3g} pcf.")', b'st.markdown(f"Operational mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n               f"programmed pumped volume: {recipe[\'pumped_volume_bbl\']:.1f} bbl. "\n               f"Closure residuals \xe2\x80\x94 mass: {recipe[\'closure\'][\'mass_lb\']:.3g} lb; "\n               f"volume: {recipe[\'closure\'][\'volume_bbl\']:.3g} bbl; "\n               f"density: {recipe[\'closure\'][\'density_pcf\']:.3g} pcf.")'), (b'st.caption("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))', b'st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))')]}

# TYPO-01A: exact approved UI fragments, reversed before older UI-03/Lab layers.
# Fixed hashes are from merged main eb907a8, not hashes of arbitrary current bytes.
TYPO01A_MAIN_PINS = {'phase_5_cement.py': 'e7e8afec4ff76804f8b55bfbaeedce0d2d65119758eaec4dc3545276aa4b8e2c', 'phase_7_lab.py': 'df61b9ccfcad297f5cf1e1528a36a05eed2a7cc511dc961469f122770b29651b', 'phase_9_centralizer.py': 'b97cfefe05991fe7cc40314fe953e8c42b56c44fef7904da6440f00a296e535f', 'phase_10_procedure.py': 'e1b71104f21bde36d97c4fc33912a3127e014e8fb1242183eb4ab965034b441f'}
TYPO01A_DISPLAY_PAIRS = {'phase_5_cement.py': [(b'st.markdown("**Name Guide:** Pick a listed commercial brand to auto-set its Material Type & Physical State. Pick **\'Other (Custom)\'** to enter a material not on the master list, then set Material Type/Physical State yourself.")', b'st.markdown("**Name Guide:** Select a listed commercial brand to set Material Type and Physical State automatically. For an unlisted material, select **\'Other (Custom)\'**, then enter Material Type and Physical State.")'), (b'st.markdown("\xe2\x84\xb9\xef\xb8\x8f For a row with a *recognized brand* in Name, Material Type/Physical State are locked to that brand\'s correct values \xe2\x80\x94 if you edit them by hand on such a row, they\'ll snap back on the next edit. This is intentional (a known brand can\'t be miscategorized), not a bug. To set Material Type/Physical State freely, change Name to **\'Other (Custom)\'** first.")', b'st.markdown("For a recognized brand in Name, Material Type and Physical State are fixed by the material catalog. Manual edits to these fields are reset to catalog values on the next edit. To enter different values, select **\'Other (Custom)\'** in Name first.")')], 'phase_7_lab.py': [(b'st.markdown("Enter measured fluid rheology using the shared Fann 35 workflow."\n                if active_slurries and all(f in (*materials_db.RHEOLOGY_ONLY_FLUIDS, materials_db.MUD_LAB_FLUID) for f in active_slurries)\n                else "Enter Lab QC parameters and inspect auto-calculated API lab test quantities (600 mL cup basis).")', b'st.markdown("Enter measured fluid rheology using the shared Fann 35 workflow."\n                if active_slurries and all(f in (*materials_db.RHEOLOGY_ONLY_FLUIDS, materials_db.MUD_LAB_FLUID) for f in active_slurries)\n                else "Enter measured Lab QC results and review calculated API lab quantities on the 600 mL cup basis.")'), (b'st.caption(f"{title}: Temp = {bhst} \xc2\xb0F (BHST); Pressure = {_bhsp_display(bhsp)} psi (BHSP)")', b'st.markdown(f"{title}: Temperature = {bhst} \xc2\xb0F (BHST); Pressure = {_bhsp_display(bhsp)} psi (BHSP)")'), (b'st.caption(f"{label}: {condition}")', b'st.markdown(f"{label}: {condition}")'), (b'st.caption(f"BHST: {bhst} \xc2\xb0F | BHCT: {bhct} \xc2\xb0F | BHSP: {_bhsp_display(st.session_state.get(\'well_data\', {}).get(\'bhsp\', \'\'))} psi")', b'st.markdown(f"BHST: {bhst} \xc2\xb0F | BHCT: {bhct} \xc2\xb0F | BHSP: {_bhsp_display(st.session_state.get(\'well_data\', {}).get(\'bhsp\', \'\'))} psi")'), (b'st.caption("Correct the lab masses before confirming the lab results; unfinished entries remain saved.")', b'st.markdown("Correct the lab masses before confirming the lab results; unfinished entries remain saved.")'), (b'st.caption("Sync or keep reviewed lab entries before confirming their measured results.")', b'st.markdown("Sync or keep reviewed lab entries before confirming their measured results.")'), (b'st.caption("Correct BHCT/BHST before confirming the lab results.")', b'st.markdown("Correct BHCT/BHST before confirming the lab results.")'), (b'st.caption("Complete the Thickening Time Test fields before confirming the lab results.")', b'st.markdown("Complete the Thickening Time Test fields before confirming the lab results.")')], 'phase_9_centralizer.py': [(b'st.expander(f"More Information \xe2\x80\x94 Zone {index + 1}")', b'st.expander(f"Product specifications \xe2\x80\x94 Zone {index + 1}")'), (b'st.spinner("Calculating Centralizer...")', b'st.spinner("Calculating centralizer placement\xe2\x80\xa6")')], 'phase_10_procedure.py': [(b'st.markdown("Injects all project phases, tables, executive summary, and notes into `master_template.docx` via DocxTemplate engine.")', b'st.markdown("Build the Word document from all project phases, tables, the executive summary, and notes using the existing report template.")'), (b'st.markdown("Review official executive summary and execution instructions, then export the complete engineering dossier to Word.")', b'st.markdown("Review the official executive summary and execution instructions, then export the complete engineering report to Word.")'), (b'st.markdown("Jump to the responsible phase to fix the problem \xe2\x80\x94 the controls below stay available in the meantime.")', b'st.markdown("Open the responsible phase to correct the issue. The controls below remain available.")'), (b'st.spinner("Compiling full engineering dossier...")', b'st.spinner("Preparing the engineering report\xe2\x80\xa6")')]}


# TYPO-02A-R functional repair, reversed separately from presentation.
TYPO02AR_OLD = b'def _commit_rheology(slurry, dataset, field, widget_key, rpm=None):\n'
TYPO02AR_NEW = b'def _commit_rheology(slurry, dataset, field, widget_key, rpm=None):\n    state = st.session_state\n    # Replacement clears native keys before queued callbacks have all drained.\n    # Validate ownership before creating rows or retiring destination evidence.\n    load_sig = str(state.get("last_loaded_hash", "default_project"))\n    token = get_slurry_key(slurry, "").strip("_")\n    cell = str(rpm) if rpm is not None else field\n    expected_key = f"_rheo_{token}_{dataset}_{cell}_{load_sig}"\n    if (state.get("_reset_navigation_to_phase1", False) or widget_key not in state\n            or widget_key != expected_key\n            or slurry not in phase7_lab_fluids(state, include_mud=True)\n            or dataset not in dict(RHEOLOGY_DATASETS)\n            or (rpm is not None and (field != "readings" or rpm not in RPM_ORDER))\n            or (rpm is None and field not in ("selected", "gel_10_sec", "gel_10_min"))):\n        return\n    qc = state.get("lab_qc_params", {}).get(slurry, {})\n    row = qc.get("rheology", {}).get(dataset)\n    if field != "selected" and (not isinstance(row, dict) or row.get("selected") is not True):\n        return\n'
TYPO02AR_REPAIR_PAIRS = ((b'def _commit_rheology(slurry, dataset, field, widget_key, rpm=None):\n', b'def _commit_rheology(slurry, dataset, field, widget_key, rpm=None):\n    state = st.session_state\n    # Replacement clears native keys before queued callbacks have all drained.\n    # Validate ownership before creating rows or retiring destination evidence.\n    load_sig = str(state.get("last_loaded_hash", "default_project"))\n    token = get_slurry_key(slurry, "").strip("_")\n    cell = str(rpm) if rpm is not None else field\n    expected_key = f"_rheo_{token}_{dataset}_{cell}_{load_sig}"\n    if (state.get("_reset_navigation_to_phase1", False) or widget_key not in state\n            or widget_key != expected_key\n            or slurry not in phase7_lab_fluids(state, include_mud=True)\n            or dataset not in dict(RHEOLOGY_DATASETS)\n            or (rpm is not None and (field != "readings" or rpm not in RPM_ORDER))\n            or (rpm is None and field not in ("selected", "gel_10_sec", "gel_10_min"))):\n        return\n    qc = state.get("lab_qc_params", {}).get(slurry, {})\n    row = qc.get("rheology", {}).get(dataset)\n    if field != "selected" and (not isinstance(row, dict) or row.get("selected") is not True):\n        return\n'), (b'    value = st.session_state[widget_key]\n    entry = st.session_state.get("lab_qc_params", {}).get(slurry)\n', b'    state = st.session_state\n    load_sig = str(state.get("last_loaded_hash", "default_project"))\n    cell = {"surface_hardened_hours": "surface_hours", "api_fl": "fl",\n            "free_water": "fw", "free_water_45": "fw45"}.get(field, field)\n    expected_key = f"_qc_{cell}_{get_slurry_key(slurry, \'in\')}_{load_sig}"\n    if (state.get("_reset_navigation_to_phase1", False) or widget_key not in state\n            or widget_key != expected_key or slurry not in phase7_lab_fluids(state)):\n        return\n    value = state[widget_key]\n    entry = state.get("lab_qc_params", {}).get(slurry)\n'), (b'def _commit_compressive(slurry, test, field, key):\n    st.session_state["lab_qc_params"][slurry]["compressive"][test][field] = st.session_state[key]\n    invalidate_document(st.session_state)\n', b'def _commit_compressive(slurry, test, field, key):\n    state = st.session_state\n    load_sig = str(state.get("last_loaded_hash", "default_project"))\n    token = get_slurry_key(slurry, "").strip("_")\n    expected_key = f"_comp_{token}_{test}_{field}_{load_sig}"\n    if (state.get("_reset_navigation_to_phase1", False) or key not in state\n            or key != expected_key or slurry not in phase7_lab_fluids(state)\n            or test not in COMPRESSIVE_TEST_FIELDS\n            or field not in ("selected", *(name for name, _ in COMPRESSIVE_TEST_FIELDS[test]))):\n        return\n    state["lab_qc_params"][slurry]["compressive"][test][field] = state[key]\n    invalidate_document(state)\n'))
TYPO02AR_PARENT_SHA256 = '039425211a5400dbb94b3b05baf628d69b2f933980e0c5f10513ebaee0c38a69'


# TYPO-02A: exact label arguments only, before all older Lab inverses.
TYPO02A_PARENT_SHA256 = '5c3fbc4d63cf3017c2daecd1a4d5b268a150984134ce99cb76adeed812a768d9'
TYPO02A_LABEL_PAIRS = ((b'                f"Surface Sample Hours - {slurry}",\n', b'                "Surface Sample Hours",\n'), (b'            columns[i % 3].number_input(f"{label} - {slurry}", value=None, key=key,\n', b'            columns[i % 3].number_input(label, value=None, key=key,\n'), (b'            columns[i % 3].text_input(f"{label} (HH:MM) - {slurry}", key=key,\n', b'            columns[i % 3].text_input(f"{label} (HH:MM)", key=key,\n'), (b'        st.checkbox(f"{title} - {slurry}", key=key, on_change=_commit_compressive,\n', b'        st.checkbox(title, key=key, on_change=_commit_compressive,\n'), (b'            column.number_input(f"{label} - {slurry}", value=None, key=key, format="%.17g",\n', b'            column.number_input(label, value=None, key=key, format="%.17g",\n'), (b'        st.checkbox(f"{label} - {slurry}", key=key, on_change=_commit_rheology,\n', b'        st.checkbox(label, key=key, on_change=_commit_rheology,\n'), (b'            st.text_input(f"{rpm} RPM - {label} - {slurry}", key=key,\n', b'            st.text_input(f"{rpm} RPM", key=key,\n'), (b'            column.text_input(f"{gel_label} - {label} - {slurry}", key=key,\n', b'            column.text_input(gel_label, key=key,\n'), (b'    st.checkbox("BHCT \xe2\x80\x94 Ramp-Down - Displacement Fluid", key=selected_key,\n', b'    st.checkbox("BHCT \xe2\x80\x94 Ramp-Down", key=selected_key,\n'), (b'            st.text_input(f"{rpm} RPM - BHCT \xe2\x80\x94 Ramp-Down - Displacement Fluid", key=key)\n', b'            st.text_input(f"{rpm} RPM", key=key)\n'), (b'            column.text_input(f"{label} - BHCT \xe2\x80\x94 Ramp-Down - Displacement Fluid", key=key,\n', b'            column.text_input(label, key=key,\n'), (b'                        f"Filtrate @ 30 min (ml) - {slurry}",\n', b'                        "Filtrate @ 30 min (ml)",\n'), (b'                        f"Free Water Collected (90\xc2\xb0 angle) (ml) - {slurry}",\n', b'                        "Free Water Collected (90\xc2\xb0 angle) (ml)",\n'), (b'                        f"Free Water Collected (45\xc2\xb0 angle) (ml) - {slurry}",\n', b'                        "Free Water Collected (45\xc2\xb0 angle) (ml)",\n'))


# TYPO-02B: exact22 local display sites before all existing protected layers.
TYPO02B_PARENT_PINS = {'phase_4_fluids.py': '32086af28785ec9e96367171f043d715a98cdb6096e49e0ba0b8f2d5cb092060', 'phase_5_cement.py': '2ed3cee8fcdbe89ae1a1e16a0a82ec4ee3dcbd6f94ed4605a53a1580f5bcfcc9', 'phase_6_spacer.py': '21c892c12c2d81e372d887f73ee9b9e2228e4dd894090cf7955cb4eb82c51351'}
TYPO02B_DISPLAY_PAIRS = {'phase_4_fluids.py': ((b'st.selectbox("Material Name - Pre Flush", options, key=choice_key,\n                 on_change=_commit_preflush_name, args=(choice_key, True))', b'st.selectbox("Material Name", options, key=choice_key,\n                 on_change=_commit_preflush_name, args=(choice_key, True))'), (b'st.text_input("Custom Material Name - Pre Flush", key=text_key,\n                      on_change=_commit_preflush_name, args=(text_key,))', b'st.text_input("Custom Material Name", key=text_key,\n                      on_change=_commit_preflush_name, args=(text_key,))'), (b'st.text_input(\n                f"Material Name - {fluid}",\n                help="Descriptive fluid name shown in the \'Name\' column (e.g. \'Cement Slurry\', \'Salt Saturated Water\', \'Mud\').",\n                key=f"matname_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "material_name", f"matname_{fluid}")\n            )', b'st.text_input(\n                "Material Name",\n                help="Descriptive fluid name shown in the \'Name\' column (e.g. \'Cement Slurry\', \'Salt Saturated Water\', \'Mud\').",\n                key=f"matname_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "material_name", f"matname_{fluid}")\n            )'), (b'st.number_input(\n                f"Volume (bbl) - {fluid}",\n                min_value=0.0,\n                step=1.0,\n                value=float(p.get("volume", 0.0)),\n                key=f"vol_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "volume", f"vol_{fluid}")\n            )', b'st.number_input(\n                "Volume (bbl)",\n                min_value=0.0,\n                step=1.0,\n                value=float(p.get("volume", 0.0)),\n                key=f"vol_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "volume", f"vol_{fluid}")\n            )'), (b'st.text_input(\n                    f"Density (pcf) - {fluid}",\n                    value=disp_density_text if _mud_density_set else "Not set in Phase II & III",\n                    disabled=True,\n                    help=(f"Dynamic reference to Phase II (Effective: {disp_effective_density:.2f} pcf)"\n                          if _mud_density_set\n                          else "Dynamic reference to Phase II \xe2\x80\x94 set Mud Weight there first."),\n                    key="den_disp_live"\n                )', b'st.text_input(\n                    "Density (pcf)",\n                    value=disp_density_text if _mud_density_set else "Not set in Phase II & III",\n                    disabled=True,\n                    help=(f"Dynamic reference to Phase II (Effective: {disp_effective_density:.2f} pcf)"\n                          if _mud_density_set\n                          else "Dynamic reference to Phase II \xe2\x80\x94 set Mud Weight there first."),\n                    key="den_disp_live"\n                )'), (b'st.text_input(\n                    f"Density (pcf) - {fluid}",\n                    value=disp_density_text,\n                    help=("Enter a single density between 51 and 54 pcf; ranges are not accepted."\n                          if fluid == "Diesel" else "Enter one positive finite density in pcf; ranges are not accepted."\n                          if fluid == "Spacer" else "Enter density in pcf (e.g. 118.0 or range 115-118)"),\n                    key=f"den_{fluid}",\n                    on_change=_commit_fluid_widget,\n                    args=(fluid, "density", f"den_{fluid}")\n                )', b'st.text_input(\n                    "Density (pcf)",\n                    value=disp_density_text,\n                    help=("Enter a single density between 51 and 54 pcf; ranges are not accepted."\n                          if fluid == "Diesel" else "Enter one positive finite density in pcf; ranges are not accepted."\n                          if fluid == "Spacer" else "Enter density in pcf (e.g. 118.0 or range 115-118)"),\n                    key=f"den_{fluid}",\n                    on_change=_commit_fluid_widget,\n                    args=(fluid, "density", f"den_{fluid}")\n                )'), (b'st.text_input(\n                f"Rate (bpm) - {fluid}",\n                value=str(p.get("pump_rate", "")),\n                help="Single value (e.g. 4.0) or range (e.g. 3-5). Calculations use minimum value.",\n                key=f"rate_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "pump_rate", f"rate_{fluid}")\n            )', b'st.text_input(\n                "Rate (bpm)",\n                value=str(p.get("pump_rate", "")),\n                help="Single value (e.g. 4.0) or range (e.g. 3-5). Calculations use minimum value.",\n                key=f"rate_{fluid}",\n                on_change=_commit_fluid_widget,\n                args=(fluid, "pump_rate", f"rate_{fluid}")\n            )')), 'phase_5_cement.py': ((b'st.selectbox(\n                    f"Base Cement - {slurry}",\n                    options=cement_options,\n                    index=cement_idx,\n                    key=cemb_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "base_cement", cemb_key)\n                )', b'st.selectbox(\n                    "Base Cement",\n                    options=cement_options,\n                    index=cement_idx,\n                    key=cemb_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "base_cement", cemb_key)\n                )'), (b'st.number_input(\n                    f"Cement SG - {slurry}",\n                    min_value=2.5,\n                    max_value=3.5,\n                    step=0.01,\n                    value=float(p.get("cmt_sg", 3.20)),\n                    format="%.2f",\n                    key=sg_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "cmt_sg", sg_key),\n                    help=f"Specific Gravity of base dry cement. Reference: {sg_ref_text}."\n                )', b'st.number_input(\n                    "Cement SG",\n                    min_value=2.5,\n                    max_value=3.5,\n                    step=0.01,\n                    value=float(p.get("cmt_sg", 3.20)),\n                    format="%.2f",\n                    key=sg_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "cmt_sg", sg_key),\n                    help=f"Specific Gravity of base dry cement. Reference: {sg_ref_text}."\n                )'), (b'st.selectbox(\n                    f"Mixing Tank - {slurry}",\n                    options=job_tank_options,\n                    index=tank_idx,\n                    key=tank_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "tank_name", tank_key)\n                )', b'st.selectbox(\n                    "Mixing Tank",\n                    options=job_tank_options,\n                    index=tank_idx,\n                    key=tank_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "tank_name", tank_key)\n                )'), (b'st.number_input(\n                    f"Dead Vol (bbl) - {slurry}",\n                    min_value=0.0,\n                    step=1.0,\n                    value=None,\n                    key=dv_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "dead_vol", dv_key),\n                    help="Unpumpable liquid volume retained in the mixing tank."\n                )', b'st.number_input(\n                    "Dead Volume (bbl)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=None,\n                    key=dv_key,\n                    on_change=_commit_cement_param,\n                    args=(slurry, "dead_vol", dv_key),\n                    help="Unpumpable liquid volume retained in the mixing tank."\n                )'), (b'st.selectbox("Stage count - Main", choices, index=None,\n                                     key=stage_key, on_change=_commit_ct_stage_count, args=(stage_key,))', b'st.selectbox("Stage count", choices, index=None,\n                                     key=stage_key, on_change=_commit_ct_stage_count, args=(stage_key,))'), (b'st.number_input(f"Word Bottom override (m MD) - {slurry}", min_value=0.0,\n                                    value=p.get("report_bottom_depth"), step=1.0, key=bottom_key,\n                                    on_change=_commit_cement_param,\n                                    args=(slurry, "report_bottom_depth", bottom_key),\n                                    help="Leave blank to use calculated placement; zero means Surface.")', b'st.number_input("Word Bottom override (m MD)", min_value=0.0,\n                                    value=p.get("report_bottom_depth"), step=1.0, key=bottom_key,\n                                    on_change=_commit_cement_param,\n                                    args=(slurry, "report_bottom_depth", bottom_key),\n                                    help="Leave blank to use calculated placement; zero means Surface.")'), (b'st.selectbox(f"Top of cement - {slurry}", top_options,\n                                             index=top_options.index(top_mode), key=mode_key,\n                                             on_change=_commit_cement_param,\n                                             args=(slurry, "top_mode", mode_key))', b'st.selectbox("Top of cement", top_options,\n                                             index=top_options.index(top_mode), key=mode_key,\n                                             on_change=_commit_cement_param,\n                                             args=(slurry, "top_mode", mode_key))'), (b'st.number_input(\n                        f"Top of cement depth (m MD) - {slurry}",\n                        min_value=0.0, step=1.0, value=float(initial_depth) if initial_depth is not None else None,\n                        key=topd_key,\n                        on_change=_commit_cement_param,\n                        args=(slurry, "top_depth", topd_key),\n                        help="0 means the depth has not yet been entered."\n                    )', b'st.number_input(\n                        "Top of cement depth (m MD)",\n                        min_value=0.0, step=1.0, value=float(initial_depth) if initial_depth is not None else None,\n                        key=topd_key,\n                        on_change=_commit_cement_param,\n                        args=(slurry, "top_depth", topd_key),\n                        help="0 means the depth has not yet been entered."\n                    )'), (b'st.text_input(f"Custom {field} - {slurry} row {idx + 1}", key=key,\n                                      on_change=_commit_custom_identity,\n                                      args=(slurry, idx, field, key, revision_key))', b'st.text_input(f"Custom {field} \xe2\x80\x94 row {idx + 1}", key=key,\n                                      on_change=_commit_custom_identity,\n                                      args=(slurry, idx, field, key, revision_key))'), (b'st.info(f"Enter Dead Vol (bbl) - {slurry} to calculate the cement program; enter 0 if none.")', b'st.info(f"Enter Dead Volume (bbl) for {slurry} to calculate the cement program; enter 0 if none.")'), (b'st.markdown(f"##### 1. {slurry} Cement Slurry Blend Data (Bulk & Dry Powders)")', b'st.markdown("##### 1. Blend Data (Bulk & Dry Powders)")'), (b'st.markdown(f"##### 2. {slurry} Cement Slurry Additives Data (Mix Water Solution)")', b'st.markdown("##### 2. Additives Data (Mix Water Solution)")')), 'phase_6_spacer.py': ((b'st.selectbox(\n            "Pre-flush Fluid Type",\n            options=pf_types,\n            index=type_idx,\n            key=f"_pf_type_select_{load_sig}",\n            on_change=_commit_preflush_param,\n            args=("type", f"_pf_type_select_{load_sig}")\n        )', b'st.selectbox(\n            "Fluid Type",\n            options=pf_types,\n            index=type_idx,\n            key=f"_pf_type_select_{load_sig}",\n            on_change=_commit_preflush_param,\n            args=("type", f"_pf_type_select_{load_sig}")\n        )'), (b'("tank_name", "Mixing Tank - Spacer")', b'("tank_name", "Mixing Tank")'), (b'("dead_vol", "Dead Volume (bbl) - Spacer")', b'("dead_vol", "Dead Volume (bbl)")'))}


# TYPO-02C: ten exact display expressions; original Word and all prior pins stay fixed.
TYPO02C_PARENT_PINS = {'phase_9_centralizer.py': '2fec1a7e48cc689a3ad43a53e26664b8960a7de31acc0f8d345ae8faabee8875', 'phase_10_procedure.py': '49ad88e8f295ff2bf5f9c2ae3e57ee98fe37c13374042ea166a30b1014833e42'}
TYPO02C_DISPLAY_PAIRS = {'phase_9_centralizer.py': ((b'column.number_input(f"{label} \xe2\x80\x94 Zone {index + 1}", min_value=0.,\n                **({"max_value":100.} if field == "target_standoff_pct" else {}),\n                value=None, key=key, on_change=_commit, args=(field, key, index),\n                kwargs={"epoch":epoch},\n                help=(("Optional for Direct Check. " if direct else "Required for Optimize. ")\n                      + "Enter a target greater than zero and at most 100%.") if field == "target_standoff_pct" else None)', b'column.number_input(label, min_value=0.,\n                **({"max_value":100.} if field == "target_standoff_pct" else {}),\n                value=None, key=key, on_change=_commit, args=(field, key, index),\n                kwargs={"epoch":epoch},\n                help=(("Optional for Direct Check. " if direct else "Required for Optimize. ")\n                      + "Enter a target greater than zero and at most 100%.") if field == "target_standoff_pct" else None)'), (b'columns[2].selectbox(f"Design Density \xe2\x80\x94 Zone {index + 1}", DENSITIES, index=None, key=key,\n                                on_change=_commit, args=("density", key, index), kwargs={"epoch":epoch})', b'columns[2].selectbox("Design Density", DENSITIES, index=None, key=key,\n                                on_change=_commit, args=("density", key, index), kwargs={"epoch":epoch})'), (b'columns[2].caption(f"{label} \xe2\x80\x94 Zone {index + 1}: {seed or \'Not set\'}")', b'columns[2].caption(f"{label}: {seed or \'Not set\'}")'), (b'st.selectbox(f"Product \xe2\x80\x94 Zone {index + 1}", [None, *choices], key=key,\n            format_func=lambda token, choices=choices: "Select an Official or Custom product" if token is None else choices[token],\n            on_change=_commit, args=("product", key, index), kwargs={"epoch":epoch})', b'st.selectbox("Product", [None, *choices], key=key,\n            format_func=lambda token, choices=choices: "Select an Official or Custom product" if token is None else choices[token],\n            on_change=_commit, args=("product", key, index), kwargs={"epoch":epoch})'), (b'st.expander(f"Product specifications \xe2\x80\x94 Zone {index + 1}")', b'st.expander("Product specifications")')), 'phase_10_procedure.py': ((b'widget(field, f"{label} override \xe2\x80\x94 {slurry}", record, slurry, number=True)', b'widget(field, f"{label} override", record, slurry, number=True)'), (b'widget("wet_stands", f"Wet stands \xe2\x80\x94 {slurry}", record, slurry, number=True)', b'widget("wet_stands", "Wet stands", record, slurry, number=True)'), (b'widget("wet_inside_host_row", f"Wet stands host \xe2\x80\x94 {slurry}", record, slurry, tokens=hosts)', b'widget("wet_inside_host_row", "Wet stands host", record, slurry, tokens=hosts)'), (b'widget("liner_lap_m", f"Liner lap (m) \xe2\x80\x94 {slurry}", record, slurry, number=True)', b'widget("liner_lap_m", "Liner lap (m)", record, slurry, number=True)'), (b'widget("liner_lap_host_row", f"Liner lap host \xe2\x80\x94 {slurry}", record, slurry, tokens=hosts)', b'widget("liner_lap_host_row", "Liner lap host", record, slurry, tokens=hosts)'))}


# B10 approved presentation-only inverse, fixed merged main authority.
B10_PARENT = 'a2922bb972888812d08cba0a4c063a8ec45bfa40'
B10_DISCLOSURE_PAIRS = {'main.py': ((b'if _has_unsaved_changes:\n    _project_manager_slot.warning("\xe2\x9a\xa0\xef\xb8\x8f You have unsaved changes.")\n    _project_manager_slot.caption("Prepare, then download the project file to save your changes.")\nelif st.session_state.get("_saved_from_upload"):\n    _project_manager_slot.caption("\xf0\x9f\x92\xbe Project loaded. Download again after editing to save changes.")\nelif st.session_state.get("_saved_at"):\n    _project_manager_slot.caption(f"\xf0\x9f\x92\xbe All changes saved at {st.session_state[\'_saved_at\']}.")\nelse:\n    _project_manager_slot.caption("\xf0\x9f\x92\xbe Nothing is saved automatically. Download your project (above) before closing this tab.")\n\ndef _clear_all_session_data(preserved_keys=None):\n', b'if _has_unsaved_changes:\n    _project_manager_slot.warning("\xe2\x9a\xa0\xef\xb8\x8f You have unsaved changes.")\n    _project_manager_slot.caption("Prepare, then download to save.")\nelif st.session_state.get("_saved_from_upload"):\n    _project_manager_slot.caption("\xf0\x9f\x92\xbe Project loaded. Download again after editing.")\nelif st.session_state.get("_saved_at"):\n    _project_manager_slot.caption(f"\xf0\x9f\x92\xbe All changes saved at {st.session_state[\'_saved_at\']}.")\nelse:\n    _project_manager_slot.caption("\xf0\x9f\x92\xbe No autosave. Download your project before closing.")\n\ndef _clear_all_session_data(preserved_keys=None):\n'),), 'phase_1_doc_control.py': ((b'def render():\n    st.header("Phase I: Document Control")\n    st.markdown("Enter program metadata in accordance with NIDC standards.")\n    \n    # 1. Initialize Flat Canonical State (shadow keys \xe2\x80\x94 survive navigation)\n', b'def render():\n    st.header("Phase I: Document Control")\n    st.caption("NIDC program metadata.")\n    \n    # 1. Initialize Flat Canonical State (shadow keys \xe2\x80\x94 survive navigation)\n'), (b'        )\n        st.session_state["hole_size"] = st.session_state[hole_widget_key]\n        st.markdown(f"\xe2\x86\xb3 Default for {st.session_state[\'job_type\']}: {materials_db.DEFAULT_HOLE_SIZES.get(st.session_state[\'job_type\'], \'\xe2\x80\x94\')} (your edited value is retained)")\n        \n        # Well Location & Names\n', b'        )\n        st.session_state["hole_size"] = st.session_state[hole_widget_key]\n        st.markdown(f"\xe2\x86\xb3 Default: {materials_db.DEFAULT_HOLE_SIZES.get(st.session_state[\'job_type\'], \'\xe2\x80\x94\')} (your edit is retained).")\n        \n        # Well Location & Names\n'), (b'    st.markdown("---")\n    st.info(\n        f"**Summary:** {st.session_state[\'job_type\']} (Hole: {st.session_state[\'hole_size\']}) | "\n        f"Well: {st.session_state[\'well_name\']} | Rig: {st.session_state[\'rig_name\']} | "\n        f"Method: **{st.session_state[\'cementing_method\']}**"\n    )\n', b'    st.markdown("---")\n    st.info(\n        f"**Summary:** Hole: {st.session_state[\'hole_size\']} | Rig: {st.session_state[\'rig_name\']} | "\n        f"Method: **{st.session_state[\'cementing_method\']}**"\n    )\n')), 'phase_2_3_well_data.py': ((b'        return\n    st.markdown("#### Well schematic \xe2\x80\x94 additional drawing data")\n    st.caption("Drawing only. Existing Hardware and engineering calculations remain authoritative.")\n    if st.session_state.get("_schematic_input_error"):\n        st.warning(st.session_state["_schematic_input_error"])\n', b'        return\n    st.markdown("#### Well schematic \xe2\x80\x94 additional drawing data")\n    st.caption("Drawing only; Hardware remains authoritative for calculations.")\n    if st.session_state.get("_schematic_input_error"):\n        st.warning(st.session_state["_schematic_input_error"])\n'), (b'                        min_value=0.0, step=10.0, format="%.1f")\n    elif geometry.get("type") == "Directional":\n        st.caption("Survey station order is authoritative. Start at MD 0 and use strictly increasing MD.")\n        key = f"_survey_editor_{st.session_state.get(\'last_loaded_hash\', \'new\')}"\n        persistent_data_editor(geometry["survey"], key=key, persist_to=("well_geometry", "survey"),\n', b'                        min_value=0.0, step=10.0, format="%.1f")\n    elif geometry.get("type") == "Directional":\n        st.caption("Start at MD 0; MD must increase in station order.")\n        key = f"_survey_editor_{st.session_state.get(\'last_loaded_hash\', \'new\')}"\n        persistent_data_editor(geometry["survey"], key=key, persist_to=("well_geometry", "survey"),\n'), (b'def render():\r\n    st.header("Phase II & III: Well Data")\r\n    st.markdown("Define well geometry, drilling fluid properties and temperatures.")\r\n    \r\n    # 1. Canonical State Initialization (shadow keys \xe2\x80\x94 survive navigation)\n', b'def render():\r\n    st.header("Phase II & III: Well Data")\r\n    \r\n    # 1. Canonical State Initialization (shadow keys \xe2\x80\x94 survive navigation)\n'), (b'    # --- SECTION 1: TUBULAR AND CASING HARDWARE ---\r\n    st.subheader("Tubular and casing hardware")\r\n    st.markdown("Double-click a cell to edit it. For **Open Hole Size**, Weight is automatically set to zero and ID is used as Bit Size.")\n    \r\n    # Hold unfinished grid rows separately: an MD entered before Description\n', b'    # --- SECTION 1: TUBULAR AND CASING HARDWARE ---\r\n    st.subheader("Tubular and casing hardware")\r\n    st.markdown("Double-click to edit. For **Open Hole Size**, Weight is automatically zero; ID is Bit Size.")\n    \r\n    # Hold unfinished grid rows separately: an MD entered before Description\n'), (b'        if _eff_md is not None:\n            is_range = any(c in st.session_state["mud_density"] for c in "-/")\n            density_caption = f"\xe2\x86\xb3 General effective density: **{_eff_md:.1f} pcf**" + (" (mean of range)" if is_range else "")\n            if is_range:\n                try:\n', b'        if _eff_md is not None:\n            is_range = any(c in st.session_state["mud_density"] for c in "-/")\n            density_caption = f"\xe2\x86\xb3 Effective density: **{_eff_md:.1f} pcf**" + (" (range mean)" if is_range else "")\n            if is_range:\n                try:\n'), (b'                    pass  # Invalid ranges have no valid BHSP basis to display.\n                else:\n                    density_caption += f"; \xe2\x86\xb3 BHSP density basis: **{bhsp_density:.1f} pcf** (upper end of range)"\n            st.markdown(density_caption)\n        \r\n', b'                    pass  # Invalid ranges have no valid BHSP basis to display.\n                else:\n                    density_caption += f"; BHSP density basis: **{bhsp_density:.1f} pcf** (upper end)"\n            st.markdown(density_caption)\n        \r\n'), (b'        _eff_pv = parse_effective_numeric(st.session_state["plastic_viscosity"], default=None)\n        if _eff_pv is not None:\n            st.markdown(f"\xe2\x86\xb3 Used in calculations: **{_eff_pv:.1f} cP**" + (" (mean of range)" if any(c in st.session_state["plastic_viscosity"] for c in "-/") else ""))\n        \r\n    with col_m4:\r\n', b'        _eff_pv = parse_effective_numeric(st.session_state["plastic_viscosity"], default=None)\n        if _eff_pv is not None:\n            st.markdown(f"\xe2\x86\xb3 Effective: **{_eff_pv:.1f} cP**" + (" (range mean)" if any(c in st.session_state["plastic_viscosity"] for c in "-/") else ""))\n        \r\n    with col_m4:\r\n'), (b'        _eff_yp = parse_effective_numeric(st.session_state["yield_point"], default=None)\n        if _eff_yp is not None:\n            st.markdown(f"\xe2\x86\xb3 Used in calculations: **{_eff_yp:.1f} lb/100ft\xc2\xb2**" + (" (mean of range)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n\r\n    # Clean bridge for mathematical models downstream\r\n', b'        _eff_yp = parse_effective_numeric(st.session_state["yield_point"], default=None)\n        if _eff_yp is not None:\n            st.markdown(f"\xe2\x86\xb3 Effective: **{_eff_yp:.1f} lb/100ft\xc2\xb2**" + (" (range mean)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n\r\n    # Clean bridge for mathematical models downstream\r\n')), 'formation_pressure_ui.py': ((b"    if domain is None:\n        return  # The shared live panel presents the applicability explanation.\n    st.caption('Endpoint MD and every TVD are read-only. Enter pressures in psig; add intermediate stations explicitly.')\n    for column, heading in zip(st.columns([1.1, 1.1, 1.6, 1.6, 1.4]),\n                               ('MD (m)', 'TVD (m)', 'Pore Pressure (psig)', 'Fracture Pressure (psig)', 'Stations')):\n", b"    if domain is None:\n        return  # The shared live panel presents the applicability explanation.\n    st.caption('Endpoint MD and all TVD are read-only. Pressures: psig. Add intermediate stations explicitly.')\n    for column, heading in zip(st.columns([1.1, 1.1, 1.6, 1.6, 1.4]),\n                               ('MD (m)', 'TVD (m)', 'Pore Pressure (psig)', 'Fracture Pressure (psig)', 'Stations')):\n"),), 'phase_4_fluids.py': ((b'def render():\n    st.header("Phase IV: Fluids Sequence")\n    st.markdown("**Displacement Fluid density is sourced from Phase II & III.**")\n\n    # 1. Dynamic Reference to Phase II Drilling Fluid Data (Live Sync)\n', b'def render():\n    st.header("Phase IV: Fluids Sequence")\n    st.markdown("**Displacement density: Phase II & III.**")\n\n    # 1. Dynamic Reference to Phase II Drilling Fluid Data (Live Sync)\n'), (b'    if inactive_drafts:\n        names = ", ".join(sorted(inactive_drafts))\n        st.info(f"Saved inactive slurry drafts: {names}. Re-select a slurry to restore its formulation; "\n                "review its Phase VII lab results before Word export.")\n\n    st.markdown("---")\n', b'    if inactive_drafts:\n        names = ", ".join(sorted(inactive_drafts))\n        st.info(f"Saved inactive slurry drafts: {names}. Re-select to restore; review Phase VII lab results before Word export.")\n\n    st.markdown("---")\n'), (b'                    # text actually resolves to for every downstream calculation,\n                    # without changing the free-text range-input behavior itself.\n                    st.markdown(f"\xe2\x86\xb3 Used in calculations: **{disp_effective_density:.1f} pcf**" + (" (mean of range)" if any(c in p["density"] for c in "-/") else ""))\n\n                # FIX (found by testing): the Mass Balance formula (Phase V)\n', b'                    # text actually resolves to for every downstream calculation,\n                    # without changing the free-text range-input behavior itself.\n                    st.markdown(f"\xe2\x86\xb3 Effective: **{disp_effective_density:.1f} pcf**" + (" (range mean)" if any(c in p["density"] for c in "-/") else ""))\n\n                # FIX (found by testing): the Mass Balance formula (Phase V)\n')), 'phase_5_cement.py': ((b'def render():\n    st.header("Phase V: Cement Program")\n    st.markdown("Define slurry composition, mixing and placement.")\n    \n    # 1. Strict SSOT Tab Derivation: Directly from Phase IV ordered active sequence\n', b'def render():\n    st.header("Phase V: Cement Program")\n    \n    # 1. Strict SSOT Tab Derivation: Directly from Phase IV ordered active sequence\n'), (b'                        st.caption(f"Modelled placement: {interval[\'top\']} \xe2\x86\x92 {interval[\'bottom\']}. "\n                                   f"Returned/dumped at Surface: {interval[\'returned_bbl\']:.2f} bbl.")\n                    st.markdown("Optional Word Top/Bottom overrides below affect presentation only. "\n                               "Engineering placement uses Phase IV volume and explicit Hardware capacity; "\n                               "it is theoretical, not measured field TOC.")\n                    bottom_key = f"_report_bottom_{get_slurry_key(slurry, \'slurry\')}_{fingerprint(job_type)[:10]}_{load_sig}"\n                    st.number_input("Word Bottom override (m MD)", min_value=0.0,\n', b'                        st.caption(f"Modelled placement: {interval[\'top\']} \xe2\x86\x92 {interval[\'bottom\']}. "\n                                   f"Returned/dumped at Surface: {interval[\'returned_bbl\']:.2f} bbl.")\n                    st.markdown("Optional Word Top/Bottom overrides affect report presentation only. Phase IV volume and explicit Hardware capacity determine theoretical placement, not measured TOC.")\n                    bottom_key = f"_report_bottom_{get_slurry_key(slurry, \'slurry\')}_{fingerprint(job_type)[:10]}_{load_sig}"\n                    st.number_input("Word Bottom override (m MD)", min_value=0.0,\n'), (b'                                    help="Leave blank to use calculated placement; zero means Surface.")\n                else:\n                    st.caption("Enter the approved top of cement for this slurry. Select Surface only when the planned top is the surface; an unknown top remains explicitly unreported.")\n                top_options = ["Not entered", "Depth (m MD)"]\n                if volume_driven or slurry != "Tail":\n', b'                                    help="Leave blank to use calculated placement; zero means Surface.")\n                else:\n                    st.caption("Enter the approved TOC. Select Surface only for planned surface placement; unknown tops remain unreported.")\n                top_options = ["Not entered", "Depth (m MD)"]\n                if volume_driven or slurry != "Tail":\n'), (b'            st.markdown("---")\n            st.markdown("#### Materials & additives")\n            st.markdown("**Mix method:** Use **\'Dry Blend\'** for powders pre-blended with bulk cement (no dead volume penalty) and **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")\n            st.markdown("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")\n            st.markdown("**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.")\n            st.markdown("For an unlisted material, select **\'Other (Custom)\'** in Name and enter both fields.")\n            \n            # Initialize only when the key is absent: old projects can contain\n', b'            st.markdown("---")\n            st.markdown("#### Materials & additives")\n            st.markdown("Salt: % BWOW, always in mix water. Listed brands reset material type and physical state to catalog values.")\n            with st.expander("Materials & additives guidance", expanded=False):\n                st.markdown("**Mix method:** Use **\'Dry Blend\'** for powders pre-blended with bulk cement (no dead volume penalty) and **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")\n                st.markdown("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")\n                st.markdown("**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.")\n                st.markdown("For an unlisted material, select **\'Other (Custom)\'** in Name and enter both fields.")\n            \n            # Initialize only when the key is absent: old projects can contain\n')), 'phase_6_spacer.py': ((b'    st.markdown("#### Spacer additives data")\n    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh Water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (including Dead Volume).")\n    with st.container(key="b8_static_spacer_additives", border=False, gap=None):\n        st.table(pd.DataFrame(_standalone_field_display(recipe)))\n    st.markdown("Doses are per bbl fresh water, including Defoamer. "\n               "The last column includes Dead Volume for every material.")\n    if recipe["inventory"]:\n        inventory_headers = {\n', b'    st.markdown("#### Spacer additives data")\n    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (incl. dead volume).")\n    with st.container(key="b8_static_spacer_additives", border=False, gap=None):\n        st.table(pd.DataFrame(_standalone_field_display(recipe)))\n    st.markdown("Doses per bbl fresh water, including Defoamer; final column includes dead volume for every material.")\n    if recipe["inventory"]:\n        inventory_headers = {\n'), (b'        st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))\n    st.info(recipe["note"])\n    st.markdown(f"Operational mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n               f"programmed pumped volume: {recipe[\'pumped_volume_bbl\']:.1f} bbl. "\n               f"Closure residuals \xe2\x80\x94 mass: {recipe[\'closure\'][\'mass_lb\']:.3g} lb; "\n', b'        st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))\n    st.info(recipe["note"])\n    st.markdown(f"Mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n               f"programmed pumped volume: {recipe[\'pumped_volume_bbl\']:.1f} bbl. "\n               f"Closure residuals \xe2\x80\x94 mass: {recipe[\'closure\'][\'mass_lb\']:.3g} lb; "\n'), (b'def render():\n    st.header("Phase VI: Pre-flush & Spacer")\n    st.markdown("Define pre-flush wash and spacer formulations.")\n\n    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))\n', b'def render():\n    st.header("Phase VI: Pre-flush & Spacer")\n\n    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))\n'), (b'\n        st.info(\n            f"**Pre-flush Total Volume (From Phase IV):** {pf_vol:.1f} bbl | "\n            f"**Target Density (From Phase IV):** {pf_density_str} pcf"\n        )\n\n', b'\n        st.info(\n            f"**Phase IV \xe2\x80\x94 Volume:** {pf_vol:.1f} bbl | **Target density:** {pf_density_str} pcf"\n        )\n\n')), 'phase_7_lab.py': ((b'    qc = st.session_state["lab_qc_params"]["Spacer"]\n    st.markdown("#### Blend & additives \xe2\x80\x94 600 mL cup")\n    st.markdown("Computed final Spacer sample. Mass is in grams for every ingredient, including liquids; only Lot No. is editable.")\n    key = f"_editor_lab_tbl_spacer_{load_sig}_{st.session_state.get(\'_lab_grid_revision_Spacer\', 0)}"\n    persistent_data_editor(\n', b'    qc = st.session_state["lab_qc_params"]["Spacer"]\n    st.markdown("#### Blend & additives \xe2\x80\x94 600 mL cup")\n    st.markdown("Calculated sample; all masses in g, including liquids. Only Lot No. is editable.")\n    key = f"_editor_lab_tbl_spacer_{load_sig}_{st.session_state.get(\'_lab_grid_revision_Spacer\', 0)}"\n    persistent_data_editor(\n'), (b'    # 1. Strict SSOT Tab Derivation from Phase IV sequence\n    active_slurries = phase7_lab_fluids(st.session_state, include_mud=True)\n    st.markdown("Enter measured fluid rheology using the shared Fann 35 workflow."\n                if active_slurries and all(f in (*materials_db.RHEOLOGY_ONLY_FLUIDS, materials_db.MUD_LAB_FLUID) for f in active_slurries)\n                else "Enter measured Lab QC results and review calculated API lab quantities on the 600 mL cup basis.")\n    \n    if not active_slurries:\n', b'    # 1. Strict SSOT Tab Derivation from Phase IV sequence\n    active_slurries = phase7_lab_fluids(st.session_state, include_mud=True)\n    st.markdown("Enter measured rheology (Fann 35)."\n                if active_slurries and all(f in (*materials_db.RHEOLOGY_ONLY_FLUIDS, materials_db.MUD_LAB_FLUID) for f in active_slurries)\n                else "Enter measured Lab QC; review calculated API quantities (600 mL cup).")\n    \n    if not active_slurries:\n')), 'phase_9_centralizer.py': ((b'    _render_zones(config, candidates, geometry_ready)\n    if config["physics_mode"] == "dynamic":\n        st.markdown("Mud PV/YP: Phase II & III. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")\n        st.markdown("Selected Spacer Ahead/Behind RPM and Gel are entered once in Phase VII Lab Report.")\n    if st.button("Execute centralizer", type="primary", key="_centralizer_execute"):\n        try:\n', b'    _render_zones(config, candidates, geometry_ready)\n    if config["physics_mode"] == "dynamic":\n        st.markdown("Dynamic inputs: Mud PV/YP \xe2\x80\x94 Phase II & III; Displacement pump rate \xe2\x80\x94 Phase IV; rheology and applicable Gel \xe2\x80\x94 Phase VII.")\n        with st.expander("Calculation sources", expanded=False):\n            st.markdown("Mud PV/YP: Phase II & III. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")\n            st.markdown("Selected Spacer Ahead/Behind RPM and Gel are entered once in Phase VII Lab Report.")\n    if st.button("Execute centralizer", type="primary", key="_centralizer_execute"):\n        try:\n'),), 'phase_10_procedure.py': ((b'def _render_report_editor(key, spec, label, height, widget_key, regenerate_label):\n    if spec["pending"]:\n        st.warning("Inputs changed, or this text came from an older project. Your text is preserved. Review it, then keep it or regenerate before export.")\n        with st.expander("Preview text generated from current inputs"):\n            st.text(spec["generated"])\n', b'def _render_report_editor(key, spec, label, height, widget_key, regenerate_label):\n    if spec["pending"]:\n        st.warning("Inputs changed or text is from an older project. Your text is preserved; review, keep or regenerate before export.")\n        with st.expander("Preview text generated from current inputs"):\n            st.text(spec["generated"])\n'), (b'            st.warning(str(exc))\n            return\n    st.markdown("Review the official executive summary and execution instructions, then build and download the complete Word report.")\n\n    # FIX (requested): before this, the first sign of an incomplete project\n', b'            st.warning(str(exc))\n            return\n\n    # FIX (requested): before this, the first sign of an incomplete project\n'), (b'    # 4. Document Generation & In-Memory Streaming\n    st.subheader("4. Word export (.docx)")\n    st.markdown("The report uses the existing template and includes all project phases, tables, the executive summary and notes.")\n    if DocxTemplate is None:\n        invalidate_document(st.session_state)\n', b'    # 4. Document Generation & In-Memory Streaming\n    st.subheader("4. Word export (.docx)")\n    st.markdown("Existing Word template: all project phases, tables, executive summary and notes.")\n    if DocxTemplate is None:\n        invalidate_document(st.session_state)\n'))}


# CMT-DIR-DISPLAY-01: reverse only the three Owner-approved display blocks.
DIRECTIONAL_DISPLAY_REFERENCE = '6e1b0710e70b9d95b638dfd44e426a73f9a82da591a9633771e3a894eed52b5c'
DIRECTIONAL_DISPLAY_PAIRS = ((b'column_config={c: st.column_config.NumberColumn(c, alignment="center") for c in SURVEY_COLUMNS})', b'column_config={c: st.column_config.NumberColumn(\n                                   "MD (m)" if c == "MD" else c + " (\xc2\xb0)",\n                                   format="%.2f", alignment="center") for c in SURVEY_COLUMNS})'), (b'col.metric(label, "\xe2\x80\x94" if value is None else f"{value:.3f}")', b'col.metric(label, "\xe2\x80\x94" if value is None else (f"{value:.2f}" if geometry.get("type") == "Directional" else f"{value:.3f}"))'), (b'        st.dataframe(st.session_state["_survey_result"], hide_index=True,\n                     column_config={column: st.column_config.Column(alignment="center")\n                                    for column in ("MD", "TVD", "DLS (deg/100 m)", "North", "East", "Horizontal Departure")})', b'        raw = st.session_state["_survey_result"]\n        display = raw.assign(**{"DLS (deg/100 m)": raw["DLS (deg/100 m)"] * 0.3048})\n        st.dataframe(display, hide_index=True,\n                     column_config={column: st.column_config.NumberColumn(\n                         "DLS (deg/100 ft)" if column == "DLS (deg/100 m)" else column + " (m)",\n                         format="%.3f" if column == "DLS (deg/100 m)" else "%.2f", alignment="center")\n                         for column in ("MD", "TVD", "DLS (deg/100 m)", "North", "East", "Horizontal Departure")})'))


OPTIONAL_PHASE_X_PARENT = '0f73c7c9db6b332d0e11f84fd1fb2a18045a421d'
OPTIONAL_PHASE_X_PARENT_SHA256 = 'cc75fe37bf9183ba449e04befbbb7838cf3941b1196b960af2d5c285bf3d53d1'
OPTIONAL_PHASE_X_PAIRS = ((b'                    widget("liner_lap_host_row", "Liner lap host", record, slurry, tokens=hosts)\n\n\ndef render():\n    st.header("Phase X: Procedure & Export")\n    if st.session_state.get("job_type") == materials_db.CT_JOB:\n        from project_state import require_ct_report_implementation\n        try:\n', b'                    widget("liner_lap_host_row", "Liner lap host", record, slurry, tokens=hosts)\n\n\ndef _commit_simulation_selection():\n    selected = st.session_state[\'_include_simulation_widget\']\n    if selected != pumping_simulation.include_simulation(st.session_state):\n        st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = selected\n        invalidate_document(st.session_state)\n\n\ndef render():\n    st.header("Phase X: Procedure & Export")\n    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get(\'job_type\')) is not None\n            and centralizer_applicable(st.session_state.get(\'job_type\'))):\n        st.session_state[\'_include_simulation_widget\'] = pumping_simulation.include_simulation(st.session_state)\n        selected = st.toggle(\'Include CFW128 simulation\', key=\'_include_simulation_widget\',\n                             on_change=_commit_simulation_selection)\n        st.caption(\'The Word document will include the three simulation charts.\' if selected else\n                   \'The Word document will be generated without simulation charts.\')\n    if st.session_state.get("job_type") == materials_db.CT_JOB:\n        from project_state import require_ct_report_implementation\n        try:\n'), (b'                                                              section_vi_programs={key: master_context[key]\n                                                                  for key in ("has_preflush", "has_spacer")})\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        if pumping.get("prediction") and (\n                                pumping_simulation.source_signature(st.session_state)\n                                != master_context["pumping_simulation_source"]):\n                            raise ValueError("CFW128 App source changed during the Word build.")\n                        st.session_state["_compiled_doc_bytes"] = final_bytes\n                        st.session_state["_compiled_doc_filename"] = filename\n                        st.session_state["_compiled_doc_signature"] = current_doc_signature\n', b'                                                              section_vi_programs={key: master_context[key]\n                                                                  for key in ("has_preflush", "has_spacer")})\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        if (\n                                pumping_simulation.source_signature(st.session_state)\n                                != master_context["pumping_simulation_source"]):\n                            raise ValueError("Pumping export selection/source changed during the Word build.")\n                        st.session_state["_compiled_doc_bytes"] = final_bytes\n                        st.session_state["_compiled_doc_filename"] = filename\n                        st.session_state["_compiled_doc_signature"] = current_doc_signature\n'))


EXPORT_UI_BASE_SHA256 = '477212653053a8ae9c1f151ee8c481aa7181a714a0decb70ac7abf2ba0450ec3'
EXPORT_UI_PAIRS = ((b'import math\nimport os\nimport re\nfrom collections import deque\nfrom copy import deepcopy\nfrom decimal import Decimal, InvalidOperation\n', b'import math\nimport os\nimport re\nimport sys\nimport time\nfrom collections import deque\nfrom copy import deepcopy\nfrom decimal import Decimal, InvalidOperation\n'), (b'                    widget("liner_lap_host_row", "Liner lap host", record, slurry, tokens=hosts)\n\n\ndef _commit_simulation_selection():\n    selected = st.session_state[\'_include_simulation_widget\']\n    if selected != pumping_simulation.include_simulation(st.session_state):\n', b'                    widget("liner_lap_host_row", "Liner lap host", record, slurry, tokens=hosts)\n\n\ndef _export_simulation_stage(state):\n    if (pumping_simulation.chart_model.chart_job_kind(state.get(\'job_type\')) is None\n            or not centralizer_applicable(state.get(\'job_type\'))):\n        return \'Simulation not applicable\'\n    if not pumping_simulation.include_simulation(state):\n        return \'Simulation omitted\'\n    if not pumping_simulation._prediction_enabled(state):\n        return \'Running simulation (legacy)\'\n    # Admission already established this process\'s runtime. Never bootstrap for UI.\n    runtime_module = sys.modules.get(\'cfw128_accelerator_bootstrap\')\n    if runtime_module is None:\n        return \'Running CFW128 simulation\'\n    runtime = runtime_module.current_runtime()\n    label = {\'ON\': \'Accelerated\', \'OFF\': \'Original\', \'FALLBACK\': \'Fallback\'}[runtime.mode]\n    return \'Running CFW128 simulation \xe2\x80\x94 Runtime: \' + label\n\n\ndef _export_build_summary(signature):\n    summary = st.session_state.get(\'_export_ui_summary\')\n    if (summary is None or signature is None\n            or st.session_state.get(\'_compiled_doc_signature\') != signature\n            or \'_compiled_doc_bytes\' not in st.session_state\n            or summary[\'signature\'] != signature\n            or summary[\'bytes\'] != len(st.session_state[\'_compiled_doc_bytes\'])):\n        st.session_state.pop(\'_export_ui_summary\', None)\n        return\n    st.success(summary[\'message\'])\n    seconds = int(summary[\'seconds\'])\n    st.caption(f"Build time: {seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d} | "\n               f"File size: {summary[\'bytes\'] / 1_000_000:.2f} MB ({summary[\'bytes\']:,} bytes)")\n\n\ndef _commit_simulation_selection():\n    selected = st.session_state[\'_include_simulation_widget\']\n    if selected != pumping_simulation.include_simulation(st.session_state):\n'), (b'            if st.button("Build Word Document", type="primary",\n                         disabled=master_context is None or bool(_unresolved)):\n                invalidate_document(st.session_state)\n                pumping = None\n                try:\n                    with st.spinner("Preparing the engineering report\xe2\x80\xa6"):\n                        pumping = pumping_simulation.run_pumping_simulation(st.session_state)\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        schematic = prepare_schematic(st.session_state)\n                        # BUG-28: render from the cached template bytes instead\n                        # of re-reading the 650 KB file on every Build.\n', b'            if st.button("Build Word Document", type="primary",\n                         disabled=master_context is None or bool(_unresolved)):\n                invalidate_document(st.session_state)\n                st.session_state.pop(\'_export_ui_summary\', None)\n                started = time.monotonic()\n                stage = \'Preparing export\'\n                stage_view = st.empty()\n                pumping = None\n                try:\n                    with st.spinner("Generating Word document\xe2\x80\xa6", show_time=True):\n                        stage = _export_simulation_stage(st.session_state)\n                        stage_view.info(\'Current stage: \' + stage + \'\\n\\nKeep this tab open until the download appears.\')\n                        pumping = pumping_simulation.run_pumping_simulation(st.session_state)\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        stage = \'Rendering Word document\'\n                        stage_view.info(\'Current stage: \' + stage + \'\\n\\nKeep this tab open until the download appears.\')\n                        schematic = prepare_schematic(st.session_state)\n                        # BUG-28: render from the cached template bytes instead\n                        # of re-reading the 650 KB file on every Build.\n'), (b'                                                              schematic_report=schematic,\n                                                              section_vi_programs={key: master_context[key]\n                                                                  for key in ("has_preflush", "has_spacer")})\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        if (\n                                pumping_simulation.source_signature(st.session_state)\n', b'                                                              schematic_report=schematic,\n                                                              section_vi_programs={key: master_context[key]\n                                                                  for key in ("has_preflush", "has_spacer")})\n                        stage = \'Final validation\'\n                        stage_view.info(\'Current stage: \' + stage + \'\\n\\nKeep this tab open until the download appears.\')\n                        pumping_simulation.validate_pumping_report(st.session_state, pumping)\n                        if (\n                                pumping_simulation.source_signature(st.session_state)\n'), (b'                        st.session_state["_compiled_doc_bytes"] = final_bytes\n                        st.session_state["_compiled_doc_filename"] = filename\n                        st.session_state["_compiled_doc_signature"] = current_doc_signature\n                        st.success("\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                                   else "\xe2\x9c\x93 Document generated.")\n                except Exception as e:\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e}")\n                finally:\n                    if pumping is not None and pumping.get("figure") is not None:\n                        pumping_simulation.fcm.plt.close(pumping["figure"])\n\n        with col_down:\n            if "_compiled_doc_bytes" in st.session_state:\n                st.download_button(\n', b'                        st.session_state["_compiled_doc_bytes"] = final_bytes\n                        st.session_state["_compiled_doc_filename"] = filename\n                        st.session_state["_compiled_doc_signature"] = current_doc_signature\n                        st.session_state[\'_export_ui_summary\'] = {\n                            \'signature\': current_doc_signature, \'seconds\': time.monotonic() - started,\n                            \'bytes\': len(final_bytes), \'message\':\n                            "\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                            else "\xe2\x9c\x93 Document generated."}\n                        stage_view.empty()\n                except Exception as e:\n                    stage_view.empty()\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e} (Stage: {stage})")\n                finally:\n                    if pumping is not None and pumping.get("figure") is not None:\n                        pumping_simulation.fcm.plt.close(pumping["figure"])\n\n        _export_build_summary(current_doc_signature)\n        with col_down:\n            if "_compiled_doc_bytes" in st.session_state:\n                st.download_button(\n'))


def before_export_ui(source, filename, *, require_current=False):
    if filename != 'phase_10_procedure.py':
        return source
    from tests.hpna03c_compatibility import before_hpna03c
    source = before_hpna03c(source, filename)
    if not require_current and not any(after in source for before, after in EXPORT_UI_PAIRS):
        return source
    for before, after in reversed(EXPORT_UI_PAIRS):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == EXPORT_UI_BASE_SHA256
    return source


def test_export_ui_exact_inverse_and_mutation_protection():
    filename = 'phase_10_procedure.py'
    from tests.hpna03c_compatibility import original_source, uat24_b2_previous_source
    source = original_source(uat24_b2_previous_source(filename), filename)
    reference = subprocess.check_output(['git', 'show', '916d0570d8bcbaeef850da86868678c966bf9d4a:' + filename])
    assert hashlib.sha256(reference).hexdigest() == EXPORT_UI_BASE_SHA256
    assert before_export_ui(source, filename, require_current=True) == reference
    assert before_export_ui(reference, filename) == reference
    for before, after in EXPORT_UI_PAIRS:
        for bad in (source.replace(after, before, 1), source + after,
                    source.replace(after, b'', 1) + after,
                    source.replace(after, after.replace(b' ', b'  ', 1), 1)):
            assert bad != source
            with pytest.raises(AssertionError):
                before_export_ui(bad, filename, require_current=True)
    for bad in (reference, source+b'\n# unapproved\n'):
        with pytest.raises(AssertionError):
            before_export_ui(bad, filename, require_current=True)


def before_optional_simulation(source, filename, *, require_current=False):
    """Reverse only the complete approved feature; older inputs keep their path."""
    from tests.hpna03c_compatibility import before_uat23_b3, before_uat23_b2
    source = before_uat23_b3(source, filename)
    source = before_uat23_b2(source, filename)
    source = before_export_ui(source, filename)
    if filename != 'phase_10_procedure.py':
        return source
    present = any(after in source for before, after in OPTIONAL_PHASE_X_PAIRS)
    if not require_current and not present:
        return source
    for before, after in reversed(OPTIONAL_PHASE_X_PAIRS):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == OPTIONAL_PHASE_X_PARENT_SHA256
    return source


def before_cent_b2(source):
    """Project only the reviewed Static-only Phase IX source to its fixed B1 authority."""
    assert hashlib.sha256(source).hexdigest() == "52604d0385f8b7fd3048786228fd63aa964cdacd0a7be2df06f08205206c0176"
    reference = subprocess.check_output([
        'git', 'show', '1e08b666434fc2dca8763a321e665510733856af:phase_9_centralizer.py'
    ])
    assert hashlib.sha256(reference).hexdigest() == "4d1ea47d90478424c63819eba8d32e3bf269a43bd25c43c09d1d5adab6e2677a"
    return reference


def before_agco_b2_phase9(source):
    """Use the exact reviewed AGCO integration bytes to enter the CENT-B2 inverse."""
    assert hashlib.sha256(source).hexdigest() == "bcfcf0197ad30cb12181df79186dcdfe2f9de9a769a7534ae595c540dae57822"
    parent = subprocess.check_output([
        'git', 'show', '120411a1d21314bb5dc4b2cea95b733ee8070b1a:phase_9_centralizer.py'
    ])
    assert hashlib.sha256(parent).hexdigest() == "52604d0385f8b7fd3048786228fd63aa964cdacd0a7be2df06f08205206c0176"
    return parent


def optional_current_source(filename):
    """Live-source entry: a missing/reverted feature is never historical input."""
    from tests.hpna03c_compatibility import before_err_b1
    source = before_err_b1(ux_b1_historical_source(filename), filename, require_current=True)
    if filename == 'phase_9_centralizer.py':
        source = before_cent_b2(before_agco_b2_phase9(source))
    return before_optional_simulation(source, filename, require_current=True)


def test_cent_b2_projection_preserves_b10_pin_and_rejects_mutations():
    filename = 'phase_9_centralizer.py'
    from tests.hpna03c_compatibility import before_uat27_a, before_gux_r4, before_uat28_a, before_uat28_b, before_uat28_c, before_uat28_d, before_uat28_e, before_uat28_f, before_uat28_g
    # GUX-R4 test-only seam: normalize the newest layer before the historical
    # inverse chain; the negatives below still mutate and reject at the
    # ORIGINAL historical boundaries (unchanged).
    source = before_uat27_a(before_gux_r4(before_uat28_a(before_uat28_b(before_uat28_c(before_uat28_d(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(Path(filename).read_bytes(), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename)
    parent = before_agco_b2_phase9(source)
    historical = before_cent_b2(parent)
    assert_b10_exact(historical, filename)
    native = b'reply = agco_runtime.run_optimize(state, plan, custom_products=config["custom_products"])'
    assert source.count(native) == 1
    for bad in (parent, source.replace(native, b'pass', 1), source.replace(native, native + native, 1),
                native + source.replace(native, b'', 1), source.replace(b'6) != md', b'5) != md', 1)):
        assert bad != source
        with pytest.raises(AssertionError):
            before_agco_b2_phase9(bad)
    source = parent
    selector = b'    st.radio("Placement", ["direct", "optimize"],'
    assert source.count(selector) == 1
    for bad in (historical, source + b'\n# unapproved\n',
                source.replace(selector, b'', 1),
                source.replace(selector, selector + selector, 1),
                selector + source.replace(selector, b'', 1),
                source.replace(b'physics_mode"] != "static"', b'physics_mode"] != "dynamic"', 1)):
        assert bad != source
        with pytest.raises(AssertionError):
            before_cent_b2(bad)


def test_optional_phase_x_projection_fixed_parent_and_historical_inputs():
    filename = 'phase_10_procedure.py'
    from tests.hpna03c_compatibility import uat24_b2_previous_source
    source = before_export_ui(uat24_b2_previous_source(filename), filename, require_current=True)
    feature = subprocess.check_output(['git', 'show', '2edcffd2dfccfa8443f5db0fb9d88b96d122c702:' + filename])
    parent = subprocess.check_output(['git', 'show', OPTIONAL_PHASE_X_PARENT + ':' + filename])
    assert source == feature
    assert hashlib.sha256(parent).hexdigest() == OPTIONAL_PHASE_X_PARENT_SHA256
    assert optional_current_source(filename) == before_optional_simulation(source, filename, require_current=True) == parent
    for historic in (parent, subprocess.check_output(['git', 'show', B10_PARENT + ':' + filename])):
        assert before_optional_simulation(historic, filename) == historic
        with pytest.raises(AssertionError):
            before_optional_simulation(historic, filename, require_current=True)
    # Older positives remain valid, and an older typography mutation still fails
    # after the feature projection rather than failing on unprojected new bytes.
    assert_b10_exact(parent, filename)
    before, after = B10_DISCLOSURE_PAIRS[filename][0]
    bad = parent.replace(after, before, 1)
    assert bad != parent
    with pytest.raises(AssertionError):
        assert_b10_exact(bad, filename)


@pytest.mark.parametrize('fault', [
    'callback', 'label', 'key', 'on_change', 'default', 'caption_on', 'caption_off',
    'guard', 'error', 'missing', 'partial', 'duplicate', 'relocated', 'reverted',
    'extra', 'unrelated',
])
def test_optional_phase_x_strict_current_projection_rejects_mutations(fault, monkeypatch):
    filename = 'phase_10_procedure.py'
    path = Path(filename).resolve()
    from tests.hpna03c_compatibility import uat24_b2_previous_source
    source = before_export_ui(uat24_b2_previous_source(filename), filename, require_current=True)
    # Establish the complete positive first, including its original fixed pin.
    test_b10_exact_inverse_preserves_fixed_main(filename)
    parent = before_optional_simulation(source, filename, require_current=True)
    first_before, first_after = OPTIONAL_PHASE_X_PAIRS[0]
    changes = {
        'callback': (b'def _commit_simulation_selection():', b'def _wrong_callback():'),
        'label': (b'Include CFW128 simulation', b'Include wrong simulation'),
        'key': (b"key='_include_simulation_widget'", b"key='_foreign_widget'"),
        'on_change': (b'on_change=_commit_simulation_selection', b'on_change=None'),
        'default': (b"st.session_state['_include_simulation_widget'] = pumping_simulation.include_simulation(st.session_state)",
                    b"st.session_state['_include_simulation_widget'] = False"),
        'caption_on': (b'The Word document will include the three simulation charts.', b'Wrong ON caption.'),
        'caption_off': (b'The Word document will be generated without simulation charts.', b'Wrong OFF caption.'),
        'guard': (b'                        if (\n', b'                        if pumping.get("prediction") and (\n'),
        'error': (b'Pumping export selection/source changed during the Word build.', b'Wrong error.'),
        'unrelated': (b'"word_output_revision": "R16-ABD"', b'"word_output_revision": "forged"'),
    }
    if fault in changes:
        old, new = changes[fault]
        assert old in source
        bad = source.replace(old, new, 1)
    elif fault == 'missing':
        bad = source.replace(first_after, first_before, 1)
    elif fault == 'partial':
        bad = source.replace(b"        invalidate_document(st.session_state)\n\n\ndef render():", b'\n\ndef render():', 1)
    elif fault == 'duplicate':
        bad = source + first_after
    elif fault == 'relocated':
        bad = source.replace(first_after, b'', 1) + first_after
    elif fault == 'reverted':
        bad = parent
    else:
        bad = source + b'\n# unauthorized unrelated bytes\n'
    assert bad != source
    with pytest.raises(AssertionError):
        before_optional_simulation(bad, filename, require_current=True)
    # Also exercise a real current-source historical positive, not only helper.
    original = Path.read_bytes
    monkeypatch.setattr(Path, 'read_bytes', lambda p: bad if p.resolve() == path else original(p))
    with pytest.raises(AssertionError):
        test_b10_exact_inverse_preserves_fixed_main(filename)


def before_directional_display(source, filename):
    source = before_optional_simulation(source, filename)
    if filename != "phase_2_3_well_data.py" or not any(after in source for before, after in DIRECTIONAL_DISPLAY_PAIRS):
        return source
    for before, after in reversed(DIRECTIONAL_DISPLAY_PAIRS):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    return source


def assert_directional_display_exact(source):
    for before, after in DIRECTIONAL_DISPLAY_PAIRS:
        assert source.count(after) == 1
    assert hashlib.sha256(before_directional_display(source, "phase_2_3_well_data.py")).hexdigest() == DIRECTIONAL_DISPLAY_REFERENCE


def before_b10_disclosure(source, filename):
    source = before_directional_display(source, filename)
    pairs = B10_DISCLOSURE_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    return source


def assert_b10_exact(source, filename):
    source = before_directional_display(source, filename)
    for before, after in B10_DISCLOSURE_PAIRS[filename]:
        assert source.count(after) == 1
    assert before_b10_disclosure(source, filename) == subprocess.check_output(
        ['git', 'show', B10_PARENT + ':' + filename])


B8_ALIGNMENT_PAIRS = {'main.py': ((b'migrate_material_properties(st.session_state)\n\nst.set_page_config(page_title="Cementing Design Program", layout="wide", page_icon="\xf0\x9f\x9b\xa2\xef\xb8\x8f")\n\ndef serialize_item(obj, path="project"):\n    """Recursively serializes objects including DataFrames and Dates for JSON export."""\n', b'migrate_material_properties(st.session_state)\n\nst.set_page_config(page_title="Cementing Design Program", layout="wide", page_icon="\xf0\x9f\x9b\xa2\xef\xb8\x8f")\n\nst.html("""\n<style>\n:is([class^="st-key-b8_static_"], [class*=" st-key-b8_static_"])\n  [data-testid="stTable"] table :is(th, td) {\n    text-align: center !important;\n}\n</style>\n""")\n\ndef serialize_item(obj, path="project"):\n    """Recursively serializes objects including DataFrames and Dates for JSON export."""\n'),), 'phase_5_cement.py': ((b'                    })\n            if _override_rows:\n                with st.expander(f"\xe2\x84\xb9\xef\xb8\x8f {len(_override_rows)} row(s) auto-corrected by the material database", expanded=True):\n                    st.table(pd.DataFrame(_override_rows))\n\n            # -------------------------------------------------------------\n            # MASS BALANCE ENGINE (FROM CMT CALCULATOR 03-3.XLS)\n', b'                    })\n            if _override_rows:\n                with st.expander(f"\xe2\x84\xb9\xef\xb8\x8f {len(_override_rows)} row(s) auto-corrected by the material database", expanded=True):\n                    with st.container(key=get_slurry_key(slurry, "b8_static_cement_auto"), border=False, gap=None):\n                        st.table(pd.DataFrame(_override_rows))\n\n            # -------------------------------------------------------------\n            # MASS BALANCE ENGINE (FROM CMT CALCULATOR 03-3.XLS)\n'), (b'\n            # UI Display\n            st.markdown("#### Blend data (bulk & dry powders)")\n            st.table(blend_df)\n            \n            st.markdown("#### Additives data (mix water solution)")\n            if not adds_df.empty:\n                st.table(adds_df)\n            else:\n                st.info("No chemical additives configured in mix water.")\n\n', b'\n            # UI Display\n            st.markdown("#### Blend data (bulk & dry powders)")\n            with st.container(key=get_slurry_key(slurry, "b8_static_cement_blend"), border=False, gap=None):\n                st.table(blend_df)\n            \n            st.markdown("#### Additives data (mix water solution)")\n            if not adds_df.empty:\n                with st.container(key=get_slurry_key(slurry, "b8_static_cement_additives"), border=False, gap=None):\n                    st.table(adds_df)\n            else:\n                st.info("No chemical additives configured in mix water.")\n\n')), 'phase_6_spacer.py': ((b'    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh Water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (including Dead Volume).")\n    st.table(pd.DataFrame(_standalone_field_display(recipe)))\n    st.markdown("Doses are per bbl fresh water, including Defoamer. "\n               "The last column includes Dead Volume for every material.")\n    if recipe["inventory"]:\n', b'    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh Water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (including Dead Volume).")\n    with st.container(key="b8_static_spacer_additives", border=False, gap=None):\n        st.table(pd.DataFrame(_standalone_field_display(recipe)))\n    st.markdown("Doses are per bbl fresh water, including Defoamer. "\n               "The last column includes Dead Volume for every material.")\n    if recipe["inventory"]:\n'), (b'            "used_lb": "Used (lb)",\n            "remaining_lb": "Remaining (lb)",\n        }\n        st.table(pd.DataFrame([{"Material": name, **{inventory_headers.get(key, key): f"{round_half_up(value, 1):.1f}"\n                             for key, value in values.items()}} for name, values in recipe["inventory"].items()]))\n        st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))\n    st.info(recipe["note"])\n    st.markdown(f"Operational mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n', b'            "used_lb": "Used (lb)",\n            "remaining_lb": "Remaining (lb)",\n        }\n        with st.container(key="b8_static_spacer_inventory", border=False, gap=None):\n            st.table(pd.DataFrame([{"Material": name, **{inventory_headers.get(key, key): f"{round_half_up(value, 1):.1f}"\n                                 for key, value in values.items()}} for name, values in recipe["inventory"].items()]))\n        st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))\n    st.info(recipe["note"])\n    st.markdown(f"Operational mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n')), 'phase_7_lab.py': ((b'        disabled=["Material", "Concentration", "Unit", "Mass"],\n        column_config={column: st.column_config.TextColumn("Mass (g)" if column == "Mass" else\n                                                         "Lot no." if column == "Lot No" else column,\n                                                         alignment={"Material": "left", "Concentration": "center", "Unit": "center", "Mass": "center", "Lot No": "center"}[column])\n                       for column in LAB_GRID_COLUMNS})\n    edited = st.session_state["lab_grid_dfs"]["Spacer"]\n    from standalone_spacer import formulation_from_state, lab_sample\n', b'        disabled=["Material", "Concentration", "Unit", "Mass"],\n        column_config={column: st.column_config.TextColumn("Mass (g)" if column == "Mass" else\n                                                         "Lot no." if column == "Lot No" else column,\n                                                         alignment={"Material": "center", "Concentration": "center", "Unit": "center", "Mass": "center", "Lot No": "center"}[column])\n                       for column in LAB_GRID_COLUMNS})\n    edited = st.session_state["lab_grid_dfs"]["Spacer"]\n    from standalone_spacer import formulation_from_state, lab_sample\n'), (b'                    # Allow an unfinished row to reach session state as soon as\n                    # its first cell is edited. Completeness is checked by the\n                    # phase status and export guard when the user is done.\n                    "Material": st.column_config.TextColumn("Material", alignment="left"),\n                    "Concentration": st.column_config.TextColumn("Concentration (% or gal/sk)", alignment="center"),\n                    "Unit": st.column_config.SelectboxColumn("Unit", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"], default="% BWOC"),\n                    "Mass": st.column_config.TextColumn("Mass (g)", default="", alignment="center"),\n', b'                    # Allow an unfinished row to reach session state as soon as\n                    # its first cell is edited. Completeness is checked by the\n                    # phase status and export guard when the user is done.\n                    "Material": st.column_config.TextColumn("Material", alignment="center"),\n                    "Concentration": st.column_config.TextColumn("Concentration (% or gal/sk)", alignment="center"),\n                    "Unit": st.column_config.SelectboxColumn("Unit", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"], default="% BWOC"),\n                    "Mass": st.column_config.TextColumn("Mass (g)", default="", alignment="center"),\n')), 'phase_9_centralizer.py': ((b'            st.warning("Required target standoff was not achieved in one or more zones. The calculation is valid.")\n        with st.expander("Installation MD", expanded=False):\n            table = pd.DataFrame(installations, columns=["Zone #", "Centralizer #", "Installation MD (m)"])\n            st.table(table.style.format({"Installation MD (m)": str}), hide_index=True,\n                     height=300 if len(installations) > 8 else "content")\n    else:\n        st.info("Needs review: Execute the current Centralizer design. Saved projects require a fresh execution after load.")\n', b'            st.warning("Required target standoff was not achieved in one or more zones. The calculation is valid.")\n        with st.expander("Installation MD", expanded=False):\n            table = pd.DataFrame(installations, columns=["Zone #", "Centralizer #", "Installation MD (m)"])\n            with st.container(key="b8_static_installation_md", border=False, gap=None):\n                st.table(table.style.format({"Installation MD (m)": str}), hide_index=True,\n                         height=300 if len(installations) > 8 else "content")\n    else:\n        st.info("Needs review: Execute the current Centralizer design. Saved projects require a fresh execution after load.")\n'),), 'phase_10_procedure.py': ((b'                 + ", ".join(unreadable_card_volumes))\n        \n    if summary_cards:\n        st.table(pd.DataFrame(summary_cards))\n        st.info(f"**Total Slurry Volume:** {total_slurry_vol:.1f} bbl | **Total Cement Sacks:** {total_well_sacks:.1f} sacks (~{total_well_sacks * 0.05:.1f} Metric Tons)")\n    else:\n        st.warning("\xe2\x9a\xa0 No cement slurries are active in the fluid train.")\n', b'                 + ", ".join(unreadable_card_volumes))\n        \n    if summary_cards:\n        with st.container(key="b8_static_logistics", border=False, gap=None):\n            st.table(pd.DataFrame(summary_cards))\n        st.info(f"**Total Slurry Volume:** {total_slurry_vol:.1f} bbl | **Total Cement Sacks:** {total_well_sacks:.1f} sacks (~{total_well_sacks * 0.05:.1f} Metric Tons)")\n    else:\n        st.warning("\xe2\x9a\xa0 No cement slurries are active in the fluid train.")\n'),), 'formation_pressure_ui.py': ((b'        st.dataframe(pd.DataFrame([{\'Boundary\': row[\'boundary\'], \'MD (m)\': f"{row[\'md_m\']:.1f}",\n            \'TVD (m)\': f"{row[\'tvd_m\']:.1f}", \'Pressure (psi)\': f"{row[\'pressure_psi\']:.0f}"}\n            for row in security[\'crossings\']]), hide_index=True,\n                     column_config={column: st.column_config.Column(alignment="left" if column == "Boundary" else "center")\n                                    for column in ("Boundary", "MD (m)", "TVD (m)", "Pressure (psi)")})\n', b'        st.dataframe(pd.DataFrame([{\'Boundary\': row[\'boundary\'], \'MD (m)\': f"{row[\'md_m\']:.1f}",\n            \'TVD (m)\': f"{row[\'tvd_m\']:.1f}", \'Pressure (psi)\': f"{row[\'pressure_psi\']:.0f}"}\n            for row in security[\'crossings\']]), hide_index=True,\n                     column_config={column: st.column_config.Column(alignment="center")\n                                    for column in ("Boundary", "MD (m)", "TVD (m)", "Pressure (psi)")})\n'),)}


def before_b8_alignment(source, filename):
    source = before_b10_disclosure(source, filename)
    pairs = B8_ALIGNMENT_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    return source


def assert_b8_exact(source, filename):
    for before, after in B8_ALIGNMENT_PAIRS[filename]:
        assert source.count(after) == 1
    assert before_b8_alignment(source, filename) == subprocess.check_output(
        ['git', 'show', '240cef2158582432af756e8ab8a940e8ce44430e:' + filename])


B7_PROFESSIONAL_PAIRS = {'main.py': ((b'\n_app_header_slot.markdown("---")\n\n_project_manager_slot.title("Project Manager")\n\n# 1. Export / Download Project\nproject_filename = cementing_program_basename(st.session_state.get("doc_control", {})) + ".json"\n', b'\n_app_header_slot.markdown("---")\n\n_project_manager_slot.title("Project manager")\n\n# 1. Export / Download Project\nproject_filename = cementing_program_basename(st.session_state.get("doc_control", {})) + ".json"\n'),), 'phase_1_doc_control.py': ((b'    col_a1, col_a2, col_a3, col_a4 = st.columns(4)\n    with col_a1:\n        _seed("_w_prepared_by", "prepared_by")\n        st.text_input("Prepared By", key="_w_prepared_by", on_change=_commit_doc_widget, args=("prepared_by",))\n        st.session_state["prepared_by"] = st.session_state["_w_prepared_by"]\n    with col_a2:\n        _seed("_w_checked_by", "checked_by")\n        st.text_input("Checked By", key="_w_checked_by", on_change=_commit_doc_widget, args=("checked_by",))\n        st.session_state["checked_by"] = st.session_state["_w_checked_by"]\n    with col_a3:\n        _seed("_w_approved_by", "approved_by")\n        st.text_input("Approved By", key="_w_approved_by", on_change=_commit_doc_widget, args=("approved_by",))\n        st.session_state["approved_by"] = st.session_state["_w_approved_by"]\n    with col_a4:\n        _seed("_w_revision_no", "revision_no")\n        st.text_input("Revision No.", key="_w_revision_no", on_change=_commit_doc_widget, args=("revision_no",), help="e.g. \'0\' for the first issue, \'1\', \'2\', ... for later revisions, or \'A\'/\'B\' if your convention uses letters.")\n        st.session_state["revision_no"] = st.session_state["_w_revision_no"]\n\n    with st.expander("Request and approval details (optional)"):\n', b'    col_a1, col_a2, col_a3, col_a4 = st.columns(4)\n    with col_a1:\n        _seed("_w_prepared_by", "prepared_by")\n        st.text_input("Prepared by", key="_w_prepared_by", on_change=_commit_doc_widget, args=("prepared_by",))\n        st.session_state["prepared_by"] = st.session_state["_w_prepared_by"]\n    with col_a2:\n        _seed("_w_checked_by", "checked_by")\n        st.text_input("Checked by", key="_w_checked_by", on_change=_commit_doc_widget, args=("checked_by",))\n        st.session_state["checked_by"] = st.session_state["_w_checked_by"]\n    with col_a3:\n        _seed("_w_approved_by", "approved_by")\n        st.text_input("Approved by", key="_w_approved_by", on_change=_commit_doc_widget, args=("approved_by",))\n        st.session_state["approved_by"] = st.session_state["_w_approved_by"]\n    with col_a4:\n        _seed("_w_revision_no", "revision_no")\n        st.text_input("Revision no.", key="_w_revision_no", on_change=_commit_doc_widget, args=("revision_no",), help="e.g. \'0\' for the first issue, \'1\', \'2\', ... for later revisions, or \'A\'/\'B\' if your convention uses letters.")\n        st.session_state["revision_no"] = st.session_state["_w_revision_no"]\n\n    with st.expander("Request and approval details (optional)"):\n'),), 'phase_2_3_well_data.py': ((b'        return\n    if not inputs:\n        return\n    st.markdown("#### Well Schematic \xe2\x80\x94 Additional Drawing Data")\n    st.caption("Drawing only. Existing Hardware and engineering calculations remain authoritative.")\n    if st.session_state.get("_schematic_input_error"):\n        st.warning(st.session_state["_schematic_input_error"])\n', b'        return\n    if not inputs:\n        return\n    st.markdown("#### Well schematic \xe2\x80\x94 additional drawing data")\n    st.caption("Drawing only. Existing Hardware and engineering calculations remain authoritative.")\n    if st.session_state.get("_schematic_input_error"):\n        st.warning(st.session_state["_schematic_input_error"])\n'), (b'    geometry = st.session_state["well_geometry"]\n    geothermal = st.session_state["geothermal_config"]\n    st.session_state["_w_geometry_type"] = geometry.get("type")\n    st.selectbox("Well Geometry", ["Vertical", "Directional"], index=None,\n                 key="_w_geometry_type", on_change=_commit_profile_widget,\n                 args=("well_geometry", "type", "_w_geometry_type"))\n    if geometry.get("type") == "Vertical":\n', b'    geometry = st.session_state["well_geometry"]\n    geothermal = st.session_state["geothermal_config"]\n    st.session_state["_w_geometry_type"] = geometry.get("type")\n    st.selectbox("Well geometry", ["Vertical", "Directional"], index=None,\n                 key="_w_geometry_type", on_change=_commit_profile_widget,\n                 args=("well_geometry", "type", "_w_geometry_type"))\n    if geometry.get("type") == "Vertical":\n'), (b'        key = f"_survey_editor_{st.session_state.get(\'last_loaded_hash\', \'new\')}"\n        persistent_data_editor(geometry["survey"], key=key, persist_to=("well_geometry", "survey"),\n                               num_rows="dynamic", hide_index=True,\n                               column_config={c: st.column_config.NumberColumn(c) for c in SURVEY_COLUMNS})\n    refresh_well_derived(st.session_state)\n    cols = st.columns(2)\n    for col, field, label in zip(cols, ("geo_md", "geo_tvd"), ("MD (m)", "TVD (m)")):\n        value = st.session_state[field]\n        col.metric(label, "\xe2\x80\x94" if value is None else f"{value:.3f}")\n    if geometry.get("type") == "Directional" and not st.session_state["_survey_result"].empty:\n        st.dataframe(st.session_state["_survey_result"], hide_index=True)\n    _profile_number("Surface Temperature (degF)", "geothermal_config", "surface_temp",\n                    "_w_surface_temp", step=1.0, format="%.2f")\n    st.session_state["_w_temperature_source"] = geothermal.get("source")\n    st.selectbox("Temperature Source", ["BHST", "Temperature Gradient"], index=None,\n                 key="_w_temperature_source", on_change=_commit_profile_widget,\n                 args=("geothermal_config", "source", "_w_temperature_source"))\n    source = geothermal.get("source")\n', b'        key = f"_survey_editor_{st.session_state.get(\'last_loaded_hash\', \'new\')}"\n        persistent_data_editor(geometry["survey"], key=key, persist_to=("well_geometry", "survey"),\n                               num_rows="dynamic", hide_index=True,\n                               column_config={c: st.column_config.NumberColumn(c, alignment="center") for c in SURVEY_COLUMNS})\n    refresh_well_derived(st.session_state)\n    cols = st.columns(2)\n    for col, field, label in zip(cols, ("geo_md", "geo_tvd"), ("MD (m)", "TVD (m)")):\n        value = st.session_state[field]\n        col.metric(label, "\xe2\x80\x94" if value is None else f"{value:.3f}")\n    if geometry.get("type") == "Directional" and not st.session_state["_survey_result"].empty:\n        st.dataframe(st.session_state["_survey_result"], hide_index=True,\n                     column_config={column: st.column_config.Column(alignment="center")\n                                    for column in ("MD", "TVD", "DLS (deg/100 m)", "North", "East", "Horizontal Departure")})\n    _profile_number("Surface Temperature (degF)", "geothermal_config", "surface_temp",\n                    "_w_surface_temp", step=1.0, format="%.2f")\n    st.session_state["_w_temperature_source"] = geothermal.get("source")\n    st.selectbox("Temperature source", ["BHST", "Temperature Gradient"], index=None,\n                 key="_w_temperature_source", on_change=_commit_profile_widget,\n                 args=("geothermal_config", "source", "_w_temperature_source"))\n    source = geothermal.get("source")\n'), (b'\ndef render():\r\n    st.header("Phase II & III: Well Data")\r\n    st.markdown("Configure tubular hardware, drilling fluid properties, and geothermal temperature profile.")\r\n    \r\n    # 1. Canonical State Initialization (shadow keys \xe2\x80\x94 survive navigation)\n    auto_fields = st.session_state.setdefault("well_auto_fields", {})\n', b'\ndef render():\r\n    st.header("Phase II & III: Well Data")\r\n    st.markdown("Define well geometry, drilling fluid properties and temperatures.")\r\n    \r\n    # 1. Canonical State Initialization (shadow keys \xe2\x80\x94 survive navigation)\n    auto_fields = st.session_state.setdefault("well_auto_fields", {})\n'), (b'                "MD (m)",\r\n                help="Single depth (e.g. 3927.0) or interval (e.g. 1200.0-2816.0)",\r\n                default="0.0",\r\n                required=True\r\n            ),\r\n            "Size (in)": st.column_config.TextColumn(\r\n                "Size (in)",\r\n                help="e.g. 20, 13 3/8, 9 5/8, 7, 5",\r\n                default="",\r\n                required=False\r\n            ),\r\n            "ID (in)": st.column_config.NumberColumn(\r\n                "ID (in)",\r\n', b'                "MD (m)",\r\n                help="Single depth (e.g. 3927.0) or interval (e.g. 1200.0-2816.0)",\r\n                default="0.0",\r\n                required=True,\r\n                alignment="center"\r\n            ),\r\n            "Size (in)": st.column_config.TextColumn(\r\n                "Size (in)",\r\n                help="e.g. 20, 13 3/8, 9 5/8, 7, 5",\r\n                default="",\r\n                required=False,\r\n                alignment="center"\r\n            ),\r\n            "ID (in)": st.column_config.NumberColumn(\r\n                "ID (in)",\r\n'), (b'                format="%.3f",\r\n                step=0.001,\r\n                default=0.000,\r\n                required=False\r\n            ),\r\n            "Joint (m)": st.column_config.NumberColumn(\r\n                "Joint (m)",\r\n', b'                format="%.3f",\r\n                step=0.001,\r\n                default=0.000,\r\n                required=False,\r\n                alignment="center"\r\n            ),\r\n            "Joint (m)": st.column_config.NumberColumn(\r\n                "Joint (m)",\r\n'), (b'                format="%.1f",\r\n                step=0.1,\r\n                default=None if st.session_state.get("job_type") == materials_db.CT_JOB else 12.2,\n                required=False\r\n            ),\r\n            "Weight (ppf)": st.column_config.NumberColumn(\r\n                "Weight (ppf)",\r\n', b'                format="%.1f",\r\n                step=0.1,\r\n                default=None if st.session_state.get("job_type") == materials_db.CT_JOB else 12.2,\n                required=False,\r\n                alignment="center"\r\n            ),\r\n            "Weight (ppf)": st.column_config.NumberColumn(\r\n                "Weight (ppf)",\r\n'), (b'                format="%.1f",\r\n                step=0.5,\r\n                default=0.0,\r\n                required=False\r\n            ),\r\n            "Grade": st.column_config.SelectboxColumn(\r\n                "Grade",\r\n', b'                format="%.1f",\r\n                step=0.5,\r\n                default=0.0,\r\n                required=False,\r\n                alignment="center"\r\n            ),\r\n            "Grade": st.column_config.SelectboxColumn(\r\n                "Grade",\r\n'), (b'                format="%.0f",\r\n                step=10.0,\r\n                default=0.0,\r\n                required=False\r\n            ),\r\n            "Burst (psi)": st.column_config.NumberColumn(\r\n                "Burst (psi)",\r\n', b'                format="%.0f",\r\n                step=10.0,\r\n                default=0.0,\r\n                required=False,\r\n                alignment="center"\r\n            ),\r\n            "Burst (psi)": st.column_config.NumberColumn(\r\n                "Burst (psi)",\r\n'), (b'                format="%.0f",\r\n                step=10.0,\r\n                default=0.0,\r\n                required=False\r\n            ),\n            **{field: st.column_config.TextColumn(field, help="Correct the unreadable numeric cell.")\n                 for field in text_columns}\n        },\r\n        num_rows="dynamic",\n', b'                format="%.0f",\r\n                step=10.0,\r\n                default=0.0,\r\n                required=False,\r\n                alignment="center"\n            ),\n            **{field: st.column_config.TextColumn(field, help="Correct the unreadable numeric cell.", alignment="center")\n                 for field in text_columns}\n        },\r\n        num_rows="dynamic",\n'), (b'        _seed("_w_mud_type", "mud_type")\r\n        if st.session_state["_w_mud_type"] not in MUD_TYPES:\r\n            st.session_state["_w_mud_type"] = MUD_TYPES[0]\r\n        st.selectbox("Mud Type", MUD_TYPES, key="_w_mud_type", on_change=_commit_well_widget, args=("mud_type",))\n        st.session_state["mud_type"] = st.session_state["_w_mud_type"]\r\n        \r\n    with col_m2:\r\n        st.text_input(\r\n            "Mud Weight (pcf)", \r\n            value=st.session_state["mud_density"], key="_w_mud_density", on_change=_commit_well_widget, args=("mud_density",),\n            help="Single density (e.g. 82.0) or range (e.g. 80-82)"\r\n        )\r\n', b'        _seed("_w_mud_type", "mud_type")\r\n        if st.session_state["_w_mud_type"] not in MUD_TYPES:\r\n            st.session_state["_w_mud_type"] = MUD_TYPES[0]\r\n        st.selectbox("Mud type", MUD_TYPES, key="_w_mud_type", on_change=_commit_well_widget, args=("mud_type",))\n        st.session_state["mud_type"] = st.session_state["_w_mud_type"]\r\n        \r\n    with col_m2:\r\n        st.text_input(\r\n            "Mud weight (pcf)", \r\n            value=st.session_state["mud_density"], key="_w_mud_density", on_change=_commit_well_widget, args=("mud_density",),\n            help="Single density (e.g. 82.0) or range (e.g. 80-82)"\r\n        )\r\n'), (b'        \r\n    with col_m3:\r\n        st.text_input(\r\n            "Plastic Viscosity (cp)", \r\n            value=st.session_state["plastic_viscosity"], key="_w_plastic_viscosity", on_change=_commit_well_widget, args=("plastic_viscosity",),\n            help="e.g. 45 or 45-50"\r\n        )\r\n', b'        \r\n    with col_m3:\r\n        st.text_input(\r\n            "Plastic viscosity (cP)", \r\n            value=st.session_state["plastic_viscosity"], key="_w_plastic_viscosity", on_change=_commit_well_widget, args=("plastic_viscosity",),\n            help="e.g. 45 or 45-50"\r\n        )\r\n'), (b'        \r\n    with col_m4:\r\n        st.text_input(\r\n            "Yield Point (lb/100ft\xc2\xb2)", \r\n            value=st.session_state["yield_point"], key="_w_yield_point", on_change=_commit_well_widget, args=("yield_point",),\n            help="e.g. 15 or 10-20"\r\n        )\r\n', b'        \r\n    with col_m4:\r\n        st.text_input(\r\n            "Yield point (lb/100ft\xc2\xb2)", \r\n            value=st.session_state["yield_point"], key="_w_yield_point", on_change=_commit_well_widget, args=("yield_point",),\n            help="e.g. 15 or 10-20"\r\n        )\r\n'), (b'    cols = st.columns(2)\n    with cols[0]:\n        _seed("_w_bhct", "bhct")\n        st.number_input("BHCT (degF)", value=None, min_value=60.0, max_value=400.0,\n                        step=5.0, key="_w_bhct", on_change=_commit_well_widget, args=("bhct",),\n                        help="Shared well circulating temperature for every fluid and slurry.")\n        suggestion = _bhct_suggestion()\n', b'    cols = st.columns(2)\n    with cols[0]:\n        _seed("_w_bhct", "bhct")\n        st.number_input("BHCT (\xc2\xb0F)", value=None, min_value=60.0, max_value=400.0,\n                        step=5.0, key="_w_bhct", on_change=_commit_well_widget, args=("bhct",),\n                        help="Shared well circulating temperature for every fluid and slurry.")\n        suggestion = _bhct_suggestion()\n')), 'phase_4_fluids.py': ((b'    choice_key, text_key = "_w_preflush_name_choice", "_w_preflush_name_custom"\n    # Callbacks commit before rerouting; seed from canonical state before mount.\n    st.session_state[choice_key] = mode\n    st.selectbox("Material Name", options, key=choice_key,\n                 on_change=_commit_preflush_name, args=(choice_key, True))\n    if mode == "Custom":\n        st.session_state[text_key] = name if isinstance(name, str) and name != "Custom" else ""\n        st.text_input("Custom Material Name", key=text_key,\n                      on_change=_commit_preflush_name, args=(text_key,))\n    try:\n        require_preflush_material_name(name)\n', b'    choice_key, text_key = "_w_preflush_name_choice", "_w_preflush_name_custom"\n    # Callbacks commit before rerouting; seed from canonical state before mount.\n    st.session_state[choice_key] = mode\n    st.selectbox("Material name", options, key=choice_key,\n                 on_change=_commit_preflush_name, args=(choice_key, True))\n    if mode == "Custom":\n        st.session_state[text_key] = name if isinstance(name, str) and name != "Custom" else ""\n        st.text_input("Custom material name", key=text_key,\n                      on_change=_commit_preflush_name, args=(text_key,))\n    try:\n        require_preflush_material_name(name)\n'), (b'            widget_key = f"matname_{fluid}"\n            st.session_state[widget_key] = "" if material_name is None else str(material_name)\n            entered_name = st.text_input(\n                "Material Name",\n                help="Descriptive fluid name shown in the \'Name\' column (e.g. \'Cement Slurry\', \'Salt Saturated Water\', \'Mud\').",\n                key=f"matname_{fluid}",\n                on_change=_commit_fluid_widget,\n', b'            widget_key = f"matname_{fluid}"\n            st.session_state[widget_key] = "" if material_name is None else str(material_name)\n            entered_name = st.text_input(\n                "Material name",\n                help="Descriptive fluid name shown in the \'Name\' column (e.g. \'Cement Slurry\', \'Salt Saturated Water\', \'Mud\').",\n                key=f"matname_{fluid}",\n                on_change=_commit_fluid_widget,\n'), (b'                    "Density (pcf)",\n                    value=disp_density_text if _mud_density_set else "Not set in Phase II & III",\n                    disabled=True,\n                    help=(f"Dynamic reference to Phase II (Effective: {disp_effective_density:.2f} pcf)"\n                          if _mud_density_set\n                          else "Dynamic reference to Phase II \xe2\x80\x94 set Mud Weight there first."),\n                    key="den_disp_live"\n                )\n            else:\n', b'                    "Density (pcf)",\n                    value=disp_density_text if _mud_density_set else "Not set in Phase II & III",\n                    disabled=True,\n                    help=(f"Dynamic reference to Phase II & III (Effective: {disp_effective_density:.2f} pcf)"\n                          if _mud_density_set\n                          else "Dynamic reference to Phase II & III \xe2\x80\x94 set Mud Weight there first."),\n                    key="den_disp_live"\n                )\n            else:\n'), (b'                # confusing rather than as two independent checks.\n                if disp_effective_density > 0 and fluid in materials_db.CEMENT_FORMULATION_FLUIDS and not (75.0 <= disp_effective_density <= 180.0):\n                    st.warning(\n                        f"\xe2\x9a\xa0 **Plausibility Check:** {fluid} density is {disp_effective_density:.1f} pcf \xe2\x80\x94 outside the "\n                        "typical range for a cement slurry (~75-180 pcf). Please verify this isn\'t a typo; an implausible "\n                        "value here can make the Phase V yield/sack calculation silently wrong or zero."\n                    )\n                \n        # Pump Rate Input\n        with col3:\n            p["pump_rate"] = st.text_input(\n                "Rate (bpm)",\n                value=str(p.get("pump_rate", "")),\n                help="Single value (e.g. 4.0) or range (e.g. 3-5). Calculations use minimum value.",\n                key=f"rate_{fluid}",\n', b'                # confusing rather than as two independent checks.\n                if disp_effective_density > 0 and fluid in materials_db.CEMENT_FORMULATION_FLUIDS and not (75.0 <= disp_effective_density <= 180.0):\n                    st.warning(\n                        f"{fluid} density is {disp_effective_density:.1f} pcf, outside the typical cement-slurry range (~75\xe2\x80\x93180 pcf). "\n                        "Verify the entered value; an implausible density can produce incorrect or zero Phase V yield/sack results."\n                    )\n                \n        # Pump Rate Input\n        with col3:\n            p["pump_rate"] = st.text_input(\n                "Pump rate (bpm)",\n                value=str(p.get("pump_rate", "")),\n                help="Single value (e.g. 4.0) or range (e.g. 3-5). Calculations use minimum value.",\n                key=f"rate_{fluid}",\n')), 'phase_5_cement.py': ((b'\ndef render():\n    st.header("Phase V: Cement Program")\n    st.markdown("Configure slurry materials, bulk blends, chemical additives, and operational mixing parameters.")\n    \n    # 1. Strict SSOT Tab Derivation: Directly from Phase IV ordered active sequence\n    active_pipeline = st.session_state.get("fluids_config", {}).get("active", [])\n', b'\ndef render():\n    st.header("Phase V: Cement Program")\n    st.markdown("Define slurry composition, mixing and placement.")\n    \n    # 1. Strict SSOT Tab Derivation: Directly from Phase IV ordered active sequence\n    active_pipeline = st.session_state.get("fluids_config", {}).get("active", [])\n'), (b'    \n    for i, slurry in enumerate(active_slurries):\n        with tabs[i]:\n            st.subheader(f"{slurry} Slurry Formulation")\n            \n            # Fluid data from Phase IV\n            f_info = fluid_data.get(slurry, {})\n', b'    \n    for i, slurry in enumerate(active_slurries):\n        with tabs[i]:\n            st.subheader(f"{slurry} slurry formulation")\n            \n            # Fluid data from Phase IV\n            f_info = fluid_data.get(slurry, {})\n'), (b'                cement_idx = cement_options.index(cur_cement) if cur_cement in cement_options else 0\n                cemb_key = f"_{get_slurry_key(slurry, \'cemb\')}_{load_sig}"\n                p["base_cement"] = st.selectbox(\n                    "Base Cement",\n                    options=cement_options,\n                    index=cement_idx,\n                    key=cemb_key,\n', b'                cement_idx = cement_options.index(cur_cement) if cur_cement in cement_options else 0\n                cemb_key = f"_{get_slurry_key(slurry, \'cemb\')}_{load_sig}"\n                p["base_cement"] = st.selectbox(\n                    "Base cement",\n                    options=cement_options,\n                    index=cement_idx,\n                    key=cemb_key,\n'), (b'                tank_idx = job_tank_options.index(cur_tank) if cur_tank in job_tank_options else 0\n                tank_key = f"_{get_slurry_key(slurry, \'tank_choice\')}_{load_sig}"\n                selected_tank = st.selectbox(\n                    "Mixing Tank",\n                    options=job_tank_options,\n                    index=tank_idx,\n                    key=tank_key,\n', b'                tank_idx = job_tank_options.index(cur_tank) if cur_tank in job_tank_options else 0\n                tank_key = f"_{get_slurry_key(slurry, \'tank_choice\')}_{load_sig}"\n                selected_tank = st.selectbox(\n                    "Mixing tank",\n                    options=job_tank_options,\n                    index=tank_idx,\n                    key=tank_key,\n'), (b'                if dv_key not in st.session_state:\n                    st.session_state[dv_key] = p["dead_vol"]\n                p["dead_vol"] = st.number_input(\n                    "Dead Volume (bbl)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=None,\n', b'                if dv_key not in st.session_state:\n                    st.session_state[dv_key] = p["dead_vol"]\n                p["dead_vol"] = st.number_input(\n                    "Dead volume (bbl)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=None,\n'), (b'                                     key=stage_key, on_change=_commit_ct_stage_count, args=(stage_key,))\n\n            if slurry in materials_db.PLACEMENT_SLURRIES:\n                st.markdown("#### Slurry Placement")\n                volume_driven = job_type not in ("CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB)\n                if volume_driven:\n                    if p.get("top_job_type") not in (None, job_type):\n', b'                                     key=stage_key, on_change=_commit_ct_stage_count, args=(stage_key,))\n\n            if slurry in materials_db.PLACEMENT_SLURRIES:\n                st.markdown("#### Slurry placement")\n                volume_driven = job_type not in ("CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB)\n                if volume_driven:\n                    if p.get("top_job_type") not in (None, job_type):\n'), (b'                p["top_job_type"] = job_type\n\n            st.markdown("---")\n            st.markdown("#### Materials & Additives Formulation")\n            st.markdown("**Mix Method Guide:** Choose **\'Dry Blend\'** for powders pre-blended dry with bulk cement (no dead volume penalty). Choose **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")\n            st.markdown("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")\n            st.markdown("**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.")\n            st.markdown("For an unlisted material, select **\'Other (Custom)\'** in Name and enter both fields.")\n', b'                p["top_job_type"] = job_type\n\n            st.markdown("---")\n            st.markdown("#### Materials & additives")\n            st.markdown("**Mix method:** Use **\'Dry Blend\'** for powders pre-blended with bulk cement (no dead volume penalty) and **\'In Mix Water\'** for chemicals dissolved in the mixing tank.")\n            st.markdown("**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.")\n            st.markdown("**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.")\n            st.markdown("For an unlisted material, select **\'Other (Custom)\'** in Name and enter both fields.")\n'), (b'                column_order=REQUIRED_ADDITIVE_COLUMNS + ["Density"],\n                column_config={\n                    "Material Type": st.column_config.SelectboxColumn(\n                        "Material Type",\n                        options=list(dict.fromkeys(all_mats + option_df["Material Type"].dropna().tolist())),\n                        default="Other (Custom)",\n                        help="Auto-set from Name for recognized brands. Only meaningful on its own for \'Other (Custom)\' rows.",\n                        required=True\n                    ),\n                    "Name": st.column_config.SelectboxColumn(\n                        "Name / Commercial Brand",\n                        options=list(dict.fromkeys(all_names + option_df["Name"].dropna().tolist())),\n                        default="Other (Custom)",\n                        help="Pick a listed brand to auto-lock Material Type & Physical State, or \'Other (Custom)\' for a material not on the master list.",\n                        required=True\n                    ),\n                    "Physical State": st.column_config.SelectboxColumn(\n                        "Physical State",\n                        options=["Powder", "Liquid"],\n                        default="Powder",\n                        required=True\n                    ),\n                    "Mix Method": st.column_config.SelectboxColumn(\n                        "Mix Method",\n                        options=["In Mix Water", "Dry Blend"],\n                        default="In Mix Water",\n                        help="\'Dry Blend\' = Bulk powders. \'In Mix Water\' = Tank chemicals. Some brands force Dry Blend regardless of this choice.",\n', b'                column_order=REQUIRED_ADDITIVE_COLUMNS + ["Density"],\n                column_config={\n                    "Material Type": st.column_config.SelectboxColumn(\n                        "Material type",\n                        options=list(dict.fromkeys(all_mats + option_df["Material Type"].dropna().tolist())),\n                        default="Other (Custom)",\n                        help="Auto-set from Name for recognized brands. Only meaningful on its own for \'Other (Custom)\' rows.",\n                        required=True\n                    ),\n                    "Name": st.column_config.SelectboxColumn(\n                        "Name / commercial brand",\n                        options=list(dict.fromkeys(all_names + option_df["Name"].dropna().tolist())),\n                        default="Other (Custom)",\n                        help="Pick a listed brand to auto-lock Material Type & Physical State, or \'Other (Custom)\' for a material not on the master list.",\n                        required=True\n                    ),\n                    "Physical State": st.column_config.SelectboxColumn(\n                        "Physical state",\n                        options=["Powder", "Liquid"],\n                        default="Powder",\n                        required=True\n                    ),\n                    "Mix Method": st.column_config.SelectboxColumn(\n                        "Mix method",\n                        options=["In Mix Water", "Dry Blend"],\n                        default="In Mix Water",\n                        help="\'Dry Blend\' = Bulk powders. \'In Mix Water\' = Tank chemicals. Some brands force Dry Blend regardless of this choice.",\n'), (b'                        min_value=0.0,\n                        format="%.3f",\n                        step=0.001,\n                        required=True\n                    ),\n                    "Density": st.column_config.NumberColumn(\n                        "Measured Density (g/cm\xc2\xb3)",\n                        help="Catalog density fills automatically. Edit to use a measured override; required for every custom material. This is the material SG input.",\n                        min_value=0.0, format="%.2f"\n                    ),\n                },\n                num_rows="dynamic",\n', b'                        min_value=0.0,\n                        format="%.3f",\n                        step=0.001,\n                        required=True,\n                        alignment="center"\n                    ),\n                    "Density": st.column_config.NumberColumn(\n                        "Measured density (g/cm\xc2\xb3)",\n                        help="Catalog density fills automatically. Edit to use a measured override; required for every custom material. This is the material SG input.",\n                        min_value=0.0, format="%.2f",\n                        alignment="center"\n                    ),\n                },\n                num_rows="dynamic",\n'), (b'            st.markdown("---")\n            col_m1, col_m2 = st.columns([2.5, 1.5])\n            with col_m1:\n                st.markdown("#### Slurry Yield & Hydraulic Results")\n            with col_m2:\n                override_key = f"_{get_slurry_key(slurry, \'override\')}_{load_sig}"\n                st.checkbox(\n', b'            st.markdown("---")\n            col_m1, col_m2 = st.columns([2.5, 1.5])\n            with col_m1:\n                st.markdown("#### Slurry yield & hydraulic results")\n            with col_m2:\n                override_key = f"_{get_slurry_key(slurry, \'override\')}_{load_sig}"\n                st.checkbox(\n'), (b'                \n                # Display Live Metrics Cards\n                c_met1, c_met2, c_met3, c_met4 = st.columns(4)\n                c_met1.metric("Calculated Yield", f"{p[\'yield\']:.3f} cuft/sk", help="From CMT Calculator equation (Cell O3)")\n                c_met2.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n                c_met3.metric("Fresh Water", f"{p[\'mix_water\']:.2f} bbl", help="Pure Fresh Water required for the field slurry, bbl; excludes Dead Volume")\n                c_met4.metric("Total Solution", f"{calc_res[\'field_solution_bbl\']:.1f} bbl", help="Total fluid volume including dissolved chemicals (Cell O6)")\n                c_base, c_water, c_fluid = st.columns(3)\n                c_base.metric("Base Fluid", f"{p[\'base_fluid_gal_sk\']:.3f} gal/sk", help="Pure Fresh Water per sack")\n                c_water.metric("Mix Water", f"{p[\'mix_water_gal_sk\']:.3f} gal/sk", help="Base Fluid plus dissolved NaCl absolute volume per sack")\n                c_fluid.metric("Mix fluid", f"{p[\'mix_fluid_gal_sk\']:.3f} gal/sk", help="Mix Water plus In-Mix-Water powder absolute volume and liquid additives per sack; excludes Dead Volume")\n            else:\n                # Manual entry fields if user overrides\n', b'                \n                # Display Live Metrics Cards\n                c_met1, c_met2, c_met3, c_met4 = st.columns(4)\n                c_met1.metric("Calculated yield", f"{p[\'yield\']:.3f} cuft/sk", help="From CMT Calculator equation (Cell O3)")\n                c_met2.metric("Total sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n                c_met3.metric("Fresh water", f"{p[\'mix_water\']:.2f} bbl", help="Pure Fresh Water required for the field slurry, bbl; excludes Dead Volume")\n                c_met4.metric("Total solution", f"{calc_res[\'field_solution_bbl\']:.1f} bbl", help="Total fluid volume including dissolved chemicals (Cell O6)")\n                c_base, c_water, c_fluid = st.columns(3)\n                c_base.metric("Base fluid", f"{p[\'base_fluid_gal_sk\']:.3f} gal/sk", help="Pure Fresh Water per sack")\n                c_water.metric("Mix water", f"{p[\'mix_water_gal_sk\']:.3f} gal/sk", help="Base Fluid plus dissolved NaCl absolute volume per sack")\n                c_fluid.metric("Mix fluid", f"{p[\'mix_fluid_gal_sk\']:.3f} gal/sk", help="Mix Water plus In-Mix-Water powder absolute volume and liquid additives per sack; excludes Dead Volume")\n            else:\n                # Manual entry fields if user overrides\n'), (b'                with col_ov3:\n                    total_sacks_manual = (vol * BBL_TO_CUFT) / p["yield"] if p["yield"] > 0 else 0.0\n                    p["total_sacks"] = total_sacks_manual\n                    st.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n                p["manual_yield"] = p["yield"]\n                p["manual_mix_water"] = p["mix_water"]\n                p["manual_job_type"] = job_type\n', b'                with col_ov3:\n                    total_sacks_manual = (vol * BBL_TO_CUFT) / p["yield"] if p["yield"] > 0 else 0.0\n                    p["total_sacks"] = total_sacks_manual\n                    st.metric("Total sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n                p["manual_yield"] = p["yield"]\n                p["manual_mix_water"] = p["mix_water"]\n                p["manual_job_type"] = job_type\n'), (b'            st.session_state[f"cement_calc_{slurry}"] = adds_df\n\n            # UI Display\n            st.markdown("##### 1. Blend Data (Bulk & Dry Powders)")\n            st.table(blend_df)\n            \n            st.markdown("##### 2. Additives Data (Mix Water Solution)")\n            if not adds_df.empty:\n                st.table(adds_df)\n            else:\n', b'            st.session_state[f"cement_calc_{slurry}"] = adds_df\n\n            # UI Display\n            st.markdown("#### Blend data (bulk & dry powders)")\n            st.table(blend_df)\n            \n            st.markdown("#### Additives data (mix water solution)")\n            if not adds_df.empty:\n                st.table(adds_df)\n            else:\n')), 'phase_6_spacer.py': ((b'        invalidate_document(st.session_state)\n        return\n    choices = {"mode": MODES, "tank_name": materials_db.get_available_tanks(job)}\n    for field, label in (("mode", "Weighting Agent Mode"), ("tank_name", "Mixing Tank")):\n        key = f"_standalone_spacer_{field}_{load_sig}"\n        if config.get(field) is not None and config[field] not in choices[field]:\n            config[field] = None\n', b'        invalidate_document(st.session_state)\n        return\n    choices = {"mode": MODES, "tank_name": materials_db.get_available_tanks(job)}\n    for field, label in (("mode", "Weighting agent mode"), ("tank_name", "Mixing tank")):\n        key = f"_standalone_spacer_{field}_{load_sig}"\n        if config.get(field) is not None and config[field] not in choices[field]:\n            config[field] = None\n'), (b'        options = choices[field]\n        config[field] = st.selectbox(label, options, index=None, key=key,\n                                    on_change=_commit_standalone_spacer, args=(field, key))\n    fields = [("dead_vol", "Dead Volume (bbl)")]\n    if config.get("mode") == "Limestone + Barite":\n        fields += [("limestone_available_lb", "Available Limestone (lb)"),\n                   ("barite_available_lb", "Available Barite (lb)")]\n    for field, label in fields:\n        key = f"_standalone_spacer_{field}_{load_sig}"\n        if key not in st.session_state:\n', b'        options = choices[field]\n        config[field] = st.selectbox(label, options, index=None, key=key,\n                                    on_change=_commit_standalone_spacer, args=(field, key))\n    fields = [("dead_vol", "Dead volume (bbl)")]\n    if config.get("mode") == "Limestone + Barite":\n        fields += [("limestone_available_lb", "Available limestone (lb)"),\n                   ("barite_available_lb", "Available barite (lb)")]\n    for field, label in fields:\n        key = f"_standalone_spacer_{field}_{load_sig}"\n        if key not in st.session_state:\n'), (b'        invalidate_document(st.session_state)\n        st.warning(str(exc))\n        return\n    st.markdown("### Spacer Additives Data")\n    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh Water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (including Dead Volume).")\n', b'        invalidate_document(st.session_state)\n        st.warning(str(exc))\n        return\n    st.markdown("#### Spacer additives data")\n    st.write(f"Volume: {recipe[\'volume_bbl\']:.1f} bbl | Weight: {recipe[\'density_pcf\']:g} pcf")\n    st.write(f"Fresh Water: {recipe[\'water_base_bbl\']:.2f} bbl (target batch); "\n             f"{recipe[\'water_total_bbl\']:.2f} bbl (including Dead Volume).")\n'), (b'\ndef render():\n    st.header("Phase VI: Pre-flush & Spacer")\n    st.markdown("Configure Pre-flush wash systems and Spacer chemical formulations.")\n\n    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))\n    \n', b'\ndef render():\n    st.header("Phase VI: Pre-flush & Spacer")\n    st.markdown("Define pre-flush wash and spacer formulations.")\n\n    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))\n    \n'), (b'    # 1. PRE-FLUSH CONFIGURATION\n    # -------------------------------------------------------------\n    if has_preflush:\n        st.subheader("Pre-flush Formulation")\n        pf_info = fluid_data.get("Pre Flush", {})\n        pf_vol = safe_float(pf_info.get("volume"), None) if isinstance(pf_info, dict) else None\n        try:\n', b'    # 1. PRE-FLUSH CONFIGURATION\n    # -------------------------------------------------------------\n    if has_preflush:\n        st.subheader("Pre-flush formulation")\n        pf_info = fluid_data.get("Pre Flush", {})\n        pf_vol = safe_float(pf_info.get("volume"), None) if isinstance(pf_info, dict) else None\n        try:\n'), (b'        water_amt = round_half_up(pf_vol, 1)\n\n        if selected_type == "Fresh Water Only":\n            st.info(f"**Water Volume Required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")\n            st.info(f"**Generated Note:** Pump **{water_amt:.1f} bbl** Fresh Water ahead as mechanical wash.")\n\n        elif selected_type == "Water + Chemical Wash":\n            col1, col2, col3 = st.columns(3)\n            with col1:\n                st.info(f"**Base Water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                wash_mult = st.number_input(\n                    "Wash Ratio (gal/bbl water)",\n                    min_value=0.0,\n                    step=0.5,\n                    value=float(pf_cfg.get("wash_multiplier", 3.0)),\n', b'        water_amt = round_half_up(pf_vol, 1)\n\n        if selected_type == "Fresh Water Only":\n            st.info(f"**Water volume required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")\n            st.info(f"**Generated Note:** Pump **{water_amt:.1f} bbl** Fresh Water ahead as mechanical wash.")\n\n        elif selected_type == "Water + Chemical Wash":\n            col1, col2, col3 = st.columns(3)\n            with col1:\n                st.info(f"**Base water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                wash_mult = st.number_input(\n                    "Wash ratio (gal/bbl water)",\n                    min_value=0.0,\n                    step=0.5,\n                    value=float(pf_cfg.get("wash_multiplier", 3.0)),\n'), (b'                pf_cfg["wash_multiplier"] = wash_mult\n            with col3:\n                wash_amt = round_half_up(pf_vol * wash_mult, 1)\n                st.info(f"**Chemical Wash Amount:**\\n\\n**{wash_amt:.1f}** gal")\n            st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        elif selected_type == "Brine (Water + NaCl)":\n            col1, col2, col3 = st.columns(3)\n            with col1:\n                st.info(f"**Base Water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                nacl_mult = st.number_input(\n                    "NaCl Ratio (lbs/bbl water)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=float(pf_cfg.get("nacl_multiplier", 126.0)),\n', b'                pf_cfg["wash_multiplier"] = wash_mult\n            with col3:\n                wash_amt = round_half_up(pf_vol * wash_mult, 1)\n                st.info(f"**Chemical wash amount:**\\n\\n**{wash_amt:.1f}** gal")\n            st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        elif selected_type == "Brine (Water + NaCl)":\n            col1, col2, col3 = st.columns(3)\n            with col1:\n                st.info(f"**Base water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                nacl_mult = st.number_input(\n                    "NaCl ratio (lb/bbl water)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=float(pf_cfg.get("nacl_multiplier", 126.0)),\n'), (b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            with col3:\n                nacl_amt = round_half_up(pf_vol * nacl_mult, 1)\n                st.info(f"**NaCl Amount:**\\n\\n**{nacl_amt:.1f}** lb")\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n\n        else:  # Combined (Water + NaCl + Wash)\n            col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, 1.2])\n            with col1:\n                st.info(f"**Base Water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                nacl_mult = st.number_input(\n                    "NaCl (lbs/bbl)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=float(pf_cfg.get("nacl_multiplier", 126.0)),\n', b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            with col3:\n                nacl_amt = round_half_up(pf_vol * nacl_mult, 1)\n                st.info(f"**NaCl amount:**\\n\\n**{nacl_amt:.1f}** lb")\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n\n        else:  # Combined (Water + NaCl + Wash)\n            col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, 1.2])\n            with col1:\n                st.info(f"**Base water:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n                nacl_mult = st.number_input(\n                    "NaCl (lb/bbl)",\n                    min_value=0.0,\n                    step=1.0,\n                    value=float(pf_cfg.get("nacl_multiplier", 126.0)),\n'), (b'                wash_amt = round_half_up(pf_vol * wash_mult, 1)\n                st.info(f"**Wash:** {wash_amt:.1f} gal")\n            with col4:\n                st.metric("Total Fluid", f"{water_amt:.1f} bbl")\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        # Expose payload for Phase X report automation\n', b'                wash_amt = round_half_up(pf_vol * wash_mult, 1)\n                st.info(f"**Wash:** {wash_amt:.1f} gal")\n            with col4:\n                st.metric("Total fluid", f"{water_amt:.1f} bbl")\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        # Expose payload for Phase X report automation\n')), 'phase_7_lab.py': ((b'\n\ndef _render_compressive(slurry, qc, load_sig, bhst, bhsp):\n    st.markdown("#### Compressive Strength Test")\n    data = compressive_inputs(qc)\n    for test, title in (("uca", "UCA"), ("crush", "Crush Test")):\n        row = data[test]\n', b'\n\ndef _render_compressive(slurry, qc, load_sig, bhst, bhsp):\n    st.markdown("#### Compressive strength test")\n    data = compressive_inputs(qc)\n    for test, title in (("uca", "UCA"), ("crush", "Crush Test")):\n        row = data[test]\n'), (b'\n\ndef _render_rheology(slurry, qc, load_sig):\n    st.markdown("#### Rheology Test")\n    data = qc.setdefault("rheology", {})\n    token = get_slurry_key(slurry, "").strip("_")\n    for dataset, label in RHEOLOGY_DATASETS:\n', b'\n\ndef _render_rheology(slurry, qc, load_sig):\n    st.markdown("#### Rheology test")\n    data = qc.setdefault("rheology", {})\n    token = get_slurry_key(slurry, "").strip("_")\n    for dataset, label in RHEOLOGY_DATASETS:\n'), (b'        st.error(f"Spacer: {exc}. Complete the current formulation in Phase VI.")\n        return\n    qc = st.session_state["lab_qc_params"]["Spacer"]\n    st.markdown("#### Blend & Additives \xe2\x80\x94 600 mL Cup")\n    st.markdown("Computed final Spacer sample. Mass is in grams for every ingredient, including liquids; only Lot No. is editable.")\n    key = f"_editor_lab_tbl_spacer_{load_sig}_{st.session_state.get(\'_lab_grid_revision_Spacer\', 0)}"\n    persistent_data_editor(\n        _spacer_lab_display(grid), persist_to=("lab_grid_dfs", "Spacer"), normalize=_commit_spacer_lots,\n        key=key, num_rows="fixed", width="stretch",\n        disabled=["Material", "Concentration", "Unit", "Mass"],\n        column_config={column: st.column_config.TextColumn("Mass (grams)" if column == "Mass" else\n                                                         "Lot No." if column == "Lot No" else column)\n                       for column in LAB_GRID_COLUMNS})\n    edited = st.session_state["lab_grid_dfs"]["Spacer"]\n    from standalone_spacer import formulation_from_state, lab_sample\n    sample = lab_sample(formulation_from_state(st.session_state))\n    st.markdown(f"Total Mass: {sample[\'mass_g\']:.1f} g / 600 mL")\n    _, issues = _render_rheology("Spacer", qc, load_sig)\n    temperature_valid = lab_temperature_valid(bhct, bhst)\n    try:\n', b'        st.error(f"Spacer: {exc}. Complete the current formulation in Phase VI.")\n        return\n    qc = st.session_state["lab_qc_params"]["Spacer"]\n    st.markdown("#### Blend & additives \xe2\x80\x94 600 mL cup")\n    st.markdown("Computed final Spacer sample. Mass is in grams for every ingredient, including liquids; only Lot No. is editable.")\n    key = f"_editor_lab_tbl_spacer_{load_sig}_{st.session_state.get(\'_lab_grid_revision_Spacer\', 0)}"\n    persistent_data_editor(\n        _spacer_lab_display(grid), persist_to=("lab_grid_dfs", "Spacer"), normalize=_commit_spacer_lots,\n        key=key, num_rows="fixed", width="stretch",\n        disabled=["Material", "Concentration", "Unit", "Mass"],\n        column_config={column: st.column_config.TextColumn("Mass (g)" if column == "Mass" else\n                                                         "Lot no." if column == "Lot No" else column,\n                                                         alignment={"Material": "left", "Concentration": "center", "Unit": "center", "Mass": "center", "Lot No": "center"}[column])\n                       for column in LAB_GRID_COLUMNS})\n    edited = st.session_state["lab_grid_dfs"]["Spacer"]\n    from standalone_spacer import formulation_from_state, lab_sample\n    sample = lab_sample(formulation_from_state(st.session_state))\n    st.markdown(f"Total mass: {sample[\'mass_g\']:.1f} g / 600 mL")\n    _, issues = _render_rheology("Spacer", qc, load_sig)\n    temperature_valid = lab_temperature_valid(bhct, bhst)\n    try:\n'), (b'    \n    for i, slurry in enumerate(active_slurries):\n        with tabs[i]:\n            st.subheader(f"{slurry} Rheology" if slurry in materials_db.RHEOLOGY_ONLY_FLUIDS else f"{slurry} Lab Data")\n            \n            if slurry == materials_db.MUD_LAB_FLUID:\n                st.session_state["_mud_rpm_owner"] = _mud_rpm_context(st.session_state)\n', b'    \n    for i, slurry in enumerate(active_slurries):\n        with tabs[i]:\n            st.subheader(f"{slurry} rheology" if slurry in materials_db.RHEOLOGY_ONLY_FLUIDS else f"{slurry} lab data")\n            \n            if slurry == materials_db.MUD_LAB_FLUID:\n                st.session_state["_mud_rpm_owner"] = _mud_rpm_context(st.session_state)\n'), (b'                    # Allow an unfinished row to reach session state as soon as\n                    # its first cell is edited. Completeness is checked by the\n                    # phase status and export guard when the user is done.\n                    "Material": st.column_config.TextColumn("Material"),\n                    "Concentration": st.column_config.TextColumn("Concentration (% or gal/sk)"),\n                    "Unit": st.column_config.SelectboxColumn("Unit", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"], default="% BWOC"),\n                    "Mass": st.column_config.TextColumn("Mass (grams)", default=""),\n                    "Lot No": st.column_config.TextColumn("Lot No", default="")\n                },\n                num_rows="dynamic",\n                key=editor_key,\n', b'                    # Allow an unfinished row to reach session state as soon as\n                    # its first cell is edited. Completeness is checked by the\n                    # phase status and export guard when the user is done.\n                    "Material": st.column_config.TextColumn("Material", alignment="left"),\n                    "Concentration": st.column_config.TextColumn("Concentration (% or gal/sk)", alignment="center"),\n                    "Unit": st.column_config.SelectboxColumn("Unit", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"], default="% BWOC"),\n                    "Mass": st.column_config.TextColumn("Mass (g)", default="", alignment="center"),\n                    "Lot No": st.column_config.TextColumn("Lot no.", default="", alignment="center")\n                },\n                num_rows="dynamic",\n                key=editor_key,\n'), (b'                st.markdown("#### QC & core lab results")\n            rheology, rheology_issues = _render_rheology(slurry, qc, load_sig)\n            if full_lab:\n                st.markdown("#### Fluid Loss and Free Water Test")\n                col2, col3 = st.columns(2)\n                with col2:\n                    fl_key = f"_qc_fl_{get_slurry_key(slurry, \'in\')}_{load_sig}"\n                    qc["api_fl"] = st.number_input(\n                        "Filtrate @ 30 min (ml)",\n                        min_value=0.0,\n                        step=1.0,\n                        value=float(qc.get("api_fl", 0.0)),\n', b'                st.markdown("#### QC & core lab results")\n            rheology, rheology_issues = _render_rheology(slurry, qc, load_sig)\n            if full_lab:\n                st.markdown("#### Fluid loss and free water test")\n                col2, col3 = st.columns(2)\n                with col2:\n                    fl_key = f"_qc_fl_{get_slurry_key(slurry, \'in\')}_{load_sig}"\n                    qc["api_fl"] = st.number_input(\n                        "Filtrate at 30 min (mL)",\n                        min_value=0.0,\n                        step=1.0,\n                        value=float(qc.get("api_fl", 0.0)),\n'), (b'                with col3:\n                    fw_key = f"_qc_fw_{get_slurry_key(slurry, \'in\')}_{load_sig}"\n                    qc["free_water"] = st.number_input(\n                        "Free Water Collected (90\xc2\xb0 angle) (ml)",\n                        min_value=0.0,\n                        step=0.1,\n                        value=float(qc.get("free_water", 0.0)),\n', b'                with col3:\n                    fw_key = f"_qc_fw_{get_slurry_key(slurry, \'in\')}_{load_sig}"\n                    qc["free_water"] = st.number_input(\n                        "Free water collected (90\xc2\xb0 angle) (mL)",\n                        min_value=0.0,\n                        step=0.1,\n                        value=float(qc.get("free_water", 0.0)),\n'), (b'                    if fw45_key not in st.session_state:\n                        st.session_state[fw45_key] = float(qc["free_water_45"]) if qc["free_water_45"] is not None else None\n                    qc["free_water_45"] = st.number_input(\n                        "Free Water Collected (45\xc2\xb0 angle) (ml)",\n                        min_value=0.0, step=0.1, value=None, key=fw45_key,\n                        on_change=_commit_lab_qc, args=(slurry, "free_water_45", fw45_key)\n                    )\n', b'                    if fw45_key not in st.session_state:\n                        st.session_state[fw45_key] = float(qc["free_water_45"]) if qc["free_water_45"] is not None else None\n                    qc["free_water_45"] = st.number_input(\n                        "Free water collected (45\xc2\xb0 angle) (mL)",\n                        min_value=0.0, step=0.1, value=None, key=fw45_key,\n                        on_change=_commit_lab_qc, args=(slurry, "free_water_45", fw45_key)\n                    )\n')), 'phase_9_centralizer.py': ((b'\n\ndef _render_custom_manager(config):\n    with st.expander("Project Custom Centralizers (maximum 5)"):\n        saved = {p["custom_id"]: p for p in config["custom_products"]}\n        st.caption(f"{len(saved)} of 5 Custom Centralizers saved.")\n        choice = st.selectbox("Custom product to manage", [None, *saved],\n            format_func=lambda value: "Add new Custom Centralizer" if value is None else f"{saved[value][\'identification\']} [{value}]",\n            key="_centralizer_custom_choice")\n', b'\n\ndef _render_custom_manager(config):\n    with st.expander("Project custom centralizers (maximum 5)"):\n        saved = {p["custom_id"]: p for p in config["custom_products"]}\n        st.caption(f"{len(saved)} of 5 custom centralizers saved.")\n        choice = st.selectbox("Custom product to manage", [None, *saved],\n            format_func=lambda value: "Add new Custom Centralizer" if value is None else f"{saved[value][\'identification\']} [{value}]",\n            key="_centralizer_custom_choice")\n'), (b'                    st.rerun()\n                except ValueError as exc:\n                    st.error(str(exc))\n        if choice is not None and st.button("Delete Custom Centralizer", key="_centralizer_delete_custom"):\n            delete_custom_product(st.session_state, choice)\n            st.session_state.pop("_centralizer_custom_choice", None)\n            st.rerun()\n', b'                    st.rerun()\n                except ValueError as exc:\n                    st.error(str(exc))\n        if choice is not None and st.button("Delete custom centralizer", key="_centralizer_delete_custom"):\n            delete_custom_product(st.session_state, choice)\n            st.session_state.pop("_centralizer_custom_choice", None)\n            st.rerun()\n'), (b'                st.write({label:p[field] for label,field in (("Manufacturer","manufacturer"),\n                    ("Starting Force (lbf)","starting_force_lbf"), ("Running Force (lbf)","running_force_lbf"),\n                    ("Max OD (in)","max_od_in"), ("Min OD (in)","min_od_in"))})\n        st.button(f"Delete Zone {index + 1}", key=f"{prefix}_delete", on_click=_zones_action, args=("delete", index))\n    st.button("Add Zone", key="_centralizer_add_zone", on_click=_zones_action, args=("add",))\n    st.button("Auto-Populate Zones", key="_centralizer_auto_zones", on_click=_zones_action, args=("auto",),\n              disabled=not geometry_ready or config["placement_mode"] != "optimize",\n              help="Drafts zones for Optimize from measured Hardware. Products remain unselected.")\n\n', b'                st.write({label:p[field] for label,field in (("Manufacturer","manufacturer"),\n                    ("Starting Force (lbf)","starting_force_lbf"), ("Running Force (lbf)","running_force_lbf"),\n                    ("Max OD (in)","max_od_in"), ("Min OD (in)","min_od_in"))})\n        st.button(f"Delete zone {index + 1}", key=f"{prefix}_delete", on_click=_zones_action, args=("delete", index))\n    st.button("Add zone", key="_centralizer_add_zone", on_click=_zones_action, args=("add",))\n    st.button("Auto-populate zones", key="_centralizer_auto_zones", on_click=_zones_action, args=("auto",),\n              disabled=not geometry_ready or config["placement_mode"] != "optimize",\n              help="Drafts zones for Optimize from measured Hardware. Products remain unselected.")\n\n'), (b'    geometry_ready = False\n    try:\n        top, shoe, pipe_size, _ = adapter.geometry_for_zones(st.session_state)\n        st.markdown(f"Active Centralizer string: {top:g}\xe2\x80\x93{shoe:g} m MD")\n        candidates = product_candidates(products, config["custom_products"], pipe_size)\n        geometry_ready = True\n    except (ValueError, TypeError, KeyError, OverflowError) as exc:\n', b'    geometry_ready = False\n    try:\n        top, shoe, pipe_size, _ = adapter.geometry_for_zones(st.session_state)\n        st.markdown(f"Active centralizer string: {top:g}\xe2\x80\x93{shoe:g} m MD")\n        candidates = product_candidates(products, config["custom_products"], pipe_size)\n        geometry_ready = True\n    except (ValueError, TypeError, KeyError, OverflowError) as exc:\n'), (b'    if config["physics_mode"] == "dynamic":\n        st.markdown("Mud PV/YP: Phase II & III. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")\n        st.markdown("Selected Spacer Ahead/Behind RPM and Gel are entered once in Phase VII Lab Report.")\n    if st.button("Execute Centralizer", type="primary", key="_centralizer_execute"):\n        try:\n            with st.spinner("Calculating centralizer placement\xe2\x80\xa6"):\n                execute(st.session_state, products)\n', b'    if config["physics_mode"] == "dynamic":\n        st.markdown("Mud PV/YP: Phase II & III. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")\n        st.markdown("Selected Spacer Ahead/Behind RPM and Gel are entered once in Phase VII Lab Report.")\n    if st.button("Execute centralizer", type="primary", key="_centralizer_execute"):\n        try:\n            with st.spinner("Calculating centralizer placement\xe2\x80\xa6"):\n                execute(st.session_state, products)\n'), (b'                         "Count": zone["count"], "Spacing (m)": zone["spacing_m"],\n                         "Min Standoff (%)": None if measured is None else measured * 100, "Status": status})\n        st.dataframe(pd.DataFrame(rows), hide_index=True,\n                     column_config={"Status": st.column_config.TextColumn(help=(\n                         "Optimize assesses the target during the engine\'s placement search. "\n                         "Minimum standoff comes from the final whole-string profile."))})\n        if any(row["Status"] == "Target missed" for row in rows):\n', b'                         "Count": zone["count"], "Spacing (m)": zone["spacing_m"],\n                         "Min Standoff (%)": None if measured is None else measured * 100, "Status": status})\n        st.dataframe(pd.DataFrame(rows), hide_index=True,\n                     column_config={**{column: st.column_config.Column(alignment="center")\n                                       for column in ("Zone #", "Computed Density", "Count", "Spacing (m)", "Min Standoff (%)")},\n                                    "Status": st.column_config.TextColumn(alignment="center", help=(\n                         "Optimize assesses the target during the engine\'s placement search. "\n                         "Minimum standoff comes from the final whole-string profile."))})\n        if any(row["Status"] == "Target missed" for row in rows):\n')), 'phase_10_procedure.py': ((b'            st.selectbox(label, options, format_func=(lambda token: tokens[token]["label"] if token else "Not specified")\n                         if tokens is not None else str, **args)\n\n    with st.expander("Executive Summary reference details (optional)"):\n        st.markdown("Report wording only. Volumes, densities, targets and slurry intervals remain engineering inputs in their existing phases.")\n        widget("placement_context_rows", "Placement context rows", config, tokens=rows, multiple=True)\n        if "SQUEEZE" in job_type:\n', b'            st.selectbox(label, options, format_func=(lambda token: tokens[token]["label"] if token else "Not specified")\n                         if tokens is not None else str, **args)\n\n    with st.expander("Executive summary reference details (optional)"):\n        st.markdown("Report wording only. Volumes, densities, targets and slurry intervals remain engineering inputs in their existing phases.")\n        widget("placement_context_rows", "Placement context rows", config, tokens=rows, multiple=True)\n        if "SQUEEZE" in job_type:\n'), (b'        st.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II/III and the slurry tops in Phase V.")\n    st.subheader("1. Executive summary (proposal preamble)")\n    _render_report_editor("exec_summary_text", specs["exec_summary_text"],\n                          "Executive Summary Text (Official NIDC Format):", 240,\n                          f"_exec_summary_editor_area_{load_sig}", "Auto-Regenerate Executive Summary")\n    st.markdown("---")\n    st.subheader("2. Rig execution procedure")\n    _render_report_editor("procedure_text", specs["procedure_text"],\n                          "Execution Instructions (Official Company Format):", 400,\n                          f"_proc_editor_area_{load_sig}", "Auto-Regenerate Procedure")\n    st.markdown("---")\n\n', b'        st.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II/III and the slurry tops in Phase V.")\n    st.subheader("1. Executive summary (proposal preamble)")\n    _render_report_editor("exec_summary_text", specs["exec_summary_text"],\n                          "Executive summary text (official NIDC format):", 240,\n                          f"_exec_summary_editor_area_{load_sig}", "Auto-Regenerate Executive Summary")\n    st.markdown("---")\n    st.subheader("2. Rig execution procedure")\n    _render_report_editor("procedure_text", specs["procedure_text"],\n                          "Execution instructions (official company format):", 400,\n                          f"_proc_editor_area_{load_sig}", "Auto-Regenerate Procedure")\n    st.markdown("---")\n\n'), (b'        with col_down:\n            if "_compiled_doc_bytes" in st.session_state:\n                st.download_button(\n                    label="Download Final Document (.docx)",\n                    data=st.session_state["_compiled_doc_bytes"],\n                    file_name=st.session_state["_compiled_doc_filename"],\n                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",\n', b'        with col_down:\n            if "_compiled_doc_bytes" in st.session_state:\n                st.download_button(\n                    label="Download final document (.docx)",\n                    data=st.session_state["_compiled_doc_bytes"],\n                    file_name=st.session_state["_compiled_doc_filename"],\n                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",\n')), 'formation_pressure_ui.py': ((b'\ndef render_formation_inputs(state, commit_basic):\n    """Native row widgets enforce endpoint/TVD locking before any edit occurs."""\n    st.subheader(\'Formation Pressure\')\n    config = state.get(\'formation_pressure_config\', {\'mode\': \'basic\', \'profile\': []})\n    load = str(state.get(\'last_loaded_hash\', \'new\'))\n    mode_key = f\'_formation_mode_{load}\'\n', b'\ndef render_formation_inputs(state, commit_basic):\n    """Native row widgets enforce endpoint/TVD locking before any edit occurs."""\n    st.subheader(\'Formation pressure\')\n    config = state.get(\'formation_pressure_config\', {\'mode\': \'basic\', \'profile\': []})\n    load = str(state.get(\'last_loaded_hash\', \'new\'))\n    mode_key = f\'_formation_mode_{load}\'\n'), (b'\ndef render_static_security(state):\n    """Both phases use one current B-1 preparation and format its records only."""\n    st.subheader(\'Static Well Security\')\n    if state.get(\'job_type\') in (\'CMT PLUG\', \'CMT SQUEEZE\', \'CMT PLUG WITH CT\'):\n        st.info(\'Static Well Security: Not applicable for Plug/Squeeze.\')\n        return\n', b'\ndef render_static_security(state):\n    """Both phases use one current B-1 preparation and format its records only."""\n    st.subheader(\'Static well security\')\n    if state.get(\'job_type\') in (\'CMT PLUG\', \'CMT SQUEEZE\', \'CMT PLUG WITH CT\'):\n        st.info(\'Static Well Security: Not applicable for Plug/Squeeze.\')\n        return\n'), (b'        st.caption(\'Crossings / boundary contacts\')\n        st.dataframe(pd.DataFrame([{\'Boundary\': row[\'boundary\'], \'MD (m)\': f"{row[\'md_m\']:.1f}",\n            \'TVD (m)\': f"{row[\'tvd_m\']:.1f}", \'Pressure (psi)\': f"{row[\'pressure_psi\']:.0f}"}\n            for row in security[\'crossings\']]), hide_index=True)\n', b'        st.caption(\'Crossings / boundary contacts\')\n        st.dataframe(pd.DataFrame([{\'Boundary\': row[\'boundary\'], \'MD (m)\': f"{row[\'md_m\']:.1f}",\n            \'TVD (m)\': f"{row[\'tvd_m\']:.1f}", \'Pressure (psi)\': f"{row[\'pressure_psi\']:.0f}"}\n            for row in security[\'crossings\']]), hide_index=True,\n                     column_config={column: st.column_config.Column(alignment="left" if column == "Boundary" else "center")\n                                    for column in ("Boundary", "MD (m)", "TVD (m)", "Pressure (psi)")})\n'))}


def before_b7_professional(source, filename):
    source = before_b8_alignment(source, filename)
    pairs = B7_PROFESSIONAL_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1
        source = source.replace(after, before, 1)
    return source


def assert_b7_exact(source, filename):
    for before, after in B7_PROFESSIONAL_PAIRS[filename]:
        assert source.count(after) == 1
    assert before_b7_professional(source, filename) == subprocess.check_output(
        ['git', 'show', 'a6f15c6036566843bf184e9246e43839418ad1ca:' + filename])


B6_VISUAL_PAIRS = {'main.py': ((b'page_title="Cementing Report Engine"', b'page_title="Cementing Design Program"'), (b'    leave_document_control()\n\nif app_mode == "Phase I: Document Control":', b'    leave_document_control()\n\n_app_header_slot = st.container()\n\nif app_mode == "Phase I: Document Control":'), (b'st.title("Cementing Engineering Report Automation")\n\n# FIX (requested): persistent summary bar \xe2\x80\x94 visible from every phase, not\n# just Phase I \xe2\x80\x94 so it\'s always obvious which well/job the open session\n# belongs to. Most useful when working through several wells back-to-back\n# in the same browser tab, where it\'s otherwise easy to lose track of\n# whether you\'re still looking at the well you think you are.\n_summary_well = str(st.session_state.get("well_name", "")).strip() or "Untitled Well"\n_summary_job = str(st.session_state.get("job_type", "")).strip() or "Job Type not set"\nst.caption(f"\xf0\x9f\x93\x8d **{_summary_well}** \xe2\x80\x94 {_summary_job}")\n\nst.markdown("---")\n\n', b'_app_header_slot.title("Cementing Design Program")\n\n# FIX (requested): persistent summary bar \xe2\x80\x94 visible from every phase, not\n# just Phase I \xe2\x80\x94 so it\'s always obvious which well/job the open session\n# belongs to. Most useful when working through several wells back-to-back\n# in the same browser tab, where it\'s otherwise easy to lose track of\n# whether you\'re still looking at the well you think you are.\n_summary_well = str(st.session_state.get("well_name", "")).strip() or "Untitled Well"\n_summary_job = str(st.session_state.get("job_type", "")).strip() or "Job Type not set"\n_app_header_slot.caption(f"\xf0\x9f\x93\x8d **{_summary_well}** \xe2\x80\x94 {_summary_job}")\n\n_app_header_slot.markdown("---")\n\n'), (b'    level = _phase_status.get(key, {}).get("level", "empty")\n    if level == "warning" and key in ("phase2_3", "phase9") and _navigation_sources_not_started(st.session_state):\n', b'    level = _phase_status.get(key, {}).get("level", "empty")\n    if (key == "phase9" and level == "ok"\n            and _phase_status.get(key, {}).get("message", "").startswith("Not applicable (")):\n        return "\xe2\x9e\x96 Not applicable"\n    if level == "warning" and key in ("phase2_3", "phase9") and _navigation_sources_not_started(st.session_state):\n')), 'phase_4_fluids.py': ((b'        with col4:\n            st.info(f"Duration:\\n\\n**{duration_str}** (hr:mm)")\n        with col5:\n            st.success(f"Cumulative time:\\n\\n**{cumul_str}** (hr:mm)")', b'        with col4:\n            if duration_str == "INVALID RATE":\n                st.error("Duration:\\n\\n**INVALID RATE**")\n            else:\n                st.info(f"Duration:\\n\\n**{duration_str}** (hr:mm)")\n        with col5:\n            if not cumulative_time_valid:\n                st.error("Cumulative time:\\n\\n**INVALID RATE**")\n            else:\n                st.info(f"Cumulative time:\\n\\n**{cumul_str}** (hr:mm)")'),), 'phase_6_spacer.py': ((b'            st.success(f"**Water Volume Required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")\n', b'            st.info(f"**Water Volume Required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")\n'), (b'                st.success(f"**Chemical Wash Amount:**\\n\\n**{wash_amt:.1f}** gal")\n', b'                st.info(f"**Chemical Wash Amount:**\\n\\n**{wash_amt:.1f}** gal")\n'), (b'                st.success(f"**NaCl Amount:**\\n\\n**{nacl_amt:.1f}** lb")\n', b'                st.info(f"**NaCl Amount:**\\n\\n**{nacl_amt:.1f}** lb")\n'), (b'                st.success(f"**NaCl:** {nacl_amt:.1f} lb")\n', b'                st.info(f"**NaCl:** {nacl_amt:.1f} lb")\n'), (b'                st.success(f"**Wash:** {wash_amt:.1f} gal")\n', b'                st.info(f"**Wash:** {wash_amt:.1f} gal")\n'), (b'st.subheader("Spacer Formulation")', b'st.subheader("Spacer formulation")')), 'phase_7_lab.py': ((b'                st.success(f"{title} result: {payload[test][\'result\']} psi")\n', b'                st.info(f"{title} result: {payload[test][\'result\']} psi")\n'), (b'                    st.success(f"**API FL (St. 2x):** {calc_fl:.1f} mL/30 min")\n', b'                    st.info(f"**API FL (St. 2x):** {calc_fl:.1f} mL/30 min")\n'), (b'                    st.success(f"**FW:** {qc[\'free_water\']:.1f} mL / 250 mL")\n', b'                    st.info(f"**FW:** {qc[\'free_water\']:.1f} mL / 250 mL")\n'), (b'st.markdown("#### Thickening Time Test")', b'st.markdown("#### Thickening time test")')), 'phase_5_cement.py': ((b'                c_met2.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT")\n', b'                c_met2.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n'), (b'                    st.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT")\n', b'                    st.metric("Total Sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n'), (b'c_fluid.metric("Mix. Fluid",', b'c_fluid.metric("Mix fluid",')), 'phase_9_centralizer.py': ((b'st.info("Needs Review: Execute the current Centralizer design. Saved projects require a fresh execution after load.")', b'st.info("Needs review: Execute the current Centralizer design. Saved projects require a fresh execution after load.")'),), 'phase_10_procedure.py': ((b'            line = f"{\'\xe2\x9c\x85\' if v[\'level\'] == \'ok\' else (\'\xe2\x9a\xa0\xef\xb8\x8f\' if v[\'level\'] == \'warning\' else \'\xe2\x9a\xaa\')} **Phase {name}** \xe2\x80\x94 {v[\'message\']}"\n', b'            line = f"{\'\xe2\x9e\x96\' if (key == \'phase9\' and v[\'level\'] == \'ok\' and v[\'message\'].startswith(\'Not applicable (\')) else (\'\xe2\x9c\x85\' if v[\'level\'] == \'ok\' else (\'\xe2\x9a\xa0\xef\xb8\x8f\' if v[\'level\'] == \'warning\' else \'\xe2\x9a\xaa\'))} **Phase {name}** \xe2\x80\x94 {v[\'message\']}"\n'),)}

def before_b6_visual(source, filename):
    source = before_b7_professional(source, filename)
    pairs = B6_VISUAL_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


B5_DIMENSION_PAIRS = {'phase_10_procedure.py': ((b'    _render_report_editor("procedure_text", specs["procedure_text"],\n                          "Execution Instructions (Official Company Format):", 380,\n                          f"_proc_editor_area_{load_sig}", "Auto-Regenerate Procedure")', b'    _render_report_editor("procedure_text", specs["procedure_text"],\n                          "Execution Instructions (Official Company Format):", 400,\n                          f"_proc_editor_area_{load_sig}", "Auto-Regenerate Procedure")'),)}

def before_b5_dimensions(source, filename):
    source = before_b6_visual(source, filename)
    pairs = B5_DIMENSION_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


EDITORIAL_B4_DISPLAY_PAIRS = {'phase_2_3_well_data.py': ((b'    st.subheader("1. Tubular and Casing Hardware")\r\n', b'    st.subheader("Tubular and casing hardware")\r\n'), (b'    st.markdown("**Guide:** Double-click a cell to edit it. For **Open Hole Size**, Weight is automatically set to zero and ID is used as Bit Size.")\n', b'    st.markdown("Double-click a cell to edit it. For **Open Hole Size**, Weight is automatically set to zero and ID is used as Bit Size.")\n'), (b'    st.subheader("Cement Placement Reference")\n', b'    st.subheader("Cement placement reference")\n'), (b'    st.subheader("2. Drilling Fluid Data")\r\n', b'    st.subheader("Drilling fluid data")\r\n'), (b'            st.markdown(f"\xe2\x86\xb3 Used in calculations as: **{_eff_pv:.1f} cp**" + (" (mean of range)" if any(c in st.session_state["plastic_viscosity"] for c in "-/") else ""))\n', b'            st.markdown(f"\xe2\x86\xb3 Used in calculations: **{_eff_pv:.1f} cP**" + (" (mean of range)" if any(c in st.session_state["plastic_viscosity"] for c in "-/") else ""))\n'), (b'            st.markdown(f"\xe2\x86\xb3 Used in calculations as: **{_eff_yp:.1f} lb/100ft\xc2\xb2**" + (" (mean of range)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n', b'            st.markdown(f"\xe2\x86\xb3 Used in calculations: **{_eff_yp:.1f} lb/100ft\xc2\xb2**" + (" (mean of range)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n'), (b'    st.subheader("3. Geothermal Temperature Profile")\n', b'    st.subheader("Geothermal temperature profile")\n')), 'phase_4_fluids.py': ((b'    st.markdown("Configure the fluid sequence. **Displacement Fluid density is sourced from Phase II.**")\n', b'    st.markdown("**Displacement Fluid density is sourced from Phase II & III.**")\n'), (b'    st.subheader("1. Fluid Selection Checklist")\n', b'    st.subheader("Fluid selection")\n'), (b'    st.subheader("2. Operational Parameters (Volume, Density, Rate)")\n', b'    st.subheader("Pumping parameters")\n'), (b'                    st.markdown(f"\xe2\x86\xb3 Used in calculations as: **{disp_effective_density:.1f} pcf**" + (" (mean of range)" if any(c in p["density"] for c in "-/") else ""))\n', b'                    st.markdown(f"\xe2\x86\xb3 Used in calculations: **{disp_effective_density:.1f} pcf**" + (" (mean of range)" if any(c in p["density"] for c in "-/") else ""))\n'), (b'            st.success(f"Cumul. Time:\\n\\n**{cumul_str}** (hr:mm)")\n', b'            st.success(f"Cumulative time:\\n\\n**{cumul_str}** (hr:mm)")\n'))}

def before_editorial_b4_display(source, filename):
    source = before_b6_visual(source, filename)
    pairs = EDITORIAL_B4_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


EDITORIAL_B3_DISPLAY_PAIRS = {'phase_1_doc_control.py': ((b'st.markdown("Enter the operational metadata for the cementing program in accordance with NIDC standards.")', b'st.markdown("Enter program metadata in accordance with NIDC standards.")'), (b'st.subheader("Approval & Revision")', b'st.subheader("Approval & revision")')), 'main.py': ((b'st.markdown("Download the current project file below, or close this dialog to continue editing.")', b'st.markdown("Download the current project file, or close this dialog to continue editing.")'), (b'_project_manager_slot.caption("Prepare a project download above, then download the file to save your changes.")', b'_project_manager_slot.caption("Prepare, then download the project file to save your changes.")')), 'phase_10_procedure.py': ((b'st.markdown("Review the official executive summary and execution instructions, then export the complete engineering report to Word.")', b'st.markdown("Review the official executive summary and execution instructions, then build and download the complete Word report.")'), (b'st.subheader("1. Executive Summary (Proposal Preamble)")', b'st.subheader("1. Executive summary (proposal preamble)")'), (b'st.subheader("2. Rig Execution Procedure")', b'st.subheader("2. Rig execution procedure")'), (b'st.subheader("3. Logistics & Material Summary")', b'st.subheader("3. Logistics & material summary")'), (b'st.subheader("4. Document Generation (.docx)")', b'st.subheader("4. Word export (.docx)")'), (b'st.markdown("Build the Word document from all project phases, tables, the executive summary, and notes using the existing report template.")', b'st.markdown("The report uses the existing template and includes all project phases, tables, the executive summary and notes.")'))}

def before_editorial_b3_display(source, filename):
    source = before_b6_visual(source, filename)
    source = before_b5_dimensions(source, filename)
    pairs = EDITORIAL_B3_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


EDITORIAL_B2_DISPLAY_PAIRS = {'phase_7_lab.py': ((b'st.markdown("#### 1. Blend & Additives (API Lab Basis - 600 mL Cup)")', b'st.markdown("#### Blend & additives (API lab basis \xe2\x80\x94 600 mL cup)")'), (b'st.markdown("#### Test Basic Data \xe2\x80\x94 Well References")', b'st.markdown("#### Well references")'), (b'st.markdown("#### 2. QC & Core Lab Results")', b'st.markdown("#### QC & core lab results")'), (b'st.success(f"**API FL (St. 2x):** {calc_fl:.1f} ml/30min")', b'st.success(f"**API FL (St. 2x):** {calc_fl:.1f} mL/30 min")'), (b'st.success(f"**FW:** {qc[\'free_water\']:.1f} ml / 250ml")', b'st.success(f"**FW:** {qc[\'free_water\']:.1f} mL / 250 mL")')), 'phase_9_centralizer.py': ((b'st.markdown("Mud PV/YP: Phase II. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")', b'st.markdown("Mud PV/YP: Phase II & III. Cement/Scavenger/Diesel/Spacer/Pre Flush: Phase VII BHCT \xe2\x80\x94 Ramp-Down. Pump rate: Phase IV Displacement Fluid.")'),)}

def before_editorial_b2_display(source, filename):
    source = before_b6_visual(source, filename)
    pairs = EDITORIAL_B2_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


def before_typo02c_display(source, filename):
    source = before_b6_visual(source, filename)
    source = before_editorial_b3_display(source, filename)
    source = before_editorial_b2_display(source, filename)
    pairs = TYPO02C_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == TYPO02C_PARENT_PINS[filename]
    return source


def assert_typo02c_current_display(source, filename):
    for before, after in TYPO02C_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    return before_typo02c_display(source, filename)


@pytest.mark.parametrize("filename", tuple(TYPO02C_PARENT_PINS))
def test_typo02c_exact_parent_ast_and_word_output_code_unchanged(filename):
    import ast
    source = before_editorial_b3_display(before_editorial_b2_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename), filename)
    parent = subprocess.check_output(["git", "show", "15a9cce23dd9991b434d77e2e2b4aba18ecfc808:" + filename])
    assert assert_typo02c_current_display(source, filename) == parent
    old, new = ast.parse(parent), ast.parse(source)
    left = [n for n in ast.walk(old) if isinstance(n, ast.Call)]
    right = [n for n in ast.walk(new) if isinstance(n, ast.Call)]
    assert len(left) == len(right)
    changes = 0
    for a, b in zip(left, right):
        if ast.dump(a) != ast.dump(b):
            index = 0 if filename == "phase_9_centralizer.py" else 1
            b.args[index] = a.args[index]
            assert ast.dump(a) == ast.dump(b)
            changes += 1
    assert changes == 5 and ast.dump(old) == ast.dump(new)
    for other in ("phase_4_fluids.py", "phase_5_cement.py", "phase_6_spacer.py", "phase_7_lab.py"):
        data = before_editorial_b2_display(ux_b1_historical_source(other), other)
        assert before_typo02c_display(data, other) == data


@pytest.mark.parametrize("filename,index", [(f,i) for f,pairs in TYPO02C_DISPLAY_PAIRS.items() for i in range(len(pairs))])
def test_typo02c_every_site_rejects_changed_missing_duplicate_relocation_and_extra(filename,index):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename); before,after = TYPO02C_DISPLAY_PAIRS[filename][index]
    for bad in (source.replace(after,before,1),source.replace(after,b"!"+after[1:],1),source+after,source.replace(after,b"",1)+after,source+b"\n# unauthorized\n"):
        assert bad != source
        with pytest.raises(AssertionError):assert_typo02c_current_display(bad, filename)


@pytest.mark.parametrize("filename,old,new", [
    ("phase_9_centralizer.py", b"key=key", b"key='forged'"),
    ("phase_9_centralizer.py", b"on_change=_commit", b"on_change=None"),
    ("phase_9_centralizer.py", b"[None, *choices]", b"[None]"),
    ("phase_9_centralizer.py", b"Top MD (m)", b"Top MD (ft)"),
    ("phase_10_procedure.py", b'if "LNR" in job_type:', b"if False:"),
    ("phase_10_procedure.py", b"def generate_executive_summary(", b"def forged_generate_executive_summary("),
    ("phase_10_procedure.py", b"on_change=_commit_summary_metadata", b"on_change=None"),
])
def test_typo02c_keys_callbacks_conditions_units_and_report_code_locked(filename,old,new):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename); assert old in source
    bad = source.replace(old,new,1)
    with pytest.raises(AssertionError):assert_typo02c_current_display(bad, filename)


EDITORIAL_B1_DISPLAY_PAIRS = {'phase_5_cement.py': ((b'            st.markdown("**Name Guide:** Select a listed commercial brand to set Material Type and Physical State automatically. For an unlisted material, select **\'Other (Custom)\'**, then enter Material Type and Physical State.")\n            st.markdown("For a recognized brand in Name, Material Type and Physical State are fixed by the material catalog. Manual edits to these fields are reset to catalog values on the next edit. To enter different values, select **\'Other (Custom)\'** in Name first.")\n', b'            st.markdown("**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.")\n            st.markdown("For an unlisted material, select **\'Other (Custom)\'** in Name and enter both fields.")\n'),), 'phase_6_spacer.py': ((b'                st.success(f"**NaCl Amount:**\\n\\n**{nacl_amt:.1f}** lbs")\n', b'                st.success(f"**NaCl Amount:**\\n\\n**{nacl_amt:.1f}** lb")\n'), (b'                st.success(f"**NaCl:** {nacl_amt:.1f} lbs")\n', b'                st.success(f"**NaCl:** {nacl_amt:.1f} lb")\n'))}

def before_editorial_b1_display(source, filename):
    source = before_b6_visual(source, filename)
    pairs = EDITORIAL_B1_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source  # Genuine immutable historical layers remain admissible.
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    return source


def before_typo02b_display(source, filename):
    source = before_b6_visual(source, filename)
    source = before_editorial_b4_display(source, filename)
    source = before_editorial_b1_display(source, filename)
    pairs = TYPO02B_DISPLAY_PAIRS.get(filename, ())
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == TYPO02B_PARENT_PINS[filename]
    return source


def assert_typo02b_current_display(source, filename):
    for before, after in TYPO02B_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    return before_typo02b_display(source, filename)


@pytest.mark.parametrize("filename", tuple(TYPO02B_PARENT_PINS))
def test_typo02b_strict_current_restores_immutable_parent_and_call_structure(filename):
    import ast
    source=before_editorial_b4_display(before_editorial_b1_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename), filename)
    original=subprocess.check_output(["git","show","dc7502cebba2e4f1b53f2146acfbfb0b06f5e097:"+filename])
    assert assert_typo02b_current_display(source, filename)==original
    assert hashlib.sha256(original).hexdigest()==TYPO02B_PARENT_PINS[filename]
    old,new=ast.parse(original),ast.parse(source)
    calls_a=[n for n in ast.walk(old) if isinstance(n,ast.Call)]
    calls_b=[n for n in ast.walk(new) if isinstance(n,ast.Call)]
    assert len(calls_a)==len(calls_b)
    changed=0
    for a,b in zip(calls_a,calls_b):
        if ast.dump(a)!=ast.dump(b):
            assert a.args and b.args
            b.args[0]=a.args[0];assert ast.dump(a)==ast.dump(b);changed+=1
    if filename=="phase_6_spacer.py":
        for key in ("tank_name","dead_vol"):
            a=next(n for n in ast.walk(old) if isinstance(n,ast.Tuple) and len(n.elts)==2 and isinstance(n.elts[0],ast.Constant) and n.elts[0].value==key and isinstance(n.elts[1],ast.Constant) and n.elts[1].value.endswith(" - Spacer"))
            b=next(n for n in ast.walk(new) if isinstance(n,ast.Tuple) and len(n.elts)==2 and isinstance(n.elts[0],ast.Constant) and n.elts[0].value==key and isinstance(n.elts[1],ast.Constant) and n.elts[1].value==a.elts[1].value.removesuffix(" - Spacer"))
            b.elts[1]=a.elts[1];changed+=1
    assert changed=={"phase_4_fluids.py":7,"phase_5_cement.py":12,"phase_6_spacer.py":3}[filename]
    assert ast.dump(old)==ast.dump(new)


@pytest.mark.parametrize("filename,index",[(f,i) for f,ps in TYPO02B_DISPLAY_PAIRS.items() for i in range(len(ps))])
def test_typo02b_each_site_rejects_changed_missing_duplicate_relocated_and_extra(filename,index):
    source=before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename);before,after=TYPO02B_DISPLAY_PAIRS[filename][index]
    for bad in (source.replace(after,b"!"+after[1:],1),source.replace(after,before,1),source+after,source.replace(after,b"",1)+after,source+b"\n# unauthorized\n"):
        assert bad!=source
        with pytest.raises(AssertionError):assert_typo02b_current_display(bad, filename)
    with pytest.raises(AssertionError):assert_typo02b_current_display(before_typo02b_display(source,filename),filename)


def before_typo02a_display(source, filename="phase_7_lab.py"):
    source = before_b6_visual(source, filename)
    source = before_editorial_b2_display(source, filename)
    if filename != "phase_7_lab.py" or not any(after in source for before, after in TYPO02A_LABEL_PAIRS):
        return source
    for before, after in TYPO02A_LABEL_PAIRS:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == TYPO02A_PARENT_SHA256
    return source


def assert_typo02a_current_display(source):
    for before, after in TYPO02A_LABEL_PAIRS:
        assert source.count(after) == 1 and source.count(before) == 0
    return before_typo02a_display(source)


def test_typo02a_fourteen_labels_restore_fixed_parent_and_all_other_ast_bytes():
    import ast
    source = before_editorial_b2_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py")
    parent = before_typo02a_display(source)
    git_parent = subprocess.check_output(["git", "show", "9fa68d490ee7d62c4ca31354927e65c8d620393c:phase_7_lab.py"])
    assert before_typo02ar_repair(parent) == git_parent
    assert assert_typo02a_current_display(source) == parent
    assert hashlib.sha256(parent).hexdigest() == TYPO02A_PARENT_SHA256
    old, new = ast.parse(parent), ast.parse(source)
    a = [n for n in ast.walk(old) if isinstance(n, ast.Call)]
    b = [n for n in ast.walk(new) if isinstance(n, ast.Call)]
    assert len(a) == len(b)
    changed = 0
    for left, right in zip(a,b):
        if ast.dump(left) != ast.dump(right):
            assert left.args and right.args
            right.args[0] = left.args[0]
            assert ast.dump(left) == ast.dump(right)
            changed += 1
    assert changed == 14
    assert ast.dump(old) == ast.dump(new)


@pytest.mark.parametrize("fragment", range(14))
def test_typo02a_current_rejects_each_changed_missing_duplicate_or_relocated_label(fragment):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py")
    before, after = TYPO02A_LABEL_PAIRS[fragment]
    for bad in (source.replace(after, b"!" + after[1:], 1),
                source.replace(after,before,1),source+after,
                source.replace(after,b"",1)+after):
        assert bad != source
        with pytest.raises(AssertionError):assert_typo02a_current_display(bad)


@pytest.mark.parametrize("old,new", [(b"key=key",b"key='forged'"),
    (b"on_change=_commit_rheology",b"on_change=None"),
    (b"args=(slurry, dataset",b"args=('forged', dataset"),
    (b"Measured lbf/100 ft",b"Measured Pa/100 ft"),
    (b'if not row.get("selected", False):',b'if False:')])
def test_typo02a_rejects_nonlabel_key_callback_args_units_conditions(old,new):
    source=before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py");assert old in source
    for bad in (source.replace(old,new,1),source+b"\n# unrelated\n"):
        assert bad != source
        with pytest.raises(AssertionError):assert_typo02a_current_display(bad)
    with pytest.raises(AssertionError):assert_typo02a_current_display(before_typo02a_display(source))


def before_typo02ar_repair(source, filename="phase_7_lab.py"):
    source = before_b6_visual(source, filename)
    if filename == "phase_7_lab.py" and any(after in source for before, after in TYPO02AR_REPAIR_PAIRS):
        for before, after in TYPO02AR_REPAIR_PAIRS:
            assert source.count(after) == 1
            source = source.replace(after, before, 1)
        assert hashlib.sha256(source).hexdigest() == TYPO02AR_PARENT_SHA256
    return source


def test_typo02ar_repair_inverse_restores_fixed_git_parent():
    source = before_typo02a_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"))
    assert source.count(TYPO02AR_NEW) == 1
    parent = subprocess.check_output(["git", "show", "9fa68d490ee7d62c4ca31354927e65c8d620393c:phase_7_lab.py"])
    assert before_typo02ar_repair(source) == parent


def before_typo01a_display(source, filename):
    source = before_b6_visual(source, filename)
    source = before_typo02c_display(source, filename)
    source = before_typo02b_display(source, filename)
    source = before_typo02ar_repair(before_typo02a_display(source, filename), filename)
    pairs = TYPO01A_DISPLAY_PAIRS.get(filename, ())
    # Genuine historical inputs contain none of the new fragments. Their older
    # fixed whole-file assertions still validate them; current-source checks below
    # independently require every new fragment.
    if not any(after in source for before, after in pairs):
        return source
    for before, after in pairs:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == TYPO01A_MAIN_PINS[filename]
    return source


def assert_typo01a_current_display(source, filename):
    source = before_typo02c_display(source, filename)
    for before, after in TYPO01A_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    assert hashlib.sha256(before_typo01a_display(source, filename)).hexdigest() == TYPO01A_MAIN_PINS[filename]


@pytest.mark.parametrize("filename", tuple(TYPO01A_MAIN_PINS))
def test_typo01a_exact_inverse_restores_approved_main_and_call_structure(filename):
    import ast
    current = before_typo02ar_repair(before_typo02a_display(before_typo02b_display(before_typo02c_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename), filename), filename), filename)
    original = subprocess.check_output(["git", "show", "eb907a8b5f777a8b9af1d0a09cfd8dc83dafe977:" + filename])
    assert_typo01a_current_display(current, filename)
    assert before_typo01a_display(current, filename) == original
    assert len([n for n in ast.walk(ast.parse(current)) if isinstance(n, ast.Call)]) == len([n for n in ast.walk(ast.parse(original)) if isinstance(n, ast.Call)])
    assert before_typo01a_display(original, filename) == original


@pytest.mark.parametrize("filename,fragment", [(f, i) for f, pairs in TYPO01A_DISPLAY_PAIRS.items() for i in range(len(pairs))])
@pytest.mark.parametrize("mutation", ["text", "missing", "duplicate", "relocated", "extra", "unapproved_call"])
def test_typo01a_current_inverse_rejects_unapproved_mutations(filename, fragment, mutation):
    source = before_typo02ar_repair(before_typo02a_display(before_typo02b_display(before_typo02c_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename), filename), filename), filename)
    before, after = TYPO01A_DISPLAY_PAIRS[filename][fragment]
    bad = {
        "text": source.replace(after, after.replace(b" ", b"  ", 1), 1),
        "missing": source.replace(after, before, 1),
        "duplicate": source + b"\n" + after,
        "relocated": source.replace(after, b"", 1) + b"\n" + after,
        "extra": source + b"\n# unauthorized byte\n",
        "unapproved_call": source.replace(b"st.number_input(", b"st.text_input(", 1) if b"st.number_input(" in source else source + b"\nst.button('unauthorized')\n",
    }[mutation]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_typo01a_current_display(bad, filename)


# TYPO-01B-R: invert only the Owner-approved ephemeral inventory header map.
TYPO01BR_PARENT_SHA256 = "e0e12b195ef4499d51067a936c44d2a3a79400e417f7a70093e5b9a9f2379300"
TYPO01BR_OLD = b'    if recipe["inventory"]:\n        st.table(pd.DataFrame([{"Material": name, **{key: f"{round_half_up(value, 1):.1f}"\n                             for key, value in values.items()}} for name, values in recipe["inventory"].items()]))\n'
TYPO01BR_NEW = b'    if recipe["inventory"]:\n        inventory_headers = {\n            "available_lb": "Available (lb)",\n            "used_lb": "Used (lb)",\n            "remaining_lb": "Remaining (lb)",\n        }\n        st.table(pd.DataFrame([{"Material": name, **{inventory_headers.get(key, key): f"{round_half_up(value, 1):.1f}"\n                             for key, value in values.items()}} for name, values in recipe["inventory"].items()]))\n'


def before_typo01br_display(source, filename):
    source = before_b6_visual(source, filename)
    source = before_typo02b_display(source, filename)
    if filename == "phase_6_spacer.py" and TYPO01BR_NEW in source:
        assert source.count(TYPO01BR_NEW) == 1 and source.count(TYPO01BR_OLD) == 0
        source = source.replace(TYPO01BR_NEW, TYPO01BR_OLD, 1)
        assert hashlib.sha256(source).hexdigest() == TYPO01BR_PARENT_SHA256
    return source


def assert_typo01br_current_display(source):
    source = before_typo02b_display(source, "phase_6_spacer.py")
    assert source.count(TYPO01BR_NEW) == 1 and source.count(TYPO01BR_OLD) == 0
    return before_typo01br_display(source, "phase_6_spacer.py")


def test_typo01br_exact_inverse_retains_fixed_parent_and_original_ui03_pins():
    current = before_typo02b_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py")
    parent = subprocess.check_output(["git", "show", "865fca117dbfb57e00101c68c66fdfaa512d0d66:phase_6_spacer.py"])
    assert assert_typo01br_current_display(current) == parent
    assert hashlib.sha256(parent).hexdigest() == TYPO01BR_PARENT_SHA256
    assert before_typo01br_display(parent, "phase_6_spacer.py") == parent
    assert before_typo01br_display(current, "phase_5_cement.py") == current


@pytest.mark.parametrize("mutation", ["alias", "value", "condition", "missing", "duplicate", "relocated", "extra", "call"])
def test_typo01br_current_source_rejects_nonapproved_changes(mutation):
    source = before_typo02b_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py"), "phase_6_spacer.py")
    bad = {
        "alias": source.replace(b'Available (lb)', b'Available (kg)', 1),
        "value": source.replace(b'round_half_up(value, 1)', b'round_half_up(value, 2)', 1),
        "condition": source.replace(b'if recipe["inventory"]:', b'if True:', 1),
        "missing": source.replace(TYPO01BR_NEW, TYPO01BR_OLD, 1),
        "duplicate": source + TYPO01BR_NEW,
        "relocated": source.replace(TYPO01BR_NEW, b'', 1) + TYPO01BR_NEW,
        "extra": source + b'\n# unauthorized insertion\n',
        "call": source.replace(b'st.number_input(', b'st.text_input(', 1),
    }[mutation]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_typo01br_current_display(bad)


def ui03_original_display_source(source, filename="phase_5_cement.py"):
    source = before_b6_visual(source, filename)
    source = before_typo02b_display(source, filename)
    source = before_typo01a_display(before_typo01br_display(source, filename), filename)
    reference = UI03_DISPLAY_PINS[filename]
    if hashlib.sha256(source).hexdigest() == reference:
        return source
    for old, new in UI03_DISPLAY_PAIRS[filename]:
        assert source.count(new) == 1 and source.count(old) == 0
        source = source.replace(new, old, 1)
    assert hashlib.sha256(source).hexdigest() == reference
    return source


@pytest.mark.parametrize("filename", ["phase_5_cement.py", "phase_6_spacer.py"])
def test_ui03_exact_display_inverse_keeps_original_source_identity(filename):
    current = before_typo01a_display(before_typo01br_display(before_typo02b_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename), filename), filename)
    baseline = subprocess.check_output(["git", "show", "84227d6da2b6e36a3ff8bbac785b127577b401e2:" + filename])
    for old, new in UI03_DISPLAY_PAIRS[filename]:
        assert current.count(new) == 1 and current.count(old) == 0
    assert ui03_original_display_source(current, filename) == baseline
    assert hashlib.sha256(baseline).hexdigest() == UI03_DISPLAY_PINS[filename]


@pytest.mark.parametrize("filename", ["phase_5_cement.py", "phase_6_spacer.py"])
@pytest.mark.parametrize("mutation", ["text", "missing", "duplicate", "relocated", "extra", "unapproved_call"])
def test_ui03_inverse_rejects_nonapproved_changes(filename, mutation):
    source = before_typo02b_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename), filename)
    old, new = UI03_DISPLAY_PAIRS[filename][0]
    modified = {
        "text": source.replace(new, new.replace(b" ", b"  ", 1), 1),
        "missing": source.replace(new, b"", 1),
        "duplicate": source + b"\n" + new,
        "relocated": source.replace(new, old, 1) + b"\n" + new,
        "extra": source + b"\n# unapproved insertion\n",
        "unapproved_call": source.replace(b"st.number_input(", b"st.text_input(", 1),
    }[mutation]
    assert modified != source
    with pytest.raises(AssertionError):
        ui03_original_display_source(modified, filename)

def test_frozen_renderer_template_and_previous_ct_authorities_match_parent():
    for name in ['well_schematic_engine.py','placement.py','ct_stages.py','phase_5_cement.py','standalone_spacer.py']:
        if name == 'well_schematic_engine.py':
            assert_authorized_radial_renderer(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source(name), name), name), name), name))
            continue
        if name == 'phase_5_cement.py':
            import hashlib
            assert hashlib.sha256(ui03_original_display_source(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source(name), name), name), name), name), name)).hexdigest() == '3422ef74b39d665d64dd7f5709be19e9314d75300ce55d272cdbeacda4a6dd14'
            continue
        reference='184cc888552f54df6a1d02fd0bdca16b77e358a4'
        source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source(name), name), name), name), name)
        if name == 'placement.py':
            from test_round13b_b1_ct_foundation import r17_original_placement_source
            source = r17_original_placement_source(source)
        assert source==subprocess.check_output(['git','show',f'{reference}:{name}'])
    from test_round13b_post_b4_word_quality import test_template_changes_only_approved_sample_text_payloads
    test_template_changes_only_approved_sample_text_payloads()


def test_conflicting_measured_open_hole_sections_cannot_hide_behind_missing_history():
    s=state('hole')
    records=s['hardware_table'].to_dict('records')
    records[1]['MD (m)']='2500-3800'
    records.insert(2,row('Open Hole Size','3800-4000','8 1/2',8.5))
    records.insert(0,row('Previous Casing'))
    s['hardware_table']=pd.DataFrame(records,columns=HARDWARE_COLUMNS)
    with pytest.raises(ValueError,match='Open Hole.*diameter|Open Hole.*Size'):
        schematic.prepare_schematic(s)


@pytest.mark.parametrize('grade',[None,'N-80'])
def test_explicit_retained_ct_edits_survive_navigation_and_real_project_restore(grade):
    from test_uat_round10c_integration import save_project,restore_project
    app=CASE.app(state('none'));CASE.phase(app,'phase1')
    app.selectbox(key='_w_job_type').set_value('CMT PLUG').run()
    CASE.phase(app,'phase2_3')
    edits={'MD (m)':'3550','Size (in)':'2 3/8','ID (in)':1.9,
           'Joint (m)':0.,'Weight (ppf)':2.,'Grade':grade,
           'Collapse (psi)':0.,'Burst (psi)':0.}
    CASE.hardware_event(app,{'edited_rows':{'0':edits}},navigate='phase5')
    assert ps.hardware_draft_pending(app.session_state)
    CASE.phase(app,'phase2_3')
    expected=app.session_state['hardware_table'].copy(deep=True)
    for key,value in edits.items():
        assert expected.iloc[0][key]==value
    CASE.phase(app,'phase5')
    raw=save_project(app)
    assert b'_well_schematic' not in raw and b'PNG' not in raw
    restored=restore_project(raw);CASE.phase(restored,'phase2_3')
    pd.testing.assert_frame_equal(restored.session_state['hardware_table'],expected,check_dtype=False)
    assert restored.session_state['well_name']=='B3 engineering UAT'
    CASE.phase(restored,'phase1')
    restored.selectbox(key='_w_job_type').set_value(db.CT_JOB).run()
    CASE.phase(restored,'phase2_3')
    pd.testing.assert_frame_equal(restored.session_state['hardware_table'],expected,check_dtype=False)
    assert placement.ct_setting_depth(restored.session_state['hardware_table'])==3550.


@pytest.mark.parametrize("fragment", range(3))
def test_typo02ar_each_repair_block_rejects_missing_changed_duplicate_or_relocated_bytes(fragment):
    source = before_typo02a_display(before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(ux_b1_historical_source("phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"), "phase_7_lab.py"))
    before, after = TYPO02AR_REPAIR_PAIRS[fragment]
    assert source.count(after) == 1
    for bad in (source.replace(after, before, 1), source.replace(after, b"!" + after[1:], 1),
                source + after, source.replace(after, b"", 1) + after):
        assert bad != source
        with pytest.raises(AssertionError):
            for old, new in TYPO02AR_REPAIR_PAIRS:
                assert bad.count(new) == 1
            assert before_typo02ar_repair(bad) == subprocess.check_output([
                "git", "show", "9fa68d490ee7d62c4ca31354927e65c8d620393c:phase_7_lab.py"])


@pytest.mark.parametrize('filename', tuple(EDITORIAL_B1_DISPLAY_PAIRS))
def test_editorial_b1_exact_inverse_preserves_fixed_main(filename):
    source=before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    for before,after in EDITORIAL_B1_DISPLAY_PAIRS[filename]:
        assert source.count(after)==1 and source.count(before)==0
    original=subprocess.check_output(['git','show','f25267d139d7ff5dd518280bfe8db2bbde4fe39e:'+filename])
    assert before_editorial_b1_display(source,filename)==original


@pytest.mark.parametrize('fault', ['missing','duplicate','changed','relocated','widget'])
@pytest.mark.parametrize('filename', tuple(EDITORIAL_B1_DISPLAY_PAIRS))
def test_editorial_b1_inverse_rejects_nonapproved_bytes(filename,fault):
    source=before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename);old,new=EDITORIAL_B1_DISPLAY_PAIRS[filename][0]
    bad={'missing':source.replace(new,b'',1),
         'duplicate':source.replace(new,new+new,1),
         'changed':source.replace(new,new.replace(b'st.',b'unknown.',1),1),
         'relocated':source.replace(new,b'',1)+new,
         'widget':source.replace(b'st.selectbox(',b'st.text_input(',1)}[fault]
    assert bad!=source
    reference=subprocess.check_output(['git','show','f25267d139d7ff5dd518280bfe8db2bbde4fe39e:'+filename])
    with pytest.raises(AssertionError):
        restored=before_editorial_b1_display(bad,filename)
        assert restored==reference


@pytest.mark.parametrize('filename', tuple(EDITORIAL_B2_DISPLAY_PAIRS))
def test_editorial_b2_exact_inverse_preserves_accepted_b1(filename):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    for before, after in EDITORIAL_B2_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    reference = subprocess.check_output(['git', 'show', 'afc10bd645ebbcc5752885493eda200b03df3468:' + filename])
    assert before_editorial_b2_display(source, filename) == reference


@pytest.mark.parametrize('filename', tuple(EDITORIAL_B2_DISPLAY_PAIRS))
@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'changed', 'relocated', 'widget'])
def test_editorial_b2_inverse_rejects_unapproved_bytes(filename, fault):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    before, after = EDITORIAL_B2_DISPLAY_PAIRS[filename][0]
    bad = {'missing': source.replace(after, b'', 1),
           'duplicate': source.replace(after, after + after, 1),
           'changed': source.replace(after, after.replace(b'st.', b'unknown.', 1), 1),
           'relocated': source.replace(after, b'', 1) + after,
           'widget': source.replace(b'st.number_input(', b'st.text_input(', 1)}[fault]
    assert bad != source
    reference = subprocess.check_output(['git', 'show', 'afc10bd645ebbcc5752885493eda200b03df3468:' + filename])
    with pytest.raises(AssertionError):
        assert before_editorial_b2_display(bad, filename) == reference


@pytest.mark.parametrize('filename', tuple(EDITORIAL_B3_DISPLAY_PAIRS))
def test_editorial_b3_exact_inverse_preserves_accepted_b2(filename):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    for before, after in EDITORIAL_B3_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    reference = subprocess.check_output(['git', 'show', '0ced1203e1bf52302a34053b72c2c090776c926e:' + filename])
    assert before_editorial_b3_display(source, filename) == reference


@pytest.mark.parametrize('filename,index', [(f,i) for f,pairs in EDITORIAL_B3_DISPLAY_PAIRS.items() for i in range(len(pairs))])
@pytest.mark.parametrize('fault', ['missing','duplicate','changed','relocated','extra','control'])
def test_editorial_b3_every_site_rejects_unapproved_bytes(filename,index,fault):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    before, after = EDITORIAL_B3_DISPLAY_PAIRS[filename][index]
    bad = {'missing': source.replace(after,b'',1),
           'duplicate': source.replace(after,after+after,1),
           'changed': source.replace(after,after.replace(b' ',b'  ',1),1),
           'relocated': source.replace(after,b'',1)+after,
           'extra': source+b'\n# unapproved\n',
           'control': source.replace(b'st.session_state',b'st.foreign_state',1)}[fault]
    assert bad != source
    reference = subprocess.check_output(['git','show','0ced1203e1bf52302a34053b72c2c090776c926e:'+filename])
    with pytest.raises(AssertionError):
        assert before_editorial_b3_display(bad,filename) == reference


@pytest.mark.parametrize('filename', tuple(EDITORIAL_B4_DISPLAY_PAIRS))
def test_editorial_b4_exact_inverse_preserves_accepted_b3(filename):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    for before, after in EDITORIAL_B4_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
    reference = subprocess.check_output(['git','show','4116265cb2aeefe01a2c14f4192e0138ad055f04:'+filename])
    assert before_editorial_b4_display(source,filename) == reference


@pytest.mark.parametrize('filename,index',[(f,i) for f,pairs in EDITORIAL_B4_DISPLAY_PAIRS.items() for i in range(len(pairs))])
@pytest.mark.parametrize('fault',['missing','reverted','duplicate','changed','relocated','extra','control'])
def test_editorial_b4_every_site_rejects_unapproved_bytes(filename,index,fault):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename), filename)
    before, after = EDITORIAL_B4_DISPLAY_PAIRS[filename][index]
    bad = {'missing': source.replace(after,b'',1),
           'reverted': source.replace(after,before,1),
           'duplicate': source.replace(after,after+after,1),
           'changed': source.replace(after,after.replace(b'st.',b'unknown.',1),1),
           'relocated': source.replace(after,b'',1)+after,
           'extra': source+b'\n# unapproved\n',
           'control': source.replace(b'st.session_state',b'st.foreign_state',1)}[fault]
    assert bad != source
    reference = subprocess.check_output(['git','show','4116265cb2aeefe01a2c14f4192e0138ad055f04:'+filename])
    with pytest.raises(AssertionError):
        assert before_editorial_b4_display(bad,filename) == reference


def test_b5_exact_dimension_inverse_preserves_accepted_b4():
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source('phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py')
    before, after = B5_DIMENSION_PAIRS['phase_10_procedure.py'][0]
    assert source.count(after) == 1 and source.count(before) == 0
    reference = subprocess.check_output(['git','show','d4a88770b294426e5dd88103abccc77e0d281d8d:phase_10_procedure.py'])
    assert before_b5_dimensions(source,'phase_10_procedure.py') == reference


@pytest.mark.parametrize('fault',['missing','reverted','duplicate','height','relocated','extra','key','callback','control'])
def test_b5_dimensions_reject_unapproved_bytes(fault):
    source = before_b6_visual(before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source('phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py'), 'phase_10_procedure.py')
    before, after = B5_DIMENSION_PAIRS['phase_10_procedure.py'][0]
    bad = {'missing':source.replace(after,b'',1),
           'reverted':source.replace(after,before,1),
           'duplicate':source.replace(after,after+after,1),
           'height':source.replace(after,after.replace(b'400,',b'401,'),1),
           'relocated':source.replace(after,b'',1)+after,
           'extra':source+b'\n# unapproved\n',
           'key':source.replace(b'_proc_editor_area_',b'_foreign_editor_area_',1),
           'callback':source.replace(b'on_change=_store_report_edit',b'on_change=None',1),
           'control':source.replace(b'st.session_state',b'st.foreign_state',1)}[fault]
    assert bad != source
    reference = subprocess.check_output(['git','show','d4a88770b294426e5dd88103abccc77e0d281d8d:phase_10_procedure.py'])
    with pytest.raises(AssertionError):
        assert bad.count(after) == 1 and bad.count(before) == 0
        assert before_b5_dimensions(bad,'phase_10_procedure.py') == reference


@pytest.mark.parametrize('filename',tuple(B6_VISUAL_PAIRS))
def test_b6_exact_inverse_preserves_accepted_b5(filename):
    source=before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename)
    for before,after in B6_VISUAL_PAIRS[filename]:
        assert source.count(after)==1 and source.count(before)==0
    assert before_b6_visual(source,filename)==subprocess.check_output(['git','show','51da49e7c29155a8c70902a21bfd1c329e2cdd46:'+filename])


@pytest.mark.parametrize('filename,index',[(f,i)for f,ps in B6_VISUAL_PAIRS.items()for i in range(len(ps))])
@pytest.mark.parametrize('fault',['revert','duplicate','changed','relocated','extra','control'])
def test_b6_each_anchor_rejects_mutation(filename,index,fault):
    source=before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename);before,after=B6_VISUAL_PAIRS[filename][index]
    bad={'revert':source.replace(after,before,1),'duplicate':source.replace(after,after+after,1),
         'changed':source.replace(after,after.replace(b' ',b'  ',1),1),
         'relocated':source.replace(after,b'',1)+after,'extra':source+b'\n# unapproved\n',
         'control':source.replace(b'st.session_state',b'st.foreign_state',1)}[fault]
    assert bad!=source
    with pytest.raises(AssertionError):
        for old,new in B6_VISUAL_PAIRS[filename]:assert bad.count(new)==1 and bad.count(old)==0
        assert before_b6_visual(bad,filename)==subprocess.check_output(['git','show','51da49e7c29155a8c70902a21bfd1c329e2cdd46:'+filename])


@pytest.mark.parametrize('filename',tuple(B6_VISUAL_PAIRS))
@pytest.mark.parametrize('fault',['key','callback','data','format'])
def test_b6_rejects_unapproved_control_data_and_format(filename,fault):
    source=before_b7_professional(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename)
    if fault=='key':
        old,new=b'key=',b'key="forged", stale_key='
    elif fault=='callback':
        old=next(x for x in (b'on_change=',b'on_click=') if x in source)
        new=b'forged_callback='
    elif fault=='data':
        old,new=b'st.session_state',b'st.foreign_state'
    else:
        old=next(x for x in (b'format_func=_format_phase',b':.1f}',b':g}') if x in source)
        new={b'format_func=_format_phase':b'format_func=str',b':.1f}':b':.0f}',b':g}':b':.1f}'}[old]
    bad=source.replace(old,new,1)
    assert old in source and bad!=source
    with pytest.raises(AssertionError):
        for before,after in B6_VISUAL_PAIRS[filename]:assert bad.count(after)==1 and bad.count(before)==0
        assert before_b6_visual(bad,filename)==subprocess.check_output(['git','show','51da49e7c29155a8c70902a21bfd1c329e2cdd46:'+filename])


@pytest.mark.parametrize('filename', tuple(B7_PROFESSIONAL_PAIRS))
def test_b7_exact_professional_inverse_preserves_accepted_b6(filename):
    assert_b7_exact(before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename), filename)


@pytest.mark.parametrize('filename,index', [(f,i) for f,ps in B7_PROFESSIONAL_PAIRS.items() for i in range(len(ps))])
@pytest.mark.parametrize('fault', ['missing','reverted','duplicate','changed','relocated','extra'])
def test_b7_every_context_rejects_mutation(filename,index,fault):
    source=before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename);before,after=B7_PROFESSIONAL_PAIRS[filename][index]
    bad={'missing':source.replace(after,b'',1),'reverted':source.replace(after,before,1),
         'duplicate':source.replace(after,after+after,1),'changed':source.replace(after,after+b'# unapproved',1),
         'relocated':after+source.replace(after,b'',1),'extra':source+b'\n# unapproved\n'}[fault]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_b7_exact(bad,filename)


@pytest.mark.parametrize('filename', tuple(B7_PROFESSIONAL_PAIRS))
def test_b7_rejects_unapproved_lifecycle_or_numeric_control(filename):
    source=before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename)
    old=next(x for x in (b'on_change=',b'on_click=',b'st.session_state',b'security[',b':.1f}') if x in source)
    bad=source.replace(old,b'UNAPPROVED_CONTROL',1)
    with pytest.raises(AssertionError):
        assert_b7_exact(bad,filename)


@pytest.mark.parametrize('filename', ['phase_2_3_well_data.py', 'phase_5_cement.py', 'phase_7_lab.py', 'phase_9_centralizer.py', 'formation_pressure_ui.py'])
def test_b7_numeric_center_rejects_alignment_regression(filename):
    source = before_b8_alignment(before_b10_disclosure(optional_current_source(filename), filename), filename)
    target = b'else "center"' if filename == 'formation_pressure_ui.py' else b'alignment="center"'
    assert target in source
    bad = source.replace(target, target.replace(b'"center"', b'"right"'), 1)
    with pytest.raises(AssertionError):
        assert_b7_exact(bad, filename)


@pytest.mark.parametrize('filename', tuple(B8_ALIGNMENT_PAIRS))
def test_b8_exact_inverse_preserves_published_b7(filename):
    assert_b8_exact(before_b10_disclosure(optional_current_source(filename), filename), filename)


@pytest.mark.parametrize('filename,index', [(f,i) for f,ps in B8_ALIGNMENT_PAIRS.items() for i in range(len(ps))])
@pytest.mark.parametrize('fault', ['missing','reverted','duplicate','changed','relocated','extra'])
def test_b8_every_anchor_rejects_mutation(filename,index,fault):
    source=before_b10_disclosure(optional_current_source(filename), filename);before,after=B8_ALIGNMENT_PAIRS[filename][index]
    bad={'missing':source.replace(after,b'',1),'reverted':source.replace(after,before,1),
         'duplicate':source.replace(after,after+after,1),'changed':source.replace(after,after+b'# unapproved',1),
         'relocated':after+source.replace(after,b'',1),'extra':source+b'\n# unapproved\n'}[fault]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_b8_exact(bad,filename)


@pytest.mark.parametrize('fault', ['widen','style','duplicate','key','data','height','control'])
def test_b8_rejects_css_key_data_and_control_changes(fault):
    filename = {'widen':'main.py','style':'main.py','duplicate':'main.py','key':'phase_5_cement.py',
                'data':'phase_6_spacer.py','height':'phase_9_centralizer.py','control':'phase_7_lab.py'}[fault]
    source=before_b10_disclosure(optional_current_source(filename), filename)
    if fault=='widen':bad=source.replace(b':is([class^="st-key-b8_static_"], [class*=" st-key-b8_static_"])', b':root',1)
    elif fault=='style':bad=source.replace(b'text-align: center !important;', b'text-align: center !important; color: red;',1)
    elif fault=='duplicate':bad=source.replace(b'st.html(', b'st.html("<style>td{color:red}</style>")\nst.html(',1)
    elif fault=='key':bad=source.replace(b'b8_static_cement_additives',b'b8_static_cement_blend',1)
    elif fault=='data':bad=source.replace(b'st.table(pd.DataFrame(_standalone_field_display(recipe)))',b'st.table(pd.DataFrame(_standalone_field_display(recipe)).astype(str))',1)
    elif fault=='height':bad=source.replace(b'height=300 if len(installations) > 8 else "content"',b'height=301 if len(installations) > 8 else "content"',1)
    else:bad=source.replace(b'normalize=_commit_spacer_lots',b'normalize=None',1)
    assert bad != source
    with pytest.raises(AssertionError):
        assert_b8_exact(bad,filename)


@pytest.mark.parametrize('filename', tuple(B10_DISCLOSURE_PAIRS))
def test_b10_exact_inverse_preserves_fixed_main(filename):
    source = before_directional_display(optional_current_source(filename), filename)
    assert_b10_exact(source, filename)
    reference = subprocess.check_output(['git', 'show', B10_PARENT + ':' + filename])
    assert before_b10_disclosure(reference, filename) == reference
    with pytest.raises(AssertionError):
        assert_b10_exact(reference, filename)
    changed = bytes([source[0] ^ 1]) + source[1:]
    with pytest.raises(AssertionError):
        assert_b10_exact(changed, filename)


@pytest.mark.parametrize('filename,index', [(f,i) for f,ps in B10_DISCLOSURE_PAIRS.items() for i in range(len(ps))])
@pytest.mark.parametrize('fault', ['missing','reverted','duplicate','changed','relocated','extra'])
def test_b10_every_context_rejects_mutation(filename,index,fault):
    source = before_directional_display(optional_current_source(filename), filename); before,after = B10_DISCLOSURE_PAIRS[filename][index]
    bad = {'missing': source.replace(after,b'',1), 'reverted': source.replace(after,before,1),
           'duplicate': source.replace(after,after+after,1), 'changed': source.replace(after,after+b'# unapproved',1),
           'relocated': after+source.replace(after,b'',1), 'extra': source+b'\n# unapproved\n'}[fault]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_b10_exact(bad,filename)


@pytest.mark.parametrize('filename,old,new', [
    ('phase_5_cement.py', b'with st.expander("Materials & additives guidance", expanded=False):', b'with st.expander("Materials & additives guidance", expanded=True):'),
    ('phase_5_cement.py', b'                st.markdown("**Mix method:', b'                st.button("Injected control")\n                st.markdown("**Mix method:'),
    ('phase_5_cement.py', b'            st.table(blend_df)', b'                st.table(blend_df)'),
    ('phase_9_centralizer.py', b'with st.expander("Calculation sources", expanded=False):', b'with st.expander("Calculation sources", expanded=True):'),
    ('phase_9_centralizer.py', b'height=300 if len(installations) > 8 else "content"', b'height=301 if len(installations) > 8 else "content"'),
    ('phase_7_lab.py', b'normalize=_commit_spacer_lots', b'normalize=None'),
    ('phase_1_doc_control.py', b'key="_w_job_type"', b'key="foreign_job"'),
    ('phase_4_fluids.py', b'st.warning("', b'st.caption("'),
    ('phase_5_cement.py', b'st.session_state[f"cement_note_{slurry}"] = note', b'st.session_state[f"cement_note_{slurry}"] = ""'),
    ('main.py', b'text-align: center !important;', b'text-align: left !important;'),
    ('phase_6_spacer.py', b'b8_static_spacer_inventory', b'foreign_inventory'),
])
def test_b10_rejects_independent_protected_mutations(filename,old,new):
    source = before_directional_display(optional_current_source(filename), filename); assert old in source
    bad = source.replace(old,new,1); assert bad != source
    with pytest.raises(AssertionError):
        assert_b10_exact(bad,filename)


def test_directional_display_exact_inverse_preserves_fixed_main():
    from tests.hpna03c_compatibility import before_err_b1
    filename = 'phase_2_3_well_data.py'
    source = before_err_b1(uat24_b1_previous_source(filename), filename, require_current=True)
    assert_directional_display_exact(source)
    fixed = subprocess.check_output(['git', 'show', '6ac6e08901a7e1854119d7574969f8a3df1ff9dd:phase_2_3_well_data.py'])
    assert before_directional_display(source, 'phase_2_3_well_data.py') == fixed
    assert before_directional_display(fixed, 'phase_2_3_well_data.py') == fixed
    with pytest.raises(AssertionError):
        assert_directional_display_exact(fixed)


@pytest.mark.parametrize('index', range(3))
@pytest.mark.parametrize('fault', ['missing', 'reverted', 'duplicate', 'changed', 'relocated', 'extra'])
def test_directional_display_inverse_rejects_mutation(index, fault):
    from tests.hpna03c_compatibility import before_err_b1
    filename = 'phase_2_3_well_data.py'
    source = before_err_b1(uat24_b1_previous_source(filename), filename, require_current=True)
    before, after = DIRECTIONAL_DISPLAY_PAIRS[index]
    bad = {'missing': source.replace(after, b'', 1), 'reverted': source.replace(after, before, 1),
           'duplicate': source.replace(after, after + after, 1),
           'changed': source.replace(after, after + b'# unapproved', 1),
           'relocated': after + source.replace(after, b'', 1),
           'extra': source + b'\n# unapproved\n'}[fault]
    assert bad != source
    with pytest.raises(AssertionError):
        assert_directional_display_exact(bad)


def test_directional_display_inverse_rejects_engineering_edit():
    from tests.hpna03c_compatibility import before_err_b1
    filename = 'phase_2_3_well_data.py'
    source = before_err_b1(uat24_b1_previous_source(filename), filename, require_current=True)
    bad = source.replace(b'refresh_well_derived(st.session_state)', b'refresh_well_derived({})', 1)
    assert bad != source
    with pytest.raises(AssertionError):
        assert_directional_display_exact(bad)


def test_err_b1_historical_projection_keeps_fixed_references_and_rejects_mutation():
    from tests.hpna03c_compatibility import ERR_B1_BASE, ERR_B1_SOURCE_PINS, before_err_b1

    for filename in ERR_B1_SOURCE_PINS:
        source = uat24_b1_previous_source(filename)
        original = subprocess.check_output(['git', 'show', ERR_B1_BASE + ':' + filename])
        assert before_err_b1(source, filename, require_current=True) == original
        for bad in (original, source[1:], source + b'\n# unauthorized\n',
                    bytes([source[0] ^ 1]) + source[1:]):
            with pytest.raises(AssertionError):
                before_err_b1(bad, filename, require_current=True)


def test_ux_b1_inverse_restores_fixed_main_and_rejects_mutations():
    from tests.hpna03c_compatibility import (
        UX_B1_BASE_PINS, UX_B1_STYLE_ANCHOR, UX_B1_STYLE_SIZE, UX_B1_TAB_PAIRS, before_ux_b1,
    )
    from project_state import is_project_key

    for filename in UX_B1_BASE_PINS:
        current = uat24_b1_previous_source(filename)
        original = before_ux_b1(current, filename)
        if filename == 'main.py':
            start = original.index(UX_B1_STYLE_ANCHOR)
            end = start + UX_B1_STYLE_SIZE
            new = current[start:end]
            old = b''
        else:
            old, new = UX_B1_TAB_PAIRS[filename]
            start = current.index(new)
            end = start + len(new)
            key = new.split(b'key="', 1)[1].split(b'"', 1)[0].decode()
            assert not is_project_key(key)
        before, after = current[:start], current[end:]
        mutations = (
            original, before + after, before + new + new + after,
            before + old + after + new, before + new[:-1] + b'X' + after,
            current + b'\n# unrelated edit\n', bytes([current[0] ^ 1]) + current[1:],
        )
        for mutation in mutations:
            assert mutation != current
            with pytest.raises(AssertionError):
                before_ux_b1(mutation, filename)



def test_uat24_b1_exact_source_projection_rejects_reversion_and_mutation():
    from tests.hpna03c_compatibility import (
        UAT24_B1_PARENT, UAT24_B1_SOURCE_PINS, UAT24_RELOAD_PAIRS, before_uat24_b1,
        uat24_b2_previous_source,
    )

    for filename in UAT24_B1_SOURCE_PINS.keys() | UAT24_RELOAD_PAIRS.keys():
        current = uat24_b2_previous_source(filename)
        prior = subprocess.check_output(['git', 'show', UAT24_B1_PARENT + ':' + filename])
        assert before_uat24_b1(current, filename) == prior
        for bad in (prior, current[1:], current + current.splitlines(keepends=True)[0],
                    bytes([current[0] ^ 1]) + current[1:]):
            with pytest.raises(AssertionError):
                before_uat24_b1(bad, filename)
        for before, after in UAT24_RELOAD_PAIRS.get(filename, ()):
            assert current.count(after) == 1
            start = current.index(after)
            prefix, suffix = current[:start], current[start + len(after):]
            for bad in (prefix + before + suffix, prefix + after * 2 + suffix,
                        prefix + suffix + after, prefix + bytes([after[0] ^ 1]) + after[1:] + suffix):
                assert bad != current
                with pytest.raises(AssertionError):
                    before_uat24_b1(bad, filename)


def test_uat24_b2_exact_projection_keeps_fixed_parent_and_rejects_mutations():
    from tests.hpna03c_compatibility import (UAT24_B2_PARENT, UAT24_B2_PINS, before_uat24_b2,
                                           before_uat24_ci_recovery, UAT24_CI_SOURCE_PINS, UAT24_CI_PARENT,
                                           before_uat25_a, before_uat25_b, before_uat26_a, uat26_a_accepted_source)

    for filename in UAT24_B2_PINS:
        live = before_uat26_a(uat26_a_accepted_source(filename), filename)
        live = before_uat25_a(before_uat25_b(live, filename), filename)
        current = before_uat24_ci_recovery(live, filename)
        if filename in UAT24_CI_SOURCE_PINS:
            assert current == subprocess.check_output(["git", "show", f"{UAT24_CI_PARENT}:{filename}"])
            marker = b"                chart_job_kind(job)  # Reject a supplied unsupported job before Lab admission.\n"
            assert live.count(marker) == 1
            for bad in (current, live + b"# unauthorized\n", live + marker,
                        live.replace(marker, b"", 1) + marker, live.replace(marker, b"", 1),
                        live.replace(marker, marker.replace(b"chart_job_kind", b"bool"), 1)):
                with pytest.raises(AssertionError):
                    before_uat24_ci_recovery(bad, filename)
        parent = subprocess.check_output(["git", "show", f"{UAT24_B2_PARENT}:{filename}"])
        assert before_uat24_b2(current, filename) == parent
        lines = current.splitlines(keepends=True)
        for bad in (parent, current + b"# unauthorized\n",
                    b"".join(lines[1:]) + lines[0], lines[0] + current,
                    bytes([current[0] ^ 1]) + current[1:]):
            assert bad != current
            with pytest.raises(AssertionError):
                before_uat24_b2(bad, filename)


@pytest.mark.parametrize("filename,marker", [
    ("standalone_spacer.py", b"DEFOAMER_LB_PER_BBL = 0.5\n"),
    ("project_state.py", b', "unit": defoamer["unit"]'),
    ("phase_6_spacer.py", b"    st.info(f\"**Generated Note:** {recipe['note']}\")\n"),
])
def test_uat25_a_projection_rejects_nonapproved_bytes(filename, marker):
    from tests.hpna03c_compatibility import UAT25_A_PARENT, before_uat25_a, before_uat25_b, before_uat26_a, uat26_a_accepted_source

    source = before_uat25_b(before_uat26_a(uat26_a_accepted_source(filename), filename), filename)
    parent = subprocess.check_output(["git", "show", f"{UAT25_A_PARENT}:{filename}"])
    assert before_uat25_a(source, filename) == parent
    assert source.count(marker) == 1
    for bad in (parent, source + b"\n# unauthorized\n",
                source.replace(marker, b"", 1), source.replace(marker, marker * 2, 1),
                marker + source.replace(marker, b"", 1),
                source.replace(marker, bytes([marker[0] ^ 1]) + marker[1:], 1)):
        assert bad != source
        with pytest.raises(AssertionError):
            before_uat25_a(bad, filename)


@pytest.mark.parametrize("filename,marker", [
    ("standalone_spacer.py", b'o_spacer_dose=DEFAULT_DOSES["o_spacer_dose"]'),
    ("phase_6_spacer.py", b'with st.expander("Additive Dosage"):'),
    ("project_state.py", b'composition[field] = {key: row[key] for key in ("dose", "basis", "unit")}'),
])
def test_uat25_b_projection_rejects_nonapproved_bytes(filename, marker):
    from tests.hpna03c_compatibility import UAT25_B_PARENT, before_uat25_a, before_uat25_b, before_uat26_a, uat26_a_accepted_source

    source = before_uat26_a(uat26_a_accepted_source(filename), filename)
    parent = subprocess.check_output(["git", "show", f"{UAT25_B_PARENT}:{filename}"])
    assert before_uat25_b(source, filename) == parent
    assert before_uat25_a(parent, filename) != parent
    assert source.count(marker) == 1
    for bad in (parent, source + b"\n# unauthorized\n",
                source.replace(marker, b"", 1), source.replace(marker, marker * 2, 1),
                marker + source.replace(marker, b"", 1),
                source.replace(marker, bytes([marker[0] ^ 1]) + marker[1:], 1)):
        assert bad != source
        with pytest.raises(AssertionError):
            before_uat25_b(bad, filename)


def test_uat26_a_exact_source_projection_rejects_nonapproved_bytes():
    from tests.hpna03c_compatibility import UAT26_A_PARENT, UAT26_A_SOURCE_PINS, before_uat26_a, uat26_a_accepted_source

    for filename in UAT26_A_SOURCE_PINS:
        source = uat26_a_accepted_source(filename)
        parent = subprocess.check_output(["git", "show", f"{UAT26_A_PARENT}:{filename}"])
        assert before_uat26_a(source, filename) == parent
        lines = source.splitlines(keepends=True)
        for bad in (parent, source[:-1], lines[0] + source, b"".join(lines[1:]) + lines[0],
                    source + b"\n# unauthorized\n", bytes([source[0] ^ 1]) + source[1:]):
            assert source != bad
            with pytest.raises(AssertionError):
                before_uat26_a(bad, filename)


def test_uat26_b_scoped_projection_keeps_a_and_rejects_mutation():
    from tests.hpna03c_compatibility import UAT26_B_PARENT, UAT26_B_SOURCE_PINS, before_uat26_b
    from tests.hpna03c_compatibility import before_uat27_a, before_gux_r4, before_uat28_a, before_uat28_b, before_uat28_c, before_uat28_d, before_uat28_e, before_uat28_f, before_uat28_g
    for filename in UAT26_B_SOURCE_PINS:
        # GUX-R4 test-only seam (same class as the hpna03c entry): newest-layer
        # normalization before the untouched historical chain and negatives.
        source = before_uat27_a(before_gux_r4(before_uat28_a(before_uat28_b(before_uat28_c(before_uat28_d(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(before_uat30_a(Path(filename).read_bytes(), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename)
        parent = subprocess.check_output(["git", "show", f"{UAT26_B_PARENT}:{filename}"])
        assert before_uat26_b(source, filename) == parent
        for bad in (parent, source[:-1], source + b"\n# unauthorized\n",
                    bytes([source[0] ^ 1]) + source[1:]):
            assert source != bad
            with pytest.raises(AssertionError):
                before_uat26_b(bad, filename)


def test_uat28_g_strict_export_ui_inverse_preserves_historical_identity_and_negatives():
    from tests.hpna03c_compatibility import before_uat28_g, UAT28_G_PARENT, UAT28_G_PHASE10_PINS, before_gux_r4
    import hashlib
    import subprocess
    name = "phase_10_procedure.py"
    source = before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name)
    parent = subprocess.check_output(["git", "show", f"{UAT28_G_PARENT}:{name}"])
    assert hashlib.sha256(parent).hexdigest() == UAT28_G_PHASE10_PINS[0]
    assert before_uat28_g(source, name) == parent
    assert before_gux_r4(parent, name)
    for bad in (parent, source[:-1], source+b"# unauthorized\n", bytes([source[0]^1])+source[1:]):
        assert bad != source
        with pytest.raises(AssertionError):
            before_uat28_g(bad, name)
    with pytest.raises(AssertionError):
        before_gux_r4(parent+b"# unauthorized\n", name)
    other = Path("phase_9_centralizer.py").read_bytes()
    assert before_uat28_g(other, "phase_9_centralizer.py") == other


def test_uat28_h_reverse_preserves_exact_parent_and_rejects_mutations():
    from subprocess import check_output
    from tests.hpna03c_compatibility import UAT28_H_REVERSE, UAT28_I_REVERSE

    for filename in UAT28_I_REVERSE:
        candidate = before_uat29_a(Path(filename).read_bytes(), filename)
        fixed_h = check_output(["git", "show", f"27d27c4bac746a05a82af3ffc7616b0109e85385:{filename}"])
        assert before_uat28_i(candidate, filename) == fixed_h
        for bad in (bytes([candidate[0] ^ 1]) + candidate[1:], candidate + b"# unauthorized\n", candidate[:-1]):
            with pytest.raises(AssertionError, match=filename):
                before_uat28_i(bad, filename)
    for filename in UAT28_H_REVERSE:
        live = before_uat28_i(before_uat29_a(Path(filename).read_bytes(), filename), filename)
        parent = check_output(["git", "show", f"b68581e5333f3217a974bb15fa98403eb398abb2:{filename}"])
        assert before_uat28_h(live, filename) == parent
        with pytest.raises(AssertionError, match=filename):
            before_uat28_h(bytes([live[0] ^ 1]) + live[1:], filename)
    raw = Path("well_report.py").read_bytes()
    assert before_uat28_h(raw, "well_report.py") == raw
