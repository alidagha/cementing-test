"""Round 7B report projections; Round 7A remains the engineering authority."""
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile
import builtins
import json
import hashlib

import numpy as np
import pandas as pd
import pytest
from docx import Document
from docx.oxml.ns import qn
from docxtpl import DocxTemplate
from PIL import Image

import phase_10_procedure as report
import test_audit_regressions as audit
import well_report as output
from centralizer_fixtures import ensure_current_centralizer
from project_state import refresh_well_derived


@pytest.fixture(scope="module")
def project():
    case = audit.AuditRegressions()
    app = case.configured_app('CSG 9 5/8"')
    restored = audit.round_trip(app.session_state.to_dict())
    ensure_current_centralizer(restored)
    return restored


def directional(project, count=31):
    state = deepcopy(project)
    state["well_geometry"] = {"version": 1, "type": "Directional", "survey": pd.DataFrame(
        [[i*3000./(count-1), 20., i*90./(count-1)] for i in range(count)],
        columns=["MD", "Deviation", "Azimuth"])}
    state["well_auto_fields"]["bhsp"] = False
    return state


def context(state):
    state = deepcopy(state)
    ensure_current_centralizer(state)
    with patch.object(report.st, "session_state", deepcopy(state)):
        return report.build_master_context()


def source_context(state, reviewed_source):
    # Only finite geothermal/geometry changes to this explicitly reviewed
    # synthetic baseline may be re-reviewed on a copy for Word/source checks.
    from engineering_tools import lab_review_signature
    from project_state import lab_source_signature, refresh_lab_payloads
    expected = deepcopy(reviewed_source)
    assert refresh_lab_payloads(expected) == []
    prepared = deepcopy(state)
    refresh_well_derived(prepared)
    assert not prepared.get("_well_profile_issues")
    assert prepared["fluids_config"] == reviewed_source["fluids_config"]
    assert prepared["cement_params"] == reviewed_source["cement_params"]
    assert prepared["lab_qc_params"] == reviewed_source["lab_qc_params"]
    assert prepared["lab_source_signatures"] == reviewed_source["lab_source_signatures"]
    pd.testing.assert_frame_equal(prepared["lab_grid_dfs"]["Main"], reviewed_source["lab_grid_dfs"]["Main"])
    for key in ("well_geometry", "geothermal_config", "well_auto_fields"):
        expected[key] = deepcopy(prepared[key])
    refresh_well_derived(expected)
    assert lab_source_signature(prepared, "Main") == lab_source_signature(expected, "Main")
    qc = prepared["lab_qc_params"]["Main"]
    qc["reviewed"] = True
    qc["review_signature"] = lab_review_signature(qc, prepared["lab_grid_dfs"]["Main"])
    prepared["lab_source_signatures"]["Main"] = lab_source_signature(prepared, "Main")
    from project_state import mud_lab_source_signature
    if mud_lab_source_signature(prepared) != mud_lab_source_signature(reviewed_source):
        from centralizer_fixtures import reconfirm_edited_export_lab
        reconfirm_edited_export_lab(prepared, "Displacement Fluid")
    assert refresh_lab_payloads(prepared) == []
    ensure_current_centralizer(prepared)
    with patch.object(report.st, "session_state", prepared):
        return report.build_master_context(calculations_prepared=True)


@pytest.mark.parametrize("change", ["qc", "grid", "fluid", "cement", "source", "temperature"])
def test_source_context_refuses_unreviewed_or_non_geothermal_changes(project, change):
    state = deepcopy(project)
    if change == "qc":
        state["lab_qc_params"]["Main"]["rheology"]["surface_down"]["readings"]["300"] = "169"
    elif change == "grid":
        state["lab_grid_dfs"]["Main"].loc[0, "Mass"] = "999.0"
    elif change == "fluid":
        state["fluids_config"]["params"]["Main"]["volume"] += 1
    elif change == "cement":
        state["cement_params"]["Main"]["dead_vol"] += 1
    elif change == "source":
        state["lab_source_signatures"]["Main"] = "stale"
    else:
        state["geothermal_config"]["value"] = None
    before = json.dumps({k:audit.namespace["serialize_item"](v) for k,v in state.items()}, sort_keys=True)
    with pytest.raises(AssertionError):
        source_context(state, project)
    assert json.dumps({k:audit.namespace["serialize_item"](v) for k,v in state.items()}, sort_keys=True) == before


def actual_word(state):
    case = audit.AuditRegressions()
    app = case.app(audit.round_trip(state))
    case.export(app)
    return Document(BytesIO(app.session_state["_compiled_doc_bytes"]))


def rendered(ctx):
    template = DocxTemplate(report.TEMPLATE_PATH)
    template.render(report._word_quantity_context(ctx))
    buffer = BytesIO()
    template.save(buffer)
    return buffer.getvalue()


def compiled(ctx):
    return output.postprocess_well_report(rendered(ctx), ctx["well_profile_report"], ctx["note_vertical"])


@pytest.mark.parametrize("source", ["BHST", "Temperature Gradient"])
def test_incomplete_temperature_context_preserves_missing_projections(project, source):
    ctx = context(project)
    state = deepcopy(project)
    state["geothermal_config"].update(source=source, value=None)
    refresh_well_derived(state)
    assert state["_well_profile_issues"]
    with patch.object(output, "render_chart_png", side_effect=AssertionError("Incomplete chart rendered")) as renderer:
        for prepared in (False, True):
            with patch.object(report.st, "session_state", deepcopy(state)), pytest.raises(ValueError, match="Phase VII"):
                report.build_master_context(calculations_prepared=prepared)
        # Pure presentation projection; the invalid state cannot enter a report.
        ctx["well_data"] = deepcopy(state["well_data"])
        ctx["well_profile_report"] = output.prepared_well_report(state)
        assert ctx["well_data"]["geo_gradient"] is None
        assert ctx["well_data"]["bhst"] is None
        assert ctx["well_profile_report"] is None
        assert state["geothermal_config"]["value"] is None
        with pytest.raises(ValueError, match="Complete Round 7A inputs"):
            compiled(ctx)
        renderer.assert_not_called()


@pytest.mark.parametrize("geometry", [
    {"version": 1, "type": None},
    {"version": 1, "type": "Vertical", "td_m": None},
    {"version": 1, "type": "Directional", "survey": pd.DataFrame(
        [[0., 0., 0.]], columns=["MD", "Deviation", "Azimuth"])},
])
def test_incomplete_geometry_context_does_not_fabricate_report_data(project, geometry):
    state = deepcopy(project)
    state["well_geometry"] = deepcopy(geometry)
    refresh_well_derived(state)
    with patch.object(output, "render_chart_png", side_effect=AssertionError("Incomplete chart rendered")) as renderer:
        assert output.prepared_well_report(state) is None
        assert state["well_data"]["geo_md"] is None
        assert state["well_data"]["geo_tvd"] is None
        assert state["well_data"]["geo_gradient"] is None
        assert state["well_data"]["bhst"] == state["geothermal_config"]["value"]
        for prepared in (False, True):
            with patch.object(report.st, "session_state", deepcopy(state)), pytest.raises(ValueError, match="Phase VII"):
                report.build_master_context(calculations_prepared=prepared)
        from centralizer_report import prepare_report
        pending = prepare_report(state)
        assert pending["current"] is False and pending["view"] is None
        renderer.assert_not_called()


@pytest.mark.parametrize("source", ["BHST", "Temperature Gradient"])
def test_fresh_incomplete_restore_direct_export_remains_blocked(project, source):
    state = deepcopy(project)
    state["geothermal_config"].update(source=source, value=None)
    case = audit.AuditRegressions()
    with patch.object(output, "render_chart_png", side_effect=AssertionError("Incomplete chart rendered")) as renderer:
        app = case.app(audit.round_trip(state))
        case.assert_export_blocked(app)
        assert not app.exception
        assert app.session_state["geo_gradient"] is None
        assert "_compiled_doc_bytes" not in app.session_state
        renderer.assert_not_called()


def chart_paragraph(doc):
    # Existing unrelated images remain; the chart occupies the Section III anchor.
    in_section = False
    for paragraph in doc.paragraphs:
        if paragraph.text.startswith("III."):
            in_section = True
        elif paragraph.text.startswith("IV."):
            break
        if in_section and paragraph._p.xpath(".//pic:pic"):
            return paragraph
    raise AssertionError("Section III combined chart missing")


def survey_table(doc):
    return next(t for t in doc.tables if t.rows[0].cells[0].text == "Directional Survey Data")


def test_vertical_word_has_combined_chart_and_real_survey_rows(project):
    doc = actual_word(project)
    assert "Temperature profile chart: Not provided." not in [p.text for p in doc.paragraphs]
    assert len(chart_paragraph(doc)._p.xpath(".//pic:pic")) == 1
    assert len(doc.inline_shapes) == len(Document(report.TEMPLATE_PATH).inline_shapes)+4
    assert len(doc._element.body.xpath('.//wp:docPr[@descr="Well Schematic"]')) == 1
    rows = [[c.text for c in row.cells] for row in survey_table(doc).rows[3:]]
    assert rows == [["0.0", "0.0", "0.00", "0.00", "0.000"],
                    ["3000.0", "3000.0", "0.00", "0.00", "0.000"]]


