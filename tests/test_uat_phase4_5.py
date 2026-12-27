"""Manual UAT Round 1: scoped density defaults, Main dead volume and pump note."""
from test_audit_regressions import presentation_widget, phase5_owner_key, lab_widget_key
from copy import deepcopy
from io import BytesIO
import json
import re
import unittest
from unittest.mock import patch

import pandas as pd
from docx import Document
import test_audit_regressions as audit
from engineering_tools import compute_phase_status, validate_cement_parameters, round_half_up
from phase_5_cement import build_cement_tables, build_components, calculate_base_results
from project_io import decode_project
import phase_10_procedure as report
import pytest
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")


class Phase45UAT(unittest.TestCase):
    app = audit.AuditRegressions.app
    phase = audit.AuditRegressions.phase
    healthy = audit.AuditRegressions.healthy
    configured_app = audit.AuditRegressions.configured_app
    export = audit.AuditRegressions.export
    assert_export_blocked = audit.AuditRegressions.assert_export_blocked

    def test_scoped_density_defaults_and_missing_params(self):
        for seeded in (False, True):
            with self.subTest(missing_params=seeded):
                app = self.app({"fluids_config": {"active": ["Main", "Pre Flush"], "params": {}}} if seeded else None)
                self.phase(app, "phase4")
                if not seeded:
                    for name in ("Pre Flush", "Main", "Lead", "Tail", "Spacer"):
                        app.checkbox(key="chk_fluid_" + name).check().run()
                if not seeded:
                    for name, value in (("Lead", "80.0"), ("Tail", "118.0"), ("Spacer", "80.0")):
                        app.text_input(key="den_" + name).set_value(value).run()
                for name in ("Pre Flush", "Main"):
                    self.assertEqual(app.text_input(key="den_" + name).value, "")
                    self.assertEqual(app.session_state["fluids_config"]["params"][name]["density"], "")
                if not seeded:
                    for name, value in (("Lead", "80.0"), ("Tail", "118.0"), ("Spacer", "80.0")):
                        self.assertEqual(app.text_input(key="den_" + name).value, value)

    def test_density_first_entries_navigation_and_legacy_restore(self):
        app = self.app()
        self.phase(app, "phase4")
        for name, value in (("Pre Flush", "90"), ("Main", "120")):
            app.checkbox(key="chk_fluid_" + name).check().run()
            app.text_input(key="den_" + name).set_value(value)
            self.phase(app, "phase1")
            self.phase(app, "phase4")
            self.assertEqual(app.text_input(key="den_" + name).value, value)
        saved = audit.round_trip(app.session_state.to_dict())
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                project = deepcopy(saved)
                if legacy:
                    project["fluids_config"]["params"] = {}
                restored = self.app(project)
                self.phase(restored, "phase4")
                for name, value in (("Pre Flush", "90"), ("Main", "120")):
                    self.assertEqual(restored.text_input(key="den_" + name).value, value)
                    self.assertEqual(audit.round_trip(restored.session_state.to_dict())["fluid_data"][name]["density"], value)

    def test_blank_required_density_blocks_export_for_all_jobs(self):
        for job in audit.BATCH1_JOBS:
            valid = self.configured_app(job, optional_fluids=True, include_standalone_spacer=False)
            self.export(valid)
            saved = valid.session_state.to_dict()
            for name in ("Pre Flush", "Main"):
                with self.subTest(job=job, fluid=name):
                    project = deepcopy(saved)
                    project["fluids_config"]["params"][name]["density"] = ""
                    app = self.app(project)
                    self.phase(app, "phase4")
                    self.assertEqual(app.text_input(key="den_" + name).value, "")
                    self.assertNotEqual(compute_phase_status(app.session_state)["phase4"]["level"], "ok")
                    self.assert_export_blocked(app)

    def test_main_dead_volume_starts_unset_other_slurries_unchanged(self):
        app = self.app()
        self.phase(app, "phase4")
        for name in ("Main", "Lead", "Tail"):
            app.checkbox(key="chk_fluid_" + name).check().run()
        self.phase(app, "phase5")
        for name in ("Lead", "Tail"):
            presentation_widget(app, 'number_input', lab_widget_key(app, f"_dv_{''.join(c if c.isalnum() else '_' for c in str(name)).lower()}_"), 'Dead Volume (bbl)', prefix=False).set_value(31.0).run()
        values = {name: presentation_widget(app, "number_input", lab_widget_key(app, "_dv_" + name.lower() + "_"), "Dead Volume (bbl)").value for name in ("Main", "Lead", "Tail")}
        self.assertIsNone(values["Main"])
        for name in ("Lead", "Tail"):
            self.assertEqual(values[name], 31.0)
        project = audit.round_trip(app.session_state.to_dict())
        project["cement_params"]["Main"].pop("dead_vol")
        app = self.app(project)
        self.phase(app, "phase5")
        self.assertIsNone(presentation_widget(app, 'number_input', lab_widget_key(app, '_dv_main_'), 'Dead Volume (bbl)', prefix=False).value)
        self.assertFalse(any("saved or calculated values" in e.value for e in app.error))

    def test_main_dead_volume_first_entry_and_restored_numeric_values(self):
        app = self.app()
        self.phase(app, "phase4")
        app.checkbox(key="chk_fluid_Main").check().run()
        self.phase(app, "phase5")
        presentation_widget(app, 'number_input', lab_widget_key(app, '_dv_main_'), 'Dead Volume (bbl)', prefix=False).set_value(20.0)
        self.phase(app, "phase1")
        self.phase(app, "phase5")
        self.assertEqual(app.session_state["cement_params"]["Main"]["dead_vol"], 20.0)
        saved = audit.round_trip(app.session_state.to_dict())
        presentation_widget(app, 'number_input', lab_widget_key(app, '_dv_main_'), 'Dead Volume (bbl)', prefix=False).set_value(None).run()
        self.phase(app, "phase1")
        self.phase(app, "phase5")
        self.assertIsNone(app.session_state["cement_params"]["Main"]["dead_vol"])
        for value in (0, 20.0, 31.0):
            with self.subTest(value=value):
                project = deepcopy(saved)
                project["cement_params"]["Main"]["dead_vol"] = value
                restored = self.app(audit.round_trip(project))
                self.phase(restored, "phase5")
                self.assertEqual(presentation_widget(restored, 'number_input', lab_widget_key(restored, '_dv_main_'), 'Dead Volume (bbl)', prefix=False).value, value)
                self.phase(restored, "phase1")
                self.phase(restored, "phase5")
                self.assertEqual(audit.round_trip(restored.session_state.to_dict())["cement_params"]["Main"]["dead_vol"], value)

    def test_blank_dead_volume_is_safe_incomplete_and_invalidates_word(self):
        for job in audit.BATCH1_JOBS:
            with self.subTest(job=job):
                valid = self.configured_app(job)
                self.export(valid)
                project = valid.session_state.to_dict()
                project["cement_params"]["Main"]["dead_vol"] = None
                # Restore the draft, retaining old compiled bytes to test invalidation.
                restored = audit.round_trip(project)
                restored.update({k: project[k] for k in ("_compiled_doc_bytes", "_compiled_doc_filename", "_compiled_doc_signature")})
                app = self.app(restored)
                for phase in ("phase5", "phase7", "phase10", "phase5"):
                    self.phase(app, phase)
                    self.assertIsNone(app.session_state["cement_params"]["Main"]["dead_vol"])
                self.assertNotEqual(compute_phase_status(app.session_state)["phase5"]["level"], "ok")
                self.assert_export_blocked(app)
                with self.assertRaises(ValueError):
                    validate_cement_parameters({})

    def test_nullable_dead_volume_json_is_scoped_and_strict(self):
        for key in ("cement_params", "inactive_slurry_drafts"):
            with self.subTest(container=key):
                params = {"dead_vol": None}
                data = {key: {"Main": params if key == "cement_params" else {"cement_params": params}}, "job_type": 'CSG 20"'}
                self.assertIn(key, audit.round_trip(data))
        for slurry, value in (("Lead", "bad"), ("Main", ""), ("Main", "bad"), ("Main", True)):
            with self.subTest(slurry=slurry, value=value):
                with self.assertRaises(ValueError):
                    decode_project(json.dumps({"job_type": 'CSG 20"', "cement_params": {slurry: {"dead_vol": value}}}).encode(), audit.namespace["deserialize_item"])

    def test_max_pump_note_exact_body_rounding_and_invalid_sources(self):
        for time, expected in ((40.0, 50), (2.0, 3), (41.2, 52), (0.1, 0)):
            with self.subTest(time=time):
                notes = report.build_ordered_notes('CSG 20"', {}, time, [], False)
                self.assertEqual(notes["note_maxpump"], f"NOTE 3: Max Pumping Time for Slurry & Displacement with Safety Factor is {expected} min")
                self.assertEqual(notes["note_geothermal"], "NOTE 1: The Calculated Temperature is based on True Vertical Depth.")
                self.assertEqual(notes["note_densities"], "NOTE 2: Densities are Displayed at P=1 atmosphere and T=70 degF.")
                self.assertEqual(notes["note_dispvol"], "NOTE 4: The Volume of Displacement Should Be Calculated at Rig Site.")
        for time in (None, "bad", 0, -1, float("inf"), float("nan")):
            with self.subTest(invalid=time):
                self.assertIn("[PUMP TIME NOT SET IN PHASE IV]", report.build_ordered_notes('CSG 20"', {}, time, [], False)["note_maxpump"])

    def test_mix_water_dead_volume_and_additive_basis_unchanged(self):
        additives = pd.DataFrame([{"Material Type": "Anti Foam", "Name": "Anti Foam", "Physical State": "Liquid", "Mix Method": "In Mix Water", "User Input": .6}])
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                p = {"mix_water": 30.0, "dead_vol": 20.0, "total_sacks": 100.0, "auto_calc": automatic, "tank_name": "Test Tank"}
                result = calculate_base_results(p, 50.0, 118.0, *build_components(additives))
                if automatic:
                    p["mix_water"] = result["field_water_bbl"]
                    p["total_sacks"] = result["field_sacks"]
                original = deepcopy(p)
                _, rows, note = build_cement_tables(p, additives, result)
                self.assertEqual(p, original)
                self.assertEqual(p["dead_vol"], 20.0)
                if automatic:
                    self.assertEqual(p["mix_water"], result["field_water_bbl"])
                else:
                    self.assertEqual(p["mix_water"], 30.0)
                    self.assertEqual(rows.iloc[0]["(lbs or gal)/bbl"], "2.000 gal/bbl")
                    self.assertEqual(rows.iloc[0]["lbs or gal (with dead Vol.)"], "100.0 gal")
                concentration = .6 * p["total_sacks"] / p["mix_water"]
                self.assertEqual(float(rows.iloc[0]["(lbs or gal)/bbl"].split()[0]), round_half_up(concentration, 3))
                self.assertEqual(float(rows.iloc[0]["lbs or gal (with dead Vol.)"].split()[0]), round_half_up((p["mix_water"] + 20.0) * concentration, 2))
                self.assertIn(f"**{round_half_up(p['mix_water'] + 20, 1):.1f} bbl**", note)

    def test_valid_word_note_and_numeric_schedule_for_all_jobs(self):
        for job in audit.BATCH1_JOBS:
            with self.subTest(job=job):
                app = self.configured_app(job)
                self.phase(app, "phase4")
                app.number_input(key="vol_Main").set_value(50.0).run()
                app.text_input(key="rate_Main").set_value("5").run()
                app.number_input(key="vol_Displacement Fluid").set_value(60.0).run()
                app.text_input(key="rate_Displacement Fluid").set_value("6").run()
                self.assertEqual(app.session_state["total_pump_time_min"], 20.0)
                self.export(app)
                self.assertEqual(app.session_state["total_pump_time_min"], 20.0)
                with patch.object(report.st, "session_state", deepcopy(app.session_state.to_dict())):
                    ctx = report.build_master_context()
                doc = Document(BytesIO(app.session_state["_compiled_doc_bytes"]))
                # Use the underlying XML paragraphs so merged cells are not counted twice.
                paragraphs = [''.join(n.text or '' for n in p.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')) for p in doc.element.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')]
                pumping = [p for p in paragraphs if "Max Pumping Time" in p]
                self.assertEqual(pumping, ["NOTE 3: Max Pumping Time for Slurry & Displacement with Safety Factor is 25 min"])
                self.assertEqual(ctx["total_pump_time_min"], 20.0)
                note_numbers = [int(n) for p in paragraphs for n in re.findall(r"NOTE (\d+):", p) if n != "20"]
                self.assertEqual(note_numbers, list(range(1, len(note_numbers) + 1)))
                self.assertNotIn("min min", '\n'.join(pumping))


