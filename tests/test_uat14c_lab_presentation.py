from tests.hpna03c_compatibility import before_uat29_a
from tests.hpna03c_compatibility import before_uat28_i
from tests.hpna03c_compatibility import before_uat28_h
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
    titles = [x.value for x in app.tabs[0].get('markdown') if 'gux-section-heading' in x.value]
    expected = ['Rheology Test', 'Fluid Loss &amp; Free Water',
                'Thickening Time &amp; Surface Sample', 'Compressive Strength Test']
    stripped = [x.replace('<h3 class="gux-section-heading" data-gux-density="normal">', '').replace('</h3>', '')
                for x in titles if x.endswith('</h3>')]
    assert [x for x in stripped if x in expected] == expected
    assert not any('Enter Time (HH:MM)' in w.label for w in app.text_input)
    hours = [w for w in app.number_input if w.key == lab_widget_key(app, '_qc_surface_hours_in_main_') and w.label == 'Surface Sample Hardening Time (h)']
    assert len(hours) == 1 and hours[0].key.startswith('_qc_surface_hours_in_main_')
    sequence = list(app.tabs[0])
    def _gux_heading(title):
        return '<h3 class="gux-section-heading" data-gux-density="normal">%s</h3>' % title
    thickening = next(i for i, w in enumerate(sequence) if w.type == 'markdown' and w.value == _gux_heading('Thickening Time &amp; Surface Sample'))
    compressive = next(i for i, w in enumerate(sequence) if w.type == 'markdown' and w.value == _gux_heading('Compressive Strength Test'))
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
    # GUX-R4: the RPM fields now live inside the Rheology Test panel body
    # (one presentational nesting level); collect them by descendants.
    assert [tab.label for tab in app.tabs] == ["Main", "Displacement Fluid (Mud)"]
    def _descendants(node):
        for child in getattr(node, 'children', {}).values():
            yield child
            yield from _descendants(child)
    for tab in app.tabs:
        direct = [w for w in _descendants(tab) if getattr(w, 'key', None) in {lab_widget_key(app, f'_rheo_main_bhct_down_{rpm}_') for rpm in (300,200,100,60,30,6,3)}]
        assert [w.label for w in direct] == ([f'{rpm} RPM' for rpm in (300,200,100,60,30,6,3)] if tab.label == 'Main' else [])
        assert len(direct) == {"Main": 7, "Displacement Fluid (Mud)": 0}[tab.label]
    result = eng.validate_lab_rheology(cement['lab_qc_params']['Main'], 'Main')
    assert result['bhct_down']['iod'] is not None
    # The existing density rejection keeps its exact cause/severity; only its
    # human-facing phase reference is restated by I05.
    CASE.phase(app, 'phase4')
    app.text_input(key='den_Main').set_value('70').run()
    CASE.phase(app, 'phase7')
    assert 'Main: invalid input from Phase IV or Phase V (slurry density 70.0 pcf is outside the realistic 75-180 pcf range for a cement slurry). Correct it before syncing lab quantities.' in [e.value for e in app.error]
    main_tab = next(tab for tab in app.tabs if tab.label == 'Main')
    assert not [b for b in main_tab.button if b.label == 'Confirm Measured Lab Results']
    assert app.session_state['fluids_config']['params']['Main']['density'] == '70'


def test_phase6_neutral_original_heading():
    app = CASE.app(spacer_state())
    CASE.phase(app, 'phase6')
    assert any('Material Requirements</h3>' in w.value for w in app.markdown)
    assert not any('Material Requirements</div>' in w.value for w in app.markdown)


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
    assert next(w for w in app.button if w.label == 'Confirm Measured Lab Results').disabled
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
    next(w for w in restored.button if w.label == 'Confirm Measured Lab Results').click().run()
    assert eng.compute_phase_status(restored.session_state)['phase7']['level'] == 'ok'


