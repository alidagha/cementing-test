from test_audit_regressions import legacy_lab_button
"""Round 2 Batch 4: one editable g/cm³ contract for formulation and lab."""
import json
import unittest
from unittest.mock import patch

import pandas as pd
import test_audit_regressions as audit
import editor_state
import materials_db
from engineering_tools import (DEFAULT_LIQUID_PROPERTIES, DEFAULT_POWDER_DENSITIES_PCF,
    resolve_additive_density, compute_phase_status,
    calculate_slurry_from_components)
from phase_5_cement import (_commit_custom_identity, _normalize_additive_rows, REQUIRED_ADDITIVE_COLUMNS,
    build_components, calculate_base_results)
from phase_7_lab import build_lab_df_from_phase5
from project_state import lab_source_signature
import pytest
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")


def row(name, method='In Mix Water', density=None):
    _, kind, state = materials_db.resolve_known_material(name)
    return {'Material Type': kind, 'Name': name, 'Physical State': state,
            'Mix Method': method, 'User Input': 2.0 if name == 'SALT' else .1 if state == 'Liquid' else .5,
            'Density': density}


class Round2DensityUAT(unittest.TestCase):
    app = audit.AuditRegressions.app
    phase = audit.AuditRegressions.phase
    healthy = audit.AuditRegressions.healthy
    configured_app = audit.AuditRegressions.configured_app
    export = audit.AuditRegressions.export
    assert_export_blocked = audit.AuditRegressions.assert_export_blocked

    def editor(self, app):
        return next(e for e in app.dataframe if '_editor_additives_main_' in e.proto.id)

    def edit_rows(self, app, edits):
        widgets = app._tree.get_widget_states()
        event = widgets.widgets.add()
        event.id = self.editor(app).proto.id
        event.string_value = json.dumps({'edited_rows': edits, 'added_rows': [], 'deleted_rows': []})
        app._run(widgets)
        self.healthy(app)

    def test_catalog_coverage_and_prefill_every_recognized_name(self):
        for name in materials_db.ALL_MATERIAL_NAMES:
            with self.subTest(name=name):
                source = row(name)
                liquid = source['Physical State'] == 'Liquid'
                table = DEFAULT_LIQUID_PROPERTIES if liquid else DEFAULT_POWDER_DENSITIES_PCF
                prop = table[name.casefold()]
                expected = prop['density_ppg'] / (62.4 / 7.48051945) if liquid else prop / 62.4
                for method in ('In Mix Water', 'Dry Blend'):
                    source['Mix Method'] = method
                    result = _normalize_additive_rows(pd.DataFrame([source]))
                    self.assertEqual(result.at[0, 'Density'], expected)
                    self.assertEqual(result.at[0, 'Mix Method'], method)
                    self.assertEqual(result.at[0, 'Physical State'], source['Physical State'])

    def test_untouched_defaults_preserve_exact_engineering_and_lab_results(self):
        for name in materials_db.ALL_MATERIAL_NAMES:
            source = row(name)
            if source['Material Type'] == 'Cement':
                continue  # Base cement remains the separate selector.
            methods = ('In Mix Water', 'Dry Blend') if source['Physical State'] == 'Powder' else ('In Mix Water',)
            for method in methods:
                with self.subTest(name=name, method=method):
                    source['Mix Method'] = method
                    before = pd.DataFrame([source])
                    after = _normalize_additive_rows(before)
                    old = build_components(before)
                    new = build_components(after)
                    self.assertEqual(new, old)
                    p = {'cmt_sg': 3.2, 'dead_vol': 20, 'mix_water': 30, 'total_sacks': 100, 'tank_name': 'Test'}
                    self.assertEqual(calculate_base_results(p, 50, 118, *new), calculate_base_results(p, 50, 118, *old))
                    pd.testing.assert_frame_equal(build_lab_df_from_phase5(after, recalculate_mass=True),
                                                  build_lab_df_from_phase5(before, recalculate_mass=True))
                    if not name.casefold() == 'salt':
                        if source['Physical State'] == 'Liquid':
                            prop = DEFAULT_LIQUID_PROPERTIES[name.casefold()]
                            self.assertEqual(new[1][0]['density_ppg'], prop['density_ppg'])
                            self.assertEqual(new[1][0]['lab_factor'], prop['lab_factor'])
                        else:
                            self.assertEqual(new[0][0]['density_pcf'], DEFAULT_POWDER_DENSITIES_PCF[name.casefold()])

    def test_manual_overrides_change_engine_and_lab_on_both_mix_paths(self):
        for name, method, density in (('O-uniFLC5', 'In Mix Water', 1.5),
                ('Bentonite', 'Dry Blend', 2.8), ('Micro Silica', 'Dry Blend', 2.3),
                ('O-GAS BLOCK', 'In Mix Water', 1.2)):
            with self.subTest(name=name, method=method):
                default = _normalize_additive_rows(pd.DataFrame([row(name, method)]))
                edited = default.copy(); edited.at[0, 'Density'] = density
                edited = _normalize_additive_rows(edited, default)
                self.assertEqual(edited.at[0, 'Density'], density)
                powders, liquids, salt = build_components(edited)
                if liquids:
                    self.assertEqual(liquids[0]['density_ppg'], density * (62.4 / 7.48051945))
                    self.assertEqual(liquids[0]['lab_factor'], density * (62.4 / 7.48051945) / 110.0)
                else:
                    self.assertEqual(powders[0]['density_pcf'], density * 62.4)
                expected = calculate_slurry_from_components(118, 50, powders=powders, liquids=liquids, salt_pct=salt)
                params = {'cmt_sg': 3.2, 'dead_vol': 20}
                calculated = calculate_base_results(params, 50, 118, powders, liquids, salt)
                self.assertEqual(calculated, expected)
                self.assertNotEqual(calculated, calculate_base_results(params, 50, 118, *build_components(default)))
                self.assertFalse(build_lab_df_from_phase5(edited, recalculate_mass=True).equals(
                    build_lab_df_from_phase5(default, recalculate_mass=True)))
                custom = edited.copy(); custom.at[0, 'Name'] = 'Other (Custom)'
                custom.at[0, 'Material Type'] = 'Other (Custom)'
                with self.assertRaises(ValueError): build_components(custom)
                custom.at[0, 'Name'] = 'FIELD-X'
                custom.at[0, 'Material Type'] = 'Local Material'
                self.assertEqual(build_components(custom), (powders if not powders else [dict(powders[0], name='FIELD-X')],
                    liquids if not liquids else [dict(liquids[0], name='FIELD-X')], salt))
                a = build_lab_df_from_phase5(edited, recalculate_mass=True)
                b = build_lab_df_from_phase5(custom, recalculate_mass=True)
                self.assertEqual(a['Mass'].tolist(), b['Mass'].tolist())

    def test_name_change_resets_density_without_cross_row_leaks(self):
        before = _normalize_additive_rows(pd.DataFrame([row('Micro Silica'), row('O-GAS BLOCK')]))
        before.at[0, 'Density'] = 2.3
        edited = before.copy(); edited.at[0, 'Name'] = 'Hidense'
        result = _normalize_additive_rows(edited, before)
        self.assertEqual(result.at[0, 'Density'], 5.2)
        self.assertEqual(result.at[1, 'Density'], 1.05)
        edited.at[0, 'Name'] = 'O-GAS BLOCK'
        self.assertEqual(_normalize_additive_rows(edited, before).at[0, 'Density'], 1.05)
        same = _normalize_additive_rows(before, before)
        self.assertEqual(same.at[0, 'Density'], 2.3)
        blank = before.copy(); blank.at[0, 'Density'] = None
        self.assertEqual(_normalize_additive_rows(blank, before).at[0, 'Density'], 137.3415375 / 62.4)

    def test_callback_commits_resets_before_navigation_and_aligns_deleted_rows(self):
        source = _normalize_additive_rows(pd.DataFrame([row('Micro Silica'), row('O-uniFLC5')]))
        source.at[1, 'Density'] = 1.5
        state = {'source': source, 'editor': {'edited_rows': {'1': {'Name': 'Hidense'}},
            'deleted_rows': [0], 'added_rows': [row('O-GAS BLOCK')]}, 'cement_additives_dfs': {}}
        with patch.object(editor_state.st, 'session_state', state):
            editor_state._commit_editor_change('editor', 'source', ('cement_additives_dfs', 'Main'), _normalize_additive_rows)
        saved = state['cement_additives_dfs']['Main']
        self.assertEqual(saved['Name'].tolist(), ['Hidense', 'O-GAS BLOCK'])
        self.assertEqual(saved['Density'].tolist(), [5.2, 1.05])
        pd.testing.assert_frame_equal(state['source'], source)

    def test_stale_custom_name_cannot_clear_a_committed_brand(self):
        selected = _normalize_additive_rows(pd.DataFrame([row('Hidense'), row('O-GAS BLOCK')]))
        state = {'cement_additives_dfs': {'Main': selected.copy(deep=True)},
                 'old_custom_name': '', 'revision': 1}
        with patch.object(editor_state.st, 'session_state', state):
            from project_state import fingerprint
            state['fluids_config'] = {'active':['Main']}
            owner=('CSG 20"', 'default_project', state['revision'],
                   fingerprint(state['cement_additives_dfs']['Main'].loc[1].to_dict()))
            _commit_custom_identity('Main', 1, 'Name', 'old_custom_name', 'revision', owner)
            pd.testing.assert_frame_equal(state['cement_additives_dfs']['Main'], selected)
            self.assertEqual(state['revision'], 1)

            state['cement_additives_dfs']['Main'].at[1, 'Name'] = 'Other (Custom)'
            state['old_custom_name'] = 'Local liquid'
            from project_state import fingerprint
            state['fluids_config'] = {'active':['Main']}
            owner=('CSG 20"', 'default_project', state['revision'],
                   fingerprint(state['cement_additives_dfs']['Main'].loc[1].to_dict()))
            _commit_custom_identity('Main', 1, 'Name', 'old_custom_name', 'revision', owner)
        saved = state['cement_additives_dfs']['Main']
        self.assertEqual(saved['Name'].tolist(), ['Hidense', 'Local liquid'])
        self.assertEqual(saved['Density'].tolist(), [5.2, 1.05])
        self.assertEqual(state['revision'], 2)

    def test_density_column_is_last_editable_gcm3_two_decimals(self):
        app = self.configured_app(audit.BATCH1_JOBS[0], additives=True)
        self.phase(app, 'phase5')
        proto = self.editor(app).proto
        self.assertEqual(list(proto.column_order), REQUIRED_ADDITIVE_COLUMNS + ['Density'])
        config = json.loads(proto.columns)['Density']
        self.assertEqual(config['label'], 'Additive Density (g/cm³)')
        self.assertEqual(config['type_config']['format'], '%.2f')
        self.assertFalse(config.get('disabled', False))

    def test_manual_first_edit_navigation_current_json_and_name_reset(self):
        app = self.configured_app(audit.BATCH1_JOBS[0])
        app.session_state['cement_additives_dfs']['Main'] = pd.DataFrame([
            row('O-uniFLC5'), row('Micro Silica', 'Dry Blend'), row('O-GAS BLOCK')])
        self.phase(app, 'phase5')
        self.edit_rows(app, {'0': {'Density': 1.5}, '1': {'Density': 2.3}, '2': {'Density': 1.2}})
        self.phase(app, 'phase2_3'); self.phase(app, 'phase5')
        self.assertEqual(app.session_state['cement_additives_dfs']['Main']['Density'].tolist(), [1.5, 2.3, 1.2])
        restored = self.app(audit.round_trip(app.session_state.to_dict()))
        self.phase(restored, 'phase5')
        self.assertEqual(restored.session_state['cement_additives_dfs']['Main']['Density'].tolist(), [1.5, 2.3, 1.2])
        self.edit_rows(restored, {'1': {'Name': 'Hidense'}})
        self.phase(restored, 'phase7')
        df = restored.session_state['cement_additives_dfs']['Main']
        self.assertEqual(df['Density'].tolist(), [1.5, 5.2, 1.2])
        self.assertEqual(df.at[1, 'Name'], 'Hidense')

    def test_custom_and_invalid_known_density_block_calculation(self):
        for state in ('Powder', 'Liquid'):
            for value in (None, '', 0, -1, float('nan'), float('inf'), 'broken'):
                with self.subTest(state=state, value=value):
                    df = pd.DataFrame([{'Material Type': 'Local Material', 'Name': 'FIELD-X',
                        'Physical State': state, 'Mix Method': 'In Mix Water', 'User Input': .1, 'Density': value}])
                    with self.assertRaises(ValueError): build_components(df)
                    with self.assertRaises(ValueError): build_lab_df_from_phase5(df, recalculate_mass=True)
            for value in (0, -1, float('inf'), 'broken'):
                with self.subTest(known_state=state, value=value):
                    with self.assertRaises(ValueError):
                        resolve_additive_density('O-GAS BLOCK' if state == 'Liquid' else 'Micro Silica', state, value)

    def test_density_edit_invalidates_existing_lab_signature_and_word(self):
        app = self.configured_app(audit.BATCH1_JOBS[0], additives=True)
        self.export(app)
        old = lab_source_signature(app.session_state, 'Main')
        self.phase(app, 'phase5'); self.edit_rows(app, {'0': {'Density': 1.2}})
        self.assertNotEqual(old, lab_source_signature(app.session_state, 'Main'))
        self.assertNotEqual(compute_phase_status(app.session_state)['phase7']['level'], 'ok')
        self.assertNotIn('_compiled_doc_bytes', app.session_state)
        self.assert_export_blocked(app)

    def test_salt_formula_ignores_display_density(self):
        before = _normalize_additive_rows(pd.DataFrame([row('SALT')]))
        after = before.copy(); after.at[0, 'Density'] = 5.0
        self.assertEqual(build_components(before), build_components(after))
        pd.testing.assert_frame_equal(build_lab_df_from_phase5(before, recalculate_mass=True),
                                      build_lab_df_from_phase5(after, recalculate_mass=True))

    def test_valid_exports_all_five_workflows_with_current_overrides(self):
        for job in audit.BATCH1_JOBS:
            with self.subTest(job=job):
                app = self.configured_app(job)
                app.session_state['cement_additives_dfs']['Main'] = pd.DataFrame([
                    row('O-uniFLC5', density=1.5), row('Micro Silica', 'Dry Blend', 2.3), row('O-GAS BLOCK', density=1.2)])
                self.phase(app, 'phase5'); self.phase(app, 'phase7')
                next(b for b in app.button if b.label == 'Sync With Phase V').click().run()
                legacy_lab_button(app).click().run()
                restored = self.app(audit.round_trip(app.session_state.to_dict()))
                self.phase(restored, 'phase5'); self.phase(restored, 'phase7')
                self.assertEqual(restored.session_state['cement_additives_dfs']['Main']['Density'].tolist(), [1.5, 2.3, 1.2])
                self.assertEqual(compute_phase_status(restored.session_state)['phase7']['level'], 'ok')
                self.export(restored)


