from tests.hpna03c_compatibility import before_uat29_a
from tests.hpna03c_compatibility import before_uat28_i
"""Round 2 Batch 3: explicit operational inputs and nullable slurry drafts."""

from tests.hpna03c_compatibility import before_uat28_h
from test_audit_regressions import presentation_widget, phase5_owner_key, lab_widget_key
import phase_5_cement as phase5
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import materials_db
import test_audit_regressions as audit
from engineering_tools import compute_phase_status, validate_cement_parameters
from project_state import refresh_fluids
from phase_5_cement import build_cement_tables, build_components, calculate_base_results
import pandas as pd
import pytest
from streamlit.runtime.state.session_state import SessionState
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")

SLURRIES = ('Main', 'Lead', 'Lead #1', 'Lead #2', 'Tail')
# These existing WBM scenarios retain their original fluid train.
WBM_FLUIDS = [fluid for fluid in materials_db.FLUID_TYPES if fluid != 'Diesel']


class Round2Phase45UAT(unittest.TestCase):
    app = audit.AuditRegressions.app
    phase = audit.AuditRegressions.phase
    healthy = audit.AuditRegressions.healthy
    configured_app = audit.AuditRegressions.configured_app
    export = audit.AuditRegressions.export
    assert_export_blocked = audit.AuditRegressions.assert_export_blocked

    def test_received_displacement_drafts_survive_interrupted_navigation(self):
        fluid = "Displacement Fluid"
        widget_changed = SessionState._widget_changed

        def interrupted(state, widget_id):
            return not widget_id.endswith(("vol_" + fluid, "rate_" + fluid)) and widget_changed(state, widget_id)

        for active, volume, rate, duration in ((True, 54., "6", 9.), (True, 54., "4-6", 13.5),
                                                (True, 0., "", None), (False, 70., "8", None)):
            with self.subTest(active=active, volume=volume, rate=rate):
                app = self.app({"mud_density": "80-82", "fluids_config": {"active": [fluid],
                               "params": {fluid: {"volume": 50.0, "pump_rate": "5"}}}})
                self.phase(app, "phase4")
                app.number_input(key="vol_" + fluid).set_value(volume)
                app.text_input(key="rate_" + fluid).set_value(rate)
                if not active:
                    app.checkbox(key="chk_fluid_" + fluid).uncheck()
                with patch.object(SessionState, "_widget_changed", interrupted):
                    self.phase(app, "phase1")
                saved = audit.round_trip(app.session_state.to_dict())
                if not active:
                    self.assertNotIn(fluid, saved["fluids_config"]["active"])
                    record = saved["fluids_config"]["params"][fluid]
                    self.assertEqual((record["volume"], record["pump_rate"]), (50., "5"))
                    continue
                for record in (saved["fluids_config"]["params"][fluid], saved["fluid_data"][fluid]):
                    self.assertEqual((record["volume"], record["pump_rate"]), (volume, rate))
                self.assertEqual(saved["fluid_data"][fluid]["effective_density"], 81.)
                if duration is not None:
                    self.assertEqual(saved["fluid_data"][fluid]["duration_min"], duration)
                    self.assertEqual(saved["total_pump_time_min"], duration)
                else:
                    with self.assertRaisesRegex(ValueError, "Phase IV:"):
                        refresh_fluids(saved)

    def test_displacement_editors_keep_their_row_when_main_rate_warning_clears(self):
        fluid = "Displacement Fluid"
        app = self.app({"mud_density": "80-82", "fluids_config": {
            "active": ["Main", fluid],
            "params": {"Main": {"volume": 42., "density": "118", "pump_rate": ""},
                       fluid: {"volume": 0., "pump_rate": ""}},
        }})
        self.phase(app, "phase4")
        keys = ("vol_" + fluid, "rate_" + fluid)

        def positions(block, parent=()):
            for index, child in block.children.items():
                path = (*parent, index)
                if getattr(child, "key", None) in keys:
                    yield child.key, (path, child.id)
                if hasattr(child, "children"):
                    yield from positions(child, path)

        self.assertTrue(any(message.value.startswith("Main:") for message in app.error))
        before = dict(positions(app._tree.main))
        self.assertEqual(set(before), set(keys))
        self.assertEqual(app.number_input(key=keys[0]).value, 0.)
        app.text_input(key="rate_Main").set_value("5").run()
        self.assertFalse(any(message.value.startswith("Main:") for message in app.error))
        self.assertEqual(dict(positions(app._tree.main)), before)
        app.number_input(key=keys[0]).set_value(54.25)
        app.text_input(key=keys[1]).set_value("5-6")
        self.phase(app, "phase1")
        saved = audit.round_trip(app.session_state.to_dict())
        record = saved["fluid_data"][fluid]
        self.assertEqual((record["volume"], record["pump_rate"], record["min_rate"]), (54.25, "5-6", 5.))
        self.assertEqual(record["duration_min"], 54.25 / 5.)
        self.phase(app, "phase4")
        app.number_input(key="vol_" + fluid).set_value(0.)
        self.phase(app, "phase1")
        saved = audit.round_trip(app.session_state.to_dict())
        self.assertEqual(saved["fluids_config"]["params"][fluid]["volume"], 0.)
        with self.assertRaisesRegex(ValueError, "active fluid volume must be positive"):
            refresh_fluids(saved)

    def select_slurries(self, app):
        self.phase(app, 'phase4')
        for slurry in SLURRIES:
            app.checkbox(key='chk_fluid_' + slurry).check().run()
        self.phase(app, 'phase5')

    def dead(self, app, slurry):
        return presentation_widget(app, 'number_input', lab_widget_key(app, f"_dv_{''.join(c if c.isalnum() else '_' for c in str(slurry)).lower()}_"), 'Dead Volume (bbl)', prefix=False)

    def test_all_initial_and_missing_fluid_inputs_blank_materials_preserved(self):
        for missing_params in (False, True):
            with self.subTest(missing_params=missing_params):
                app = self.app({'fluids_config': {'active': WBM_FLUIDS[:], 'params': {}}} if missing_params else None)
                self.phase(app, 'phase4')
                if not missing_params:
                    for fluid in WBM_FLUIDS:
                        app.checkbox(key='chk_fluid_' + fluid).check().run()
                for fluid in WBM_FLUIDS:
                    with self.subTest(fluid=fluid):
                        params = app.session_state['fluids_config']['params'][fluid]
                        self.assertEqual(app.text_input(key='rate_' + fluid).value, '')
                        self.assertEqual(params['pump_rate'], '')
                        if fluid != 'Displacement Fluid':
                            self.assertEqual(app.text_input(key='den_' + fluid).value, '')
                            self.assertEqual(params['density'], '')
                        material = (app.selectbox(key='_w_preflush_name_choice') if fluid == 'Pre Flush'
                                    else app.text_input(key='matname_' + fluid))
                        self.assertEqual(material.value, materials_db.DEFAULT_MATERIAL_NAMES[fluid])
                        self.assertEqual(params['volume'], 0.0)
                        record = app.session_state['fluid_data'][fluid]
                        self.assertEqual(record['duration_str'], 'INVALID RATE')
                        self.assertEqual(record['cumul_time_str'], 'INVALID RATE')
                self.assertNotEqual(compute_phase_status(app.session_state)['phase4']['level'], 'ok')

    def test_blank_rate_untouched_but_entered_four_is_meaningful(self):
        app = self.app()
        self.phase(app, 'phase4')
        self.phase(app, 'phase1')
        self.assertFalse(any('unsaved changes' in w.value for w in app.warning))
        self.phase(app, 'phase4')
        app.text_input(key='rate_Displacement Fluid').set_value('4')
        self.phase(app, 'phase1')
        self.assertTrue(any('unsaved changes' in w.value for w in app.warning))
        self.assertEqual(app.session_state['fluids_config']['params']['Displacement Fluid']['pump_rate'], '4')

    def test_density_rate_first_entry_navigation_json_and_mud_dependency(self):
        app = self.app()
        self.phase(app, 'phase2_3')
        app.text_input(key='_w_mud_density').set_value('82-84').run()
        self.phase(app, 'phase4')
        for fluid in WBM_FLUIDS:
            app.checkbox(key='chk_fluid_' + fluid).check().run()
            if fluid != 'Displacement Fluid':
                app.text_input(key='den_' + fluid).set_value('118' if fluid in SLURRIES else '90')
            app.text_input(key='rate_' + fluid).set_value('3-5')
            self.phase(app, 'phase1')
            self.phase(app, 'phase4')
            self.assertEqual(app.text_input(key='rate_' + fluid).value, '3-5')
            if fluid != 'Displacement Fluid':
                self.assertEqual(app.text_input(key='den_' + fluid).value, '118' if fluid in SLURRIES else '90')
        self.assertEqual(app.text_input(key='den_disp_live').value, '82-84')
        self.assertEqual(app.session_state['fluid_data']['Displacement Fluid']['effective_density'], 83.0)
        saved = audit.round_trip(app.session_state.to_dict())
        restored = self.app(saved)
        self.phase(restored, 'phase4')
        self.assertEqual(restored.session_state['fluids_config'], saved['fluids_config'])
        self.phase(restored, 'phase2_3')
        restored.text_input(key='_w_mud_density').set_value('90').run()
        self.phase(restored, 'phase4')
        self.assertEqual(restored.text_input(key='den_disp_live').value, '90')
        self.assertEqual(restored.session_state['fluid_data']['Displacement Fluid']['effective_density'], 90.0)

    def test_all_slurry_dead_volume_blank_zero_edits_and_current_restore(self):
        app = self.app()
        self.select_slurries(app)
        for slurry in SLURRIES:
            self.assertIsNone(self.dead(app, slurry).value)
            self.assertIsNone(app.session_state['cement_params'][slurry]['dead_vol'])
        for value in (7.5, None, 0.0):
            for slurry in SLURRIES:
                with self.subTest(slurry=slurry, value=value):
                    self.dead(app, slurry).set_value(value)
                    self.phase(app, 'phase1')
                    self.phase(app, 'phase5')
                    self.assertEqual(self.dead(app, slurry).value, value)
                    self.assertEqual(app.session_state['cement_params'][slurry]['dead_vol'], value)
            saved = audit.round_trip(app.session_state.to_dict())
            restored = self.app(saved)
            self.phase(restored, 'phase5')
            self.assertEqual(restored.session_state['cement_params'], saved['cement_params'])
            for slurry in SLURRIES:
                self.assertEqual(self.dead(restored, slurry).value, value)

    def test_current_json_nullable_active_and_inactive_dead_volume_is_strict(self):
        for slurry in SLURRIES:
            for container in ('cement_params', 'inactive_slurry_drafts'):
                for value in (None, 0.0, 7.5):
                    with self.subTest(slurry=slurry, container=container, value=value):
                        params = {'dead_vol': value}
                        project = {'job_type': 'CSG 20"', container: {slurry: params if container == 'cement_params' else {'cement_params': params}}}
                        restored = audit.round_trip(project)[container][slurry]
                        self.assertEqual((restored if container == 'cement_params' else restored['cement_params'])['dead_vol'], value)
                for value in ('', 'bad', True, float('inf'), float('nan')):
                    with self.subTest(slurry=slurry, container=container, invalid=value):
                        params = {'dead_vol': value}
                        project = {'job_type': 'CSG 20"', container: {slurry: params if container == 'cement_params' else {'cement_params': params}}}
                        with self.assertRaises(ValueError):
                            audit.decode_project(json.dumps(project).encode(), audit.namespace['deserialize_item'])

    def test_inactive_drafts_preserve_blank_and_zero_through_restore_reselection(self):
        app = self.app()
        self.select_slurries(app)
        for values in ((None,) * 5, (0.0,) * 5, (7.5, 0.0, None, None, None)):
            with self.subTest(values=values):
                for slurry, value in zip(SLURRIES, values):
                    self.dead(app, slurry).set_value(value).run()
                self.phase(app, 'phase4')
                for slurry in SLURRIES:
                    app.checkbox(key='chk_fluid_' + slurry).uncheck().run()
                saved = audit.round_trip(app.session_state.to_dict())
                self.assertEqual(tuple(saved['inactive_slurry_drafts'][s]['cement_params']['dead_vol'] for s in SLURRIES), values)
                app = self.app(saved)
                self.select_slurries(app)
                self.assertEqual(tuple(self.dead(app, s).value for s in SLURRIES), values)
                self.assertFalse(app.session_state['inactive_slurry_drafts'])

    def test_blank_dead_volume_blocks_stale_export_and_keeps_repair_for_every_slurry(self):
        for job in audit.BATCH1_JOBS:
            app = self.configured_app(job)
            self.export(app)
            saved = app.session_state.to_dict()
            for slurry in SLURRIES:
                with self.subTest(job=job, slurry=slurry):
                    project = deepcopy(saved)
                    project['fluids_config']['active'] = [slurry, 'Displacement Fluid']
                    project['fluids_config']['params'][slurry] = deepcopy(project['fluids_config']['params']['Main'])
                    project['cement_params'][slurry] = deepcopy(project['cement_params']['Main'])
                    project['cement_params'][slurry]['dead_vol'] = None
                    project['cement_additives_dfs'][slurry] = project['cement_additives_dfs']['Main'].copy()
                    restored = audit.round_trip(project)
                    restored.update({k: saved[k] for k in ('_compiled_doc_bytes', '_compiled_doc_filename', '_compiled_doc_signature')})
                    app = self.app(restored)
                    for phase in ('phase4', 'phase5', 'phase7', 'phase10'):
                        self.phase(app, phase)
                    self.assertIsNone(app.session_state['cement_params'][slurry]['dead_vol'])
                    self.assertNotEqual(compute_phase_status(app.session_state)['phase5']['level'], 'ok')
                    self.assert_export_blocked(app)
                    self.phase(app, 'phase5')
                    self.assertIsNotNone(presentation_widget(app, 'number_input', lab_widget_key(app, '_' + phase5.get_slurry_key(slurry, 'dv') + '_'), 'Dead Volume (bbl)'))
        for value in (None, -1.0):
            with self.assertRaises(ValueError):
                validate_cement_parameters({'dead_vol': value})
        validate_cement_parameters({'dead_vol': 0.0})

    def test_explicit_schedule_water_and_additive_results_unchanged(self):
        state = {'mud_density': '90', 'fluids_config': {'active': ['Lead', 'Main', 'Displacement Fluid'], 'params': {
            'Lead': {'volume': 30.0, 'density': '104', 'pump_rate': '3-5'},
            'Main': {'volume': 45.0, 'density': '118', 'pump_rate': '4.5'},
            'Displacement Fluid': {'volume': 20.0, 'pump_rate': '4'}}}}
        refresh_fluids(state)
        self.assertEqual([state['fluid_data'][s]['duration_min'] for s in state['fluids_config']['active']], [10.0, 10.0, 5.0])
        self.assertEqual([state['fluid_data'][s]['cumul_time_min'] for s in state['fluids_config']['active']], [10.0, 20.0, 25.0])
        self.assertEqual(state['total_pump_time_min'], 25.0)
        missing = deepcopy(state);missing['fluids_config']['params']['Main']['pump_rate'] = ''
        with self.assertRaises(ValueError):refresh_fluids(missing)
        additives = pd.DataFrame([{'Material Type': 'Anti Foam', 'Name': 'Anti Foam', 'Physical State': 'Liquid', 'Mix Method': 'In Mix Water', 'User Input': .6}])
        for slurry in SLURRIES:
            with self.subTest(slurry=slurry):
                p = {'mix_water': 30.0, 'dead_vol': 20.0, 'total_sacks': 100.0, 'auto_calc': False, 'tank_name': slurry}
                result = calculate_base_results(p, 50.0, 118.0, *build_components(additives))
                original = deepcopy(p)
                _, rows, note = build_cement_tables(p, additives, result)
                self.assertEqual(p, original)
                self.assertEqual(rows.iloc[0]['(lbs or gal)/bbl'], '2.000 gal/bbl')
                self.assertEqual(rows.iloc[0]['lbs or gal (with dead Vol.)'], '100.0 gal')
                self.assertIn('**50.0 bbl**', note)


