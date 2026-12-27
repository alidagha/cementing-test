from test_audit_regressions import legacy_lab_button
from test_audit_regressions import lab_widget_key, keyed_lab_widget
"""Manual UAT Round 1: measured BHCT, collection angles and surface hardening."""
from copy import deepcopy
from io import BytesIO
import re
import unittest
from unittest.mock import patch

from docx import Document
import test_audit_regressions as audit
from engineering_tools import (compute_phase_status, lab_review_signature,
                               validate_lab_collection_results)
from bhct_helper import suggest_bhct, M_TO_FT
import phase_10_procedure as report
from project_state import lab_source_signature
import pytest
from streamlit.runtime.state.session_state import SessionState
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")


class Phase7UAT(unittest.TestCase):
    app = audit.AuditRegressions.app
    phase = audit.AuditRegressions.phase
    healthy = audit.AuditRegressions.healthy
    configured_app = audit.AuditRegressions.configured_app
    export = audit.AuditRegressions.export
    assert_export_blocked = audit.AuditRegressions.assert_export_blocked

    def test_received_mud_rpm_drafts_survive_interrupted_navigation(self):
        fluid = "Displacement Fluid"
        names = {rpm: f"_rheo_displacement_fluid_bhct_down_{rpm}_default_project" for rpm in (200, 300)}
        widget_changed = SessionState._widget_changed

        def interrupted(state, widget_id):
            return not widget_id.endswith(tuple(names.values())) and widget_changed(state, widget_id)

        for selected, first, second in ((True, "61", "43"), (True, "", "00"), (False, "93", "95")):
            with self.subTest(selected=selected, first=first, second=second):
                app = self.app({"job_type": 'CSG 9 5/8"', "mud_density": "80-82",
                                "fluids_config": {"active": [fluid], "params": {
                                    fluid: {"volume": 50., "pump_rate": "5"}}}})
                self.phase(app, "phase7")
                next(w for w in app.checkbox if w.key == lab_widget_key(app, '_rheo_displacement_fluid_bhct_down_selected_') and w.label == 'BHCT — Ramp-Down').check().run()
                app.text_input(key=names[200]).set_value("58").run()
                app.text_input(key=names[300]).set_value("41").run()
                app.text_input(key=names[200]).set_value(first)
                app.text_input(key=names[300]).set_value(second)
                if not selected:
                    next(w for w in app.checkbox if w.key == lab_widget_key(app, '_rheo_displacement_fluid_bhct_down_selected_') and w.label == 'BHCT — Ramp-Down').uncheck()
                with patch.object(SessionState, "_widget_changed", interrupted):
                    self.phase(app, "phase1")
                saved = audit.round_trip(app.session_state.to_dict())
                row = saved["lab_qc_params"][fluid]["rheology"]["bhct_down"]
                self.assertIs(row["selected"], selected)
                self.assertEqual((row["readings"]["200"], row["readings"]["300"]),
                                 (first, second) if selected else ("58", "41"))
                self.assertEqual(len(row["readings"]), 7)
                self.assertFalse(saved["lab_qc_params"][fluid]["reviewed"])

    def input(self, app, label):
        return next(w for w in app.number_input if w.label == label)

    def lab(self, slurries=("Main",), qc=None, tvd=100.0, bhst=200, bhct=None):
        app = self.app({**audit.well_profile_fixture(tvd, bhst=bhst), "geo_md": tvd, "geo_tvd": tvd, "bhst": bhst, "bhct": bhct,
                        "fluids_config": {"active": list(slurries), "params": {
                            s: {"volume": 50.0, "density": "118", "pump_rate": "4"} for s in slurries}},
                        "lab_qc_params": qc or {}})
        self.phase(app, "phase4")
        self.phase(app, "phase7")
        return app

    def test_new_main_bhct_blank_other_archetypes_unchanged(self):
        app = self.lab(("Main", "Lead", "Lead #1", "Lead #2", "Tail"))
        self.assertIsNone(app.session_state["bhct"])
        for s in ("Lead", "Lead #1", "Lead #2", "Tail"):
            self.assertNotIn("bhct", app.session_state["lab_qc_params"][s])
        self.phase(app, "phase1")
        self.phase(app, "phase7")
        self.assertIsNone(app.session_state["bhct"])
        self.assertNotEqual(compute_phase_status(app.session_state)["phase7"]["level"], "ok")
        with self.assertRaises(AssertionError):
            legacy_lab_button(app)  # Multiple cement owners must stay ambiguous.
        self.assertTrue(legacy_lab_button(app, fluid="Main").disabled)
        self.phase(app, "phase2_3")
        self.input(app, "BHCT (°F)").set_value(155.0).run()
        self.phase(app, "phase1")
        self.phase(app, "phase7")
        self.assertEqual(app.session_state["bhct"], 155)
        for s in ("Main", "Lead", "Lead #1", "Lead #2", "Tail"):
            self.assertEqual(app.session_state[f"lab_payload_{s}"]["bhct"], 155)

    def test_main_bhct_first_entry_clear_and_restore(self):
        app = self.lab()
        self.phase(app, "phase2_3")
        self.input(app, "BHCT (°F)").set_value(140.0)
        self.phase(app, "phase1")
        self.phase(app, "phase2_3")
        self.assertEqual(self.input(app, "BHCT (°F)").value, 140)
        saved = audit.round_trip(app.session_state.to_dict())
        restored = self.app(saved)
        self.phase(restored, "phase2_3")
        self.assertEqual(self.input(restored, "BHCT (°F)").value, 140)
        self.input(restored, "BHCT (°F)").set_value(None).run()
        self.phase(restored, "phase10")
        self.phase(restored, "phase2_3")
        self.assertIsNone(self.input(restored, "BHCT (°F)").value)
        self.assertIsNone(audit.round_trip(restored.session_state.to_dict())["well_data"]["bhct"])

    def test_legacy_main_150_and_90_angle_preserved(self):
        app = self.lab(qc={"Main": {"free_water": 1.5}}, bhct=150)
        self.assertEqual(app.session_state["bhct"], 150)
        self.assertEqual(keyed_lab_widget(app, 'number_input', '_qc_fw_in_main_', 'Free water collected (90° angle) (mL)').value, 1.5)
        self.assertIsNone(keyed_lab_widget(app, 'number_input', '_qc_fw45_in_main_', 'Free water collected (45° angle) (mL)').value)
        self.assertIsNone(keyed_lab_widget(app, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').value)
        self.phase(app, "phase10")
        self.phase(app, "phase7")
        project = audit.round_trip(app.session_state.to_dict())
        saved = project["lab_qc_params"]["Main"]
        self.assertEqual(project["bhct"], 150)
        self.assertEqual(saved["free_water"], 1.5)
        self.assertIsNone(saved["surface_hardened_hours"])
        self.assertNotEqual(compute_phase_status(app.session_state)["phase7"]["level"], "ok")

    def test_low_tvd_squeeze_is_not_bhct_guidance(self):
        for tvd in (100.0, 3000.0):
            with self.subTest(tvd=tvd):
                self.assertEqual(suggest_bhct(tvd * M_TO_FT, max_rbhest_f=200)["kind"], "SQUEEZE")
                app = self.lab(tvd=tvd)
                self.phase(app, "phase2_3")
                self.assertFalse(any("Suggested SQUEEZE" in c.value for c in app.caption))
                self.assertFalse(any(b.label.startswith("Apply ") and "°F" in b.label for b in app.button))
                self.assertIsNone(self.input(app, "BHCT (°F)").value)

    def test_high_tvd_bhct_suggestion_only_applies_on_click(self):
        for tvd in (10000 / M_TO_FT, 3100.0):
            with self.subTest(tvd=tvd):
                app = self.lab(tvd=tvd)
                self.phase(app, "phase2_3")
                self.assertTrue(any("Suggested BHCT" in c.value for c in app.caption))
                self.assertIsNone(self.input(app, "BHCT (°F)").value)
                self.input(app, "BHCT (°F)").set_value(140.0).run()
                app.run()
                self.assertEqual(self.input(app, "BHCT (°F)").value, 140)
                button = next(b for b in app.button if b.label.startswith("Apply ") and "°F" in b.label)
                button.click().run()
                expected = max(60, min(400, round(suggest_bhct(tvd * M_TO_FT, max_rbhest_f=200)["temp_degF"])))
                self.assertEqual(self.input(app, "BHCT (°F)").value, expected)
                self.assertEqual(app.session_state["well_data"]["bhct"], expected)

    def test_free_water_angles_first_edits_navigation_and_restore(self):
        app = self.lab()
        for angle, value in ((90, 1.5), (45, 2.5)):
            keyed_lab_widget(app, 'number_input', '_qc_fw_in_main_' if angle == 90 else '_qc_fw45_in_main_', f'Free water collected ({angle}° angle) (mL)').set_value(value)
            self.phase(app, "phase1")
            self.phase(app, "phase7")
            self.assertEqual(keyed_lab_widget(app, 'number_input', '_qc_fw_in_main_' if angle == 90 else '_qc_fw45_in_main_', f'Free water collected ({angle}° angle) (mL)').value, value)
        restored = self.app(audit.round_trip(app.session_state.to_dict()))
        self.phase(restored, "phase7")
        self.assertEqual(keyed_lab_widget(restored, 'number_input', '_qc_fw_in_main_', 'Free water collected (90° angle) (mL)').value, 1.5)
        self.assertEqual(keyed_lab_widget(restored, 'number_input', '_qc_fw45_in_main_', 'Free water collected (45° angle) (mL)').value, 2.5)
        self.assertEqual(restored.session_state["lab_qc_params"]["Main"]["free_water"], 1.5)

    def test_surface_hours_independent_first_entry_and_restore(self):
        app = self.lab()
        self.assertIsNone(keyed_lab_widget(app, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').value)
        keyed_lab_widget(app, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').set_value(8.25)
        self.phase(app, "phase1")
        self.phase(app, "phase7")
        self.assertEqual(keyed_lab_widget(app, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').value, 8.25)
        tt = next(w for w in app.text_input if w.key == lab_widget_key(app, '_qc_thickening_time_in_main_') and w.label == 'Time to 70 Bc (HH:MM)')
        tt.set_value("03:30").run()  # Explicit measured setup, no implicit lab time.
        self.assertEqual(tt.value, "03:30")
        tt.set_value("04:45").run()
        self.assertEqual(keyed_lab_widget(app, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').value, 8.25)
        restored = self.app(audit.round_trip(app.session_state.to_dict()))
        self.phase(restored, "phase7")
        self.assertEqual(keyed_lab_widget(restored, 'number_input', '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)').value, 8.25)
        self.assertEqual(restored.session_state["lab_qc_params"]["Main"]["thickening_time"], "04:45")

    def test_collection_validation_finite_nonnegative_and_missing(self):
        good = {"free_water": 0.0, "free_water_45": 0.0, "surface_hardened_hours": 0.0}
        validate_lab_collection_results(good)
        for field in good:
            for bad in (None, -1, True, "bad", float("nan"), float("inf")):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaises(ValueError):
                        validate_lab_collection_results({**good, field: bad})

    def test_nullable_qc_drafts_restore_active_and_inactive(self):
        qc = {"free_water": 1.5, "free_water_45": None, "surface_hardened_hours": None}
        for archived in (False, True):
            with self.subTest(archived=archived):
                project = ({"inactive_slurry_drafts": {"Main": {"lab_qc_params": qc}}} if archived
                           else {"lab_qc_params": {"Main": qc}})
                project["job_type"] = 'CSG 20"'
                project["bhct"] = None
                project["material_property_schema"] = 1
                self.assertEqual(audit.round_trip(project), project)
        for field in ("bhct", "free_water_45", "surface_hardened_hours"):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    project = {"job_type": 'CSG 20"', "lab_qc_params": {"Main": dict(qc)}}
                    if field == "bhct": project["bhct"] = True
                    else: project["lab_qc_params"]["Main"][field] = True
                    audit.round_trip(project)

    def test_qc_edits_invalidate_review_and_compiled_word(self):
        valid = self.configured_app(audit.BATCH1_JOBS[0])
        self.export(valid)
        saved = valid.session_state.to_dict()
        for field, prefix, label, value in (("free_water", '_qc_fw_in_main_', 'Free water collected (90° angle) (mL)', 1.5),
                                    ("free_water_45", '_qc_fw45_in_main_', 'Free water collected (45° angle) (mL)', 2.5),
                                    ("surface_hardened_hours", '_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)', 9.25)):
            with self.subTest(field=field):
                app = self.app(deepcopy(saved))
                self.phase(app, "phase7")
                keyed_lab_widget(app, 'number_input', prefix, label).set_value(value)
                self.phase(app, "phase1")
                qc = app.session_state["lab_qc_params"]["Main"]
                self.assertNotEqual(qc["review_signature"], lab_review_signature(qc, app.session_state["lab_grid_dfs"]["Main"]))
                self.assertNotEqual(compute_phase_status(app.session_state)["phase7"]["level"], "ok")
                self.assert_export_blocked(app)
                self.phase(app, "phase7")
                legacy_lab_button(app).click().run()
                self.assertEqual(compute_phase_status(app.session_state)["phase7"]["level"], "ok")

    def test_missing_new_values_block_even_forged_review_for_all_jobs(self):
        for job in audit.BATCH1_JOBS:
            valid = self.configured_app(job)
            saved = audit.round_trip(valid.session_state.to_dict())
            for field in ("bhct", "free_water_45", "surface_hardened_hours"):
                with self.subTest(job=job, field=field):
                    project = deepcopy(saved)
                    qc = project["lab_qc_params"]["Main"]
                    if field == "bhct":
                        project["bhct"] = project["well_data"]["bhct"] = None
                        project["lab_source_signatures"]["Main"] = lab_source_signature(project, "Main")
                    else:
                        qc[field] = None
                    qc["review_signature"] = lab_review_signature(qc, project["lab_grid_dfs"]["Main"])
                    app = self.app(audit.round_trip(project))
                    self.phase(app, "phase7")
                    self.assertTrue(legacy_lab_button(app).disabled)
                    self.assertNotEqual(compute_phase_status(app.session_state)["phase7"]["level"], "ok")
                    self.assert_export_blocked(app)
                    self.phase(app, "phase7")
                    self.assertIsNone(app.session_state["bhct"] if field == "bhct" else app.session_state["lab_qc_params"]["Main"][field])

    def test_legacy_reviewed_without_hours_is_incomplete_draft(self):
        valid = self.configured_app(audit.BATCH1_JOBS[0])
        project = audit.round_trip(valid.session_state.to_dict())
        qc = project["lab_qc_params"]["Main"]
        qc.pop("free_water_45")
        qc.pop("surface_hardened_hours")
        qc["review_signature"] = lab_review_signature(qc, project["lab_grid_dfs"]["Main"])
        restored = self.app(project)
        self.phase(restored, "phase7")
        self.assertEqual(restored.session_state["lab_qc_params"]["Main"]["free_water"], 0.0)
        self.assertEqual(restored.session_state["bhct"], 150)
        self.assertIsNone(restored.session_state["lab_qc_params"]["Main"]["surface_hardened_hours"])
        self.assert_export_blocked(restored)

    def test_exact_surface_note_compact_hours_and_sequential_numbers(self):
        values = (8.0, 8.25, 8.123456789, 0.0, 10.0)
        slurries = [{"name": str(i), "lab": {"surface_hardened_hours": v,
                     "thickening_time": "04:45", "thickening_endpoint": "100 Bc"}} for i, v in enumerate(values)]
        notes = report.build_ordered_notes('CSG 9 5/8"', {}, 40, slurries, True)
        for s, expected in zip(notes["slurries"], ("8", "8.25", "8.123456789", "0", "10")):
            body = s["lab"]["note_thickening"].split(": ", 1)[1]
            self.assertEqual(body, f"The Surface Sample Exhibited Hardening After {expected} Hours")
            self.assertEqual(s["lab"]["thickening_time"], "04:45")
            self.assertEqual(s["lab"]["thickening_endpoint"], "100 Bc")
        numbers = [int(re.match(r"NOTE (\d+):", n)[1]) for n in notes["all_notes"]]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))

    def test_actual_word_and_save_restore_navigation_for_all_jobs(self):
        for job in audit.BATCH1_JOBS:
            with self.subTest(job=job):
                app = self.configured_app(job)
                for prefix, label, value in (('_qc_fw_in_main_', 'Free water collected (90° angle) (mL)', 1.5),
                                     ('_qc_fw45_in_main_', 'Free water collected (45° angle) (mL)', 2.5),
                                     ('_qc_surface_hours_in_main_', 'Surface Sample Hardening Time (h)', 8.0)):
                    keyed_lab_widget(app, 'number_input', prefix, label).set_value(value).run()
                app.session_state["lab_qc_params"]["Main"]["thickening_endpoint"] = "100 Bc"
                app.run()  # Obsolete state cannot choose the report endpoint.
                legacy_lab_button(app).click().run()
                restored = self.app(audit.round_trip(app.session_state.to_dict()))
                for phase in ("phase2_3", "phase4", "phase5", "phase7"):
                    self.phase(restored, phase)
                self.assertEqual(compute_phase_status(restored.session_state)["phase7"]["level"], "ok")
                self.export(restored)
                doc = Document(BytesIO(restored.session_state["_compiled_doc_bytes"]))
                paragraphs = [''.join(n.text or '' for n in p.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')) for p in doc.element.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')]
                text = '\n'.join(paragraphs)
                self.assertIn("The Surface Sample Exhibited Hardening After 8 Hours", text)
                self.assertNotIn("Reported thickening time endpoint:", text)
                self.assertIn("03:30", text)
                self.assertIn("70 Bc", text)
                self.assertNotIn("100 Bc", text)
                found = {}
                for table in doc.tables:
                    for row in table.rows:
                        cells = [c.text for c in row.cells]
                        for angle in (90, 45):
                            if cells[0] == f"Collected ({angle}° angle)":
                                found[angle] = cells[1]
                self.assertEqual(found, {90: "1.5 ml in 250 ml @ 2hr", 45: "2.5 ml in 250 ml @ 2hr"})
                numbers = [int(n) for p in paragraphs for n in re.findall(r"NOTE (\d+):", p) if n != "20"]
                self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
                with patch.object(report.st, "session_state", deepcopy(restored.session_state.to_dict())):
                    ctx = report.build_master_context()
                self.assertEqual(ctx["slurries"][0]["lab"]["free_water"], 1.5)
                self.assertEqual(ctx["slurries"][0]["lab"]["free_water_45"], 2.5)


def test_r16c_note_change_is_only_approved_body_with_mutation_controls():
    import ast
    import subprocess
    source = subprocess.check_output(["git", "show", "a582f7593efedda2e69d27eb71f3d43e56254019:phase_10_procedure.py"])
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "build_ordered_notes")
    namespace = dict(report.__dict__)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "prior_approved_notes", "exec"), namespace)
    slurries = [{"name": str(i), "lab": {"surface_hardened_hours": hours,
                 "thickening_time": "04:45", "thickening_endpoint": "100 Bc"}}
                for i, hours in enumerate((8.0, 8.25, 8.123456789, 0.0, 10.0))]
    original = deepcopy(slurries)
    old = namespace["build_ordered_notes"]('CSG 9 5/8"', {}, 40, deepcopy(slurries), True)
    new = report.build_ordered_notes('CSG 9 5/8"', {}, 40, slurries, True)
    expected = deepcopy(old)
    for row, hours in zip(expected["slurries"], ("8", "8.25", "8.123456789", "0", "10")):
        before = row["lab"]["note_thickening"]
        after = before.split(": ", 1)[0] + f": The Surface Sample Exhibited Hardening After {hours} Hours"
        row["lab"]["note_thickening"] = after
        expected["all_notes"][expected["all_notes"].index(before)] = after
    assert new == expected  # Includes every other NOTE, order, number and raw lab field.
    assert [s["lab"]["surface_hardened_hours"] for s in slurries] == [s["lab"]["surface_hardened_hours"] for s in original]
    for mutation in ("other_note", "hours", "order", "old_body"):
        changed = deepcopy(new)
        if mutation == "other_note": changed["all_notes"][0] += " unauthorized"
        elif mutation == "hours": changed["slurries"][0]["lab"]["surface_hardened_hours"] = 8.1
        elif mutation == "order": changed["all_notes"][0:2] = reversed(changed["all_notes"][0:2])
        else: changed["slurries"][0]["lab"]["note_thickening"] = old["slurries"][0]["lab"]["note_thickening"]
        assert changed != expected, mutation


@pytest.mark.parametrize("fault", ["missing", "old_present", "same_file_replace", "inactive", "unselected", "wrong_key"])
def test_typo02ar_stale_rheology_callback_preserves_destination(fault):
    import pickle
    import phase_7_lab as lab
    from test_round13a_a2_spacer_lab import hydraulic_lab_state
    from rheology import new_rheology_dataset
    state = hydraulic_lab_state()
    row = new_rheology_dataset()
    row.update(selected=True, readings={"300": "168"})
    state.update(last_loaded_hash="new-source", lab_qc_params={"Spacer": {"rheology": {"surface_down": row}, "reviewed": True}},
                 lab_payload_Spacer={"preserve": True}, _compiled_doc_bytes=b"destination")
    key = "_rheo_spacer_surface_down_300_new-source"
    state[key] = "171.25"
    if fault == "missing":state.pop(key)
    elif fault == "old_present":key = "_rheo_spacer_surface_down_300_old-source";state[key] = "999"
    elif fault == "same_file_replace":state["_reset_navigation_to_phase1"] = True
    elif fault == "inactive":state["fluids_config"]["active"] = []
    elif fault == "unselected":row["selected"] = False
    else:key = "_rheo_spacer_surface_down_200_new-source";state[key] = "999"
    before = pickle.dumps(state)
    with patch.object(lab.st, "session_state", state):lab._commit_rheology("Spacer", "surface_down", "readings", key, 300)
    assert pickle.dumps(state) == before


@pytest.mark.parametrize("value", ["171.25", "", "0", "-", " 9.5000000001 "])
def test_typo02ar_current_rheology_callback_retains_genuine_edits(value):
    import phase_7_lab as lab
    from test_round13a_a2_spacer_lab import hydraulic_lab_state
    from rheology import new_rheology_dataset
    state = hydraulic_lab_state();row = new_rheology_dataset();row.update(selected=True, readings={"300": "168"})
    state.update(last_loaded_hash="current", lab_qc_params={"Spacer": {"rheology": {"surface_down": row}, "reviewed": True}},
                 lab_payload_Spacer={"stale": True}, _compiled_doc_bytes=b"stale", _app_mode_key="phase1")
    key = "_rheo_spacer_surface_down_300_current";state[key] = value
    with patch.object(lab.st, "session_state", state):lab._commit_rheology("Spacer", "surface_down", "readings", key, 300)
    assert row["readings"]["300"] == value
    assert not state["lab_qc_params"]["Spacer"]["reviewed"]
    assert "lab_payload_Spacer" not in state and "_compiled_doc_bytes" not in state


@pytest.mark.parametrize("kind", ["qc", "compressive"])
@pytest.mark.parametrize("fault", ["missing", "old_present", "replacement", "inactive", "wrong_key"])
def test_typo02ar_all_measurement_callbacks_reject_stale_destination(kind, fault):
    import pickle
    import phase_7_lab as lab
    state = {"job_type": 'CSG 9 5/8"', "last_loaded_hash": "incoming",
             "fluids_config": {"active": ["Main"], "params": {"Main": {"volume": 40., "density": "118", "pump_rate": "4"}}},
             "lab_qc_params": {"Main": {"thickening_test_start": "23:59", "reviewed": True,
                 "compressive": {"uca": {"selected": True, "cs_8": 123.456789}}}},
             "_compiled_doc_bytes": b"incoming document"}
    key = "_qc_thickening_test_start_in_main_incoming" if kind == "qc" else "_comp_main_uca_cs_8_incoming"
    state[key] = "01:23" if kind == "qc" else 987.654321
    if fault == "missing":state.pop(key)
    elif fault == "old_present":key=key.removesuffix("incoming")+"outgoing";state[key]="obsolete"
    elif fault == "replacement":state["_reset_navigation_to_phase1"] = True
    elif fault == "inactive":state["fluids_config"]["active"] = []
    else:key="unowned";state[key]="obsolete"
    before = pickle.dumps(state)
    with patch.object(lab.st, "session_state", state):
        if kind == "qc":lab._commit_lab_qc("Main", "thickening_test_start", key)
        else:lab._commit_compressive("Main", "uca", "cs_8", key)
    assert pickle.dumps(state) == before


@pytest.mark.parametrize("kind,value", [("qc", "01:23"), ("qc", ""), ("compressive", None),
                                        ("compressive", 0.), ("compressive", 987.654321)])
def test_typo02ar_current_qc_and_compressive_edits_preserve_navigation(kind, value):
    import phase_7_lab as lab
    state = {"job_type": 'CSG 9 5/8"', "last_loaded_hash": "current", "_app_mode_key": "phase1",
             "fluids_config": {"active": ["Main"], "params": {"Main": {"volume": 40., "density": "118", "pump_rate": "4"}}},
             "lab_qc_params": {"Main": {"thickening_test_start": "23:59", "reviewed": True,
                 "compressive": {"uca": {"selected": True, "cs_8": 123.456789}}}},
             "_compiled_doc_bytes": b"stale"}
    key = "_qc_thickening_test_start_in_main_current" if kind == "qc" else "_comp_main_uca_cs_8_current"
    state[key] = value
    with patch.object(lab.st, "session_state", state):
        if kind == "qc":lab._commit_lab_qc("Main", "thickening_test_start", key)
        else:lab._commit_compressive("Main", "uca", "cs_8", key)
    actual = state["lab_qc_params"]["Main"]["thickening_test_start"] if kind == "qc" else state["lab_qc_params"]["Main"]["compressive"]["uca"]["cs_8"]
    assert actual == value
    assert "_compiled_doc_bytes" not in state
