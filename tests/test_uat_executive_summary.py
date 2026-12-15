"""Owner-reference coverage for the report-only NIDC operational summary."""
from copy import deepcopy
from io import BytesIO
import re
import math
import unittest
from unittest.mock import patch

import pandas as pd
from docx import Document
from docxtpl import DocxTemplate
import test_audit_regressions as audit
import materials_db
import phase_10_procedure as report
from placement import (hardware_choices, hardware_context_label, target_row_metadata,
                       slurry_intervals, resolve_report_excess,
                       summary_config_for_job)
from project_state import accept_report_text, restore_previous_text, fingerprint
from engineering_tools import compute_phase_status, BBL_TO_CUFT
import pytest
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")

JOB = 'CSG 9 5/8"'
P1 = ('Enclosed are our recommendations for NIDC Cement Engineering and Planning Department intervention '
      'on the referenced well. The proposal includes well data, materials and resources requirements.')
P2 = ('NIDC has established a safety policy to which all NIDC personnel must adhere. A pre-job safety meeting '
      'will be held with client representatives and other on location personnel to familiarize everyone with existing '
      'hazards and safety procedures. We would appreciate close cooperation between the client representative and '
      'the NIDC representative to ensure a safe operation.')
DRY = pd.DataFrame([
    {'Material Type': 'Weighting Agent', 'Name': 'Hidense', 'Physical State': 'Powder', 'Mix Method': 'Dry Blend'},
    {'Material Type': 'Anti Foam', 'Name': 'TA-47', 'Physical State': 'Liquid', 'Mix Method': 'In Mix Water'}])


def hardware():
    return pd.DataFrame([{'Description': desc, 'MD (m)': str(depth), 'Size (in)': size, 'ID (in)': inner}
                         for desc, depth, size, inner in [('Casing', 3030, '9 5/8', 8.535), ('Liner Shoe', 3000, '7', 6.276),
                            ('Open Hole Size', 3200, '12 1/4', 12.25), ('Tie Back Liner Shoe', 2838, '7', 6.276),
                            ('Previous Casing', 1500, '13 3/8', 12.25), ('Drill Pipes', 1000, '5', 4.276),
                            ('Liner Lap', 1000, '9 5/8', 8.535), ('Liner Shoe', '3000-3300', '7', 6.276),
                            ('Tie Back Liner Shoe', '2838-3300', '7', 6.276)]])


def tokens():
    selected = {}
    for token, row in hardware_choices(hardware(), {'Casing', 'Liner Shoe', 'Open Hole Size', 'Tie Back Liner Shoe'}).items():
        selected.setdefault(row['description'], token)
    return selected


def summary_hardware(job):
    """Synthetic, job-specific sources; the old label catalog was not one well."""
    table = hardware()
    if job == JOB:
        return table.loc[table['Description'].isin(('Casing', 'Previous Casing', 'Open Hole Size'))].copy()
    if job.startswith('TIE BACK'):
        table = table.loc[table['Description'].isin(('Casing', 'Previous Casing', 'Open Hole Size'))].copy()
        size, inner = ('5', 4.276) if job == 'TIE BACK LNR 5"' else ('7', 6.276)
        return pd.concat([table, pd.DataFrame([
            {'Description': 'Tie Back Liner Shoe', 'MD (m)': '0-3300', 'Size (in)': size, 'ID (in)': inner},
            {'Description': 'Previous Liner Shoe', 'MD (m)': '3000-3300', 'Size (in)': '7.625', 'ID (in)': 7.25}
        ])], ignore_index=True)
    if job == 'LNR 7"':
        table = table.loc[table['Description'] != 'Tie Back Liner Shoe'].copy()
        table.loc[table['Description'] == 'Liner Lap', ['Size (in)', 'ID (in)']] = ['7', 6.276]
        return table
    if job == 'LNR 5"':
        table = table.loc[~table['Description'].isin(('Tie Back Liner Shoe', 'Liner Shoe', 'Liner Lap'))].copy()
        return pd.concat([table, pd.DataFrame([
            {'Description': 'Previous Liner Shoe', 'MD (m)': '1000-2800', 'Size (in)': '7', 'ID (in)': 6.276},
            {'Description': 'Liner Shoe', 'MD (m)': '1000-3300', 'Size (in)': '5', 'ID (in)': 4.276},
            {'Description': 'Liner Lap', 'MD (m)': '1000', 'Size (in)': '5', 'ID (in)': 4.276}
        ])], ignore_index=True)
    if job.startswith(('CSG ', 'LNR ')):
        return audit.chart_fixture(job, target=3030.)['hardware_table']
    return table  # Plug/Squeeze tests use the label catalog, not chart admission.


def config(job=JOB, records=None, **fields):
    return {'version': 1, 'job_type': job, 'per_slurry': records or {}, **fields}