def test_b6_rate_results_neutral_valid_error_invalid_and_recovery():
    case = audit.AuditRegressions()
    app = case.app({'job_type':'CSG 9 5/8"','mud_density':'80','fluids_config':{
        'active':['Main','Tail','Displacement Fluid'], 'params':{
        'Main':{'volume':42.,'density':'118','pump_rate':'0'},
        'Tail':{'volume':12.,'density':'125','pump_rate':'5'},
        'Displacement Fluid':{'volume':20.,'pump_rate':'5'}}}})
    case.phase(app,'phase4')
    def counts(duration_errors,cumulative_errors,unavailable,valid_durations,valid_cumulative):
        owned = {}
        for role, label in (("duration", "Duration (hr:mm)"), ("cumulative", "Cumulative Time (hr:mm)")):
            owned[role] = []
            for fluid in app.session_state['fluids_config']['active']:
                matches = [block for block in app.get('flex_container')
                           if block.proto.id.endswith(f'-phase4_time_{role}_{fluid}')]
                assert len(matches) == 1
                block = matches[0]
                assert [item.value for item in block.markdown] == [label]
                assert len(block.info) + len(block.error) == 1 and not block.success
                owned[role].append(block)
        assert sum(any(x.value=='**INVALID RATE**' for x in b.error) for b in owned['duration'])==duration_errors
        assert sum(any(x.value=='**INVALID RATE**' for x in b.error) for b in owned['cumulative'])==cumulative_errors
        assert sum(any(x.value=='**UNAVAILABLE**\n\nAn earlier stage has an invalid pump rate.' for x in b.error) for b in owned['cumulative'])==unavailable
        assert sum(len(b.info) for b in owned['duration'])==valid_durations
        assert sum(len(b.info) for b in owned['cumulative'])==valid_cumulative
    counts(1,1,2,2,0)
    assert app.session_state['fluid_data']['Main']['duration_str']=='INVALID RATE'
    assert app.session_state['fluid_data']['Tail']['duration_str']=='00:02'
    assert app.session_state['fluid_data']['Tail']['cumul_time_str']=='INVALID RATE'
    assert app.session_state['total_pump_time_hhmm']=='INVALID RATE'
    app.text_input(key='rate_Main').set_value('5').run()
    counts(0,0,0,3,3)
    app.text_input(key='rate_Displacement Fluid').set_value('0').run()
    counts(1,1,0,2,2)
    app.text_input(key='rate_Displacement Fluid').set_value('5').run()
    counts(0,0,0,3,3)