if __name__ == '__main__':
    unittest.main()


@pytest.mark.parametrize('volume,water,dead,expected', [
    (100,60,10,'116.7 bbl'), (100,60,0,'100.0 bbl'), (100.5,60.125,10.25,'117.6 bbl'),
    (100,0,10,'N/A'), (0,60,10,'N/A'), (-1,60,10,'N/A'), (100,-1,10,'N/A'),
    (100,60,-1,'N/A'), (None,60,10,'N/A'), (True,60,10,'N/A'),
    (100,float('nan'),10,'N/A'), (100,60,float('inf'),'N/A'), (1e308,1,1e308,'N/A')])
def test_u23_equivalent_metric_precise_and_invalid(volume,water,dead,expected):
    from phase_5_cement import _equivalent_slurry_volume
    assert _equivalent_slurry_volume(volume,water,dead) == expected


def test_u23_b2_parent_inverse_and_live_mutations():
    import hashlib,subprocess
    from tests.hpna03c_compatibility import before_uat23_b2,UAT23_B2_CHANGES
    for filename,(pin,pairs) in UAT23_B2_CHANGES.items():
        from tests.hpna03c_compatibility import before_uat23_b3, ux_b1_historical_source
        current=before_uat23_b3(ux_b1_historical_source(filename),filename)
        parent=subprocess.check_output(['git','show','7659bd439105c78fb1541a5f7e40bffa932fe1fe:'+filename])
        assert hashlib.sha256(parent).hexdigest()==pin
        assert before_uat23_b2(current,filename,require_current=True)==parent
        assert before_uat23_b2(parent,filename)==parent
        with pytest.raises(AssertionError):before_uat23_b2(parent,filename,require_current=True)
        for before,after in pairs:
            for bad in (current.replace(after,b'',1),current.replace(after,before,1),current.replace(after,after+after,1),current.replace(after,after+b'# unapproved\n',1),current.replace(after,b'',1)+after):
                assert bad!=current
                with pytest.raises(AssertionError):before_uat23_b2(bad,filename,require_current=True)
        with pytest.raises(AssertionError):before_uat23_b2(current+b'\n# unrelated\n',filename,require_current=True)