def generate(job=JOB, active=('Lead', 'Tail'), metadata=None, adds=None, excess=True, table=None):
    fluids = {name: {'volume': 79. if name == 'Tail' else 731., 'density': '123' if name == 'Tail' else '152'}
              for name in active}
    params = {name: {'top_mode': 'Surface'} if i == 0 else {'top_mode': 'Depth (m MD)', 'top_depth': 2000. + i * 400}
              for i, name in enumerate(active)}
    if active == ('Lead', 'Tail'):
        params['Tail']['top_depth'] = 2830.
    placement = {'job_type': job, 'target_row': '__manual__', 'manual_depth_m': 3030.,
                 'chart_excess_mode': 'ignore', 'host_row': tokens()['Casing'],
                 'excess_csg_oh_pct': 100. if excess else None, 'excess_csg_csg_pct': 20. if excess else None}
    return report.generate_executive_summary(job, fluids, list(active), adds or {},
        summary_hardware(job) if table is None else table, cement_params=params, placement_config=placement,
        executive_summary_config=metadata)


class ExecutiveSummaryReferences(unittest.TestCase):
    def test_r17_global_basis_precedes_hidden_slurry_basis_and_keeps_existing_prose(self):
        for job in (JOB, 'LNR 7"'):
            for active in (('Main',), ('Lead', 'Tail'), ('Lead', 'Tail', 'Main')):
                for basis in ('client_request', 'excess'):
                    with self.subTest(job=job, active=active, basis=basis):
                        records = {name: {'volume_basis': 'direct' if basis == 'client_request' else 'client_request',
                                         'excess_csg_oh_pct': 25. + i * 25., 'wet_stands': i + 1.}
                                   for i, name in enumerate(active[:2])}
                        cfg = config(job, records, volume_basis=basis)
                        snapshot = deepcopy(cfg)
                        text = generate(job, active, cfg)
                        self.assertEqual(cfg, snapshot)
                        self.assertEqual(text.split('The calculated cement volume')[0],
                                         generate(job, active, config(job, records)).split('The calculated cement volume')[0])
                        volume_text = text.split('The calculated cement volume', 1)[1]
                        if basis == 'client_request':
                            self.assertIn('is based on client request', volume_text)
                            self.assertNotIn('% excess', volume_text)
                        else:
                            self.assertNotIn('client request', volume_text)
                            for i, name in enumerate(active[:2]):
                                self.assertIn(f'{25 + i * 25}% excess for OH-CSG', volume_text)
                        for name in active:
                            self.assertIn(('79.0' if name == 'Tail' else '731.0') + f' bbl for {name.lower()} slurry', volume_text)
                        self.assertIn('with 1 stands wet', volume_text)
        cfg = config(volume_basis='excess')
        self.assertIn('The calculated cement volume is 731.0 bbl.',
                      generate(active=('Main',), metadata=cfg, excess=False))
        self.assertNotIn('client request', generate(active=('Main',), excess=False))
        self.assertEqual(generate('LNR 7"', ('Main',), config(volume_basis='client_request')),
                         generate('LNR 7"', ('Main',)))

    def test_locked_paragraphs_and_sga043(self):
        text = generate(adds={'Lead': DRY})
        capacity = math.pi/4*(12.25**2-9.625**2)/144/.3048/BBL_TO_CUFT
        track = math.pi/4*8.535**2/144/.3048/BBL_TO_CUFT*12.2
        tail_top = 3030.-(79.-track)/capacity
        self.assertLess(tail_top-731./capacity, 0.)  # Official Lead volume fills the annulus and returns at Surface.
        self.assertEqual(text.split('\n\n')[:2], [P1, P2])
        historical = (
            '9 5/8" Casing will be set and cemented at 3030.0 m MD. '
            'Dry blend and neat cement design will be used to cement this casing; '
            f'123 pcf tail cement slurry will be cemented from the shoe at 3030.0 m to {tail_top:.1f} m '
            f'and 152 pcf lead cement slurry will be cemented from {tail_top:.1f} m to surface. '
            'The calculated cement volume is based on 100% excess for OH-CSG and 20% excess for CSG-CSG, '
            'giving 731.0 bbl for lead slurry and 79.0 bbl for tail slurry.')
        import ast, subprocess
        parent = ast.parse(subprocess.check_output(['git','show',
            '8133dc03cd57743ead434b9a39d876410eab8b33:phase_10_procedure.py']))
        namespace = dict(report.__dict__)
        exec(compile(ast.Module(body=[n for n in parent.body if isinstance(n,ast.FunctionDef)
            and n.name=='generate_executive_summary'],type_ignores=[]),'original_summary_reference','exec'),namespace)
        with patch.object(report,'generate_executive_summary',namespace['generate_executive_summary']):
            self.assertEqual(generate(adds={'Lead':DRY}).split('\n\n')[2],historical)
        planned = historical.replace(f'to {tail_top:.1f} m','to 2830.0 m').replace(
            f'from {tail_top:.1f} m','from 2830.0 m')
        self.assertNotEqual(historical,planned)  # Returning the calculated narrative cannot pass.
        self.assertEqual(text.split('\n\n')[2],planned)

    def test_all_current_jobs_safe_and_taxonomy_unchanged(self):
        self.assertEqual(len(materials_db.JOB_TYPES), 16)
        self.assertNotIn('TIE BACK LNR 9 5/8"', materials_db.JOB_TYPES)
        for job in materials_db.JOB_TYPES:
            with self.subTest(job=job):
                if job == materials_db.CT_JOB:
                    state = {"job_type": job, "_compiled_doc_bytes": b"old"}
                    with patch.object(report.st, 'session_state', state):
                        with self.assertRaisesRegex(ValueError, "Phase IV"):
                            generate(job, ('Main',), excess=False)
                    self.assertNotIn("_compiled_doc_bytes", state)
                    continue
                text = generate(job, ('Main',), excess=False)
                self.assertEqual(text.split('\n\n')[:2], [P1, P2])
                self.assertNotIn('None', text)
                self.assertNotIn('client request', text)
                self.assertIn('731.0 bbl', text)

    def test_design_classification_is_per_slurry(self):
        for adds, expected in (({}, 'Neat'), ({'Lead': DRY}, 'Dry blend and neat'),
                               ({'Lead': DRY, 'Tail': DRY}, 'Dry blend')):
            with self.subTest(expected=expected):
                self.assertIn(expected + ' cement design will be used', generate(adds=adds))
                if expected == 'Dry blend':
                    self.assertNotIn('Dry blend and neat', generate(adds=adds))

    def test_csg_main_shoe_surface_and_oh_only(self):
        cfg = config(records={'Main': {'volume_basis': 'excess', 'excess_csg_oh_pct': 25.}})
        text = generate(active=('Main',), metadata=cfg, excess=False)
        self.assertIn('from the shoe at 3030.0 m to surface', text)
        self.assertIn('25% excess for OH-CSG', text)
        self.assertNotIn('excess for CSG-CSG', text)

    def test_three_slurry_chain_and_report_volume_order(self):
        names = ('Lead #1', 'Lead #2', 'Tail')
        cfg = config(records={name: {'volume_basis': 'excess', 'excess_csg_oh_pct': value}
                              for name, value in zip(names, (100., 50., 25.))})
        text = generate(active=names, metadata=cfg)
        chain, volumes = text.split('The calculated cement volume', 1)
        self.assertEqual(re.findall(r'(lead #\d|tail) cement slurry will', chain), ['tail', 'lead #2', 'lead #1'])
        self.assertEqual(re.findall(r'for (lead #\d|tail) slurry', volumes), list(n.lower() for n in names))
        for percent in (100, 50, 25):
            self.assertIn(f'{percent}% excess for OH-CSG', volumes)

    def test_liner_lap_and_contexts(self):
        job = 'LNR 7"'
        cfg = config(job, {'Main': {'volume_basis': 'excess', 'liner_lap_m': 70.,
                                    'liner_lap_host_row': tokens()['Casing']}},
                     placement_context_rows=[tokens()['Liner Shoe'], tokens()['Open Hole Size']])
        text = generate(job, ('Main',), cfg)
        self.assertIn('inside 7" Liner and 12 1/4" Open Hole', text)
        self.assertIn('and 70.0 m liner lap inside 9 5/8" Casing', text)

    def test_liner_client_request_wet_stands_with_and_without_host(self):
        # The 7-inch wet-stand host is installed history, not the active 5-inch liner.
        host_token = next(iter(hardware_choices(summary_hardware('LNR 5"'), {'Previous Liner Shoe'})))
        for host in ('', host_token):
            with self.subTest(host=host):
                cfg = config('LNR 5"', {'Main': {'volume_basis': 'client_request', 'wet_stands': 10., 'wet_inside_host_row': host}})
                text = generate('LNR 5"', ('Main',), cfg)
                self.assertIn('based on client request with 10 stands wet', text)
                self.assertEqual('with 10 stands wet inside 7" Liner' in text, bool(host))

    def test_plug_one_and_multiple_contexts(self):
        for contexts, expected in (([tokens()['Open Hole Size']], 'inside 12 1/4" Open Hole'),
                                   ([tokens()['Liner Shoe'], tokens()['Casing']], 'inside 7" Liner and 9 5/8" Casing')):
            with self.subTest(contexts=contexts):
                text = generate('CMT PLUG', ('Main',), config('CMT PLUG', placement_context_rows=contexts))
                self.assertIn(expected, text)
                self.assertIn('from 3030.0 m to surface', text)

    def test_squeeze_reference_scopes_and_volume_modes(self):
        for scope, token, basis, opening in (
            ('Liner', tokens()['Liner Shoe'], 'direct', '7" Liner will be squeeze cemented'),
            ('Liner Lap', tokens()['Liner Shoe'], 'client_request', '7" Liner Lap Squeeze will be cemented'),
            ('Casing Region', tokens()['Casing'], 'client_request', '9 5/8" Casing Region will be squeeze cemented')):
            with self.subTest(scope=scope):
                cfg = config('CMT SQUEEZE', {'Main': {'volume_basis': basis}}, squeeze_scope=scope, squeeze_context_row=token)
                text = generate('CMT SQUEEZE', ('Main',), cfg)
                self.assertIn(opening + ' at 3030.0 m MD.', text)
                self.assertNotIn('from 3030', text)
                self.assertIn('The calculated cement volume is 731.0 bbl.' if basis == 'direct' else 'based on client request', text)

    def test_tie_back_origin_size_design_and_optional_host(self):
        for job in ('TIE BACK LNR 5"', 'TIE BACK LNR 7"'):
            for origin in ('Target depth', 'Tie Back Sleeve', 'Shoe'):
                with self.subTest(job=job, origin=origin):
                    cfg = config(job, {'Main': {'volume_basis': 'client_request'}}, tie_back_origin=origin)
                    text = generate(job, ('Main',), cfg)
                    self.assertIn(job.removeprefix('TIE BACK LNR ') + ' Tie Back cementing will be ' +
                                  ('set' if origin == 'Target depth' else 'done'), text)
                    self.assertNotIn('inside', text)
                    self.assertIn('from ' + ('the Tie Back Sleeve at ' if origin == 'Tie Back Sleeve' else
                                            'the shoe at ' if origin == 'Shoe' else '') + '3030.0 m', text)
        cfg = config('TIE BACK LNR 7"', {'Main': {'volume_basis': 'client_request', 'wet_stands': 7.,
                                                'wet_inside_host_row': tokens()['Casing']}})
        text = generate('TIE BACK LNR 7"', ('Main',), cfg, {'Main': DRY})
        self.assertIn('7" Tie Back', text)
        self.assertIn('Dry blend cement design', text)
        self.assertIn('with 7 stands wet inside 9 5/8" Casing', text)

    def test_stale_tokens_omit_optional_labels(self):
        cfg = config('CMT PLUG', placement_context_rows=[tokens()['Liner Shoe']])
        changed = hardware(); changed.loc[1, 'Size (in)'] = '5'
        text = generate('CMT PLUG', ('Main',), cfg, table=changed)
        self.assertNotIn('7" Liner', text)
        self.assertIn('inside casing / open hole', text)
        self.assertIsNone(hardware_context_label(changed, tokens()['Liner Shoe']))

    def test_selected_target_metadata_uses_shared_tokens(self):
        row = target_row_metadata(hardware(), 'LNR 7"', {'job_type': 'LNR 7"', 'target_row': tokens()['Liner Shoe']})
        self.assertEqual((row['size'], row['depth']), ('7', 3000.))

    def test_job_provenance_and_inactive_drafts_do_not_change_generated_text(self):
        cfg = config('CMT SQUEEZE', {'Main': {'volume_basis': 'client_request'}}, squeeze_scope='Liner')
        self.assertEqual(generate(metadata=cfg), generate())
        cfg = config(records={'Main': {'volume_basis': 'client_request', 'wet_stands': 99.}})
        self.assertEqual(generate(metadata=cfg), generate(metadata=config()))
        self.assertEqual(summary_config_for_job(cfg, JOB, ['Lead', 'Tail']), {})

    def test_excess_shared_override_global_blank_zero(self):
        placement = {'job_type': JOB, 'excess_csg_oh_pct': 100., 'excess_csg_csg_pct': None}
        cfg = config(records={'Lead': {'excess_csg_oh_pct': 0., 'excess_csg_csg_pct': 25.}, 'Tail': {'excess_csg_oh_pct': None}})
        for name, expected in [('Lead', {'excess_oh': 0., 'excess_csg': 25.}), ('Tail', {'excess_oh': 100., 'excess_csg': None})]:
            self.assertEqual(resolve_report_excess(JOB, placement, cfg, name), expected)
            self.assertEqual(report._placement_excess_values(placement, JOB, cfg, name),
                             {k: 'N/A' if v is None else f'{v:g}%' for k, v in expected.items()})

    def test_inactive_metadata_is_reused_only_when_reselected_for_same_job(self):
        cfg = config(records={'Main': {'volume_basis': 'client_request', 'wet_stands': 10.}})
        self.assertNotIn('client request', generate(metadata=cfg))
        self.assertIn('based on client request with 10 stands wet', generate(active=('Main',), metadata=cfg))
        self.assertNotIn('client request', generate('LNR 7"', ('Main',), cfg))

    def test_no_optional_basis_or_context_fabricates_facts(self):
        for basis in ('auto', 'unspecified', 'excess', 'direct'):
            with self.subTest(basis=basis):
                cfg = config('CMT PLUG', {'Main': {'volume_basis': basis}}, placement_context_rows=['stale'])
                text = generate('CMT PLUG', ('Main',), cfg, excess=False)
                self.assertIn('inside casing / open hole', text)
                self.assertIn('The calculated cement volume is 731.0 bbl.', text)
                self.assertNotIn('client request', text)
                self.assertNotIn('excess', text)
                self.assertNotIn('stale', text)

    def test_config_trust_boundary_and_nullable_drafts(self):
        valid = config(records={'Main': {'volume_basis': 'auto', 'wet_stands': None, 'excess_csg_oh_pct': 0., 'liner_lap_host_row': 'stale'}})
        self.assertEqual(audit.round_trip({'job_type': JOB, 'executive_summary_config': valid})['executive_summary_config'], valid)
        self.assertNotIn('executive_summary_config', audit.round_trip({'job_type': JOB}))
        for basis in ('client_request', 'excess'):
            selected = config(volume_basis=basis)
            self.assertEqual(audit.round_trip({'job_type': JOB, 'executive_summary_config': selected})['executive_summary_config'], selected)
        for malformed in (None, [], {'version': 2, 'job_type': JOB}, config(squeeze_scope='Unknown'),
                          *(config(volume_basis=value) for value in (None, '', 'auto', 'unspecified', 'direct', True, 2, [])),
                          config(squeeze_scope=2), config(placement_context_rows=[2]), config(squeeze_context_row=2),
                          config(per_slurry=[]), config(records={'Main': []}),
                          config(records={'Main': {'volume_basis': 'guess'}}),
                          config(records={'Main': {'wet_stands': float('inf')}}),
                          config(records={'Main': {'liner_lap_m': -1.}}),
                          config(records={'Main': {'excess_csg_oh_pct': True}}),
                          config(records={'Main': {'volume_basis': 2}}),
                          config(tie_back_origin='Unknown'),
                          {'version': True, 'job_type': JOB},
                          config(records={'Main': {'wet_inside_host_row': 3}}),
                          config(records={'Main': {'volume': 12.}})):
            with self.subTest(malformed=malformed):
                with self.assertRaises(ValueError):
                    audit.round_trip({'job_type': JOB, 'executive_summary_config': malformed})