def test_uat28_b_fixed_phase4_inverse_preserves_historical_mutation_boundaries():
    from pathlib import Path
    from subprocess import check_output
    import pytest
    from tests.hpna03c_compatibility import before_uat28_b, UAT28_B_PARENT, before_gux_r4, GUX_R4_BASE, before_uat28_c
    filename = "phase_4_fluids.py"
    live = before_uat28_c(before_uat28_h(before_uat28_i(before_uat29_a(Path(filename).read_bytes(), filename), filename), filename), filename)
    parent = check_output(["git", "show", f"{UAT28_B_PARENT}:{filename}"])
    assert before_uat28_b(live, filename) == parent
    assert before_gux_r4(parent, filename) == check_output(["git", "show", f"{GUX_R4_BASE}:{filename}"])
    for bad in (parent, live[:-1], live + b"# unauthorized\n", bytes([live[0] ^ 1]) + live[1:], live + live):
        with pytest.raises(AssertionError):
            before_uat28_b(bad, filename)
    # Mutations reach the original GUX boundary after genuine parent normalization.
    for bad in (parent[:-1], parent + b"# unauthorized\n", bytes([parent[0] ^ 1]) + parent[1:]):
        with pytest.raises(AssertionError):
            before_gux_r4(bad, filename)
    unrelated = Path("phase_6_spacer.py").read_bytes()
    assert before_uat28_b(unrelated, "phase_6_spacer.py") == unrelated