def test_u23_metric_auto_manual_and_caption_authority():
    from copy import deepcopy
    import test_audit_regressions as audit
    case=Round2DensityUAT();app=case.configured_app(audit.BATCH1_JOBS[0]);case.phase(app,'phase5')
    from phase_5_cement import _equivalent_slurry_volume
    p=app.session_state['cement_params']['Main']; vol=app.session_state['fluid_data']['Main']['volume']
    before=deepcopy(p)
    actual=next(m for m in app.metric if m.label=='Equivalent Slurry Volume')
    assert actual.value==_equivalent_slurry_volume(vol,p['mix_water'],p['dead_vol'])
    assert p==before
    labels=[m.label for m in app.metric]
    assert labels[:2]==['Programmed Volume (bbl)','Target Density (pcf)']
    assert labels[2:7]==['Calculated Yield','Total Sacks','Fresh Water','Total Solution','Equivalent Slurry Volume']
    next(c for c in app.checkbox if c.label=='Manual Override (Yield & Fresh Water)').check().run()
    case.healthy(app)
    water=next(w for w in app.number_input if w.label=='Custom Fresh Water (bbl)')
    water.set_value(60.).run();p=app.session_state['cement_params']['Main']
    assert next(m.value for m in app.metric if m.label=='Equivalent Slurry Volume')==_equivalent_slurry_volume(vol,60,p['dead_vol'])
    assert 'Total Solution' not in [m.label for m in app.metric]
    app.session_state['rig_name']='Rig **45**';case.phase(app,'phase2_3')
    caption=next(c.value for c in app.caption if c.value.startswith('**Rig '))
    assert 'Rig \\*\\*45\\*\\*' in caption


