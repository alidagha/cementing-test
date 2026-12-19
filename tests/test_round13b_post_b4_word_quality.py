"""Presentation-only Word corrections; engineering and template structure stay pinned."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import subprocess
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
from docx import Document
from docxtpl import DocxTemplate

import phase_10_procedure as report
import project_state as ps
from test_round13b_b4_ct_report import valid_ct, context

PARENT = "acfe9d216f5b2ff24c62b240cf1e8729326c797e"
PRE_ALIGNMENT_TEMPLATE = "54dc0a36079cd0067f586b569dcc5a67ec336d32"
PRE_ALIGNMENT_SHA = "a1128b0e9352e1dd7c8768eecc9335c50858356cee80ed33c0ec275e26c4d08b"
PROCEDURE_INDENT_BASE = "84fb5f24af9fe55688780e6224235670c88133ca"
PRE_INDENT_TEMPLATE_SHA = "b66be15dce3e63c558d2a3e8f7d148dad1c70cd686fd80e6b58b3c26ba823631"
APPROVED_TEMPLATE_SHA = "30c3591d6b07e9e68be6e0e9d5bcda5a4831d90a78ede4e5759402d58bdab99d"
PROCEDURE_INDENT = b'<w:ind w:left="432" w:firstLine="0"/>'


def pre_indent_template():
    template = subprocess.check_output(['git', 'show', PROCEDURE_INDENT_BASE + ':master_template.docx'])
    assert sha256(template).hexdigest() == PRE_INDENT_TEMPLATE_SHA
    return template


def assert_procedure_indent_delta(candidate, baseline):
    with ZipFile(BytesIO(candidate)) as current, ZipFile(BytesIO(baseline)) as prior:
        assert current.namelist() == prior.namelist()
        for name in prior.namelist():
            original = prior.read(name)
            if name == 'word/document.xml':
                paragraphs = re.findall(rb'<w:p w14:paraId="311A6E18"[^>]*>.*?</w:p>', original, re.S)
                assert len(paragraphs) == 1
                paragraph = paragraphs[0]
                anchor = b'<w:spacing w:before="60" w:after="60"/><w:jc w:val="both"/>'
                assert paragraph.count(anchor) == 1 and b'{{ line }}' in paragraph
                revised = paragraph.replace(anchor, anchor.replace(b'<w:jc', PROCEDURE_INDENT + b'<w:jc'), 1)
                original = original.replace(paragraph, revised, 1)
            assert current.read(name) == original, name


UAT26_B_TEMPLATE = "416499940dc9c989759c9f2094ead282e42fc661a81b686f48555edf324624f9"
UAT26_B_SPACER_REGION = "8e960e688e394fd0a4e67bbd7b85bdfdebcc1962e168db837ffb78b71aa25663"


def before_uat26_b_template(template):
    """Match the exact Mud System insertion and restore only the original Section VI XML."""
    from tests.hpna03c_compatibility import UAT26_B_PARENT
    assert sha256(template).hexdigest() == UAT26_B_TEMPLATE
    baseline = subprocess.check_output(["git", "show", UAT26_B_PARENT + ":master_template.docx"])
    assert sha256(baseline).hexdigest() == APPROVED_TEMPLATE_SHA
    with ZipFile(BytesIO(template)) as live, ZipFile(BytesIO(baseline)) as prior:
        assert live.namelist() == prior.namelist()
        source = prior.read("word/document.xml")
        current = live.read("word/document.xml")
        opening = re.findall(rb'<w:p w14:paraId="33878366"[^>]*>.*?</w:p>', source, re.S)
        inserted = re.findall(rb'<w:p w14:paraId="67260000"[^>]*>.*?<w:p w14:paraId="33878366"[^>]*>.*?</w:p>', current, re.S)
        assert len(opening) == len(inserted) == 1
        assert sha256(inserted[0]).hexdigest() == UAT26_B_SPACER_REGION
        active, inactive = b'{%p if not has_spacer %}', b'{%p if not has_spacer and not mud_system_spacer %}'
        assert source.count(active) == current.count(inactive) == 1
        assert current.replace(inserted[0], opening[0], 1).replace(inactive, active, 1) == source
        for name in prior.namelist():
            if name != "word/document.xml":
                assert live.read(name) == prior.read(name), name
    return baseline


def before_template_alignment(template):
    """Prove the current local indent, then recover the fixed historical reference."""
    template = before_uat26_b_template(template)
    assert sha256(template).hexdigest() == APPROVED_TEMPLATE_SHA
    assert_procedure_indent_delta(template, pre_indent_template())
    historical = subprocess.check_output(['git', 'show', PRE_ALIGNMENT_TEMPLATE + ':master_template.docx'])
    assert sha256(historical).hexdigest() == PRE_ALIGNMENT_SHA
    return historical


def neutralize_centralizer_samples(xml):
    """Replace only text payloads in the 18 owner-allowlisted sample cells."""
    edits = []
    tables = list(re.finditer(rb'<w:tbl[ >].*?</w:tbl>', xml, re.S))
    for title, indices in ((b'Centralizer Data', (2, 4, 6, 8, 10, 12)),
                           (b'Centralizer Placement', range(7, 19))):
        matches = [m for m in tables if b''.join(re.findall(
            rb'<w:t(?: [^>]*)?>(.*?)</w:t>', m.group(), re.S)).startswith(title)]
        assert len(matches) == 1
        table = matches[0]
        cells = list(re.finditer(rb'<w:tc[ >].*?</w:tc>', table.group(), re.S))
        assert len(cells) == (13 if title == b'Centralizer Data' else 19)
        for index in indices:
            cell = cells[index]
            texts = list(re.finditer(rb'<w:t(?: [^>]*)?>(.*?)</w:t>', cell.group(), re.S))
            assert texts
            for i, text in enumerate(texts):
                offset = table.start() + cell.start()
                edits.append((offset + text.start(1), offset + text.end(1), b'-' if i == 0 else b''))
    for start, end, value in sorted(edits, reverse=True):
        xml = xml[:start] + value + xml[end:]
    return xml


def approved_thickening_text(xml):
    """Change only three uniquely located cells; preserve every XML tag/run."""
    tables = [m for m in re.finditer(rb'<w:tbl[ >].*?</w:tbl>', xml, re.S)
              if b''.join(re.findall(rb'<w:t(?: [^>]*)?>(.*?)</w:t>', m.group(), re.S)).startswith(b'Thickening Time Test')]
    assert len(tables) == 1
    table = tables[0]
    rows = list(re.finditer(rb'<w:tr[ >].*?</w:tr>', table.group(), re.S))
    assert len(rows) == 4
    edits = []
    for row_index, cell_index, before, after in (
        (2, 2, (b'Enter Time', b'', b'hr:mm', b''), (b'Initial Temp', b'', b'(degF)', b'')),
        (3, 2, (b'{{ s.lab.thickening_enter_time }}',), (b'70',)),
        (3, 3, (b'-',), (b'Surface',)),
    ):
        row = rows[row_index]
        cells = list(re.finditer(rb'<w:tc[ >].*?</w:tc>', row.group(), re.S))
        assert len(cells) == 9
        cell = cells[cell_index]
        texts = list(re.finditer(rb'<w:t(?: [^>]*)?>(.*?)</w:t>', cell.group(), re.S))
        assert tuple(t.group(1) for t in texts) == before
        offset = table.start() + row.start() + cell.start()
        for text, value in zip(texts, after):
            edits.append((offset + text.start(1), offset + text.end(1), value))
    for start, end, value in sorted(edits, reverse=True):
        xml = xml[:start] + value + xml[end:]
    return xml


def approved_template_xml(xml):
    """Historical tests retain every old check after exact new-cell verification."""
    parent = ZipFile(BytesIO(subprocess.check_output([
        'git', 'show', PARENT + ':master_template.docx'])))
    original = parent.read('word/document.xml')
    assert xml == approved_thickening_text(neutralize_centralizer_samples(original))
    return original


def assert_historical_sample_text_payloads(template):
    with ZipFile(BytesIO(subprocess.check_output(['git', 'show', PARENT + ':master_template.docx']))) as old, \
         ZipFile(BytesIO(template)) as new:
        assert old.namelist() == new.namelist()
        for name in old.namelist():
            if name == 'word/document.xml':
                assert approved_template_xml(new.read(name)) == old.read(name)
            else:
                assert new.read(name) == old.read(name), name


def test_template_changes_only_approved_sample_text_payloads():
    current = Path(report.TEMPLATE_PATH).read_bytes()
    historical = before_template_alignment(current)
    assert_historical_sample_text_payloads(historical)
    with ZipFile(BytesIO(current)) as template:
        assert b'<w:updateFields w:val="true"/>' in template.read('word/settings.xml')
    with pytest.raises(AssertionError):
        before_template_alignment(current[:-1] + bytes([current[-1] ^ 1]))


@pytest.mark.parametrize('part,old,new', [
    ('word/document.xml', b'Top Cent. MD', b'Unapproved label'),
    ('word/document.xml', b'<w:t>-</w:t>', b'<w:t>123</w:t>'),
    ('word/document.xml', b'<w:br w:type="page"/>', b'<w:br/>'),
    ('word/document.xml', b'<w:t>Initial Temp</w:t>', b'<w:t>Initial Temp changed</w:t>'),
    ('word/document.xml', b'>70</w:t>', b'>71</w:t>'),
    ('word/document.xml', b'>Surface</w:t>', b'>Downhole</w:t>'),
    ('word/document.xml', b'{{ s.lab.bhct }}', b'70'),
    ('word/document.xml', b'{{ s.lab.thickening_30_bc }}', b'00:00'),
    ('word/styles.xml', b'</w:styles>', b'<!-- changed --></w:styles>'),
    ('word/_rels/document.xml.rels', b'</Relationships>', b'<!-- changed --></Relationships>'),
])
def test_template_contract_rejects_changes_beyond_neutral_sample_values(tmp_path, part, old, new):
    target = tmp_path / 'mutated.docx'
    historical = before_template_alignment(Path(report.TEMPLATE_PATH).read_bytes())
    with ZipFile(BytesIO(historical)) as source, ZipFile(target, 'w') as archive:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == part:
                assert old in data
                data = data.replace(old, new, 1)
            archive.writestr(info, data)
    with pytest.raises(AssertionError):
        assert_historical_sample_text_payloads(target.read_bytes())


@pytest.mark.parametrize('missing', [None, np.nan, pd.NA, '', '   '])
def test_hardware_missing_cells_are_report_only_dashes(valid_ct, missing):
    s = deepcopy(valid_ct)
    frame = s['hardware_table'].astype(object)
    ct = frame.index[frame.Description == 'CT'][0]
    for column in ('Grade', 'Joint', 'Weight (lb/ft)'):
        if column in frame: frame.at[ct, column] = missing
    frame.at[ct, 'Grade'] = missing
    s['hardware_table'] = frame
    before = frame.copy(deep=True)
    ctx = context(s)
    row = next(r for r in ctx['hardware'] if r['Description'] == 'CT')
    assert row['Grade'] == '-'
    pd.testing.assert_frame_equal(frame, before)
    doc = DocxTemplate(report.TEMPLATE_PATH); doc.render(report._word_quantity_context(ctx))
    stream = BytesIO(); doc.save(stream)
    out = Document(BytesIO(stream.getvalue()))
    table = next(t for t in out.tables if any(c.text == 'CT' for r in t.rows for c in r.cells))
    text = '\n'.join(c.text for r in table.rows for c in r.cells)
    assert not re.search(r'\b(?:None|nan|<NA>)\b', text)


@pytest.mark.parametrize('value', [0, 0.0, '0', 'N-80', 'Measured & <grade>'])
def test_hardware_nonmissing_values_and_sources_are_preserved(valid_ct, value):
    s = deepcopy(valid_ct)
    frame = s['hardware_table'].astype(object)
    ct = frame.index[frame.Description == 'CT'][0]
    frame.at[ct, 'Grade'] = value
    s['hardware_table'] = frame
    ctx = context(s)
    assert next(r for r in ctx['hardware'] if r['Description'] == 'CT')['Grade'] == report._escape_xml_special_chars(value)
    assert frame.at[ct, 'Grade'] == value


@pytest.mark.parametrize('volume,rate,display', [(1., '0.7-1.2', '1.43'),
    (7.5, '0.7-1.2', '10.71'), (10., '2', '5.00')])
def test_ct_duration_is_one_decimal_minute_projection(valid_ct, volume, rate, display):
    s = deepcopy(valid_ct)
    s['fluids_config']['params']['Displacement Fluid'].update(volume=volume, pump_rate=rate)
    ps.refresh_fluids(s)
    before = deepcopy(s['fluid_data'])
    ctx = context(s)
    line = next(l for l in ctx['procedure'].splitlines() if 'Displace cement slurry with' in l)
    assert line.split('. ', 1)[1] == (
        f'Displace cement slurry with {volume:.1f} bbl Mud (planned; confirm final volume at rig site).'
    )
    assert not any(token in line for token in ('HH:MM', 'bpm', 'calculated duration'))
    expected_rate = {'0.7-1.2': '0.7–1.2', '2': '2.0'}[rate]
    template = DocxTemplate(report.TEMPLATE_PATH)
    template.render(report._word_quantity_context(ctx))
    buf = BytesIO()
    template.save(buf)
    rows = [tuple(cell.text for cell in row.cells) for table in Document(buf).tables for row in table.rows]
    displacement = next(row for row in rows if row[0] == 'Displacement Fluid')
    from engineering_tools import format_to_hr_mm
    main_end = before['Main']['cumul_time_min']
    end = before['Displacement Fluid']['cumul_time_min']
    minutes = lambda value: sum(x * int(y) for x, y in zip((60, 1), format_to_hr_mm(value).split(':')))
    elapsed = minutes(end) - minutes(main_end)
    assert displacement[3:7] == (f'{volume:.1f}*', expected_rate, f'{elapsed // 60:02d}:{elapsed % 60:02d}',
                                 format_to_hr_mm(end))
    assert s['fluid_data'] == before
    assert before['Displacement Fluid']['duration_min'] == volume / float(rate.split('-')[0])
    assert f"{before['Displacement Fluid']['duration_min']:.2f}" == display


def test_procedure_template_delta_rejects_wrong_missing_or_unrelated_changes():
    original = pre_indent_template()
    current = before_uat26_b_template(Path(report.TEMPLATE_PATH).read_bytes())
    assert_procedure_indent_delta(current, original)
    for part, old, new in (
        ('word/document.xml', PROCEDURE_INDENT, b''),
        ('word/document.xml', PROCEDURE_INDENT, b'<w:ind w:left="431" w:firstLine="0"/>'),
        ('word/document.xml', b'{{ line }}', b'{{ line }} changed'),
        ('word/styles.xml', b'w:firstLine="432"', b'w:firstLine="431"'),
    ):
        out = BytesIO()
        with ZipFile(BytesIO(current)) as source, ZipFile(out, 'w') as archive:
            for name in source.namelist():
                data = source.read(name)
                if name == part:
                    assert old in data
                    data = data.replace(old, new, 1)
                archive.writestr(name, data)
        with pytest.raises(AssertionError, match=re.escape(part)):
            assert_procedure_indent_delta(out.getvalue(), original)


def test_rendered_procedure_indent_preserves_generated_and_reviewed_content(valid_ct, tmp_path):
    from html import unescape

    from docx.oxml.ns import qn
    from pumping_simulation import prepare_pumping_simulation
    from well_report import postprocess_well_report
    from well_schematic_adapter import prepare_schematic

    def render(template, ctx):
        doc = DocxTemplate(BytesIO(template))
        doc.render(report._word_quantity_context(ctx))
        stream = BytesIO()
        doc.save(stream)
        return Document(BytesIO(postprocess_well_report(
            stream.getvalue(), ctx['well_profile_report'], ctx['note_vertical'],
            ctx['cement_chart_report'], ctx['centralizer_report'],
            pumping_report=prepare_pumping_simulation(state),
            schematic_report=prepare_schematic(state),
            section_vi_programs={key: ctx[key] for key in ('has_preflush', 'has_spacer', 'has_scavenger')},
        )))

    original = pre_indent_template()
    modified = Path(report.TEMPLATE_PATH).read_bytes()
    baseline_path = tmp_path / 'old.docx'
    baseline_path.write_bytes(original)
    state = deepcopy(valid_ct)
    generated = context(state)
    steps = generated['procedure_steps']
    assert any(re.match(r'\d+\. ', step) and len(step) >= 150 for step in steps)
    assert any(re.match(r'\d+\. ', step) and len(step) < 150 for step in steps)

    mixing = report.build_additives_mixing_procedure(
        'Main', pd.DataFrame([{'Name': 'Defoamer'}, {'Name': 'Salt'}])
    )
    manual = 'Engineer reviewed the instruction and retained all operating checks.'
    state['procedure_text'] += '\n' + mixing + '\n' + manual
    with patch.object(report.st, 'session_state', state):
        spec = report.synchronize_report_texts()['procedure_text']
        ps.accept_report_text(state, 'procedure_text', spec['generated'], spec['signature'])
    reviewed = context(state)
    assert reviewed['procedure_steps'][-4:] == mixing.splitlines() + [manual]
    assert not reviewed['procedure_steps'][-4].startswith(' ')
    assert all(line.startswith('           ') for line in reviewed['procedure_steps'][-3:-1])

    assert report.document_signature(generated, baseline_path) != report.document_signature(generated, report.TEMPLATE_PATH)
    for ctx in (generated, reviewed):
        before, after = render(original, ctx), render(modified, ctx)
        procedure = [p for p in after.paragraphs if p._p.get(qn('w14:paraId')) == '311A6E18']
        assert [p.text for p in procedure] == [unescape(line) for line in ctx['procedure_steps']]
        for paragraph in procedure:
            assert not paragraph._p.xpath('.//w:br')
            props = paragraph._p.pPr
            assert props.xpath('./w:spacing')[0].get(qn('w:before')) == '60'
            assert props.xpath('./w:spacing')[0].get(qn('w:after')) == '60'
            assert props.xpath('./w:jc')[0].get(qn('w:val')) == 'both'
            indent, = props.xpath('./w:ind')
            assert indent.attrib == {qn('w:left'): '432', qn('w:firstLine'): '0'}
            props.remove(indent)
        assert before.styles['Normal']._element.xml == after.styles['Normal']._element.xml
        assert before._element.xml == after._element.xml


def test_uat26_b_template_scope_rejects_outside_and_spacer_mutations():
    current = Path(report.TEMPLATE_PATH).read_bytes()
    assert sha256(before_uat26_b_template(current)).hexdigest() == APPROVED_TEMPLATE_SHA
    for part, token in (
        ("word/document.xml", b"Spacer Data"),
        ("word/document.xml", b"VI. Pre-flush Program"),
        ("word/settings.xml", b"updateFields"),
    ):
        modified = BytesIO()
        with ZipFile(BytesIO(current)) as live, ZipFile(modified, "w") as out:
            for info in live.infolist():
                data = live.read(info)
                if info.filename == part:
                    assert token in data
                    data = data.replace(token, token[:-1] + b"X", 1)
                out.writestr(info, data)
        with pytest.raises(AssertionError):
            before_uat26_b_template(modified.getvalue())