@pytest.mark.parametrize('kind,salt,wash',[
    ('Fresh Water Only',0.,0.),('Water + Chemical Wash',0.,180.),
    ('Brine (Water + NaCl)',7560.,0.),('Combined (Water + NaCl + Wash)',7560.,180.),
    ('Chemical Wash',0.,180.),('Combined / Custom',7560.,180.)])
def test_u23_b3_preflush_preparation_is_separate_from_pumped(kind,salt,wash):
    from phase_6_spacer import compute_preflush_payload
    cfg={'type':kind,'nacl_multiplier':126.,'wash_multiplier':3.,'dead_vol':10.}
    info={'volume':50.,'density':'75','effective_density':75.}
    before=deepcopy((cfg,info));p=compute_preflush_payload(cfg,info)
    assert p['volume_bbl']==50. and p['water_bbl']==60.
    assert p['nacl_lbs']==salt and p['wash_gal']==wash
    assert p['base_wash_gal']==(150. if wash else 0.)
    assert p['base_nacl_lbs']==(6300. if salt else 0.)
    assert (cfg,info)==before
    case = audit.AuditRegressions()
    app = case.app({"job_type": 'CSG 9 5/8"', "mud_density": "90",
        "fluids_config": {"active": ["Pre Flush", "Displacement Fluid"], "params": {
            "Pre Flush": {"volume": 50., "density": "75", "pump_rate": "4"},
            "Displacement Fluid": {"volume": 5., "pump_rate": "4"}}},
        "preflush_config": deepcopy(cfg)})
    case.phase(app, "phase4")  # Commit the authoritative projected fluid_data before consuming it.
    case.phase(app, "phase6"); case.healthy(app)
    expected = {"Programmed Volume (bbl)": "50.0", "Target Density (pcf)": "75.0",
                "Preparation Water (Including Dead Volume)": "60.0 bbl"}
    if salt: expected["NaCl (lb)"] = f"{salt:.1f}"
    if wash: expected["Chemical Wash (gal)"] = f"{wash:.1f}"
    assert {m.label: m.value for m in app.metric} == expected
    assert len(app.metric) == len(expected)
    if kind == "Fresh Water Only":
        note = "**Generated Note:** Pump **50.0 bbl** Fresh Water ahead as mechanical wash."
    elif not salt:
        note = "**Generated Note:** Mix **180.0 gal** Chemical Wash in **60.0 bbl** Fresh Water."
    elif not wash:
        note = "**Generated Note:** Dissolve **7560.0 lbs** NaCl in **60.0 bbl** Fresh Water."
    else:
        note = "**Generated Note:** Dissolve **7560.0 lbs** NaCl and mix **180.0 gal** Chemical Wash in **60.0 bbl** Fresh Water."
    assert [i.value for i in app.info if "**Generated Note:**" in i.value] == [note]
    assert app.session_state["fluids_config"]["params"]["Pre Flush"]["volume"] == 50.