def test_free_water_45_feedback_distinguishes_unmeasured_zero_and_nonzero(cement):
    app = CASE.app(deepcopy(cement))
    CASE.phase(app, 'phase7')
    qc = app.session_state['lab_qc_params']['Main']
    reference = qc['free_water']
    key = lab_widget_key(app, '_qc_fw45_in_main_')
    for value, display in ((None, '—'), (0.0, '0.0 mL'), (1.7, '1.7 mL')):
        next(w for w in app.number_input if w.key == key).set_value(value).run()
        labels = [box.value for box in app.info if box.value.startswith('**FW:**')]
        assert labels == []  # Raw values are inputs; no duplicate result boxes.
        inputs = [w for w in app.number_input if w.key == key]
        assert len(inputs) == 1 and inputs[0].label == 'Free Water (45°) (mL)'
        assert inputs[0].value == value
        assert app.session_state['lab_qc_params']['Main']['free_water'] == reference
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
    next(w for w in app.button if w.label == 'Confirm Measured Lab Results').click().run()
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
    assert sum('API Fluid Loss (mL/30 min):' in x.value for x in app.info) == 1
    assert not any('**FW:**' in x.value for x in app.info)
    assert {'Free Water (90°) (mL)', 'Free Water (45°) (mL)'} <= {w.label for w in app.number_input}
    assert not any('API Fluid Loss (mL/30 min):' in x.value or '**FW:**' in x.value or ' result:' in x.value for x in app.success)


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
            assert configs['Unit']['alignment'] == 'center'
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
    assert any('Target Batch (lb or gal)' in t.value.columns and len(t.value) for t in app.table)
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
    # GUX-R4: both inline style blocks moved (tokenized) into the single
    # ui_sections.install_styles() owner; main.py itself carries no styles.
    live_calls = static_html_calls(Path('main.py').read_bytes())
    assert len(live_calls) == 0
    live_calls = static_html_calls(Path('ui_sections.py').read_bytes())
    assert len(live_calls) == 1
    import ui_sections as _ui_owner
    style = _ui_owner._build_stylesheet(native_primary='#003D83', native_sidebar_bg='#173B61')
    assert isinstance(style, str)
    assert style.strip().startswith('<style>') and style.strip().endswith('</style>')
    assert style.count('<style>') == style.count('</style>') == 1
    assert all(token not in style.casefold() for token in ('javascript', 'url(', '<script'))
    assert all(keyword.arg != 'unsafe_allow_javascript' for keyword in live_calls[0].keywords)
    # The B8 static-table rule survives the relocation through the token
    # contract with identical selector and declaration.
    assert ':is([class^="st-key-b8_static_"], [class*=" st-key-b8_static_"])' in style
    assert 'text-align: center !important;' in style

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
    summaries = 'Powder: % BWOC · Liquid: gal/sk · Salt: % BWOW'
    expected = ["**Mix method:** Use **'Dry Blend'** for powders pre-blended with bulk cement (no dead volume penalty) and **'In Mix Water'** for chemicals dissolved in the mixing tank.",
                "**NaCl / Salt:** Enter % BWOW (weight of water). Salt is always included in mix water; its totals include the selected water volume and, in the last column, dead volume.",
                "**Material selection:** Listed commercial brands automatically set Material Type and Physical State from the catalog. Manual edits to these fields reset to catalog values on the next edit.",
                "For an unlisted material, select **'Other (Custom)'** in Name, then enter the custom name and material type below the table."]
    for tab in app.tabs:
        disclosures = [x for x in tab.get('expander') if x.label == 'Mixing & Material Guidance']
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
    assert [m.value for m in app.metric if m.label == "Fresh Water (Target Batch)"] == [f"{recipe['water_base_bbl']:.2f} bbl"]
    assert [m.value for m in app.metric if m.label == "Fresh Water (Including Dead Volume)"] == [f"{recipe['water_total_bbl']:.2f} bbl"]
    assert 'Doses per bbl fresh water, including Defoamer; final column includes dead volume for every material.' not in values
    closure = f"Mixed volume: {recipe['mixed_volume_bbl']:.1f} bbl; programmed pumped volume: {recipe['pumped_volume_bbl']:.1f} bbl. Closure residuals — mass: {recipe['closure']['mass_lb']:.3g} lb; volume: {recipe['closure']['volume_bbl']:.3g} bbl; density: {recipe['closure']['density_pcf']:.3g} pcf."
    assert closure not in values
    assert [info.value for info in app.info if recipe["note"] in info.value] == [
        f"**Generated Note:** {recipe['note']}"]
    CASE.phase(app,'phase7'); sample = lab_sample(formulation_from_state(app.session_state))
    assert 'Calculated sample; all masses in g, including liquids. Only Lot No. is editable.' in [m.value for m in app.markdown]
    assert f"Total Sample Mass (g): **{sample['mass_g']:.1f}**" in [m.value for m in app.markdown]
    assert 'Enter measured Lab QC; review calculated API quantities (600 mL cup).' not in [m.value for m in app.markdown]
    assert sum('Blend &amp; Additives (600 mL Cup)</h3>' in m.value for m in app.markdown) == 1
    CASE.healthy(app)

    assert [m.label for m in app.metric if m.label.startswith("BH")] == ["BHCT (°F)", "BHST (°F)"]
    assert [m.value for m in app.metric if m.label == "BHCT (°F)"] == [str(app.session_state["well_data"]["bhct"])]
    assert [m.value for m in app.metric if m.label == "BHST (°F)"] == [str(app.session_state["well_data"]["bhst"])]
    # Pure render fixture: unfinished references and actual zero stay distinct;
    # no Lab review or export admission is forged by this display control.
    from streamlit.testing.v1 import AppTest
    for bhct, bhst, shown in ((None, " ", ["—", "—"]), (0, 0, ["0", "0"])):
        source = app.session_state.to_dict()
        source["well_data"] = {**source["well_data"], "bhct": bhct, "bhst": bhst}
        view = AppTest.from_string("import phase_7_lab; phase_7_lab.render()")
        from project_state import is_project_key
        for key, value in source.items():
            if is_project_key(key):
                view.session_state[key] = value
        view.run()
        assert not view.exception
        assert [m.value for m in view.metric if m.label in ("BHCT (°F)", "BHST (°F)")] == shown
        assert not [m for m in view.metric if m.label == "BHSP (psi)"]
        assert [c.value for c in view.caption].count("Source: Phase II & III") == 1
        assert view.session_state["well_data"]["bhct"] == bhct
        assert view.session_state["well_data"]["bhst"] == bhst