def test_directional_word_prints_twenty_actual_stations(project):
    doc = actual_word(directional(project))
    rows = survey_table(doc).rows[3:]
    assert len(rows) == 20
    assert rows[0].cells[0].text == "0.00"
    assert rows[-1].cells[0].text == "3000.00"


def test_full_survey_source_changes_document_signature(project):
    state = directional(project)
    before = report.document_signature(context(state), report.TEMPLATE_PATH)
    state["well_geometry"]["survey"].loc[1, "Azimuth"] += .01
    assert report.document_signature(context(state), report.TEMPLATE_PATH) != before


def test_full_geothermal_source_changes_document_signature(project):
    state = deepcopy(project)
    before = report.document_signature(context(state), report.TEMPLATE_PATH)
    state["geothermal_config"]["surface_temp"] += 1e-8
    assert report.document_signature(context(state), report.TEMPLATE_PATH) != before


def test_vertical_note_uses_global_sequence_after_lab_notes(project):
    ctx = context(project)
    assert ctx["all_notes"][-2].endswith("The Well is Considered Vertical")
    assert ctx["all_notes"][-1].endswith("Recommended Centralizer Performance Data is Based on API 10D Specifications.")
    numbers = [int(note.split(":", 1)[0].split()[1]) for note in ctx["all_notes"]]
    assert numbers == list(range(1, numbers[-1]+1))


@pytest.mark.parametrize("count", [2, 19, 20, 21, 31, 101])
def test_rows_are_real_ordered_unique_and_only_word_is_thinned(project, count):
    state = directional(project, count)
    ctx = context(state)
    payload = ctx["well_profile_report"]
    rows = payload["rows"]
    selected = output.select_survey_rows(rows)
    assert len(selected) == min(count, 20)
    assert selected[0] == rows[0] and selected[-1] == rows[-1]
    assert len({row[0] for row in selected}) == len(selected)
    assert all(row in rows for row in selected)
    assert [row[0] for row in selected] == sorted(row[0] for row in selected)
    spec = output.build_chart_spec(payload)
    assert len(spec["dep_data"][0]) == count
    np.testing.assert_array_equal(spec["dep_data"][1], [row[1] for row in rows])
    doc = Document(BytesIO(compiled(ctx)))
    printed = [[c.text for c in row.cells] for row in survey_table(doc).rows[3:]]
    assert printed == [[f"{md:.2f}", f"{tvd:.2f}", f"{inc:.2f}", f"{azi:.2f}", f"{dls*0.3048:.3f}"]
                       for md, tvd, inc, azi, dls in selected]
    assert len(payload["rows"]) == count
    assert ctx["note_vertical"].endswith("The Well is Considered Directional")
    r15cd_assert_note(doc, ctx["note_vertical"])
    assert [p.text for p in doc.paragraphs if "The Well is Considered " in p.text] == [ctx["note_vertical"]]
    assert all("Considered Vertical" not in p.text for p in doc.paragraphs)
    pd.testing.assert_frame_equal(state["well_geometry"]["survey"], directional(project, count)["well_geometry"]["survey"])


def test_exact_target_algorithm_and_lower_md_tie():
    # Targets 10..180; first target has a tie at 9/11. 11 is still available
    # for subsequent targets, proving selection removes only the winning row.
    rows = [[md, md, 0., 0., 0.] for md in [0, 9, 11, *range(20, 181, 10), 185, 190]]
    assert [r[0] for r in output.select_survey_rows(rows)] == [0, 9, *range(20, 181, 10), 190]
    rows = [[md, md, 0., 0., 0.] for md in range(0, 3001, 100)]
    assert [r[0] for r in output.select_survey_rows(rows)] == [0, 200, 300, 500, 600, 800, 900,
              1100, 1300, 1400, 1600, 1700, 1900, 2100, 2200, 2400, 2500, 2700, 2800, 3000]


@pytest.mark.parametrize("raw,maximum,step,label,factor,labels", [
    (3927,4000,500,1000,100,["0","10","20","30","40"]),
    (5000,5000,1000,1000,100,["0","10","20","30","40","50"]),
    (6000,6000,1000,2000,100,["0","20","40","60"]),
    (8000,8000,1000,2000,100,["0","20","40","60","80"]),
    (2000,2000,250,500,100,["0","5","10","15","20"]),
    (1000,1000,200,200,1,["0","200","400","600","800","1000"]),
    (500,500,100,100,1,["0","100","200","300","400","500"]),
])
def test_v22_depth_acceptance(raw, maximum, step, label, factor, labels):
    spec = output.resolve_depth_axis(raw)
    assert (spec["depth_max"], spec["depth_step"], spec["depth_label_step"], spec["depth_factor"],
            spec["depth_tick_labels"]) == (maximum, step, label, factor, labels)
    assert all(0 < grid < maximum and grid/step == round(grid/step) for grid in spec["depth_grid"])


@pytest.mark.parametrize("low,high,minimum,maximum", [(80,240,50,250), (80,400,0,400),
    (80,600,0,800), (80,800,0,800), (60,300,0,400), (70,150,50,150)])
def test_v22_temperature_acceptance(low, high, minimum, maximum):
    step, left, right = output.pick_temp_axis(low, high)
    assert (left, right) == (minimum, maximum)
    assert (right-left)/step == 4


def test_v22_reference_labels_png_dimensions_and_colors():
    payload = {"rows": [[0.,0.,0.,0.,0.], [3927.,3927.,0.,0.,0.]], "departure": [0.,0.],
               "surface": 80.24, "bhst": 80.24+1.24*3927*3.28084/100}
    spec = output.build_chart_spec(payload)
    assert spec["depth_grid"] == list(range(500, 4000, 500))
    assert spec["temp_ticks"] == [50.,150.,250.]
    assert spec["temp_grid"] == [100.,150.,200.]
    assert spec["dep_grid"] == [.25,.5,.75]
    assert spec["dep_tick_labels"] == ["0","0.5","1.0"]
    assert spec["depth_label"] == "(x 100)   TVD (m)"
    assert (spec["dep_legend"], spec["temp_legend"]) == ("Hori. Depart.", "Geoth.Profile")
    assert output.fmt_ticks([0,250,500],100) == ["0","2.5","5.0"]
    image = Image.open(BytesIO(output.render_chart_png(payload)))
    assert image.size == (2000,1600)
    assert image.info["dpi"] == pytest.approx((200,200), abs=.01)
    pixels = np.array(image.convert("RGB"))
    for color, minimum in ((output.GRID_GRAY,500), (output.PANEL_BG,5000), (output.RED,500)):
        rgb = [int(color[i:i+2],16) for i in (1,3,5)]
        assert np.all(np.abs(pixels.astype(int)-rgb) <= 1,axis=-1).sum() > minimum


@pytest.mark.parametrize("kind", ["Vertical", "Directional"])
@pytest.mark.parametrize("source", ["BHST", "Temperature Gradient"])
def test_chart_uses_prepared_source_and_no_png_persists(project, kind, source):
    state = deepcopy(project) if kind == "Vertical" else directional(project)
    if source == "Temperature Gradient":
        state["geothermal_config"].update(source=source, value=1.3)
    before = json.dumps({k:audit.namespace["serialize_item"](v) for k,v in state.items()}, sort_keys=True)
    ctx = source_context(state, project)
    payload = ctx["well_profile_report"]
    spec = output.build_chart_spec(payload)
    assert spec["temp_data"][0][0] == state["geothermal_config"]["surface_temp"]
    assert spec["temp_data"][0][-1] == payload["bhst"]
    assert compiled(ctx)
    assert json.dumps({k:audit.namespace["serialize_item"](v) for k,v in state.items()}, sort_keys=True) == before
    saved = audit.round_trip(state)
    assert not any("png" in k.lower() or k == "well_profile_report" for k in saved)


def test_chart_retains_actual_nonmonotonic_tvd_and_endpoint_convention():
    payload = {"rows": [[0,0,0,0,0], [1000,900,80,0,0], [2000,800,110,0,0]],
               "departure": [0,500,1300], "surface": 80., "bhst": 200.}
    spec = output.build_chart_spec(payload)
    np.testing.assert_array_equal(spec["dep_data"][1], [0,900,800])
    assert spec["depth_max"] >= 900
    assert spec["temp_data"][0][-1] == 200.  # v2.2 endpoint hold beyond bottom TVD.