@pytest.mark.parametrize('dead',[None,'',True,-1.,float('nan'),float('inf'),'bad'])
def test_u23_b3_invalid_explicit_dead_never_uses_legacy_zero(dead):
    from phase_6_spacer import compute_preflush_payload
    with pytest.raises(ValueError):
        compute_preflush_payload({'type':'Fresh Water Only','dead_vol':dead},
                                 {'volume':50.,'density':'62.4','effective_density':62.4})


def test_u23_b3_exact_parent_inverse_has_real_mutation_protection():
    import hashlib,subprocess
    from tests.hpna03c_compatibility import before_uat23_b3,UAT23_B3_CHANGES,UAT23_B3_PARENT
    for name,(pin,pairs) in UAT23_B3_CHANGES.items():
        from tests.hpna03c_compatibility import before_uat23_mud_gel_recovery, before_pr59_recovery, ux_b1_historical_source
        current=before_uat23_mud_gel_recovery(before_pr59_recovery(ux_b1_historical_source(name),name),name);parent=subprocess.check_output(['git','show',UAT23_B3_PARENT+':'+name])
        assert hashlib.sha256(parent).hexdigest()==pin
        assert before_uat23_b3(current,name,require_current=True)==parent
        assert before_uat23_b3(parent,name)==parent
        with pytest.raises(AssertionError):before_uat23_b3(parent,name,require_current=True)
        for before,after in pairs:
            for bad in (current.replace(after,b'',1),current.replace(after,before,1),current.replace(after,after+after,1),current.replace(after,after+b'# unapproved\n',1),current.replace(after,b'',1)+after):
                assert bad!=current
                with pytest.raises(AssertionError):before_uat23_b3(bad,name,require_current=True)
        with pytest.raises(AssertionError):before_uat23_b3(current+b'\n# unauthorized\n',name,require_current=True)


