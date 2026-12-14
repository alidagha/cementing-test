"""Native preparation gate; real browser blur/download proofs live outside Git."""
import hashlib
import json
from unittest.mock import patch

from tests.hpna03c_compatibility import ux_b1_historical_source
import pytest
import streamlit as st
import test_audit_regressions as audit


CASE = audit.AuditRegressions()


@pytest.fixture
def downloads(monkeypatch):
    """Observe the real native widget; AppTest cannot click a download."""
    calls = []
    native = st.download_button

    def observe(**kwargs):
        calls.append(kwargs)
        return native(**kwargs)

    monkeypatch.setattr(st, "download_button", observe)
    return calls


def prepare(app):
    next(b for b in app.button if b.label == "Prepare project download").click().run()
    CASE.healthy(app)


@pytest.mark.parametrize("job", [*audit.BATCH1_JOBS, 'LNR 4 1/2"'])
def test_prepare_offers_current_inputs_without_marking_them_saved(downloads, job):
    app = CASE.app({"job_type": job})
    app.text_input(key="_w_well_name").set_value("Latest well & چاه").run()
    assert not app.get("download_button")
    assert any("unsaved changes" in w.value for w in app.warning)

    prepare(app)
    offered = downloads[-1]
    saved = json.loads(offered["data"])
    assert saved["well_name"] == saved["doc_control"]["well_name"] == "Latest well & چاه"
    assert saved["job_type"] == job
    from phase_10_procedure import _word_download_filename
    assert offered["file_name"] == _word_download_filename(saved["doc_control"]).removesuffix(".docx") + ".json"
    assert offered["args"] == (offered["data"],)
    assert "_saved_sig" not in app.session_state
    assert any("unsaved changes" in w.value for w in app.warning)
    assert len(app.get("download_button")) == 1
    assert not any(key.startswith("_") for key in saved)
    restored = audit.decode_project(offered["data"].encode(), audit.namespace["deserialize_item"])
    assert restored["well_name"] == "Latest well & چاه"

    # A later ordinary rerun cannot leave an old prepared link on the page.
    app.run()
    CASE.healthy(app)
    assert not app.get("download_button")
    assert "_saved_sig" not in app.session_state


def test_download_receipt_fingerprints_offered_bytes_not_a_newer_snapshot(downloads):
    app = CASE.app({"well_name": "Offered well"})
    prepare(app)
    offered = downloads[-1]
    callback = offered["on_click"]
    receipt = {"_saved_from_upload": True}
    newer = json.dumps({"well_name": "Newer, unsaved well"})
    with patch.object(st, "session_state", receipt), patch.dict(
            callback.__globals__, {"current_project_json": newer}):
        callback(*offered["args"])
    assert receipt["_saved_sig"] == hashlib.md5(offered["data"].encode()).hexdigest()
    assert receipt["_saved_sig"] != hashlib.md5(newer.encode()).hexdigest()
    assert receipt["_saved_at"]
    assert "_saved_from_upload" not in receipt


@pytest.mark.parametrize("job,fields,stem", [
    ('CSG 9 5/8"', {
        "well_location": " South:Pars ",
        "well_name": 'SP/101\\West? چاه',
        "rig_name": '"Rig-28".',
        "proposal_number": "pr#PR #1457",
        "revision_no": "r#R #0",
    }, "CSG 9.625 - South Pars - SP 101 West چاه - Rig-28 - PR #1457 - R #0"),
    ('LNR 4 1/2"', {"well_name": " چاه ۱۰۱ ", "rig_name": "  Rig   9 "}, "LNR 4.5 - چاه ۱۰۱ - Rig 9 - R #0"),
    ('TIE BACK LNR 4 1/2"', {"well_location": " A | B ", "well_name": "  ", "revision_no": ""}, "TIE BACK LNR 4.5 - A B"),
    ('CMT PLUG WITH CT', {'revision_no': ''}, "CMT PLUG WITH CT"),
])
def test_uat20_project_name_matches_word_with_no_word_build(downloads, job, fields, stem, tmp_path):
    from phase_10_procedure import _word_download_filename

    app = CASE.app({"doc_control": {"job_type": job}})
    for key, value in fields.items():
        app.text_input(key="_w_" + key).set_value(value).run()
    prepare(app)
    offered = downloads[-1]
    saved = json.loads(offered["data"])
    word_name = _word_download_filename(saved["doc_control"])
    assert word_name == f"Cementing Program - {stem}.docx"
    print("JSON:", offered["file_name"], "| Word:", word_name)
    (tmp_path / "project.json").write_bytes(offered["data"].encode())
    assert "_compiled_doc_bytes" not in app.session_state
    assert "_saved_sig" not in app.session_state
    assert offered["file_name"] == word_name.removesuffix(".docx") + ".json"
    restored = audit.decode_project(offered["data"].encode(), audit.namespace["deserialize_item"])
    second = CASE.app(restored)
    prepare(second)
    assert downloads[-1]["file_name"] == offered["file_name"]
    assert downloads[-1]["data"] == offered["data"]