def test_uat28_c_fixed_parent_inverse_and_mutation_boundaries():
    from pathlib import Path
    from subprocess import check_output
    from tests.hpna03c_compatibility import before_uat28_c, UAT28_C_PARENT, UAT28_C_SOURCE_PINS
    import pytest
    for filename in UAT28_C_SOURCE_PINS:
        live = before_uat28_h(before_uat28_i(before_uat29_a(Path(filename).read_bytes(), filename), filename), filename)
        parent = check_output(["git", "show", f"{UAT28_C_PARENT}:{filename}"])
        assert before_uat28_c(live, filename) == parent
        for bad in (parent, live[:-1], live + b"# unauthorized\n", bytes([live[0] ^ 1]) + live[1:], live + live):
            with pytest.raises(AssertionError):
                before_uat28_c(bad, filename)
    unrelated = Path("phase_6_spacer.py").read_bytes()
    assert before_uat28_c(unrelated, "phase_6_spacer.py") == unrelated


def test_uat28_c_displacement_mean_requires_genuine_positive_range():
    case = audit.AuditRegressions()
    for raw, show in (("80-82", True), ("80/82", True), ("81", False), ("", False),
                      ("80-", False), ("bad-value", False), ("-118", False), ("-80/-82", False)):
        app = case.app({"mud_density":raw, "fluids_config":{"active":["Displacement Fluid"],
                        "params":{"Displacement Fluid":{"volume":10.,"pump_rate":"2"}}}})
        case.phase(app, "phase4")
        means = [m.value for m in app.markdown if "(range mean)" in m.value]
        assert bool(means) == show, (raw, means)
        if show:
            assert means == ["↳ Effective: **81.0 pcf** (range mean)"]
        assert app.text_input(key="den_disp_live").disabled
        assert app.session_state['mud_density'] == raw
    case.phase(app, "phase2_3")
    app.text_input(key="_w_mud_density").set_value("80-82").run()
    case.phase(app, "phase4")
    assert any("**81.0 pcf** (range mean)" in m.value for m in app.markdown)