def test_concurrent_report_builds_are_isolated(project):
    contexts = [context(project), context(directional(project))]
    sequential = [compiled(ctx) for ctx in contexts]
    with ThreadPoolExecutor(max_workers=2) as pool:
        parallel = list(pool.map(compiled, contexts))
    def png(raw):
        doc = Document(BytesIO(raw))
        node = chart_paragraph(doc)._p.xpath(".//a:blip")[0]
        return doc.part.related_parts[node.get(qn("r:embed"))].blob
    assert [hashlib.sha256(png(raw)).hexdigest() for raw in parallel] == [
        hashlib.sha256(png(raw)).hexdigest() for raw in sequential]
    assert png(parallel[0]) != png(parallel[1])


@pytest.mark.parametrize("anchor", [output.CHART_ANCHOR, output.SURVEY_ANCHOR, output.SURVEY_TITLE])
@pytest.mark.parametrize("fault", ["missing", "duplicate"])
def test_exact_anchor_cardinality_fails_before_renderer(project, anchor, fault):
    ctx = context(project)
    doc = Document(BytesIO(rendered(ctx)))
    if anchor == output.SURVEY_TITLE:
        element = survey_table(doc)._tbl
    else:
        element = next(p._p for p in doc.paragraphs if p.text == anchor)
    if fault == "missing":
        element.getparent().remove(element)
    else:
        element.addnext(deepcopy(element))
    buffer = BytesIO()
    doc.save(buffer)
    with patch.object(output, "render_chart_png", side_effect=AssertionError("must validate anchors first")):
        with pytest.raises(ValueError, match="exactly one"):
            output.postprocess_well_report(buffer.getvalue(), ctx["well_profile_report"], ctx["note_vertical"])


@pytest.mark.parametrize("index", [0, 1, 3, 30])
def test_printed_and_unprinted_source_changes_signature_without_render(project, index):
    state = directional(project)
    with patch.object(output, "render_chart_png", side_effect=AssertionError("no render during status")):
        before = report.document_signature(context(state), report.TEMPLATE_PATH)
        state["well_geometry"]["survey"].loc[index,"Azimuth"] += .001
        assert report.document_signature(context(state), report.TEMPLATE_PATH) != before
    if index == 1:
        assert 100. not in [r[0] for r in output.select_survey_rows(context(state)["well_profile_report"]["rows"])]


@pytest.mark.parametrize("change", [{"source":"Temperature Gradient","value":1.3},
                                      {"surface_temp":80.00000001}, {"value":201.}])
def test_each_canonical_geothermal_source_stales_document(project, change):
    before = report.document_signature(context(project), report.TEMPLATE_PATH)
    state = deepcopy(project)
    state["geothermal_config"].update(change)
    assert report.document_signature(source_context(state, project), report.TEMPLATE_PATH) != before
    if "value" in change:
        with pytest.raises(ValueError, match="review Phase VII"):
            context(state)


def test_missing_renderer_is_controlled_and_import_is_lazy(project):
    original = builtins.__import__
    def blocked(name, *args, **kwargs):
        if name.startswith("matplotlib"):
            raise ImportError("renderer unavailable")
        return original(name, *args, **kwargs)
    with patch("builtins.__import__", side_effect=blocked):
        ctx = context(project)  # Context/status does not import Matplotlib.
        with pytest.raises(ValueError, match="matplotlib==3.10.8"):
            output.render_chart_png(ctx["well_profile_report"])



def _u23_restore_lab_alignment(before, after):
    """Independent inverse of only horizontal jc in actual Test Basic Data."""
    from lxml import etree
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    _uat27_b_restore_geothermal_tvd(before, after)
    old_tables = [t for t in before.tables if t.cell(0,0).text == 'Test Basic Data']
    new_tables = [t for t in after.tables if t.cell(0,0).text == 'Test Basic Data']
    assert len(old_tables) == len(new_tables)
    canon = lambda e: None if e is None else etree.tostring(e, method='c14n', exclusive=True)
    for old, new in zip(old_tables, new_tables, strict=True):
        assert len(old.rows) == len(new.rows) == 6 and len(old.columns) == len(new.columns) == 4
        visited = set()
        for a,b in zip((c for r in old.rows for c in r.cells),(c for r in new.rows for c in r.cells), strict=True):
            if b._tc in visited:continue
            visited.add(b._tc)
            assert a.text == b.text and len(a.paragraphs) == len(b.paragraphs)
            for x,y in zip(a.paragraphs,b.paragraphs,strict=True):
                assert y.alignment == (WD_ALIGN_PARAGRAPH.LEFT if b._tc is new.cell(0,0)._tc
                                       else WD_ALIGN_PARAGRAPH.CENTER)
                expected = deepcopy(y._p.pPr)
                jcs = expected.findall(qn('w:jc')); assert len(jcs) == 1
                old_jc = x._p.pPr.find(qn('w:jc')) if x._p.pPr is not None else None
                if old_jc is None:expected.remove(jcs[0])
                else:expected.replace(jcs[0],deepcopy(old_jc))
                if x._p.pPr is None:
                    assert not len(expected) and not expected.attrib
                    y._p.remove(y._p.pPr)
                else:
                    assert canon(expected) == canon(x._p.pPr)
                    y._p.replace(y._p.pPr,expected)


def _r17_restore_exact_lab_total_border_delta(before, after):
    """Validate and reverse ONLY BUG-01's approved total-row border delta.

    The original Round 7B full XML comparisons remain authoritative for all
    other structure. This rejects unexpected new edges, attributes, and cells.
    """
    from lxml import etree
    from docx.oxml import OxmlElement
    canon = lambda el: etree.tostring(el, method="c14n", exclusive=True)
    old_tables = [t for t in before.tables if t.rows and t.rows[0].cells[0].text == "Conventional"]
    new_tables = [t for t in after.tables if t.rows and t.rows[0].cells[0].text == "Conventional"]
    assert len(old_tables) == len(new_tables) == 1  # Main-only Round 7B fixture.
    totals = 0
    for original, actual in zip(old_tables, new_tables):
        assert len(original.rows) == len(actual.rows)
        assert len(original._tbl.tblGrid.gridCol_lst) == len(actual._tbl.tblGrid.gridCol_lst) == 6
        for old_row, new_row in zip(original.rows, actual.rows):
            texts = [c.text for c in old_row.cells]
            if len(old_row._tr.tc_lst) != 6 or texts[:5] != [""] * 5 or not texts[5]:
                continue
            totals += 1
            assert len(new_row._tr.tc_lst) == 6
            assert [c.text for c in new_row.cells] == texts
            old_borders = [c._tc.tcPr.find(qn("w:tcBorders")) for c in old_row.cells]
            new_borders = [c._tc.tcPr.find(qn("w:tcBorders")) for c in new_row.cells]
            assert all(edge is not None for edge in old_borders + new_borders)
            for index in range(5):
                expected = deepcopy(old_borders[index])
                for side in ("top", "left", "bottom", "right"):
                    edge = expected.find(qn("w:" + side))
                    if edge is None:
                        edge = OxmlElement("w:" + side)
                        expected.append(edge)
                    edge.set(qn("w:val"), "nil")
                assert canon(new_borders[index]) == canon(expected)
                new_row.cells[index]._tc.tcPr.replace(new_borders[index], deepcopy(old_borders[index]))
            expected_mass = deepcopy(old_borders[5])
            left = expected_mass.find(qn("w:left"))
            if left is None or left.get(qn("w:val")) in ("nil", "none"):
                shared = old_borders[4].find(qn("w:right"))
                assert shared is not None and shared.get(qn("w:val")) not in ("nil", "none")
                edge = deepcopy(shared)
                edge.tag = qn("w:left")
                if left is None:
                    expected_mass.insert(0, edge)
                else:
                    expected_mass.replace(left, edge)
            assert canon(new_borders[5]) == canon(expected_mass)
            new_row.cells[5]._tc.tcPr.replace(new_borders[5], deepcopy(old_borders[5]))
    assert totals == 2  # Exactly two Main-slurry totals: Conventional and Additives.


def test_r17_lab_border_compatibility_rejects_unapproved_mutations(project):
    ctx = context(project)
    source = rendered(ctx)
    output_bytes = output.postprocess_well_report(source, ctx["well_profile_report"], ctx["note_vertical"])
    before = Document(BytesIO(source))
    for index, side in ((0, "right"), (5, "left")):
        after = Document(BytesIO(output_bytes))
        table = next(t for t in after.tables if t.rows[0].cells[0].text == "Conventional")
        row = next(r for r in table.rows if not any(c.text for c in r.cells[:5]) and r.cells[5].text)
        edge = row.cells[index]._tc.tcPr.find(qn("w:tcBorders")).find(qn("w:" + side))
        assert edge is not None
        edge.set(qn("w:color"), "FF0000")
        with pytest.raises(AssertionError):
            _r17_restore_exact_lab_total_border_delta(before, after)