# TYPO-01C: fixed accepted-feature references; reverse only six independent
# display fragments. No serializer/state/widget/engineering changes permitted.
TYPO01C_SOURCE_PINS = {'main.py': '1f00f80fa9ebebe5f64915b7e3cae660b8eac231e498a16ed2acaa8ce65e8c00', 'phase_1_doc_control.py': '312aeb789475379376b068d63f57ae459842ac8c04cd1d47493a99c12a7cc2c4', 'phase_2_3_well_data.py': '4bcabc7e18f34483821c19ffb48d7bdf7b3b5cff6f1d6e5ba3d096ea2e587293', 'phase_4_fluids.py': 'bf5e22f30b1f51fd82612f1c37ec3223e6bf79c11b2b3e0bb8c489c9f660a2db'}
TYPO01C_DISPLAY_PAIRS = {'main.py': [(b'st.markdown("Your current inputs are ready. Download below, or close to continue editing.")', b'st.markdown("Download the current project file below, or close this dialog to continue editing.")'), (b'_project_manager_slot.caption("Prepare a download above, then save the file to keep them safe.")', b'_project_manager_slot.caption("Prepare a project download above, then download the file to save your changes.")')], 'phase_1_doc_control.py': [(b'st.markdown("Enter primary operational metadata for the cementing program compliant with NIDC standards.")', b'st.markdown("Enter the operational metadata for the cementing program in accordance with NIDC standards.")'), (b'st.markdown(f"\xe2\x86\xb3 Default for {st.session_state[\'job_type\']}: {materials_db.DEFAULT_HOLE_SIZES.get(st.session_state[\'job_type\'], \'\xe2\x80\x94\')} (your own value is kept once edited)")', b'st.markdown(f"\xe2\x86\xb3 Default for {st.session_state[\'job_type\']}: {materials_db.DEFAULT_HOLE_SIZES.get(st.session_state[\'job_type\'], \'\xe2\x80\x94\')} (your edited value is retained)")')], 'phase_2_3_well_data.py': [(b'st.markdown("**Guide:** Double-click any cell to edit. For **Open Hole Size**, Weight is automatically zeroed and ID serves as Bit Size.")', b'st.markdown("**Guide:** Double-click a cell to edit it. For **Open Hole Size**, Weight is automatically set to zero and ID is used as Bit Size.")')], 'phase_4_fluids.py': [(b'st.markdown("Configure fluid train parameters. **Displacement Fluid density is dynamically referenced from Phase II.**")', b'st.markdown("Configure the fluid sequence. **Displacement Fluid density is sourced from Phase II.**")')]}


def _assert_typo01c_display_source(source, filename):
    from test_round13b_b3_ct_schematic import before_typo02b_display, before_editorial_b3_display
    source = before_typo02b_display(before_editorial_b3_display(source, filename), filename)
    for before, after in TYPO01C_DISPLAY_PAIRS[filename]:
        assert source.count(after) == 1 and source.count(before) == 0
        source = source.replace(after, before, 1)
    assert hashlib.sha256(source).hexdigest() == TYPO01C_SOURCE_PINS[filename]
    return source


def test_typo01c_six_literals_restore_fixed_feature_and_control_identity():
    import ast
    import subprocess
    for filename in TYPO01C_SOURCE_PINS:
        from test_round13b_b3_ct_schematic import before_typo02b_display, before_editorial_b3_display
        source = before_typo02b_display(before_editorial_b3_display(ux_b1_historical_source(filename), filename), filename)
        original = subprocess.check_output([
            "git", "show", "a89abe0f215f153ee3d3d08c0d7a11610e4c736f:" + filename])
        assert _assert_typo01c_display_source(source, filename) == original
        before_calls = [n for n in ast.walk(ast.parse(original)) if isinstance(n, ast.Call)]
        after_calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)]
        assert len(before_calls) == len(after_calls)


@pytest.mark.parametrize("mutation", ["text", "missing", "duplicate", "relocated", "extra", "interpolation"])
def test_typo01c_inverse_rejects_every_unapproved_fragment_mutation(mutation):
    for filename, pairs in TYPO01C_DISPLAY_PAIRS.items():
        from test_round13b_b3_ct_schematic import before_typo02b_display, before_editorial_b3_display
        source = before_typo02b_display(before_editorial_b3_display(ux_b1_historical_source(filename), filename), filename)
        for before, after in pairs:
            bad = {
                "text": source.replace(after, after.replace(b" ", b"  ", 1), 1),
                "missing": source.replace(after, before, 1),
                "duplicate": source + b"\n" + after,
                "relocated": source.replace(after, b"", 1) + b"\n" + after,
                "extra": source + b"\n# unapproved bytes\n",
                "interpolation": source.replace(b"DEFAULT_HOLE_SIZES.get", b"DEFAULT_HOLE_SIZES.pop", 1)
                    if b"DEFAULT_HOLE_SIZES.get" in source else source + b"\nst.button('unapproved')\n",
            }[mutation]
            assert bad != source
            with pytest.raises(AssertionError):
                _assert_typo01c_display_source(bad, filename)