def test_uat27_a_only_approved_display_source_changes_and_mutation_guards():
    import ast
    from tests.hpna03c_compatibility import (UAT27_A_PARENT, UAT27_A_SOURCE_PINS,
                                              before_uat27_a, before_gux_r4, GUX_R4_BASE, before_uat28_d, before_uat28_e, before_uat28_f, before_uat28_g)
    # Historical UAT27-A proof (intact original semantics): the strict GUX-R4
    # inverse reconstructs the independently pinned current-Main base, and that
    # genuine normalized base feeds the untouched historical equality and the
    # original negative set at the original UAT27-A boundary.
    for name in UAT27_A_SOURCE_PINS:
        base = before_gux_r4(before_uat28_d(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name), name), name), name), name), name)  # current -> GUX-R4 base
        parent = subprocess.check_output(["git", "show", f"{UAT27_A_PARENT}:{name}"])
        assert before_uat27_a(base, name) == parent
        for bad in (parent, base[:-1], base + b"# unauthorized\n",
                    base.splitlines(keepends=True)[0] + base, bytes([base[0] ^ 1]) + base[1:]):
            assert bad != base
            with pytest.raises(AssertionError):
                before_uat27_a(bad, name)
    # The GUX-R4 layer itself fails closed on its own boundary (kept separate so
    # these negatives cannot mask or replace the historical UAT27-A ones above;
    # the helper-existence guard runs inside every before_gux_r4 call).
    for name in UAT27_A_SOURCE_PINS:
        live = before_uat28_d(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name), name), name), name), name)
        for bad in (live[:-1], live + b"# unauthorized\n",
                    live.splitlines(keepends=True)[0] + live, bytes([live[0] ^ 1]) + live[1:]):
            assert bad != live
            with pytest.raises(AssertionError):
                before_gux_r4(bad, name)
    for name in ("main.py", "phase_7_lab.py"):
        current = ast.parse(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name), name), name), name))
        if name == "main.py":
            # GUX-R4: the two inline style blocks moved verbatim (tokenized)
            # into ui_sections.install_styles(); main.py itself now carries
            # zero st.html calls and one import + call of the shared owner.
            def styles(tree):
                return [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute) and node.func.attr == "html"]
            base = ast.parse(subprocess.check_output(["git", "show", f"{GUX_R4_BASE}:{name}"]))
            base_style_stmts = [n for n in base.body
                                if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                                and isinstance(n.value.func, ast.Attribute)
                                and n.value.func.attr == "html"]
            assert len(styles(current)) == 0 and len(base_style_stmts) == 2
            owners = styles(ast.parse(Path("ui_sections.py").read_text()))
            assert len(owners) == 1
            import ui_sections
            payload = ui_sections._build_stylesheet(native_primary='#003D83',
                                                    native_sidebar_bg='#173B61')
            assert "stNumberInputStepDown" in payload
            assert "_phase6_preflush_tabs" in payload
            # Approved relocation, independently compared: candidate minus the
            # shared owner wiring vs current-Main minus the two relocated style
            # statements (each side derived from independent bytes; no
            # self-derived parent substitution).
            current = gux_r4_display_normalized(current)
            base.body = [n for n in base.body if n not in base_style_stmts]
            assert ast.dump(current) == ast.dump(base)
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
            parent = ast.parse(subprocess.check_output(["git", "show", f"{UAT27_A_PARENT}:{name}"]))
            current = gux_r4_display_normalized(current)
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
    assert [t.label for t in app.tabs] == (["Pre-flush", "Spacer"] if "Pre Flush" in fluids and "Spacer" in fluids else [])
    saved = audit.round_trip(app.session_state.to_dict())
    assert saved["fluids_config"]["active"] == fluids
    assert saved["fluids_config"].get(SYSTEM_CONFIG_KEY) == s["fluids_config"].get(SYSTEM_CONFIG_KEY)