def test_unrelated_xml_package_and_survey_cell_properties_are_preserved(project):
    ctx = context(project)
    before = rendered(ctx)
    after = output.postprocess_well_report(before, ctx["well_profile_report"], ctx["note_vertical"])
    old, new = Document(BytesIO(before)), Document(BytesIO(after))
    _r17_restore_exact_lab_total_border_delta(old, new)
    _u23_restore_lab_alignment(old, new)
    def xml(element):
        from lxml import etree
        return None if element is None else etree.tostring(element, method="c14n")
    for a,b in zip(old.tables, new.tables):
        if a.rows[0].cells[0].text != output.SURVEY_TITLE:
            assert xml(a._tbl) == xml(b._tbl)
    a,b = survey_table(old), survey_table(new)
    assert xml(a._tbl.tblPr) == xml(b._tbl.tblPr)
    assert xml(a._tbl.tblGrid) == xml(b._tbl.tblGrid)
    assert a.cell(2,4).text == "(deg/m)" and b.cell(2,4).text == "(deg/100 ft)"
    a.cell(2,4)._tc.xpath(".//w:t")[0].text = "(deg/100 ft)"
    for i in range(3):
        assert xml(a.rows[i]._tr) == xml(b.rows[i]._tr)
    for row in b.rows[3:]:
        for original, clone in zip(a.rows[3].cells, row.cells):
            assert xml(original._tc.tcPr) == xml(clone._tc.tcPr)
            assert xml(original.paragraphs[0]._p.pPr) == xml(clone.paragraphs[0]._p.pPr)
            assert xml(original.paragraphs[0].runs[0]._r.rPr) == xml(clone.paragraphs[0].runs[0]._r.rPr)
    assert [xml(s._sectPr) for s in old.sections] == [xml(s._sectPr) for s in new.sections]
    with ZipFile(BytesIO(before)) as original, ZipFile(BytesIO(after)) as changed:
        for name in original.namelist():
            if name not in ("word/document.xml", "word/_rels/document.xml.rels", "[Content_Types].xml"):
                if name.endswith(".xml"):
                    from lxml import etree
                    assert xml(etree.fromstring(original.read(name))) == xml(etree.fromstring(changed.read(name))), name
                else:
                    assert original.read(name) == changed.read(name), name
    assert output.CHART_ANCHOR not in "\n".join(p.text for p in new.paragraphs)
    assert output.SURVEY_ANCHOR not in "\n".join(p.text for p in new.paragraphs)


def test_vertical_note_participates_in_collision_validation(project):
    ctx = context(project)
    state = deepcopy(project)
    # Existing manual numbering validation must see the new final note.
    state["procedure_text"] = ctx["note_vertical"]
    with pytest.raises(ValueError, match="NOTE.*conflicts"):
        report.validate_manual_numbering(state, {"procedure_text":{"generated":""},
             "exec_summary_text":{"generated":state.get("exec_summary_text","")}}, ctx["all_notes"])


@pytest.mark.parametrize("kind", ["Vertical", "Directional"])
def test_only_six_authorized_spacers_removed_break_and_ix_unchanged(project, kind):
    from lxml import etree
    ctx = context(project if kind == "Vertical" else directional(project))
    before = rendered(ctx)
    old = Document(BytesIO(before))
    body = list(old._element.body)
    anchor = next(p._p for p in old.paragraphs if p.text == output.SURVEY_ANCHOR)
    ix = next(p._p for p in old.paragraphs if p.text.strip() == "IX. Centralizer Placement Recommendation")
    page_break = ix.getprevious()
    region = body[body.index(anchor)+1:body.index(page_break)]
    spacers = [p for p in region if p.xpath('./w:pPr/w:pStyle[@w:val="Heading1"]')]
    assert len(spacers) == 6
    def xml(element):
        return etree.tostring(element, method="c14n")
    after = Document(BytesIO(output.postprocess_well_report(before, ctx["well_profile_report"], ctx["note_vertical"])))
    _r17_restore_exact_lab_total_border_delta(old, after)
    _u23_restore_lab_alignment(old, after)
    new_ix = next(p._p for p in after.paragraphs if p.text.strip() == "IX. Centralizer Placement Recommendation")
    assert xml(new_ix) == xml(ix)
    assert xml(new_ix.getprevious()) == xml(page_break)
    permitted_old = {anchor, survey_table(old)._tbl, next(p._p for p in old.paragraphs if p.text == output.CHART_ANCHOR), *spacers}
    permitted_new = {survey_table(after)._tbl, chart_paragraph(after)._p}
    permitted_new.add(next(p._p for p in after.paragraphs if p.text == ctx["note_vertical"]))
    assert [xml(e) for e in body if e not in permitted_old] == [
        xml(e) for e in after._element.body if e not in permitted_new]


@pytest.mark.parametrize("count", [5, 7])
def test_spacing_cardinality_mismatch_stops_before_render(project, count):
    ctx = context(project)
    doc = Document(BytesIO(rendered(ctx)))
    body = list(doc._element.body)
    anchor = next(p._p for p in doc.paragraphs if p.text == output.SURVEY_ANCHOR)
    ix = next(p._p for p in doc.paragraphs if p.text.strip() == "IX. Centralizer Placement Recommendation")
    spacers = [p for p in body[body.index(anchor)+1:body.index(ix.getprevious())]
               if p.xpath('./w:pPr/w:pStyle[@w:val="Heading1"]')]
    assert len(spacers) == 6
    if count == 5:
        spacers[0].getparent().remove(spacers[0])
    else:
        spacers[0].addnext(deepcopy(spacers[0]))
    buffer = BytesIO(); doc.save(buffer)
    with patch.object(output, "render_chart_png", side_effect=AssertionError("must validate spacing first")):
        with pytest.raises(ValueError, match="exactly six"):
            output.postprocess_well_report(buffer.getvalue(), ctx["well_profile_report"], ctx["note_vertical"])


# Existing reviewed Spacer fixture; no new state field, note input or module.
from test_round13a_a4_spacer_word import source as r15cd_spacer_project
from test_audit_regressions import legacy_word_fixture

pytestmark = pytest.mark.usefixtures("legacy_word_fixture")


def r15cd_section(doc, first="VI. Pre-flush Program", last="VII. Laboratory Report"):
    body = list(doc._element.body)
    start = next(i for i, e in enumerate(body) if e.tag == qn("w:p") and
                 "".join(t.text or "" for t in e.iter(qn("w:t"))).strip() == first)
    end = next(i for i, e in enumerate(body) if e.tag == qn("w:p") and
               "".join(t.text or "" for t in e.iter(qn("w:t"))).strip() == last)
    return body[start+1:end]


def r15cd_effective_note(paragraph):
    # Independent OOXML cascade: paragraph-mark rPr does NOT style text runs.
    def overlay(target, node):
        if node is None:
            return
        for child in node:
            if child.tag == qn("w:rPr"):
                continue
            name = child.tag.split("}")[-1]
            if child.attrib:
                for key, value in child.attrib.items():
                    target[(name, key.split("}")[-1])] = value
            else:
                target[(name, "val")] = "1"
    styles = paragraph.part.styles.element
    defaults = styles.find(qn("w:docDefaults"))
    p, r = {}, {}
    if defaults is not None:
        for label, values in (("pPrDefault", p), ("rPrDefault", r)):
            parent = defaults.find(qn("w:"+label))
            if parent is not None:
                overlay(values, parent[0])
    chain, style = [], paragraph.style
    while style is not None:
        chain.append(style); style = style.base_style
    for style in reversed(chain):
        overlay(p, style.element.pPr)
        overlay(r, style.element.rPr)
    overlay(p, paragraph._p.pPr)
    runs = []
    for run in paragraph.runs:
        if not run.text:
            continue
        values = dict(r)
        chain, style = [], run.style
        while style is not None:
            chain.append(style); style = style.base_style
        for style in reversed(chain):
            overlay(values, style.element.rPr)
        overlay(values, run._r.rPr)
        runs.append(values)
    return p, runs


def r15cd_assert_note(doc, note):
    reference = next(p for p in doc.paragraphs if p.text.strip().endswith(
        ": The Volume of Displacement Should Be Calculated at Rig Site."))
    target = next(p for p in doc.paragraphs if p.text == note)
    expected = r15cd_effective_note(reference)
    assert expected[1] and expected[1][0][("sz", "val")] == "20"
    assert expected[1][0][("color", "val")] == "003D83"
    assert r15cd_effective_note(target) == expected


