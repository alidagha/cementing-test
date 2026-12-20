from test_audit_regressions import lab_widget_key, keyed_lab_widget
"""Owner-approved 14C presentation and retained measured-source boundaries."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import hashlib
import subprocess
from zipfile import ZipFile

import pandas as pd
import pytest
from docx import Document

import engineering_tools as eng
import project_state as ps
import test_audit_regressions as audit
from test_round13a_a2_spacer_lab import state as spacer_state
from test_uat_round5_thickening import FIELDS
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")

CASE = audit.AuditRegressions()
BASE = 'b21d1fc94bcc5e1853800b802c48f77026fefd6c'


@pytest.fixture(scope='module')
def cement():
    return audit.round_trip(CASE.configured_app('CSG 9 5/8"').session_state.to_dict())


def test_original_cement_qc_controls_and_visual_order(cement):
    app = CASE.app(deepcopy(cement))
    CASE.phase(app, 'phase7')
    titles = [x.value for x in app.markdown if x.value.startswith('#### ')]
    expected = ['#### Rheology test', '#### Fluid loss and free water test',
                '#### Thickening time test', '#### Compressive strength test']
    assert [x for x in titles if x in expected] == expected
    assert not any('Enter Time (HH:MM)' in w.label for w in app.text_input)
    hours = [w for w in app.number_input if w.key == lab_widget_key(app, '_qc_surface_hours_in_main_') and w.label == 'Surface Sample Hardening Time (h)']
    assert len(hours) == 1 and hours[0].key.startswith('_qc_surface_hours_in_main_')
    sequence = list(app.tabs[0])
    thickening = next(i for i, w in enumerate(sequence) if w.type == 'markdown' and w.value == '#### Thickening time test')
    compressive = next(i for i, w in enumerate(sequence) if w.type == 'markdown' and w.value == '#### Compressive strength test')
    hours_position = next(i for i, w in enumerate(sequence) if getattr(w, 'key', None) == hours[0].key)
    assert thickening < hours_position < compressive
    assert all(w.label != 'IOD' for w in app.metric)
    from rheology import RHEOLOGY_DATASETS
    for dataset, label in RHEOLOGY_DATASETS:
        selected = next(w for w in app.checkbox if w.key == lab_widget_key(app, f'_rheo_main_{dataset}_selected_') and w.label == f'{label}')
        if not selected.value:
            selected.check().run()
        readings = [w for w in app.text_input if w.key in {lab_widget_key(app, f'_rheo_main_{dataset}_{rpm}_') for rpm in (300,200,100,60,30,6,3)}]
        assert [w.label.split(' RPM')[0] for w in readings] == ['300', '200', '100', '60', '30', '6', '3']
    # The actual AppTest tree places RPM fields directly in their shared tab,
    # rather than inside the old seven horizontal columns.
    assert [tab.label for tab in app.tabs] == ["Main", "Displacement Fluid (Mud)"]
    for tab in app.tabs:
        direct = [child for child in tab.children.values() if getattr(child, 'key', None) in {lab_widget_key(app, f'_rheo_main_bhct_down_{rpm}_') for rpm in (300,200,100,60,30,6,3)}]
        assert [w.label for w in direct] == ([f'{rpm} RPM' for rpm in (300,200,100,60,30,6,3)] if tab.label == 'Main' else [])
        assert len(direct) == {"Main": 7, "Displacement Fluid (Mud)": 0}[tab.label]
    result = eng.validate_lab_rheology(cement['lab_qc_params']['Main'], 'Main')
    assert result['bhct_down']['iod'] is not None


def test_phase6_neutral_original_heading():
    app = CASE.app(spacer_state())
    CASE.phase(app, 'phase6')
    assert '#### Spacer additives data' in [w.value for w in app.markdown]
    assert not any('Spacer additives data</div>' in w.value for w in app.markdown)


def test_new_water_lot_only_and_explicit_clear_roundtrip():
    state = spacer_state()
    grid = ps.refresh_spacer_lab(state)
    assert grid.loc[grid.Material == 'Fresh Water', 'Lot No'].item() == 'Lab Sample'
    for lot in ('operator lot & <1>', ''):
        grid.loc[grid.Material == 'Fresh Water', 'Lot No'] = lot
        state['lab_grid_dfs']['Spacer'] = grid
        restored = audit.round_trip(state)
        rebuilt = ps.refresh_spacer_lab(restored)
        assert rebuilt.loc[rebuilt.Material == 'Fresh Water', 'Lot No'].item() == lot
        assert (rebuilt.loc[rebuilt.Material != 'Fresh Water', 'Lot No'] == '').all()
        grid = rebuilt


def test_water_lot_actual_editor_clear_and_review_retirement():
    from test_round13a_a2_spacer_lab import measured, edit_lot_with_navigation, hydraulic_lab_state
    state = measured(hydraulic_lab_state())
    app = CASE.app(state)
    CASE.phase(app, 'phase7')
    editor = next(w for w in app.dataframe if '_editor_lab_tbl_spacer_' in w.proto.id)
    assert editor.value.iloc[0]['Lot No'] == 'Lab Sample'
    app.session_state['_compiled_doc_bytes'] = b'stale'
    edit_lot_with_navigation(app, 0, '')
    assert not app.session_state['lab_qc_params']['Spacer']['reviewed']
    assert '_compiled_doc_bytes' not in app.session_state
    restored = CASE.app(audit.round_trip(app.session_state.to_dict()))
    CASE.phase(restored, 'phase7')
    editor = next(w for w in restored.dataframe if '_editor_lab_tbl_spacer_' in w.proto.id)
    assert editor.value.iloc[0]['Lot No'] == ''
    assert eng.compute_phase_status(restored.session_state)['phase7']['level'] != 'ok'


def test_final_template_sha_rejects_one_byte_and_unrelated_parts():
    import ast
    tree = ast.parse(Path('tests/test_uat_round8b_report.py').read_text())
    identity = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == 'test_template_dependency_and_protected_sources_identical')
    # The expected pin is a fixed literal in the actual existing protected test.
    expected = next(n.value for n in ast.walk(identity) if isinstance(n, ast.Constant)
                    and isinstance(n.value, str) and len(n.value) == 64)
    from test_round13b_post_b4_word_quality import before_uat26_b_template, before_uat27_c_template
    live = before_uat27_c_template(Path('master_template.docx').read_bytes())
    actual = before_uat26_b_template(live)
    assert hashlib.sha256(actual).hexdigest() == expected
    assert hashlib.sha256(bytes([actual[0] ^ 1]) + actual[1:]).hexdigest() != expected
    with pytest.raises(AssertionError):
        before_uat26_b_template(bytes([live[0] ^ 1]) + live[1:])
    modified = BytesIO()
    with ZipFile(BytesIO(live)) as source, ZipFile(modified, 'w') as archive:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == 'word/settings.xml':
                assert b'updateFields' in data
                data = data.replace(b'updateFields', b'updateFieldX', 1)
            archive.writestr(info, data)
    with pytest.raises(AssertionError):
        before_uat26_b_template(modified.getvalue())


def test_surface_hours_original_callback_and_independent_admission(cement):
    app = CASE.app(deepcopy(cement))
    CASE.phase(app, 'phase7')
    legacy = app.session_state['lab_qc_params']['Main']['thickening_enter_time']
    hours = next(w for w in app.number_input if w.key == lab_widget_key(app, '_qc_surface_hours_in_main_') and w.label == 'Surface Sample Hardening Time (h)')
    key = hours.key
    hours.set_value(None).run()
    assert next(w for w in app.button if w.label == 'Confirm measured lab results').disabled
    assert eng.compute_phase_status(app.session_state)['phase7']['level'] != 'ok'
    CASE.assert_export_blocked(app)
    CASE.phase(app, 'phase7')
    next(w for w in app.number_input if w.key == key).set_value(9.25)
    CASE.phase(app, 'phase1')  # Pending blur commits the original collection field.
    assert app.session_state['lab_qc_params']['Main']['surface_hardened_hours'] == 9.25
    restored = CASE.app(audit.round_trip(app.session_state.to_dict()))
    CASE.phase(restored, 'phase7')
    assert next(w for w in restored.number_input if w.key == lab_widget_key(restored, '_qc_surface_hours_in_main_') and w.label == 'Surface Sample Hardening Time (h)').value == 9.25
    assert restored.session_state['lab_qc_params']['Main']['thickening_enter_time'] == legacy
    next(w for w in restored.button if w.label == 'Confirm measured lab results').click().run()
    assert eng.compute_phase_status(restored.session_state)['phase7']['level'] == 'ok'


def test_free_water_45_feedback_distinguishes_unmeasured_zero_and_nonzero(cement):
    app = CASE.app(deepcopy(cement))
    CASE.phase(app, 'phase7')
    qc = app.session_state['lab_qc_params']['Main']
    reference = f"**FW:** {qc['free_water']:.1f} mL / 250 mL"
    key = lab_widget_key(app, '_qc_fw45_in_main_')
    for value, display in ((None, '—'), (0.0, '0.0 mL'), (1.7, '1.7 mL')):
        next(w for w in app.number_input if w.key == key).set_value(value).run()
        labels = [box.value for box in app.info if box.value.startswith('**FW:**')]
        assert labels == [reference, f'**FW:** {display} / 250 mL']
        assert app.session_state['lab_qc_params']['Main']['free_water_45'] == value
        assert audit.round_trip(app.session_state.to_dict())['lab_qc_params']['Main']['free_water_45'] == value


@pytest.mark.parametrize('legacy', ['absent', None, '', '01:25', 'unfinished legacy'])
def test_hidden_legacy_not_completion_authority(legacy):
    qc = {**FIELDS, 'free_water': 0., 'free_water_45': 0., 'surface_hardened_hours': 8.}
    if legacy == 'absent':
        qc.pop('thickening_enter_time')
    else:
        qc['thickening_enter_time'] = legacy
    before = deepcopy(qc)
    eng.validate_thickening_test(qc)
    eng.validate_lab_collection_results(qc)
    assert qc == before
    for key in ('thickening_test_start', 'thickening_cell', 'thickening_30_bc', 'thickening_50_bc', 'thickening_time'):
        bad = {**qc, key: None}
        with pytest.raises(ValueError):
            eng.validate_thickening_test(bad)
    with pytest.raises(ValueError):
        eng.validate_lab_collection_results({**qc, 'surface_hardened_hours': None})


def test_template_only_three_text_cells_and_real_render(cement, tmp_path):
    old = subprocess.check_output(['git', 'show', BASE + ':master_template.docx'])
    from test_round13b_post_b4_word_quality import approved_template_xml, before_template_alignment
    historical = before_template_alignment(Path('master_template.docx').read_bytes())
    with ZipFile(BytesIO(old)) as original, ZipFile(BytesIO(historical)) as current:
        assert original.namelist() == current.namelist()
        for name in original.namelist():
            if name != 'word/document.xml':
                assert original.read(name) == current.read(name), name
        approved_template_xml(current.read('word/document.xml'))
    state = deepcopy(cement)
    state['lab_qc_params']['Main'].pop('thickening_enter_time', None)
    app = CASE.app(audit.round_trip(state))
    CASE.phase(app, 'phase7')
    # Confirm actual current measurements after changing the reviewed QC record.
    next(w for w in app.button if w.label == 'Confirm measured lab results').click().run()
    assert eng.compute_phase_status(app.session_state)['phase7']['level'] == 'ok'
    CASE.export(app)
    data = app.session_state['_compiled_doc_bytes']
    (tmp_path / 'uat14c-csg.docx').write_bytes(data)
    table = next(t for t in Document(BytesIO(data)).tables if t.cell(0, 0).text == 'Thickening Time Test')
    assert ' '.join(table.rows[2].cells[2].text.split()) == 'Initial Temp (degF)'
    assert table.rows[3].cells[2].text == '70'
    assert table.rows[3].cells[3].text == 'Surface'
    assert table.rows[2].cells[3].text == 'Initial Pressure'
    assert 'Enter Time' in [c.text for c in table.rows[1].cells]
    qc = app.session_state['lab_qc_params']['Main']
    assert table.rows[3].cells[4].text == qc['thickening_test_start']
    assert [table.rows[3].cells[i].text for i in (6, 7, 8)] == [qc[k] for k in ('thickening_30_bc', 'thickening_50_bc', 'thickening_time')]


def test_b6_computed_qc_values_are_neutral_not_review_success(cement):
    app=CASE.app(deepcopy(cement))
    CASE.phase(app,'phase7')
    assert any('API FL (St. 2x):' in x.value for x in app.info)
    assert any('**FW:**' in x.value for x in app.info)
    assert not any('API FL (St. 2x):' in x.value or '**FW:**' in x.value or ' result:' in x.value for x in app.success)


@pytest.mark.parametrize('kind', ['spacer', 'survey', 'crossing', 'hardware', 'additives', 'centralizer', 'cement_lab'])
def test_b7_native_alignment_keeps_source_values_and_column_contract(kind, tmp_path, cement):
    """Use existing engineering fixtures; exported sources support native browser checks."""
    import json
    import os
    from pathlib import Path
    import pandas as pd
    from test_uat_round10c_integration import save_project
    from test_uat_round8a_chart_model import balanced_state
    import cement_chart_model as model
    if kind == 'spacer':
        from test_round13a_a2_spacer_lab import measured, hydraulic_lab_state
        state = measured(hydraulic_lab_state())
        app = CASE.app(state)
        CASE.phase(app, 'phase7')
        frame = next(w for w in app.dataframe if '_editor_lab_tbl_spacer_' in w.proto.id)
        configs = json.loads(frame.proto.columns)
        for name in ('Material', 'Concentration', 'Unit', 'Mass'):
            assert configs[name]['disabled'] is True
        assert not configs['Lot No'].get('disabled', False)
        assert configs['Material']['alignment'] == 'center'
        assert configs['Concentration']['alignment'] == configs['Mass']['alignment'] == 'center'
        assert configs['Unit']['alignment'] == configs['Lot No']['alignment'] == 'center'
        source = app.session_state['lab_grid_dfs']['Spacer']
        pd.testing.assert_frame_equal(source, ps.spacer_lab_grid(app.session_state))
    elif kind in ('hardware', 'additives', 'centralizer', 'cement_lab'):
        if kind == 'centralizer':
            from test_uat_round9f_phase9 import configured, ui_app
            import centralizer_adapter
            app = ui_app(configured(centralizer_adapter.load_official_catalog()))
            app.button(key='_centralizer_execute').click().run()
            frame = app.dataframe[-1]
            names = ('Zone #', 'Computed Density', 'Count', 'Spacing (m)', 'Min Standoff (%)', 'Status')
        elif kind == 'cement_lab':
            app = CASE.app(deepcopy(cement))
            CASE.phase(app, 'phase7')
            frame = next(w for w in app.dataframe if '_editor_lab_tbl_' in w.proto.id)
            names = ('Material', 'Concentration', 'Mass', 'Lot No')
            configs = json.loads(frame.proto.columns)
            assert configs['Unit']['type_config']['type'] == 'selectbox'
        else:
            app = CASE.app(deepcopy(cement))
            CASE.phase(app, 'phase2_3' if kind == 'hardware' else 'phase5')
            frame = next(w for w in app.dataframe if ('_editor_hardware_' if kind == 'hardware' else '_editor_additives_') in w.proto.id)
            names = ('MD (m)', 'Size (in)', 'ID (in)', 'Joint (m)', 'Weight (ppf)', 'Collapse (psi)', 'Burst (psi)') if kind == 'hardware' else ('User Input', 'Density')
        configs = json.loads(frame.proto.columns)
        assert all(configs[column]['alignment'] == 'center' for column in names)
        if kind == 'additives':
            assert configs['User Input']['type_config']['format'] == '%.3f'
            assert configs['Density']['type_config']['format'] == '%.2f'
        if kind == 'hardware':
            assert configs['ID (in)']['type_config']['format'] == '%.3f'
        if kind == 'centralizer':
            zone = app.session_state['_centralizer_result']['zones'][0]
            assert frame.value.iloc[0]['Count'] == len(zone['centralizer_md'])
    else:
        state = balanced_state()
        if kind == 'survey':
            state['well_geometry']['type'] = 'Directional'
            state['well_geometry']['survey'] = pd.DataFrame({'MD': [0., 1000.], 'Deviation': [30., 30.], 'Azimuth': [0., 0.]})
        else:
            hydro = model.build_chart_model(state)['hydrostatic']
            rows = []
            for md, delta in zip([500., 625., 750., 875., 1000.], [-100., 100., -100., 100., -100.]):
                pressure = model._linear_pressure(hydro['tvd_m'], hydro['pressure_psi'], md)
                rows.append({'md_m': md, 'pore_psi': 1., 'frac_psi': pressure - delta})
            state['formation_pressure_config'] = {'mode': 'advanced', 'profile': rows}
        app = CASE.app(state)
        CASE.phase(app, 'phase2_3')
        if kind == 'survey':
            frame = next(w for w in app.dataframe if '_survey_editor_' in w.proto.id)
            assert frame.value['MD'].tolist() == [0., 1000.]
            assert all(pd.api.types.is_numeric_dtype(frame.value[c]) for c in ('MD', 'Deviation', 'Azimuth'))
        else:
            frame = next(w for w in app.dataframe if 'Boundary' in w.value.columns)
            configs = json.loads(frame.proto.columns)
            assert configs['Boundary']['alignment'] == 'center'
            for column in ('MD (m)', 'TVD (m)', 'Pressure (psi)'):
                assert configs[column]['alignment'] == 'center'
            security = model.chart_readiness(app.session_state, True)['model']['static_security']
            assert frame.value['MD (m)'].tolist() == [f"{r['md_m']:.1f}" for r in security['crossings']]
    CASE.healthy(app)
    raw = save_project(app)
    folder = Path(os.environ.get('B7_NATIVE_EVIDENCE', tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (kind + '-source.json')).write_bytes(raw)


def test_b8_static_keys_frames_and_genuine_correction_source(tmp_path):
    import ast
    import json
    import os
    from pathlib import Path
    from tests.hpna03c_compatibility import ux_b1_historical_source
    from test_uat_round10c_integration import save_project
    import phase_5_cement as cement_ui
    state = CASE.configured_app('CSG 9 5/8"', additives=True).session_state.to_dict()
    state['cement_additives_dfs']['Main'].loc[0, 'Mix Method'] = 'Dry Blend'
    app = CASE.app(state)
    CASE.phase(app, 'phase5')
    CASE.healthy(app)
    assert_b10_guidance(app)
    corrections = [t.value for t in app.table if 'System uses' in t.value.columns]
    assert len(corrections) == 1
    assert corrections[0].iloc[0]['You selected'] == 'Dry Blend'
    assert corrections[0].iloc[0]['System uses'] == 'In Mix Water'
    assert any('lbs or gal' in t.value.columns and len(t.value) for t in app.table)
    raw = save_project(app)
    assert b'b8_static_' not in raw
    folder = Path(os.environ.get('B8_EVIDENCE', tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'auto-source.json').write_bytes(raw)
    keys = [cement_ui.get_slurry_key(name, family)
            for name in ('Scavenger', 'Main', 'Lead', 'Lead #1', 'Lead #2', 'Tail')
            for family in ('b8_static_cement_auto', 'b8_static_cement_blend', 'b8_static_cement_additives')]
    assert len(keys) == len(set(keys)) == 18
    def static_html_calls(source):
        return [n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == 'st' and n.func.attr == 'html']

    html_calls = static_html_calls(ux_b1_historical_source('main.py'))
    assert len(html_calls) == 1 and isinstance(html_calls[0].args[0], ast.Constant)
    css = html_calls[0].args[0].value
    assert 'text-align: center !important;' in css and 'st-key-b8_static_' in css
    assert 'javascript' not in css.casefold() and 'url(' not in css.casefold()
    assert all(k.arg != 'unsafe_allow_javascript' for k in html_calls[0].keywords)
    live_calls = static_html_calls(Path('main.py').read_bytes())
    assert len(live_calls) == 2
    live_styles = []
    for call in live_calls:
        assert len(call.args) == 1 and isinstance(call.args[0], ast.Constant)
        style = call.args[0].value
        assert isinstance(style, str)
        assert style.strip().startswith('<style>') and style.strip().endswith('</style>')
        assert style.count('<style>') == style.count('</style>') == 1
        assert all(token not in style.casefold() for token in ('javascript', 'url(', '<script'))
        assert all(keyword.arg != 'unsafe_allow_javascript' for keyword in call.keywords)
        live_styles.append(style)
    assert [style for style in live_styles if 'st-key-b8_static_' in style] == [css]

    # Use the established multi-slurry UI entry pattern without fabricating review.
    CASE.phase(app, 'phase4')
    for name in ('Scavenger', 'Lead', 'Tail'):
        app.checkbox(key='chk_fluid_' + name).check().run()
        app.number_input(key='vol_' + name).set_value(50.).run()
        app.text_input(key='den_' + name).set_value('118').run()
        app.text_input(key='rate_' + name).set_value('4').run()
        app.session_state['cement_params'][name] = deepcopy(app.session_state['cement_params']['Main'])
        app.session_state['cement_additives_dfs'][name] = app.session_state['cement_additives_dfs']['Main'].copy(deep=True)
    CASE.phase(app, 'phase5')
    CASE.healthy(app)
    assert_b10_guidance(app)
    assert [t.label for t in app.tabs] == ['Scavenger', 'Main', 'Lead', 'Tail']
    assert len([t for t in app.table if 'System uses' in t.value.columns]) == 4
    (folder / 'multi-source.json').write_bytes(save_project(app))


def assert_b10_guidance(app):
    summaries = 'Salt: % BWOW, always in mix water. Listed brands reset material type and physical state to catalog values.'
    expected = ["**Mix method:** Use **'Dry Blend'** for powders pre-blended with bulk cement (no dead volume penalty) and **'In Mix Water'** for chemicals dissolved in the mixing tank.",
                "**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.",
                "**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.",
                "For an unlisted material, select **'Other (Custom)'** in Name, then enter the custom name and material type below the table."]
    for tab in app.tabs:
        disclosures = [x for x in tab.get('expander') if x.label == 'Materials & additives guidance']
        assert len(disclosures) == 1 and not disclosures[0].proto.expanded
        assert [m.value for m in disclosures[0].get('markdown')] == expected
        markdown = [m.value for m in tab.get('markdown')]
        assert markdown.count(summaries) == 1
        assert all(markdown.count(value) == 1 for value in expected)
        for kind in ('dataframe','table','number_input','text_input','selectbox','button'):
            assert not disclosures[0].get(kind)
        assert tab.get('dataframe')


def test_b10_spacer_and_lab_copy_retains_real_source_and_closure():
    from standalone_spacer import formulation_from_state, lab_sample
    state = spacer_state(job='CSG 9 5/8"'); app = CASE.app(state); CASE.phase(app,'phase6')
    recipe = formulation_from_state(app.session_state)
    values = [m.value for m in app.markdown]
    assert f"Fresh water: {recipe['water_base_bbl']:.2f} bbl (target batch); {recipe['water_total_bbl']:.2f} bbl (incl. dead volume)." in values
    assert 'Doses per bbl fresh water, including Defoamer; final column includes dead volume for every material.' not in values
    closure = f"Mixed volume: {recipe['mixed_volume_bbl']:.1f} bbl; programmed pumped volume: {recipe['pumped_volume_bbl']:.1f} bbl. Closure residuals — mass: {recipe['closure']['mass_lb']:.3g} lb; volume: {recipe['closure']['volume_bbl']:.3g} bbl; density: {recipe['closure']['density_pcf']:.3g} pcf."
    assert closure not in values
    assert [info.value for info in app.info if recipe["note"] in info.value] == [
        f"**Generated Note:** {recipe['note']}"]
    CASE.phase(app,'phase7'); sample = lab_sample(formulation_from_state(app.session_state))
    assert 'Calculated sample; all masses in g, including liquids. Only Lot No. is editable.' in [m.value for m in app.markdown]
    assert f"Total mass: {sample['mass_g']:.1f} g / 600 mL" in [m.value for m in app.markdown]
    assert 'Enter measured Lab QC; review calculated API quantities (600 mL cup).' in [m.value for m in app.markdown]
    CASE.healthy(app)


def test_uat27_a_only_approved_display_source_changes_and_mutation_guards():
    import ast
    from tests.hpna03c_compatibility import UAT27_A_PARENT, UAT27_A_SOURCE_PINS, before_uat27_a
    for name in UAT27_A_SOURCE_PINS:
        raw = Path(name).read_bytes()
        parent = subprocess.check_output(["git", "show", f"{UAT27_A_PARENT}:{name}"])
        assert before_uat27_a(raw, name) == parent
        for bad in (parent, raw[:-1], raw + b"# unauthorized\n",
                    raw.splitlines(keepends=True)[0] + raw, bytes([raw[0] ^ 1]) + raw[1:]):
            assert bad != raw
            with pytest.raises(AssertionError):
                before_uat27_a(bad, name)
    for name in ("main.py", "phase_7_lab.py"):
        current = ast.parse(Path(name).read_bytes())
        parent = ast.parse(subprocess.check_output(["git", "show", f"{UAT27_A_PARENT}:{name}"]))
        if name == "main.py":
            def styles(tree):
                return [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute) and node.func.attr == "html"]
            live, old = styles(current), styles(parent)
            assert len(live) == len(old) == 2 and ast.dump(live[0]) == ast.dump(old[0])
            assert "stNumberInputStepDown" in live[1].args[0].value
            assert "_phase6_preflush_tabs" in live[1].args[0].value
            live[1].args = old[1].args
        else:
            editors = [node for node in ast.walk(current) if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name) and node.func.id == "persistent_data_editor"]
            assert len(editors) == 2
            fixed = [node for node in editors if any(kw.arg == "num_rows" and kw.value.value == "fixed"
                                                     for kw in node.keywords)]
            assert len(fixed) == 1
            flags = [kw for kw in fixed[0].keywords if kw.arg == "hide_index"]
            assert len(flags) == 1 and flags[0].value.value is True
            fixed[0].keywords = [kw for kw in fixed[0].keywords if kw.arg != "hide_index"]
        assert ast.dump(current) == ast.dump(parent)


@pytest.mark.parametrize("fluids,system", [
    ([], "Spacer"), (["Pre Flush"], "Spacer"), (["Spacer"], "Spacer"),
    (["Spacer"], "Mud System"), (["Pre Flush", "Spacer"], "Spacer"),
    (["Pre Flush", "Spacer"], "Mud System"),
])
def test_uat27_a_phase6_tabs_preserve_sources_and_quantities(fluids, system):
    from test_round13a_a1_standalone_spacer import state
    from standalone_spacer import SYSTEM_CONFIG_KEY
    s = state(job='CSG 9 5/8"')
    s["fluids_config"]["active"] = fluids
    if "Pre Flush" in fluids:
        s["fluids_config"]["params"]["Pre Flush"] = {
            "volume": 5., "density": "80", "pump_rate": "4", "material_name": "Fresh Water"}
        s["preflush_config"] = {"type": "Fresh Water Only", "dead_vol": 0.}
    if system == "Mud System":
        s["fluids_config"][SYSTEM_CONFIG_KEY] = {"system": system, "dead_vol": 0.}
    if fluids:
        ps.refresh_fluids(s)
    app = CASE.app(s)
    CASE.phase(app, "phase6")
    CASE.healthy(app)
    assert [t.label for t in app.tabs] == (
        (["Pre-flush"] if "Pre Flush" in fluids else []) + (["Spacer"] if "Spacer" in fluids else []))
    saved = audit.round_trip(app.session_state.to_dict())
    assert saved["fluids_config"]["active"] == fluids
    assert saved["fluids_config"].get(SYSTEM_CONFIG_KEY) == s["fluids_config"].get(SYSTEM_CONFIG_KEY)