def test_u23_b3_fractional_preparation_precision_and_overflow():
    import project_state as ps
    cfg = {'type': 'Combined / Custom', 'dead_vol': .06, 'nacl_multiplier': 1.2345, 'wash_multiplier': .3456}
    info = {'volume': 50.06, 'density': '75', 'effective_density': 75.}
    p = ps.preflush_payload(cfg, info)
    assert p['water_total_bbl'] == 50.06 + .06
    assert p['water_bbl'] == 50.1
    assert p['nacl_lbs'] == 61.9 and p['wash_gal'] == 17.3
    assert p['volume_bbl'] == 50.06
    for volume, dead, ratio in ((1e308, 1e308, 1.), (1., 1e308, 1e308), (1e308, 0., 1.)):
        bad = dict(cfg, dead_vol=dead, nacl_multiplier=ratio)
        with pytest.raises(ValueError):
            ps.preflush_payload(bad, dict(info, volume=volume))


def test_u23_b3_preparation_callback_keeps_noop_and_rejects_foreign_load():
    from unittest.mock import patch
    import phase_6_spacer as ui
    state = {'fluids_config': {'active': ['Pre Flush']}, 'last_loaded_hash': 'current',
             'preflush_config': {'dead_vol': 0.}, '_pf_dead_vol_current': 0.,
             '_compiled_doc_bytes': b'current document', 'procedure_text': 'manual text'}
    with patch.object(ui.st, 'session_state', state):
        ui._commit_preflush_param('dead_vol', '_pf_dead_vol_current')
        assert state['_compiled_doc_bytes'] == b'current document'
        state['_pf_dead_vol_old'] = 99.
        ui._commit_preflush_param('dead_vol', '_pf_dead_vol_old')
        assert state['preflush_config']['dead_vol'] == 0.
        state['_pf_dead_vol_current'] = None
        ui._commit_preflush_param('dead_vol', '_pf_dead_vol_current')
        assert state['preflush_config']['dead_vol'] is None
        assert '_compiled_doc_bytes' not in state and state['procedure_text'] == 'manual text'