@pytest.mark.parametrize("preflush,spacer", [(False,False),(True,False),(False,True),(True,True)])
def test_r15cd_actual_program_flags_remove_only_inactive_status_paragraphs(
        r15cd_spacer_project, preflush, spacer, tmp_path):
    from lxml import etree
    from html import unescape
    from docx.text.paragraph import Paragraph
    import materials_db
    import project_state as ps
    case = audit.AuditRegressions()
    state = deepcopy(r15cd_spacer_project)
    if not spacer:
        state["fluids_config"]["active"].remove("Spacer")
    if preflush:
        state["fluids_config"]["active"].insert(0,"Pre Flush")
        state["fluids_config"]["params"]["Pre Flush"] = dict(volume=20.,density="80",pump_rate="4",
            material_name=materials_db.DEFAULT_MATERIAL_NAMES["Pre Flush"])
        state["preflush_config"] = {"type":"Fresh Water Only"}
        state["centralizer_config"]["aux_rheology"]["Pre Flush"] = dict(zip(
            ("300","200","100","60","30","6","3"), (168.,116.,64.,41.,24.,8.,6.)))
    ps.refresh_fluids(state)
    if preflush:
        from centralizer_fixtures import confirm_synthetic_export_lab
        confirm_synthetic_export_lab(state, only="Pre Flush")
    app = case.app(audit.round_trip(state))
    case.phase(app,"phase6")
    case.phase(app,"phase10")  # Normalize the real fresh-project/export lifecycle before comparison.
    ctx = context(app.session_state.to_dict())
    assert (ctx["has_preflush"],ctx["has_spacer"]) == (preflush,spacer)
    raw = rendered(ctx)
    (tmp_path/"before.docx").write_bytes(raw)
    before = Document(BytesIO(raw))
    physical = ps.fingerprint({k:app.session_state[k] for k in
        ("well_data","fluid_data","fluids_config","lab_qc_params","lab_grid_dfs")})
    case.export(app)
    data = app.session_state["_compiled_doc_bytes"]
    (tmp_path/"after.docx").write_bytes(data)
    after = Document(BytesIO(data))
    assert physical == ps.fingerprint({k:app.session_state[k] for k in
        ("well_data","fluid_data","fluids_config","lab_qc_params","lab_grid_dfs")})
    title = {(False,False): "VI. Pre-flush Program", (True,False): "VI. Pre-flush Program",
             (False,True): "VI. Spacer Program", (True,True): "VI. Pre-flush & Spacer Program"}[preflush,spacer]
    old = r15cd_section(before); new = r15cd_section(after, first=title)
    def text(e): return "".join(t.text or "" for t in e.iter(qn("w:t")))
    statuses = [e for e in old if e.tag==qn("w:p") and text(e)=="Not applicable."]
    assert len(statuses) == 2-int(preflush)-int(spacer)
    xml = lambda e: etree.tostring(e,method="c14n",exclusive=True)
    expected = [e for e in old if e not in statuses]
    if preflush and spacer:
        separator = next(e for e in old if e.tag == qn("w:p") and not text(e)
                         and not e.xpath(".//w:br | .//w:drawing | .//w:fldChar | .//w:instrText"))
        assert expected[0].tag == expected[1].tag == qn("w:tbl")
        expected.insert(1,deepcopy(separator))
    assert [xml(e) for e in new] == [xml(e) for e in expected]
    assert not any(text(e)=="Not applicable." for e in new)
    for title,active in (("Pre Flush Data",preflush),("Spacer Additives Data",spacer)):
        assert sum(e.tag==qn("w:tbl") and text(e).startswith(title) for e in new)==int(active)
    # Every unrelated status survives; no global text-stripping.
    outside = lambda doc: [p.text for p in doc.paragraphs if p.text=="Not applicable." and p._p not in r15cd_section(doc)]
    assert outside(before)==outside(after)
    assert [p.text.strip() for p in after.paragraphs if p.text.strip().startswith("NOTE ")] == [unescape(n) for n in ctx["all_notes"]]
    r15cd_assert_note(after,ctx["note_vertical"])
    ix = lambda doc: next(p._p for p in doc.paragraphs if p.text.strip()=="IX. Centralizer Placement Recommendation")
    assert xml(ix(before))==xml(ix(after))
    assert xml(ix(before).getprevious())==xml(ix(after).getprevious())
    # A repeat Build on unchanged sources retires no valid state and is stable.
    signature = app.session_state["_compiled_doc_signature"]
    case.phase(app,"phase10")
    assert app.session_state["_compiled_doc_signature"]==signature
    # Compute the real prior renderer signature; never forge review/source state.
    import ast, subprocess
    previous = subprocess.check_output(["git","show","02a2a59c64571fbf25f3a58580cb88f3cc05c962:phase_10_procedure.py"]).decode()
    function = next(n for n in ast.parse(previous).body if isinstance(n,ast.FunctionDef) and n.name=="document_signature")
    namespace = dict(report.__dict__)
    exec(compile(ast.Module(body=[function],type_ignores=[]),"approved_previous_document_signature","exec"),namespace)
    previous_signature = namespace["document_signature"](ctx,report.TEMPLATE_PATH)
    assert previous_signature != signature
    app.session_state["_compiled_doc_signature"] = previous_signature
    case.phase(app,"phase10")
    assert "_compiled_doc_bytes" not in app.session_state
    assert "_compiled_doc_signature" not in app.session_state


def test_r15cd_real_vertical_note_has_certified_effective_style(project,tmp_path):
    ctx=context(project)
    data=compiled(ctx)
    (tmp_path/"vertical.docx").write_bytes(data)
    r15cd_assert_note(Document(BytesIO(data)),ctx["note_vertical"])


@pytest.mark.parametrize("fault", ["missing_flags","nonbool","wrong_active","duplicate_vi",
    "missing_status","extra_status","status_page_break","status_data"])
def test_r15cd_ambiguous_section_vi_rejects_before_render(project,fault):
    from docx.oxml import OxmlElement
    ctx=context(project)
    doc=Document(BytesIO(rendered(ctx)))
    programs={"has_preflush":ctx["has_preflush"],"has_spacer":ctx["has_spacer"]}
    assert programs=={"has_preflush":False,"has_spacer":False}
    elements=r15cd_section(doc)
    vi=elements[0].getprevious()
    status=elements[0]
    if fault=="missing_flags":programs.pop("has_spacer")
    elif fault=="nonbool":programs["has_preflush"]=0
    elif fault=="wrong_active":programs["has_preflush"]=True
    elif fault=="duplicate_vi":vi.addprevious(deepcopy(vi))
    elif fault=="missing_status":status.getparent().remove(status)
    elif fault=="extra_status":status.addprevious(deepcopy(status))
    elif fault=="status_page_break":
        node=OxmlElement("w:br");node.set(qn("w:type"),"page");status[0].append(node)
    elif fault=="status_data":
        node=OxmlElement("w:t");node.text="Keep measured content";status[0].append(node)
    stream=BytesIO();doc.save(stream)
    with patch.object(output,"render_chart_png",side_effect=AssertionError("ambiguity checked too late")) as render:
        with pytest.raises(ValueError,match="Section VI"):
            output.postprocess_well_report(stream.getvalue(),ctx["well_profile_report"],ctx["note_vertical"],
                section_vi_programs=programs)
        render.assert_not_called()


def test_r15cd_same_text_outside_vi_survives_and_absence_is_not_inferred(project):
    ctx=context(project)
    doc=Document(BytesIO(rendered(ctx)))
    doc.add_paragraph("Not applicable.")  # Unrelated Section X text, not a program flag.
    source=BytesIO();doc.save(source)
    args=(source.getvalue(),ctx["well_profile_report"],ctx["note_vertical"])
    legacy=Document(BytesIO(output.postprocess_well_report(*args)))
    assert len([p for p in legacy.paragraphs if p.text=="Not applicable."])==3
    result=Document(BytesIO(output.postprocess_well_report(*args,
        section_vi_programs={"has_preflush":False,"has_spacer":False})))
    assert len([p for p in result.paragraphs if p.text=="Not applicable."])==1
    assert result.paragraphs[-1].text=="Not applicable."


@pytest.mark.parametrize("mutation",["color","size","bold","indent","spacing","alignment"])
def test_r15cd_effective_style_comparator_detects_mutation(project,mutation):
    from docx.shared import RGBColor,Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    ctx=context(project)
    doc=Document(BytesIO(compiled(ctx)))
    r15cd_assert_note(doc,ctx["note_vertical"])
    note=next(p for p in doc.paragraphs if p.text==ctx["note_vertical"])
    if mutation=="color":note.runs[0].font.color.rgb=RGBColor.from_string("FF0000")
    elif mutation=="size":note.runs[0].font.size=Pt(11)
    elif mutation=="bold":note.runs[0].font.bold=True
    elif mutation=="indent":note.paragraph_format.first_line_indent=Pt(20)
    elif mutation=="spacing":note.paragraph_format.space_after=Pt(9)
    else:note.alignment=WD_ALIGN_PARAGRAPH.CENTER
    with pytest.raises(AssertionError):r15cd_assert_note(doc,ctx["note_vertical"])