class ExecutiveSummaryStateAndWord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = audit.AuditRegressions()
        app = cls.case.configured_app(JOB)
        cls.case.export(app)
        cls.state = audit.round_trip(app.session_state.to_dict())
        audit.ensure_current_centralizer(cls.state)

    def test_r17_volume_basis_selector_location_and_unselected_state(self):
        app = self.case.app(deepcopy(self.state))
        self.case.phase(app, 'phase2_3')
        choices = [w for w in app.selectbox if w.label == 'Volume Basis']
        self.assertEqual(len(choices), 1)
        self.assertEqual(choices[0].options, ['Client Request', 'Actual Calculation'])
        self.assertIsNone(choices[0].value)
        self.assertNotIn('volume_basis', app.session_state.get('executive_summary_config', {}))
        self.assertTrue(any(w.label == 'Target shoe / treatment depth source' for w in app.selectbox))
        for label in ('Excess CSG-OH %', 'Excess CSG-CSG %'):
            self.assertTrue(any(w.label == label for w in app.number_input))
        self.assertTrue(any(w.label == 'Chart Capacity Excess Mode' for w in app.selectbox))

    def test_r17_phase_x_volume_basis_widgets_are_removed(self):
        app = self.case.app(deepcopy(self.state))
        self.case.phase(app, 'phase10')
        self.assertFalse([w.label for w in app.selectbox if w.label.startswith('Volume basis — ')])
        self.assertIsNotNone(audit.summary_reference_widget(app, 'number_input', 'Main', 'excess_csg_oh_pct', 'Excess CSG-OH % override'))
        self.assertIsNotNone(audit.summary_reference_widget(app, 'number_input', 'Main', 'excess_csg_csg_pct', 'Excess CSG-CSG % override'))

    def test_summary_metadata_changes_only_summary_source_and_document(self):
        state = deepcopy(self.state)
        with patch.object(report.st, 'session_state', state):
            before = report.synchronize_report_texts()
            state['exec_summary_text'] = 'Manually reviewed operational summary.'
            state['_compiled_doc_bytes'] = b'old Word'
            state['_test_summary'] = 'client_request'
            report._commit_summary_metadata('_test_summary', 'volume_basis', 'Main')
            after = report.synchronize_report_texts()
            self.assertTrue(after['exec_summary_text']['pending'])
            self.assertEqual(state['exec_summary_text'], 'Manually reviewed operational summary.')
            self.assertEqual(before['procedure_text'], after['procedure_text'])
            self.assertNotIn('_compiled_doc_bytes', state)
            spec = after['exec_summary_text']
            accept_report_text(state, 'exec_summary_text', spec['generated'], spec['signature'])
            self.assertFalse(report.synchronize_report_texts()['exec_summary_text']['pending'])
            accept_report_text(state, 'exec_summary_text', spec['generated'], spec['signature'], replace=True)
            self.assertEqual(state['exec_summary_text'], spec['generated'])
            restore_previous_text(state, 'exec_summary_text')
            self.assertEqual(state['exec_summary_text'], 'Manually reviewed operational summary.')
            self.assertTrue(report.synchronize_report_texts()['exec_summary_text']['pending'])

    def test_inactive_metadata_signature_and_phase_status_unchanged(self):
        state = deepcopy(self.state)
        with patch.object(report.st, 'session_state', state):
            before = report.synchronize_report_texts()
            status = compute_phase_status(state)
            state['executive_summary_config'] = config()
            empty = report.synchronize_report_texts()
            state['executive_summary_config']['per_slurry']['Tail'] = {'wet_stands': 17., 'volume_basis': 'client_request'}
            after = report.synchronize_report_texts()
            self.assertEqual(before, empty)
            self.assertEqual(empty, after)
            self.assertEqual(before['procedure_text'], after['procedure_text'])
            self.assertEqual(status, compute_phase_status(state))

    def test_metadata_first_edit_navigation_and_fresh_json_restore(self):
        app = self.case.app(deepcopy(self.state)); self.case.phase(app, 'phase2_3')
        next(w for w in app.selectbox if w.label == 'Volume Basis').set_value('client_request').run()
        self.case.healthy(app)
        self.case.phase(app, 'phase10')
        self.assertIn('based on client request', app.session_state['exec_summary_text'])
        self.case.phase(app, 'phase4'); self.case.phase(app, 'phase2_3')
        self.assertEqual(next(w for w in app.selectbox if w.label == 'Volume Basis').value, 'client_request')
        self.assertEqual(app.session_state['executive_summary_config']['volume_basis'], 'client_request')
        self.case.phase(app, 'phase10')
        audit.summary_reference_widget(app, 'number_input', 'Main', 'excess_csg_oh_pct', 'Excess CSG-OH % override').set_value(25.).run()
        self.assertEqual(app.session_state['executive_summary_config']['per_slurry']['Main']['excess_csg_oh_pct'], 25.)
        saved = audit.round_trip(app.session_state.to_dict())
        self.assertFalse(any(key.startswith('_summary') for key in saved))
        fresh = self.case.app(saved); self.case.phase(fresh, 'phase10')
        self.assertEqual(fresh.session_state['executive_summary_config'], saved['executive_summary_config'])
        self.assertEqual(audit.summary_reference_widget(fresh, 'number_input', 'Main', 'excess_csg_oh_pct', 'Excess CSG-OH % override').value, 25.)
        self.case.phase(fresh, 'phase2_3')
        self.assertEqual(next(w for w in fresh.selectbox if w.label == 'Volume Basis').value, 'client_request')

    def test_r17_selection_is_report_only_and_manual_review_actions_stay_authoritative(self):
        from test_pre_checkpoint_b2_cross_module_integration import signatures
        import project_state as ps
        import phase_9_centralizer as phase9
        app = self.case.app(deepcopy(self.state))
        self.case.phase(app, 'phase2_3')
        before = signatures(app.session_state)
        canonical_keys = ('hardware_table', 'placement_config', 'cement_params', 'fluids_config',
                          'fluid_data', 'well_data', 'lab_qc_params')
        canonical = ps.fingerprint({k: app.session_state[k] for k in canonical_keys})
        intervals = slurry_intervals(app.session_state['hardware_table'], JOB, app.session_state['placement_config'],
                                     ['Main'], app.session_state['cement_params'], app.session_state['fluid_data'])
        for basis in ('client_request', 'excess', None):
            next(w for w in app.selectbox if w.label == 'Volume Basis').set_value(basis)
            self.case.phase(app, 'phase10')  # First edit commits before navigation unmounts the widget.
            self.assertEqual(app.session_state['executive_summary_config'].get('volume_basis'), basis)
            self.assertEqual(signatures(app.session_state), before)
            self.assertEqual(ps.fingerprint({k: app.session_state[k] for k in canonical_keys}), canonical)
            self.assertEqual(slurry_intervals(app.session_state['hardware_table'], JOB, app.session_state['placement_config'],
                                             ['Main'], app.session_state['cement_params'], app.session_state['fluid_data']), intervals)
            self.assertTrue(phase9.result_is_current(app.session_state))
            self.assertEqual('based on client request' in app.session_state['exec_summary_text'], basis == 'client_request')
            self.case.phase(app, 'phase2_3')
            for label in ('Excess CSG-OH %', 'Excess CSG-CSG %'):
                self.assertTrue(any(w.label == label for w in app.number_input))
            self.assertEqual(next(w for w in app.selectbox if w.label == 'Chart Capacity Excess Mode').value,
                             app.session_state['placement_config']['chart_excess_mode'])
        self.case.export(app)
        original_procedure = app.session_state['procedure_text']
        manual = 'Owner-reviewed Executive Summary.'
        audit.presentation_widget(app, 'text_area', '_exec_summary_editor_area_', 'Executive summary text (official NIDC format):', prefix=True).set_value(manual).run()
        self.case.phase(app, 'phase2_3')
        next(w for w in app.selectbox if w.label == 'Volume Basis').set_value('client_request').run()
        self.assertNotIn('_compiled_doc_bytes', app.session_state)
        self.case.phase(app, 'phase10')
        self.assertEqual(app.session_state['exec_summary_text'], manual)
        self.assertTrue(any(b.key == '_keep_exec_summary_text' for b in app.button))
        app.button(key='_keep_exec_summary_text').click().run()
        self.assertEqual(app.session_state['exec_summary_text'], manual)
        self.assertFalse(any(b.key == '_keep_exec_summary_text' for b in app.button))
        app.button(key='_regenerate_exec_summary_text').click().run()
        self.assertIn('based on client request', app.session_state['exec_summary_text'])
        app.button(key='_restore_exec_summary_text').click().run()
        self.assertEqual(app.session_state['exec_summary_text'], manual)
        self.assertTrue(any(b.key == '_keep_exec_summary_text' for b in app.button))
        self.assertEqual(app.session_state['procedure_text'], original_procedure)

    def test_r17_job_and_project_scoping_and_late_events(self):
        from test_uat_round10c_integration import save_project, restore_project
        import phase_2_3_well_data as well
        app = self.case.app(deepcopy(self.state)); self.case.phase(app, 'phase2_3')
        next(w for w in app.selectbox if w.label == 'Volume Basis').set_value('client_request').run()
        old_key = next(w for w in app.selectbox if w.label == 'Volume Basis').key
        restored = restore_project(save_project(app))
        self.case.phase(restored, 'phase2_3')
        new_widget = next(w for w in restored.selectbox if w.label == 'Volume Basis')
        self.assertNotEqual(new_widget.key, old_key)
        self.assertEqual(new_widget.value, 'client_request')
        self.case.phase(app, 'phase1')
        app.selectbox(key='_w_job_type').set_value('LNR 7"').run()
        self.case.phase(app, 'phase2_3')
        self.assertIsNone(next(w for w in app.selectbox if w.label == 'Volume Basis').value)
        next(w for w in app.selectbox if w.label == 'Volume Basis').set_value('excess').run()
        self.assertEqual(app.session_state['executive_summary_config'],
                         {'version': 1, 'job_type': 'LNR 7"', 'volume_basis': 'excess'})
        self.case.phase(app, 'phase1')
        app.selectbox(key='_w_job_type').set_value(JOB).run()
        self.case.phase(app, 'phase2_3')
        self.assertIsNone(next(w for w in app.selectbox if w.label == 'Volume Basis').value)
        state = app.session_state.to_dict(); state['_late_basis'] = 'client_request'
        snapshot = deepcopy(state)
        with patch.object(well.st, 'session_state', state):
            well._commit_volume_basis('_late_basis', 'LNR 7"', str(state.get('last_loaded_hash', 'default_project')))
            well._commit_volume_basis('_late_basis', JOB, 'another-project')
        self.assertEqual(fingerprint(state), fingerprint(snapshot))

    def test_context_callback_commits_first_edit_before_navigation(self):
        app = self.case.app(deepcopy(self.state)); self.case.phase(app, 'phase10')
        choices = hardware_choices(app.session_state['hardware_table'], {'Previous Casing'})
        token = next(iter(choices))
        app.multiselect[0].set_value([token])
        self.case.phase(app, 'phase4')
        self.assertEqual(app.session_state['executive_summary_config']['placement_context_rows'], [token])
        self.case.phase(app, 'phase10')
        self.assertEqual(app.multiselect[0].value, [token])
        self.assertEqual(app.session_state['exec_summary_text'],
                         app.session_state['report_text_state']['exec_summary_text']['generated'])

    def test_actual_word_summary_and_placement_consistent_without_engineering_change(self):
        state = deepcopy(self.state)
        with patch.object(report.st, 'session_state', state):
            old = report.build_master_context()
            state['executive_summary_config'] = config(records={'Main': {'volume_basis': 'excess',
                'excess_csg_oh_pct': 25., 'excess_csg_csg_pct': 10.5}})
            context = report.build_master_context()
            self.assertEqual(old['procedure'], context['procedure'])
            self.assertEqual((context['slurries'][0]['excess_oh'], context['slurries'][0]['excess_csg']), ('25%', '10.5%'))
            self.assertIn('25% excess for OH-CSG and 10.5% excess for CSG-CSG', context['exec_summary'])
            self.assertEqual({k:v for k,v in old['slurries'][0].items() if k not in ('excess_oh', 'excess_csg')},
                             {k:v for k,v in context['slurries'][0].items() if k not in ('excess_oh', 'excess_csg')})
            doc = DocxTemplate(report.TEMPLATE_PATH); doc.render(context)
            out = BytesIO(); doc.save(out); word = Document(BytesIO(out.getvalue()))
            self.assertIn(context['exec_summary'].split('\n\n')[2], '\n'.join(p.text for p in word.paragraphs))
            self.assertIn('25%', '\n'.join(c.text for t in word.tables for r in t.rows for c in r.cells))

    def test_three_slurry_word_excess_matches_each_summary_clause(self):
        state = deepcopy(self.state)
        names = ['Lead #1', 'Lead #2', 'Tail']
        state['fluids_config']['active'] = names + ['Displacement Fluid']
        for i, name in enumerate(names):
            state['fluids_config']['params'][name] = deepcopy(state['fluids_config']['params']['Main'])
            state['cement_params'][name] = dict(state['cement_params']['Main'],
                top_mode='Not entered', top_depth=None)
            state['cement_additives_dfs'][name] = state['cement_additives_dfs']['Main'].copy()
            state['lab_qc_params'][name] = dict(state['lab_qc_params']['Main'], reviewed=False)
        state['executive_summary_config'] = config(records={name: {'volume_basis': 'excess',
            'excess_csg_oh_pct': pct, 'excess_csg_csg_pct': pct / 10} for name, pct in zip(names, (100., 50., 25.))})
        app = self.case.app(audit.round_trip(state))
        for phase in ('phase4', 'phase5', 'phase7'):
            self.case.phase(app, phase)
        for button in list(app.button):
            if button.label == 'Sync with Phase V':
                app.button(key=button.key).click().run()
        for _ in names:
            next(b for b in app.button if b.label == 'Confirm measured lab results' and not b.disabled).click().run()
        self.case.export(app)
        word = Document(BytesIO(app.session_state['_compiled_doc_bytes']))
        with patch.object(report.st, 'session_state', deepcopy(app.session_state.to_dict())):
            context = report.build_master_context()
        intervals = slurry_intervals(app.session_state['hardware_table'], JOB, app.session_state['placement_config'],
                                     names, app.session_state['cement_params'], app.session_state['fluids_config']['params'])
        for payload, name, pct in zip(context['slurries'], names, (100., 50., 25.)):
            self.assertEqual((payload['excess_oh'], payload['excess_csg']), (f'{pct:g}%', f'{pct / 10:g}%'))
            self.assertIn(f'{pct:g}% excess for OH-CSG and {pct / 10:g}% excess for CSG-CSG', context['exec_summary'])
            self.assertEqual(payload['top'], intervals[name]['top'])
            table = next(t for t in word.tables if t.rows[0].cells[0].text == name + ' Cement Slurry Data')
            cells = '\n'.join(c.text for row in table.rows for c in row.cells)
            self.assertIn(f'{pct:g}%', cells)
            self.assertIn(f'{pct / 10:g}%', cells)

    def test_no_config_actual_export_still_valid(self):
        state = deepcopy(self.state); state.pop('executive_summary_config', None)
        with patch.object(report.st, 'session_state', state):
            context = report.build_master_context()
            self.assertEqual((context['slurries'][0]['excess_oh'], context['slurries'][0]['excess_csg']), ('N/A', 'N/A'))
            self.assertNotIn('client request', context['exec_summary'])