def test_u23_retired_custom_widget_events_cannot_cross_revision_or_session():
    """Exercise the actual Streamlit widget registry, not a direct callback forgery."""
    import json
    import test_audit_regressions as audit
    case=Round2DensityUAT();app=case.configured_app(audit.BATCH1_JOBS[0])
    app.session_state['cement_additives_dfs']['Main']=pd.DataFrame([{
        'Name':'Other (Custom)','Material Type':'Other (Custom)','Physical State':'Powder',
        'Mix Method':'In Mix Water','User Input':2.,'Density':2.2}])
    case.phase(app,'phase5')
    old=next(w for w in app.text_input if w.label=='Custom Name — row 1')
    old_id=old.proto.id
    old.set_value('CURRENT-X').run();case.healthy(app)
    assert not any(w.label == 'Custom Name — row 1' for w in app.text_input)
    assert any(w.label == 'Custom Material Type — row 1' for w in app.text_input)
    states=app._tree.get_widget_states();event=states.widgets.add();event.id=old_id;event.string_value='STALE-X'
    app._run(states);case.healthy(app)
    assert app.session_state['cement_additives_dfs']['Main'].at[0,'Name']=='CURRENT-X'
    source=audit.round_trip(app.session_state.to_dict());source['well_name']='FOREIGN SESSION'
    source.setdefault('doc_control',{})['well_name']='FOREIGN SESSION'
    fresh=case.app(source);case.phase(fresh,'phase5')
    states=fresh._tree.get_widget_states();event=states.widgets.add();event.id=old_id;event.string_value='FOREIGN-X'
    fresh._run(states);case.healthy(fresh)
    assert fresh.session_state['cement_additives_dfs']['Main'].at[0,'Name']=='CURRENT-X'
    assert app.session_state['cement_additives_dfs']['Main'].at[0,'Name']=='CURRENT-X'


def test_u23_b3_retired_custom_event_after_real_deactivation_is_safe():
    import test_audit_regressions as audit
    case=Round2DensityUAT();app=case.configured_app(audit.BATCH1_JOBS[0])
    app.session_state['cement_additives_dfs']['Main']=pd.DataFrame([{
        'Name':'Other (Custom)','Material Type':'Other (Custom)','Physical State':'Powder',
        'Mix Method':'In Mix Water','User Input':2.,'Density':2.2}])
    case.phase(app,'phase5');old=next(w for w in app.text_input if w.label=='Custom Name — row 1').proto.id
    case.phase(app,'phase4');app.checkbox(key='chk_fluid_Main').uncheck().run();case.healthy(app)
    assert 'Main' not in app.session_state['cement_additives_dfs']
    states=app._tree.get_widget_states();event=states.widgets.add();event.id=old;event.string_value='RETIRED-X'
    app._run(states);case.healthy(app)
    assert 'Main' not in app.session_state['cement_additives_dfs']