def test_pr59_exact_historical_inverse_rejects_unapproved_mutations():
    import hashlib, subprocess
    import pytest
    from tests.hpna03c_compatibility import PR59_PARENT, PR59_CHANGES, before_pr59_recovery, ux_b1_historical_source
    for name, (pin, pairs) in PR59_CHANGES.items():
        current = ux_b1_historical_source(name)
        parent = subprocess.check_output(['git', 'show', PR59_PARENT + ':' + name])
        assert hashlib.sha256(parent).hexdigest() == pin
        assert before_pr59_recovery(current, name, require_current=True) == parent
        assert before_pr59_recovery(parent, name) == parent
        with pytest.raises(AssertionError):
            before_pr59_recovery(parent, name, require_current=True)
        for before, after in pairs:
            assert current.count(after) == 1
            for mutant in (current.replace(after, b'', 1), current + after,
                           current.replace(after, b'# relocated\n', 1) + after,
                           current.replace(after, after[:-1] + b'!', 1),
                           current.replace(after, before, 1)):
                with pytest.raises(AssertionError):
                    before_pr59_recovery(mutant, name, require_current=True)
        with pytest.raises(AssertionError):
            before_pr59_recovery(current + b'\n# unauthorized\n', name, require_current=True)


def test_pr59_historical_procedure_projection_keeps_real_mutation_sensitivity():
    from copy import deepcopy
    import pytest
    from test_uat_round12a5_diesel_word_e2e import uat23_historical_procedure_source
    old = [1, ['CSG 9 5/8"', ['Pre Flush'], {'Pre Flush': {'volume': 25.}}, {}, {},
               {'water_bbl': 25., 'nacl_lbs': 3150., 'wash_gal': 75.}, 3000., 10., {}, {}]]
    live = deepcopy(old)
    live[1].append({'uat23_b1_word_procedure_revision': 2})
    live[1][5].update(water_base_bbl=25., water_total_bbl=25., dead_vol_bbl=0.,
                      base_nacl_lbs=3150., base_wash_gal=75.)
    unchanged = deepcopy(live)
    assert uat23_historical_procedure_source(live) == old
    assert live == unchanged
    mutations = []
    for key, value in [('dead_vol_bbl', 1.), ('dead_vol_bbl', False), ('water_base_bbl', 26.),
                       ('base_nacl_lbs', 3151.), ('base_wash_gal', 76.)]:
        mutant = deepcopy(live); mutant[1][5][key] = value; mutations.append(mutant)
    for marker in (None, {'uat23_b1_word_procedure_revision': 3}, {'uat23_b1_word_procedure_revision': 2, 'extra': 1}):
        mutant = deepcopy(live)
        if marker is None: mutant[1].pop()
        else: mutant[1][-1] = marker
        mutations.append(mutant)
    mutant = deepcopy(live); mutant[1].append(deepcopy(mutant[1][-1])); mutations.append(mutant)
    mutant = deepcopy(live); mutant[1][2]['Pre Flush']['volume'] = 26.; mutations.append(mutant)
    mutant = deepcopy(live); mutant[1][5]['unapproved'] = 1; mutations.append(mutant)
    for mutant in mutations:
        with pytest.raises(AssertionError):
            assert uat23_historical_procedure_source(mutant) == old