if __name__ == '__main__':
    unittest.main()


def test_uat24_overlap_groups_only_current_liner_records():
    from placement import validate_executive_summary_config

    volumes = {"Main": {"volume": 23.0}, "Tail": {"volume": 12.0}}
    jobs = [job for job in materials_db.JOB_TYPES if job.startswith(("LNR ", "TIE BACK LNR "))]
    assert len(jobs) == 6
    for job in jobs:
        config = {"version": 1, "job_type": job, "volume_basis": "client_request",
                  "per_slurry": {"Main": {"overlap_m": 70.0}, "Tail": {"overlap_m": 0.0}}}
        projected = summary_config_for_job(config, job, ["Main", "Tail"])
        text = report._summary_volume_sentences(job, volumes, ["Main", "Tail"], {}, projected, pd.DataFrame())
        assert text == ("The calculated cement volume is based on client request with 70.0 m overlap, giving 23.0 bbl for main slurry. "
                        "The calculated cement volume is based on client request with 0.0 m overlap, giving 12.0 bbl for tail slurry.")
        projected["per_slurry"]["Main"]["wet_stands"] = 2
        text = report._summary_volume_sentences(job, volumes, ["Main", "Tail"], {}, projected, pd.DataFrame())
        assert "with 70.0 m overlap and 2 stands wet" in text
        for invalid in (True, -1, "70", float("inf"), float("nan")):
            malformed = deepcopy(config)
            malformed["per_slurry"]["Main"]["overlap_m"] = invalid
            with pytest.raises(ValueError):
                validate_executive_summary_config(malformed)
        assert not summary_config_for_job(config, "CMT PLUG", ["Main"])
        assert "Tail" not in summary_config_for_job(config, job, ["Main"])["per_slurry"]
    off = {"version": 1, "job_type": JOB, "per_slurry": {"Main": {"overlap_m": 70.0}}}
    assert summary_config_for_job(off, JOB, ["Main"]) == {}