@pytest.mark.parametrize('kind', ['Vertical', 'Directional'])
def test_directional_precision_only_word_delta_against_fixed_main(project, kind):
    import ast
    import subprocess
    from lxml import etree
    state = directional(project, 31) if kind == 'Directional' else deepcopy(project)
    if kind == 'Directional':
        state['well_geometry']['survey'].loc[1, ['MD', 'Deviation', 'Azimuth']] = [100.123456, 20.123456, 220.123456]
    ctx = context(state)
    payload = deepcopy(ctx['well_profile_report'])
    raw = subprocess.check_output(['git', 'show', '6ac6e08901a7e1854119d7574969f8a3df1ff9dd:well_report.py'])
    function = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == 'postprocess_well_report')
    namespace = dict(output.__dict__)
    exec(compile(ast.Module(body=[function], type_ignores=[]), 'fixed-main-well-report', 'exec'), namespace)
    initial = rendered(ctx)
    baseline = namespace['postprocess_well_report'](initial, payload, ctx['note_vertical'])
    candidate = output.postprocess_well_report(initial, payload, ctx['note_vertical'])
    assert payload == ctx['well_profile_report']
    with ZipFile(BytesIO(baseline)) as old, ZipFile(BytesIO(candidate)) as new:
        assert old.namelist() == new.namelist()
        for name in old.namelist():
            if name != 'word/document.xml':
                assert old.read(name) == new.read(name), name
        before, after = Document(BytesIO(baseline)), Document(BytesIO(candidate))
        old_table, new_table = survey_table(before), survey_table(after)
        assert len(old_table.rows) == len(new_table.rows) == min(len(payload['rows']), 20) + 3
        _u23_restore_lab_alignment(before, after)
        assert old_table.cell(2,4).text == '(deg/m)'
        assert new_table.cell(2,4).text == '(deg/100 ft)'
        old_table.cell(2,4)._tc.xpath('.//w:t')[0].text = '(deg/100 ft)'
        assert [c.text for c in old_table.rows[2].cells] == [c.text for c in new_table.rows[2].cells]
        for old_row, new_row, values in zip(old_table.rows[3:], new_table.rows[3:], output.select_survey_rows(payload['rows'])):
            assert old_row.cells[4].text == f'{values[4] / 100:.3f}'
            assert new_row.cells[4].text == f'{values[4] * .3048:.3f}'
            old_row.cells[4]._tc.xpath('.//w:t')[0].text = new_row.cells[4].text
            assert [c.text for c in old_row.cells[2:]] == [c.text for c in new_row.cells[2:]]
            for i in (0, 1):
                assert old_row.cells[i].text == f'{values[i]:.1f}'
                assert new_row.cells[i].text == (f'{values[i]:.2f}' if kind == 'Directional' else f'{values[i]:.1f}')
                old_text, = old_row.cells[i]._tc.xpath('.//w:t')
                new_text, = new_row.cells[i]._tc.xpath('.//w:t')
                old_text.text = new_text.text
        if kind == 'Directional':
            notes = [p for p in after.paragraphs if p.text == ctx['note_vertical']]
            assert len(notes) == 1 and not any('The Well is Considered ' in p.text for p in before.paragraphs)
            r15cd_assert_note(after, ctx['note_vertical'])
            body = list(after.element.body)
            assert body.index(new_table._tbl) < body.index(notes[0]._p) < body.index(next(p._p for p in after.paragraphs if p.text == 'IX. Centralizer Placement Recommendation'))
            after.element.body.remove(notes[0]._p)
        assert etree.tostring(before._element, method='c14n') == etree.tostring(after._element, method='c14n')
        if kind == 'Vertical':
            assert old.read('word/document.xml') != new.read('word/document.xml')  # exact approved display delta above


@pytest.mark.parametrize('inclination,expected', [(0., '0.000'), (30., '0.914'), (34.56, '1.053')],
                         ids=['0.0-0.000','30.0-0.030','34.56-0.035'])
def test_word_dls_stays_deg_per_m_independent_of_ui_conversion(project, inclination, expected):
    state = directional(project, 2)
    state['well_geometry']['survey'] = pd.DataFrame([[0., 0., 0.], [1000., inclination, 220.], [3000., inclination, 220.]], columns=['MD', 'Deviation', 'Azimuth'])
    ctx = context(state)
    rows = ctx['well_profile_report']['rows']
    assert rows[1][4] == pytest.approx(inclination / 10., abs=1e-12)
    doc = Document(BytesIO(compiled(ctx)))
    table = survey_table(doc)
    assert table.cell(2,4).text == '(deg/100 ft)'
    assert table.rows[4].cells[4].text == expected
    if inclination:
        assert table.rows[4].cells[4].text != f'{inclination / 1000.:.3f}'


@pytest.fixture(scope='module')
def u23_program_source():
    case = audit.AuditRegressions()
    app = case.configured_app('CSG 9 5/8"', optional_fluids=True)
    case.phase(app, 'phase4')
    app.checkbox(key='chk_fluid_Scavenger').check().run()
    app.number_input(key='vol_Scavenger').set_value(30.).run()
    app.text_input(key='den_Scavenger').set_value('118').run()
    app.text_input(key='rate_Scavenger').set_value('3-5').run()
    case.phase(app, 'phase5')
    audit.presentation_widget(app, 'number_input', audit.lab_widget_key(app, '_sg_scavenger_') + '_', 'Cement SG', prefix=True).set_value(3.20).run()
    audit.presentation_widget(app, 'number_input', audit.lab_widget_key(app, '_dv_scavenger_'), 'Dead Volume (bbl)', prefix=False).set_value(2.).run()
    app.session_state['lab_qc_params']['Scavenger'] = {'rheology': audit.valid_export_rheology_fixture()}
    case.phase(app, 'phase7')
    for key in [b.key for b in app.button if b.label == 'Sync With Phase V' and not b.disabled]:
        app.button(key=key).click().run()
    for key in [b.key for b in app.button if (b.label == "Confirm Measured Lab Results" and (b.key or "").startswith("_confirm_lab_btn_")) and not b.disabled]:
        app.button(key=key).click().run()
    ensure_current_centralizer(app.session_state)
    case.healthy(app)
    return app.session_state.to_dict()


def test_u23_fixed_parent_inverse_and_real_mutations():
    import subprocess
    from pathlib import Path
    from tests.hpna03c_compatibility import before_uat23_b1, UAT23_B1_CHANGES, UAT23_B1_PARENT
    for name, (pin, pairs) in UAT23_B1_CHANGES.items():
        from tests.hpna03c_compatibility import before_uat23_b3, uat24_b2_previous_source
        raw = before_uat23_b3(uat24_b2_previous_source(name), name)
        parent = subprocess.check_output(['git', 'show', UAT23_B1_PARENT+':'+name])
        assert hashlib.sha256(parent).hexdigest() == pin
        assert before_uat23_b1(raw, name, require_current=True) == parent
        assert before_uat23_b1(parent, name) == parent
        with pytest.raises(AssertionError):before_uat23_b1(parent, name, require_current=True)
        for before, after in pairs:
            assert raw.count(after) == parent.count(before) == 1
            for bad in (raw.replace(after,before,1),raw.replace(after,b'',1),raw+after,
                        after+raw.replace(after,b'',1),raw.replace(after,after+b' ',1),raw+b'\n# unapproved\n'):
                assert bad != raw
                with pytest.raises(AssertionError):before_uat23_b1(bad,name,require_current=True)


@pytest.mark.parametrize('bits', range(8))
def test_u23_real_program_matrix_and_terminal_word(u23_program_source,bits,tmp_path):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from html import unescape
    import project_state as ps
    state = deepcopy(u23_program_source)
    fluids = ('Pre Flush','Scavenger','Spacer')
    flags = dict(zip(('has_preflush','has_scavenger','has_spacer'),(bool(bits & (1<<i)) for i in range(3))))
    for name,active in zip(fluids,flags.values()):
        if not active:state['fluids_config']['active'].remove(name)
    ps.refresh_fluids(state)
    ctx = context(state)
    assert {k:ctx[k] for k in flags} == flags
    raw = deepcopy(ctx)
    initial = rendered(ctx)
    final = output.postprocess_well_report(initial,ctx['well_profile_report'],ctx['note_vertical'],
        section_vi_programs=flags)
    assert ctx == raw
    doc = Document(BytesIO(final))
    names=[label for key,label in (('has_preflush','Pre-flush'),('has_scavenger','Scavenger'),('has_spacer','Spacer')) if flags[key]]
    label = (' & '.join(names) if len(names)<3 else ', '.join(names[:-1])+' & '+names[-1]) or 'Pre-flush'
    expected='VI. '+label+' Program'
    assert sum(p.text==expected for p in doc.paragraphs)==1
    assert sum(''.join(t.text or '' for t in p.iter(qn('w:t')))==expected+'-' for p in doc.element.iter(qn('w:p')))==1
    tables=[t for t in doc.tables if t.cell(0,0).text=='Test Basic Data']
    assert len(tables)==len(ctx['slurries'])
    assert all(p.alignment==(WD_ALIGN_PARAGRAPH.LEFT if i==0 else WD_ALIGN_PARAGRAPH.CENTER)
               for t in tables for i,r in enumerate(t.rows) for c in r.cells for p in c.paragraphs)
    survey=next(t for t in doc.tables if t.cell(0,0).text=='Directional Survey Data')
    assert survey.cell(2,4).text=='(deg/100 ft)'
    for row,values in zip(survey.rows[3:],output.select_survey_rows(ctx['well_profile_report']['rows'])):
        assert row.cells[4].text==f'{values[4]*0.3048:.3f}'
    orientation=[p.text for p in doc.paragraphs if 'The Well is Considered ' in p.text]
    assert orientation==[unescape(ctx['note_vertical'])]
    displacement=[r for t in doc.tables for r in t.rows if r.cells[0].text=='Displacement Fluid']
    assert len(displacement)==1 and displacement[0].cells[3].text.endswith('*')
    region=r15cd_section(doc,first=expected)
    assert not any(a.tag==b.tag==qn('w:tbl') for a,b in zip(region,region[1:]))
    (tmp_path/'current.docx').write_bytes(final)
    import subprocess, types
    previous = types.ModuleType('uat23_fixed_parent_well_report')
    source = subprocess.check_output(['git','show','3fc116d7b9cebe0511860efe639f2ed5f333a67d:well_report.py'])
    assert hashlib.sha256(source).hexdigest() == '75e0a30e6519d847eb2be9c87c93eb64c7b7d96629697f3953d7b2d4ab902489'
    exec(compile(source,'uat23_fixed_parent_well_report','exec'),previous.__dict__)
    baseline = previous.postprocess_well_report(initial,ctx['well_profile_report'],ctx['note_vertical'])
    with ZipFile(BytesIO(baseline)) as a,ZipFile(BytesIO(final)) as b:
        assert a.namelist()==b.namelist()
        assert all(a.read(k)==b.read(k) for k in a.namelist() if k!='word/document.xml')
    for key in flags:
        bad={**flags,key:not flags[key]}
        with pytest.raises(ValueError):output.postprocess_well_report(initial,ctx['well_profile_report'],ctx['note_vertical'],section_vi_programs=bad)