def test_uat28_h_phase5_display_aliases_preserve_canonical_values():
    case = audit.AuditRegressions()
    app = case.configured_app('CSG 9 5/8"', additives=True, optional_fluids=False)
    case.phase(app, "phase4")
    volume = app.number_input(key="vol_Main")
    assert volume.label == "Programmed Volume (bbl)"
    original = volume.value
    for value in (12.345678, 0.0, original):
        app.number_input(key="vol_Main").set_value(value).run()
        case.healthy(app)
        assert app.session_state["fluids_config"]["params"]["Main"]["volume"] == value
        assert app.number_input(key="vol_Main").key == "vol_Main"
    case.phase(app, "phase5")
    case.healthy(app)
    aliases = (
        ("cement_blend_Main", {"Name": "Material", "sks or lbs": "Quantity", "lbs / sk": "Dosage (lb/sk)"}),
        ("cement_calc_Main", {
            "Name": "Material", "lbs or gal": "Target Batch (lb or gal)",
            "(lbs or gal)/sk": "Dosage (lb/sk or gal/sk)",
            "(lbs or gal)/bbl": "Dosage (lb/bbl or gal/bbl)",
            "lbs or gal (with dead Vol.)": "Including Dead Volume (lb or gal)",
        }),
    )
    for key, columns in aliases:
        canonical = app.session_state[key]
        assert not canonical.empty and set(columns) <= set(canonical)
        tables = [table.value for table in app.table if set(columns.values()) <= set(table.value)]
        assert len(tables) == 1
        pd.testing.assert_frame_equal(
            tables[0].rename(columns={alias: original for original, alias in columns.items()}),
            canonical,
        )