def gux_r4_display_normalized(tree):
    """Strip the approved GUX-R4 presentation wrappers/heading forms (test-only
    same-class adaptation for the UAT27-A AST equality check)."""
    import ast as _ast

    class Norm(_ast.NodeTransformer):
        def _orig_heading(self, text):
            return ("markdown", "#### " + text)

        def visit_With(self, node):
            self.generic_visit(node)
            if not node.items:
                return node
            ctx = node.items[0].context_expr
            if (isinstance(ctx, _ast.Call) and isinstance(ctx.func, _ast.Attribute)
                    and isinstance(ctx.func.value, _ast.Name) and ctx.func.value.id == "ui_sections"
                    and ctx.func.attr in ("section_panel", "dataset_band")):
                if ctx.func.attr == "dataset_band":
                    return node.body
                heading = ctx.args[1].value if isinstance(ctx.args[1], _ast.Constant) else None
                if heading is None:
                    return node.body
                call = _ast.Call(
                    func=_ast.Attribute(value=_ast.Name(id="st", ctx=_ast.Load()),
                                        attr="markdown", ctx=_ast.Load()),
                    args=[_ast.Constant(value="#### " + heading)], keywords=[])
                return [_ast.Expr(value=call)] + node.body
            return node

        def visit_Call(self, node):
            self.generic_visit(node)
            if not (isinstance(node.func, _ast.Attribute) and isinstance(node.func.value, _ast.Name)
                    and node.func.value.id == "ui_sections"):
                return node
            if node.func.attr in ("phase_heading", "section_heading", "subsection_heading"):
                text = node.args[0].value if isinstance(node.args[0], _ast.Constant) else "gux"
                if node.func.attr == "phase_heading":
                    return _ast.Call(
                        func=_ast.Attribute(value=_ast.Name(id="st", ctx=_ast.Load()), attr="header",
                                            ctx=_ast.Load()),
                        args=[_ast.Constant(value=text)], keywords=[])
                if node.func.attr == "subsection_heading":
                    return _ast.Call(
                        func=_ast.Attribute(value=_ast.Name(id="st", ctx=_ast.Load()), attr="markdown",
                                            ctx=_ast.Load()),
                        args=[_ast.Constant(value="#### " + text)], keywords=[])
                return _ast.Call(
                    func=_ast.Attribute(value=_ast.Name(id="st", ctx=_ast.Load()), attr="subheader",
                                        ctx=_ast.Load()),
                    args=[_ast.Constant(value=text)], keywords=[])
            return node

        def visit_Expr(self, node):
            self.generic_visit(node)
            if (isinstance(node.value, _ast.Call) and isinstance(node.value.func, _ast.Attribute)
                    and isinstance(node.value.func.value, _ast.Name)
                    and node.value.func.value.id == "ui_sections"
                    and node.value.func.attr == "install_styles"):
                return None  # relocated stylesheet owner; compared separately
            return node

        def visit_Import(self, node):
            if any(a.name == "ui_sections" for a in node.names):
                return None
            return node

        def visit_Module(self, node):
            self.generic_visit(node)
            self._revert_enumerated_repositions(node)
            return node

        def _revert_enumerated_repositions(self, tree):
            # Revert the two approved GUX-R4 heading relocations and the
            # helper heading reposition so the pre-GUX AST equality holds.
            # (a) _render_rheology: "#### Rheology test" back to function top.
            for func in [n for n in _ast.walk(tree) if isinstance(n, _ast.FunctionDef)]:
                body = func.body
                for i, stmt in enumerate(body):
                    if (isinstance(stmt, _ast.Expr) and isinstance(stmt.value, _ast.Call)
                            and stmt.value.args and isinstance(stmt.value.args[0], _ast.Constant)
                            and stmt.value.args[0].value == "#### Rheology test" and i > 0):
                        body.insert(0, body.pop(i))
                        break
            # (b) the blend title moves back inside its original col_h1 column
            # (the sequence lives nested inside the tab loop, so scan every
            # statement list in the tree).
            for holder in [n for n in _ast.walk(tree)
                           if isinstance(getattr(n, "body", None), list)
                           and (isinstance(n, (_ast.Module, _ast.FunctionDef, _ast.For, _ast.With, _ast.If,
                                               _ast.Try, _ast.While, _ast.AsyncFunctionDef)))]:
                body = holder.body
                for i in range(len(body) - 2):
                    stmt, assign, with_h1 = body[i], body[i + 1], body[i + 2]
                    if (isinstance(stmt, _ast.Expr) and isinstance(stmt.value, _ast.Call)
                            and stmt.value.args and isinstance(stmt.value.args[0], _ast.Constant)
                            and stmt.value.args[0].value == "#### Blend & additives (API lab basis — 600 mL cup)"
                            and isinstance(assign, _ast.Assign) and assign.targets
                            and isinstance(assign.targets[0], _ast.Tuple)
                            and [el.id for el in assign.targets[0].elts if isinstance(el, _ast.Name)] == ["col_h1", "col_h2"]
                            and isinstance(with_h1, _ast.With) and isinstance(with_h1.items[0].context_expr, _ast.Name)
                            and with_h1.items[0].context_expr.id == "col_h1"):
                        with_h1.body.insert(0, body.pop(i))
                        break

    return Norm().visit(tree)