@pytest.mark.parametrize('job',['CSG 9 5/8"','CSG 13 3/8"','CSG 20"','LNR 5"','TIE BACK LNR 7"','CMT PLUG','CMT SQUEEZE'])
def test_u23_selected_tanks_keep_actual_water_and_woc(project,job):
    import materials_db
    params={'Lead':{'tank_name':'Mud Reserve Tanks','mix_water':70.,'dead_vol':10.},
            'Main':{'tank_name':materials_db.get_available_tanks(job)[-1],'mix_water':40.,'dead_vol':5.}}
    original=deepcopy(params)
    with patch.object(report.st,'session_state',deepcopy(project)):
        text=report.generate_official_procedure(job,{},['Lead','Main'],params,{},None)
    assert params==original
    lines=[line for line in text.splitlines() if line.startswith(('1. ','2. '))]
    assert len(lines)==2
    for tank in dict.fromkeys(p['tank_name'] for p in params.values()):assert tank in lines[0] and tank in lines[1]
    assert '80.0 bbl' in lines[1] and '45.0 bbl' in lines[1]
    assert 'Wait on cement.(12 hours)' not in text
    assert '125.0' not in lines[1]
    params['Main']['tank_name']='Unknown tank'
    with patch.object(report.st,'session_state',deepcopy(project)):
        bad=report.generate_official_procedure(job,{},['Lead','Main'],params,{},None)
    assert '[MIXING TANK NOT SET IN PHASE V]' in bad and 'Unknown tank' not in bad


@pytest.mark.parametrize('volume', [True, False, None, '', '-', 'not set', float('nan'), float('inf'), -1.])
def test_u23_displacement_asterisk_does_not_admit_invalid_tokens(volume):
    row={'name':'Displacement Fluid','volume':volume}
    source={'fluids_train':[row,{'name':'Spacer Ahead','volume':40.0}]}
    result=report._word_quantity_context(source)
    assert result['fluids_train'][0]['volume'] is volume
    assert result['fluids_train'][1]['volume']==40.0
    assert source['fluids_train'][0]['volume'] is volume
    for number in (0.,40.,944.0,'944.00'):
        value={'fluids_train':[{'name':'Displacement Fluid','volume':number}]}
        displayed=report._word_quantity_context(value)
        assert displayed['fluids_train'][0]['volume']==str(number)+'*'
        assert report._word_quantity_context(displayed)==displayed
        assert value['fluids_train'][0]['volume']==number


@pytest.mark.parametrize('fault',['orientation','duplicate_note','unit','missing_lab','duplicate_lab','moved_lab','duplicate_vi'])
def test_u23_directional_note_and_word_target_mutations(project,fault):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    ctx=context(directional(project))
    source=rendered(ctx)
    flags={key:ctx[key] for key in ('has_preflush','has_spacer','has_scavenger')}
    positive=output.postprocess_well_report(source,ctx['well_profile_report'],ctx['note_vertical'],section_vi_programs=flags)
    doc=Document(BytesIO(positive))
    note=[p for p in doc.paragraphs if 'The Well is Considered ' in p.text]
    assert len(note)==1 and note[0].text==ctx['note_vertical']
    assert note[0].text.endswith('The Well is Considered Directional')
    r15cd_assert_note(doc,ctx['note_vertical'])
    counter=[int(n.split(':',1)[0].split()[1]) for n in ctx['all_notes']]
    assert counter==list(range(1,len(counter)+1))
    assert ctx['all_notes'][-2]==ctx['note_vertical'] and ctx['all_notes'][-1].startswith('NOTE '+str(counter[-2]+1)+':')
    manual=deepcopy(project)
    manual['procedure_text']=ctx['note_vertical']
    with pytest.raises(ValueError,match='NOTE.*conflicts'):
        report.validate_manual_numbering(manual,{'procedure_text':{'generated':''},
            'exec_summary_text':{'generated':manual.get('exec_summary_text','')}},ctx['all_notes'])
    old_note=ctx['note_vertical']
    raw=Document(BytesIO(source))
    lab=next(t for t in raw.tables if t.cell(0,0).text=='Test Basic Data')
    if fault=='orientation':old_note=old_note.replace('Directional','Vertical')
    elif fault=='duplicate_note':raw.add_paragraph(old_note)
    elif fault=='unit':survey_table(raw).cell(2,4).text='(deg/ft)'
    elif fault=='missing_lab':lab._tbl.getparent().remove(lab._tbl)
    elif fault=='duplicate_lab':lab._tbl.addnext(deepcopy(lab._tbl))
    elif fault=='moved_lab':next(p._p for p in raw.paragraphs if p.text=='VIII. Directional Well Survey Data').addnext(lab._tbl)
    else:raw.add_paragraph('VI. Pre-flush Program')
    changed=BytesIO();raw.save(changed)
    with pytest.raises(ValueError):
        output.postprocess_well_report(changed.getvalue(),ctx['well_profile_report'],old_note,section_vi_programs=flags)


@pytest.mark.parametrize('kind,fractional', [('Vertical', False), ('Vertical', True),
                                           ('Directional', False), ('Directional', True)])
def test_uat27_b_actual_docx_precision_alignment_and_exact_scope(project, kind, fractional, tmp_path):
    import subprocess
    import types
    from lxml import etree
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    state = directional(project, 3) if kind == 'Directional' else deepcopy(project)
    if kind == 'Vertical':
        state['well_geometry']['td_m'] = 3000.125 if fractional else 3000.
    elif not fractional:
        state['well_geometry']['survey']['Deviation'] = 0.
    ctx = source_context(state, project)
    before_context = deepcopy(ctx)
    initial = rendered(ctx)
    baseline = types.ModuleType('uat27_b_fixed_parent')
    source = subprocess.check_output(['git', 'show', 'c29db5dd8d926998a3fc86c2126d03c8cb0fb99f:well_report.py'])
    assert hashlib.sha256(source).hexdigest() == 'c8a3c92dd37a90e468029e0328954d7353c8dcf76de2899b4fb684b69e972a28'
    exec(compile(source, 'uat27_b_fixed_parent', 'exec'), baseline.__dict__)
    old_bytes = baseline.postprocess_well_report(initial, ctx['well_profile_report'], ctx['note_vertical'])
    new_bytes = output.postprocess_well_report(initial, ctx['well_profile_report'], ctx['note_vertical'])
    (tmp_path/'baseline.docx').write_bytes(old_bytes)
    (tmp_path/'candidate.docx').write_bytes(new_bytes)
    old, new = Document(BytesIO(old_bytes)), Document(BytesIO(new_bytes))
    old_geo = next(t for t in old.tables if [c.text for c in t.rows[1].cells] ==
                   ['MD (m)', 'TVD (m)', 'BHST (degF)', 'Gradient (degF/100ft)'])
    new_geo = next(t for t in new.tables if [c.text for c in t.rows[1].cells] ==
                   ['MD (m)', 'TVD (m)', 'BHST (degF)', 'Gradient (degF/100ft)'])
    assert new_geo.cell(2, 1).text == f"{ctx['well_data']['geo_tvd']:.1f}"
    assert ctx == before_context
    old_nodes, new_nodes = old_geo.cell(2, 1)._tc.xpath('.//w:t'), new_geo.cell(2, 1)._tc.xpath('.//w:t')
    assert len(old_nodes) == len(new_nodes)
    for i, (a, b) in enumerate(zip(old_nodes, new_nodes, strict=True)):
        assert b.text == (f"{float(old_geo.cell(2, 1).text):.1f}" if i == 0 else '')
        b.text = a.text
    old_labs = [t for t in old.tables if t.cell(0,0).text == 'Test Basic Data']
    new_labs = [t for t in new.tables if t.cell(0,0).text == 'Test Basic Data']
    assert len(old_labs) == len(new_labs) == len(ctx['slurries']) > 0
    for a, b in zip(old_labs, new_labs, strict=True):
        for row in b.rows:
            for cell in {c._tc:c for c in row.cells}.values():
                assert all(p.alignment == (WD_ALIGN_PARAGRAPH.LEFT if cell._tc is b.cell(0,0)._tc
                                           else WD_ALIGN_PARAGRAPH.CENTER) for p in cell.paragraphs)
        for p, q in zip(a.cell(0,0).paragraphs, b.cell(0,0).paragraphs, strict=True):
            q.alignment = p.alignment
    assert etree.tostring(old.element, method='c14n') == etree.tostring(new.element, method='c14n')
    with ZipFile(BytesIO(old_bytes)) as a, ZipFile(BytesIO(new_bytes)) as b:
        assert a.namelist() == b.namelist()
        assert all(a.read(k) == b.read(k) for k in a.namelist() if k != 'word/document.xml')