def test_uat24_overlap_keeps_manual_summary_and_engineering_sources_until_review():
    from test_pre_checkpoint_b2_cross_module_integration import signatures

    job = 'LNR 7"'
    app = audit.AuditRegressions().configured_app(job)
    state = deepcopy(app.session_state.to_dict())
    state["_summary_overlap_owner"] = "current"
    state["_overlap_widget"] = 70.0
    state["executive_summary_config"] = {"version": 1, "job_type": job, "volume_basis": "client_request"}
    with patch.object(report.st, "session_state", state):
        before = report.synchronize_report_texts()
        numeric = signatures(state)
        state["exec_summary_text"] = "Reviewed liner summary."
        state["_compiled_doc_bytes"] = b"old"
        report._commit_summary_metadata("_overlap_widget", "overlap_m", "Main", (job, "retired"))
        assert "_compiled_doc_bytes" in state
        assert "per_slurry" not in state["executive_summary_config"]
        report._commit_summary_metadata("_overlap_widget", "overlap_m", "Main", (job, "current"))
        after = report.synchronize_report_texts()
        assert "with 70.0 m overlap" in after["exec_summary_text"]["generated"]
        assert after["exec_summary_text"]["pending"]
        assert state["exec_summary_text"] == "Reviewed liner summary."
        assert "_compiled_doc_bytes" not in state
        assert after["procedure_text"] == before["procedure_text"]
        assert signatures(state) == numeric
        state["_overlap_widget"] = None
        report._commit_summary_metadata("_overlap_widget", "overlap_m", "Main", (job, "current"))
        cleared = report.synchronize_report_texts()
        assert cleared["exec_summary_text"]["signature"] == before["exec_summary_text"]["signature"]
        assert cleared["procedure_text"] == before["procedure_text"]