def test_uat28_d_exact_parent_projection_and_mutation_negatives():
    from tests.hpna03c_compatibility import before_uat28_d, UAT28_D_PARENT, before_gux_r4
    from pathlib import Path
    from subprocess import check_output
    import pytest
    filename = "phase_6_spacer.py"
    source = before_uat28_h(before_uat28_i(before_uat29_a(Path(filename).read_bytes(), filename), filename), filename)
    parent = check_output(["git", "show", f"{UAT28_D_PARENT}:{filename}"])
    assert before_uat28_d(source, filename) == parent
    assert before_gux_r4(parent, filename)
    for bad in (parent, source[:-1], source+b"# unauthorized\n", source+source, bytes([source[0]^1])+source[1:]):
        with pytest.raises(AssertionError):
            before_uat28_d(bad, filename)
    for bad in (parent[:-1], parent+b"# unauthorized\n", bytes([parent[0]^1])+parent[1:]):
        with pytest.raises(AssertionError):
            before_gux_r4(bad, filename)
    raw=Path("phase_7_lab.py").read_bytes()
    assert before_uat28_d(raw,"phase_7_lab.py")==raw


def test_uat28_d_ordinary_invalid_preflush_is_local_but_phase_stays_incomplete():
    from test_round13a_a1_standalone_spacer import state
    from engineering_tools import compute_phase_status
    s=state(job='CSG 9 5/8"');s['fluids_config']['active'].insert(0,'Pre Flush')
    s['fluids_config']['params']['Pre Flush']={'volume':5.,'density':'bad','pump_rate':'4','material_name':'Fresh Water'}
    app=CASE.app(s);CASE.phase(app,'phase6');CASE.healthy(app)
    assert any('Review the Pre-flush source' in e.value for e in app.error)
    assert app.table  # the independently valid Spacer still has its own projection
    assert compute_phase_status(app.session_state)['phase6']['level']!='ok'
    assert [t.label for t in app.tabs]==['Pre-flush','Spacer']
    for active, operational in [([],False),(['Spacer Ahead'],True),(['Spacer Behind'],True)]:
        s=state();s['fluids_config']['active']=active
        app=CASE.app(s);CASE.phase(app,'phase6');CASE.healthy(app)
        assert not app.tabs and not app.table
        message='Spacer Ahead/Behind are operational fluids configured in Phase IV; no chemical formulation is required.'
        assert any(i.value==message for i in app.info)==operational
        assert any(b.label=='Go to Phase IV' for b in app.button)==(not operational)