def _uat27_b_restore_geothermal_tvd(before, after):
    """Independent exact text-only inverse; retain all other XML protection."""
    def target(doc):
        return next(t for t in doc.tables if len(t.rows) == 3 and
                    [c.text for c in t.rows[1].cells] ==
                    ['MD (m)', 'TVD (m)', 'BHST (degF)', 'Gradient (degF/100ft)']).cell(2,1)
    a, b = target(before), target(after)
    assert b.text == f"{float(a.text):.1f}"
    old, new = a._tc.xpath('.//w:t'), b._tc.xpath('.//w:t')
    assert len(old) == len(new)
    for i, (x, y) in enumerate(zip(old, new, strict=True)):
        assert y.text == (f"{float(a.text):.1f}" if i == 0 else '')
        y.text = x.text


def test_uat27_b_fixed_parent_projection_and_meaningful_mutations():
    import subprocess
    from pathlib import Path
    from tests.hpna03c_compatibility import before_uat27_b, before_uat26_b, UAT26_B_PARENT
    raw = Path('well_report.py').read_bytes()
    parent = subprocess.check_output(['git', 'show', 'c29db5dd8d926998a3fc86c2126d03c8cb0fb99f:well_report.py'])
    assert hashlib.sha256(parent).hexdigest() == 'c8a3c92dd37a90e468029e0328954d7353c8dcf76de2899b4fb684b69e972a28'
    assert before_uat27_b(raw, 'well_report.py') == parent
    assert before_uat26_b(before_uat27_b(raw, 'well_report.py'), 'well_report.py') == subprocess.check_output(
        ['git', 'show', UAT26_B_PARENT+':well_report.py'])
    for bad in (parent, raw[:-1], raw+b'# unauthorized\n', bytes([raw[0]^1])+raw[1:],
                raw.replace(b'    _format_geothermal_tvd(doc)\n',b'',1),
                raw.replace(b'paragraph.alignment = alignment',b'paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER',1)):
        assert bad != raw
        with pytest.raises(AssertionError):before_uat27_b(bad, 'well_report.py')


@pytest.mark.parametrize('system',['Spacer','Mud System'])
def test_uat27_c_actual_all_program_tables_and_dynamic_geometry(r15cd_spacer_project,u23_program_source,system,tmp_path):
    import project_state as ps
    import standalone_spacer as sp
    import pumping_simulation as pumping
    from pathlib import Path
    from test_round13a_a4_spacer_word import measured, reviewed_mud_for_word, context as spacer_context
    source=r15cd_spacer_project
    from docx.oxml.ns import qn
    from test_round13b_post_b4_word_quality import assert_uat27_c_table_geometry, UAT27_C_PARENT
    import subprocess
    state=deepcopy(u23_program_source)
    state[pumping.SIMULATION_PREFERENCE]=False
    # Scavenger has its own program but is not a second cement Lab entry.
    # Add a genuine selected Lead using the existing complete Main recipe/QC;
    # the normal Phase V/ VII Sync and Confirm below rebuild its own sources.
    state['fluids_config']['active'].append('Lead')
    state['fluids_config']['params']['Lead']=deepcopy(state['fluids_config']['params']['Main'])
    state['cement_params']['Lead']=deepcopy(state['cement_params']['Main'])
    state['cement_additives_dfs']['Lead']=state['cement_additives_dfs']['Main'].copy(deep=True)
    state['lab_qc_params']['Lead']=deepcopy(state['lab_qc_params']['Main'])
    if 'Spacer' not in state['fluids_config']['active']:state['fluids_config']['active'].append('Spacer')
    state['fluids_config']['params']['Spacer']=deepcopy(source['fluids_config']['params']['Spacer'])
    state[sp.CONFIG_KEY]=deepcopy(source[sp.CONFIG_KEY])
    ps.refresh_fluids(state);measured(state)
    if system=='Mud System':state=reviewed_mud_for_word(state)
    # Stabilize the combined existing fixtures through the real Phase II–VII
    # authorities, then Sync/Confirm the measured records after that refresh.
    case=audit.AuditRegressions();app=case.app(audit.round_trip(state))
    for phase in ('phase2_3','phase4','phase5','phase6','phase7'):case.phase(app,phase)
    for key in [b.key for b in app.button if b.label=='Sync With Phase V' and not b.disabled]:
        app.button(key=key).click().run()
    from phase_7_lab import phase7_lab_fluids
    for fluid in phase7_lab_fluids(app.session_state, include_mud=True):
        case.review_measured_lab(app, fluid)
    case.healthy(app)
    state=app.session_state.to_dict()
    assert ps.refresh_lab_payloads(state)==[]
    ensure_current_centralizer(state)
    ctx=spacer_context(state)
    before=deepcopy(ctx)
    flags={key:ctx[key] for key in ('has_preflush','has_spacer','has_scavenger')}
    flags['has_mud_system_spacer']=system=='Mud System'
    parent_template=subprocess.check_output(['git','show',UAT27_C_PARENT+':master_template.docx'])
    def build(template):
        doc=DocxTemplate(BytesIO(template));doc.render(report._word_quantity_context(ctx))
        out=BytesIO();doc.save(out)
        return report.postprocess_well_report(out.getvalue(),ctx['well_profile_report'],ctx['note_vertical'],
            ctx['cement_chart_report'],ctx['centralizer_report'],section_vi_programs=flags)
    baseline=build(parent_template);candidate=build(Path(report.TEMPLATE_PATH).read_bytes())
    (tmp_path/'baseline.docx').write_bytes(baseline);(tmp_path/'candidate.docx').write_bytes(candidate)
    assert ctx==before
    old,new=Document(BytesIO(baseline)),Document(BytesIO(candidate))
    assert len(old.tables)==len(new.tables)
    protected={'Rheology Test','Spacer Rheology'}
    from lxml import etree
    canon=lambda e:etree.tostring(e,method='c14n')
    approved=[]
    for i,(a,b) in enumerate(zip(old.tables,new.tables,strict=True)):
        title=b.cell(0,0).text.strip()
        if i==0 or title in protected:
            assert canon(a._tbl)==canon(b._tbl)
            continue
        grid=assert_uat27_c_table_geometry(b);approved.append(title)
        assert [[c.text for c in r.cells] for r in a.rows]==[[c.text for c in r.cells] for r in b.rows]
        b._tbl.replace(b._tbl.tblPr,deepcopy(a._tbl.tblPr));b._tbl.replace(b._tbl.tblGrid,deepcopy(a._tbl.tblGrid))
        for x,y in zip(a._tbl.xpath('./w:tr/w:tc'),b._tbl.xpath('./w:tr/w:tc'),strict=True):
            y.tcPr.replace(y.tcPr.tcW,deepcopy(x.tcPr.tcW))
        assert canon(a._tbl)==canon(b._tbl)
    assert canon(old.element)==canon(new.element)
    assert {'Request Information','Approvals','Revision History','Tubular and Casing Hardware','Temperature',
            'Fluids','Pre Flush Data','Scavenger Cement Slurry Data','Scavenger Cement Slurry Blend Data',
            'Scavenger Cement Slurry Additives Data','Directional Survey Data','Centralizer Data','Centralizer Placement'}<=set(approved)
    assert ('Spacer Data' in approved)==(system=='Mud System')
    assert ('Spacer Additives Data' in approved)==(system=='Spacer')
    assert ('Spacer Lab Results' in approved)==(system=='Spacer')
    assert approved.count('Test Basic Data')>=2
    with ZipFile(BytesIO(baseline)) as a,ZipFile(BytesIO(candidate)) as b:
        assert a.namelist()==b.namelist()
        assert all(a.read(k)==b.read(k) for k in a.namelist() if k!='word/document.xml')