def test_pr59_historical_word_alignment_is_exact_and_nonmutating():
    from copy import deepcopy
    from decimal import InvalidOperation
    import pytest
    from tests.hpna03c_compatibility import uat23_word_presentation_reference
    context = {'date': '2026-01-02', 'fluids_train': [{'name': 'Displacement Fluid', 'volume': 50.}]}
    old = {'date': '2026-01-02', 'fluids_train': [{'name': 'Displacement Fluid', 'volume': '50.0'}], 'note': 'unchanged'}
    expected = {'date': '2026/02/01', 'fluids_train': [{'name': 'Displacement Fluid', 'volume': '50.0*'}], 'note': 'unchanged'}
    before = deepcopy(old)
    assert uat23_word_presentation_reference(old, context) == expected
    assert old == before
    formatted = deepcopy(old); formatted['date'] = '2026/01/02'
    assert uat23_word_presentation_reference(formatted, context, dates_formatted=True) == expected
    mutants = []
    for field, value in [('date', '2026-01-03'), ('date', 'unapproved'), ('note', 'changed')]:
        m = deepcopy(old); m[field] = value; mutants.append(m)
    for field, value in [('volume', '51.0'), ('volume', '50.0*'), ('name', 'Main')]:
        m = deepcopy(old); m['fluids_train'][0][field] = value; mutants.append(m)
    m = deepcopy(old); m['fluids_train'].append(deepcopy(m['fluids_train'][0])); mutants.append(m)
    m = deepcopy(old); m['extra'] = 1; mutants.append(m)
    for m in mutants:
        with pytest.raises((AssertionError, InvalidOperation, ValueError)):
            assert uat23_word_presentation_reference(m, context) == expected


def test_pr59_final_type_inverse_preserves_fixed_parent_and_mutation_rejection():
    import hashlib, subprocess
    from pathlib import Path
    from tests.hpna03c_compatibility import (PR59_FINAL_PARENT, PR59_FINAL_PROJECT_STATE_SHA256,
        PR59_FINAL_TYPE_CHANGE, before_pr59_final_recovery)
    from tests.hpna03c_compatibility import uat24_b2_previous_source
    name = 'project_state.py'
    current = uat24_b2_previous_source(name)
    parent = subprocess.check_output(['git', 'show', PR59_FINAL_PARENT + ':' + name])
    assert hashlib.sha256(parent).hexdigest() == PR59_FINAL_PROJECT_STATE_SHA256
    assert before_pr59_final_recovery(current, name, require_current=True) == parent
    assert before_pr59_final_recovery(parent, name) == parent
    before, after = PR59_FINAL_TYPE_CHANGE
    assert parent.count(before) == current.count(after) == 1
    for mutant in (parent, current.replace(after, b'', 1), current + after,
                   current.replace(after, b'', 1) + after,
                   current.replace(b'isinstance(config.get("type"), str)', b'isinstance(config.get("type"), list)', 1),
                   current + b'\n# unapproved\n'):
        with pytest.raises(AssertionError):
            before_pr59_final_recovery(mutant, name, require_current=True)