def test_uat28_e_strict_parent_projection_and_original_negative_boundaries():
    from tests.hpna03c_compatibility import before_uat28_e, UAT28_E_PARENT, UAT28_E_PHASE7_PINS, before_gux_r4
    name = 'phase_7_lab.py'
    current = before_uat28_h(before_uat28_i(before_uat29_a(Path(name).read_bytes(), name), name), name)
    parent = subprocess.check_output(['git', 'show', f'{UAT28_E_PARENT}:{name}'])
    assert hashlib.sha256(parent).hexdigest() == UAT28_E_PHASE7_PINS[0]
    assert before_uat28_e(current, name) == parent
    assert before_gux_r4(parent, name)
    for bad in (parent, current[:-1], current + b'# unauthorized\n', bytes([current[0] ^ 1]) + current[1:]):
        assert bad != current
        with pytest.raises(AssertionError):
            before_uat28_e(bad, name)
    with pytest.raises(AssertionError):
        before_gux_r4(parent + b'# unauthorized\n', name)
    raw = Path('phase_6_spacer.py').read_bytes()
    assert before_uat28_e(raw, 'phase_6_spacer.py') == raw


def test_uat28_e_spacer_alias_lots_preserve_canonical_numbers_and_disabled_identity():
    import phase_7_lab as lab
    from unittest.mock import patch
    from types import SimpleNamespace
    from test_round13a_a2_spacer_lab import measured, hydraulic_lab_state
    state = measured(hydraulic_lab_state())
    raw = ps.refresh_spacer_lab(state).copy(deep=True)
    view = lab._spacer_lab_display(raw)
    index = raw.index[raw.Material.eq('O-Spacer')][0]
    assert view.loc[index, 'Material'] == 'Spacer'
    assert set(view['Unit']) <= {'lb/bbl Fresh Water','gal/bbl Fresh Water','mL/600 mL Finished Spacer'}
    pd.testing.assert_frame_equal(raw, state['lab_grid_dfs']['Spacer'])
    state['_compiled_doc_bytes'] = b'current-marker'
    with patch.object(lab.st, 'session_state', state):
        same = lab._commit_spacer_lots(view, view)
        pd.testing.assert_frame_equal(same, raw)
        assert state['lab_qc_params']['Spacer']['reviewed']
        assert state['_compiled_doc_bytes'] == b'current-marker'
        changed = view.copy();changed.loc[index,'Lot No'] = 'E alias lot'
        changed.loc[index,'Mass'] = '999999';changed.loc[index,'Unit'] = 'forged'
        saved = lab._commit_spacer_lots(changed, view)
        expected = raw.copy();expected.loc[index,'Lot No'] = 'E alias lot'
        pd.testing.assert_frame_equal(saved, expected)
        assert not state['lab_qc_params']['Spacer']['reviewed'] and '_compiled_doc_bytes' not in state
        state['lab_grid_dfs']['Spacer'] = saved
        cleared = changed.copy();cleared.loc[index,'Lot No'] = ''
        state['lab_grid_dfs']['Spacer'] = lab._commit_spacer_lots(cleared, view)
        pd.testing.assert_frame_equal(state['lab_grid_dfs']['Spacer'], raw)
        forged = view.copy();forged.loc[index,'Material'] = 'Salt';forged.loc[index,'Lot No'] = 'wrong ingredient'
        pd.testing.assert_frame_equal(lab._commit_spacer_lots(forged, view), raw)
    restored = audit.round_trip(state)
    pd.testing.assert_frame_equal(restored['lab_grid_dfs']['Spacer'], raw)


@pytest.mark.parametrize('slurry', ['Main', 'Scavenger'])
def test_uat28_e_cement_scavenger_view_canonical_identity_and_json(slurry, tmp_path):
    import phase_7_lab as lab
    from test_uat_round6_scavenger_bhct import state_for
    from test_uat_round10c_integration import save_project
    app = CASE.app(state_for(slurry));CASE.phase(app,'phase7')
    frame = next(w for w in app.dataframe if '_editor_lab_tbl_' in w.proto.id)
    canonical = app.session_state['lab_grid_dfs'][slurry].copy()
    assert canonical.loc[canonical.Unit.eq('BWOW'),'Material'].tolist() == ['Base Water']
    assert frame.value.loc[frame.value.Unit.eq('BWOW'),'Material'].tolist() == ['Fresh Water']
    pd.testing.assert_frame_equal(app.session_state['lab_payload_'+slurry]['grid'], canonical)
    view = lab._cement_lab_display(canonical)
    edited = view.copy();water=edited.index[edited['_cement_base_water'].eq(True)][0]
    edited.loc[water,'Lot No'] = 'E water lot'
    edited = pd.concat([edited,pd.DataFrame([{'Material':'Fresh Water','Concentration':'1','Unit':'% BWOC','Mass':'1','Lot No':'custom','_cement_base_water':False}])],ignore_index=True)
    recovered = lab._canonical_cement_lab_grid(edited,view)
    assert recovered.iloc[-1]['Material'] == 'Fresh Water'
    assert recovered.loc[water,'Material'] == 'Base Water' and recovered.loc[water,'Lot No'] == 'E water lot'
    assert '_cement_base_water' not in recovered
    deleted = view.drop(index=water).reset_index(drop=True)
    previous = view.drop(index=water).reset_index(drop=True)
    assert 'Base Water' not in lab._canonical_cement_lab_grid(deleted,previous)['Material'].tolist()
    renamed = view.copy();renamed.loc[water,'Material'] = 'Operator Water'
    assert lab._canonical_cement_lab_grid(renamed,view).loc[water,'Material'] == 'Operator Water'
    raw=save_project(app)
    assert b'_cement_base_water' not in raw
    if slurry == 'Scavenger':
        (tmp_path / 'scavenger-source.json').write_bytes(raw)
    restored=CASE.app(audit.round_trip(app.session_state.to_dict()));CASE.phase(restored,'phase7')
    pd.testing.assert_frame_equal(restored.session_state['lab_grid_dfs'][slurry],canonical)
