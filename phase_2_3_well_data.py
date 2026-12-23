# phase_2_3_well_data.py
import streamlit as st
import pandas as pd
import math
from uuid import uuid4
import materials_db
from placement import (hardware_choices, target_descriptions, HOST_DESCRIPTIONS, measured_depth, EXCESS_FIELDS,
                       SUMMARY_VERSION, summary_config_for_job)
from bhct_helper import M_TO_FT, suggest_bhct
from project_state import (fingerprint, WELL_DATA_DEFAULTS, refresh_well_derived,
                           invalidate_document, reconcile_fluid_applicability, hardware_draft_pending)
from project_io import normalize_hardware_text_columns
from input_guard import repair_invalid_inputs
from editor_state import persistent_data_editor
from well_profile import SURVEY_COLUMNS
from engineering_tools import parse_effective_numeric, parse_fractional_size, require_bhsp_density
from cement_chart_model import chart_job_kind, chart_readiness, PORE_FIELD, FRAC_FIELD
import ui_sections

HARDWARE_COLUMNS = ["Description", "MD (m)", "Size (in)", "ID (in)", "Joint (m)", "Weight (ppf)", "Grade", "Collapse (psi)", "Burst (psi)"]
MUD_TYPES = ["WBM", "OBM"]
_MUD_TEXT_INPUTS = (("mud_density", "effective_mud_density"),
                    ("plastic_viscosity", "effective_pv"),
                    ("yield_point", "effective_yp"))

def _seed(widget_key, shadow_key):
    """Send the committed value on every mount, including correction reruns.

    Callbacks commit edits before render. Seeding only an absent key leaves
    nullable controls with a blank frontend default on subsequent remounts.
    """
    st.session_state[widget_key] = st.session_state[shadow_key]

def get_well_data() -> dict:
    """
    Clean Helper/Getter function for Phase X export and external consumers.
    Eliminates redundant state duplication while maintaining full backwards compatibility.
    """
    return {**{field: st.session_state.get(field, default)
               for field, default in WELL_DATA_DEFAULTS.items()},
            **{field: st.session_state.get(field)
               for field in ("effective_mud_density", "effective_pv", "effective_yp")}}


def _commit_well_widget(field):
    """Keep the flat input and export-facing well snapshot in step on blur."""
    if field == "bhsp" and st.session_state["well_auto_fields"].get(field):
        current = st.session_state[field]
        precise = hardware_number(current)
        displayed = (str(math.ceil(precise))
                     if current not in (None, "") and precise is not None else current)
        if st.session_state[f"_w_{field}"] == displayed:
            return  # An unchanged automatic display is not a manual pressure edit.
    st.session_state[field] = st.session_state[f"_w_{field}"]
    if field in ("bhsp",):
        st.session_state["well_auto_fields"][field] = False
    for source, effective in _MUD_TEXT_INPUTS:
        if field == source:
            st.session_state[effective] = parse_effective_numeric(st.session_state[field], default=None)
    st.session_state["well_data"] = get_well_data()
    if field == "mud_type":
        reconcile_fluid_applicability(st.session_state)
    invalidate_document(st.session_state)

def commit_pending_mud_inputs():
    """Commit drafts already received before Streamlit interrupted a callback."""
    state = st.session_state
    for field, _ in _MUD_TEXT_INPUTS:
        widget_key = f"_w_{field}"
        if widget_key in state and state[widget_key] != state.get(field, WELL_DATA_DEFAULTS[field]):
            _commit_well_widget(field)


def _bhct_suggestion():
    """Advisory correlation in feet; only a BHCT regime may be applied."""
    try:
        tvd_m = float(st.session_state.get("geo_tvd"))
        bhst = float(st.session_state.get("bhst"))
        if tvd_m <= 0 or bhst <= 80:
            return None
        suggestion = suggest_bhct(tvd_ft=tvd_m * M_TO_FT, max_rbhest_f=bhst)
        return (tvd_m, suggestion) if suggestion["kind"] == "BHCT" else None
    except (TypeError, ValueError, OverflowError):
        return None


def _apply_bhct_suggestion():
    suggestion = _bhct_suggestion()
    if suggestion is None:
        return
    value = float(max(60, min(400, round(suggestion[1]["temp_degF"]))))
    st.session_state["_w_bhct"] = st.session_state["bhct"] = value
    st.session_state["well_data"] = get_well_data()
    invalidate_document(st.session_state)


def _placement_widget_key(field):
    state = st.session_state
    owner = state.get("_placement_widget_owner")
    if owner is None:
        return None
    load_sig = str(state.get("last_loaded_hash", "default_project"))
    job = fingerprint(state.get("job_type", ""))[:10]
    if field in {name for name, _, _ in EXCESS_FIELDS}:
        revision = state.get("_placement_excess_revision", 0)
        return f"_placement_{field}_{job}_{load_sig}_{owner}_{revision}"
    prefix = {"target_row": "target", "manual_depth_m": "manual_depth",
              "host_row": "host", "chart_excess_mode": "chart_excess_mode"}.get(field)
    return f"_placement_{prefix}_{job}_{load_sig}_{owner}" if prefix is not None else None


def _commit_volume_basis(widget_key, job_type, load_sig):
    state = st.session_state
    if (state.get("job_type"), str(state.get("last_loaded_hash", "default_project"))) != (job_type, load_sig):
        return  # Ignore a late event from another job or loaded project.
    stored = state.get("executive_summary_config")
    config = dict(stored) if stored and stored.get("job_type") == job_type else {"version": SUMMARY_VERSION, "job_type": job_type}
    value = state[widget_key]
    if value is None:
        config.pop("volume_basis", None)
    else:
        config["volume_basis"] = value
    state["executive_summary_config"] = config
    invalidate_document(state)


def _commit_placement(field, widget_key):
    if (widget_key is None or widget_key != _placement_widget_key(field)
            or widget_key not in st.session_state):
        return  # A retired job/load generation cannot commit a late value.
    placement = st.session_state.setdefault("placement_config", {})
    placement.update(job_type=st.session_state.get("job_type", ""), **{field: st.session_state[widget_key]})
    invalidate_document(st.session_state)
    if field == "target_row" and placement[field] == "__manual__":
        placement.setdefault("manual_depth_m", 0.0)  # Existing "not entered" value.


def _commit_schematic(field, widget_key=None, interval=None):
    from copy import deepcopy
    from well_schematic_adapter import additional_drawing_inputs, validate_schematic_config
    config = deepcopy(st.session_state.get("schematic_config", {"version": 1}))
    config.setdefault("version", 1)
    if field == "clear":
        fields = ("plug_bore_sections",) if st.session_state.get("job_type") == "CMT PLUG" else ("squeeze_target_id", "squeeze_wall")
        for name in fields:
            config.pop(name, None)
    elif field == "clear_target":
        config.pop("squeeze_target_id", None)
    else:
        if widget_key not in st.session_state:
            return
        value = st.session_state[widget_key]
        try:
            needed = additional_drawing_inputs(st.session_state)
            if field == "squeeze_target_id":
                if value and value not in needed.get("squeeze_targets", {}):
                    return  # Hardware retired this queued selection callback.
                config[field] = value
            elif field == "plug_bore_sections":
                if interval not in needed.get("plug_bores", []):
                    return
                sections = [section for section in config.get(field, [])
                            if (section["top_md"], section["bottom_md"]) != (interval["top_md"], interval["bottom_md"])]
                if value is not None:
                    sections.append({**interval, "diameter_in": value})
                config[field] = sections
            elif field == "squeeze_wall":
                if needed.get("squeeze_wall_depth") != interval:
                    return
                config.pop(field, None)
                if value is not None:
                    config[field] = {"depth_m": interval, "diameter_in": value}
            validate_schematic_config(config)
        except ValueError as exc:
            st.session_state["_schematic_input_error"] = str(exc)
            return
    if config != st.session_state.get("schematic_config", {}):
        st.session_state["schematic_config"] = config
        invalidate_document(st.session_state)
    st.session_state.pop("_schematic_input_error", None)


def _render_schematic_inputs(load_sig):
    from well_schematic_adapter import additional_drawing_inputs
    try:
        inputs = additional_drawing_inputs(st.session_state)
    except ValueError as exc:
        st.warning(f"Well schematic: {exc}")
        if st.session_state.get("schematic_config"):
            st.button("Clear conflicting schematic drawing data", key="_schematic_clear_conflict",
                      on_click=_commit_schematic, args=("clear",))
        return
    if not inputs:
        return
    ui_sections.section_heading("Well Schematic")
    st.caption("Drawing only; Hardware remains authoritative for calculations.")
    if st.session_state.get("_schematic_input_error"):
        st.warning(st.session_state["_schematic_input_error"])
    config = st.session_state.get("schematic_config", {})
    if "squeeze_targets" in inputs:
        targets = inputs["squeeze_targets"]
        selected = config.get("squeeze_target_id", "")
        choices = ["", *targets]
        if selected and selected not in choices:
            choices.append(selected)
        key = f"_schematic_squeeze_target_{load_sig}"
        st.session_state[key] = selected
        st.selectbox("Squeeze Target for Well Schematic", choices, key=key,
                     format_func=lambda token: "Select the physical target" if not token else
                         targets.get(token, {}).get("label", "Unavailable target — reselect"),
                     on_change=_commit_schematic, args=("squeeze_target_id", key))
    if inputs.get("obsolete_squeeze_target"):
        st.warning("The saved schematic target no longer resolves. Clear it to review the current geometry.")
        st.button("Clear obsolete schematic target", key="_schematic_clear_target",
                  on_click=_commit_schematic, args=("clear_target",))
    for interval in inputs.get("plug_bores", []):
        top, bottom = interval["top_md"], interval["bottom_md"]
        saved = next((section["diameter_in"] for section in config.get("plug_bore_sections", [])
                      if (section["top_md"], section["bottom_md"]) == (top, bottom)), None)
        key = f"_schematic_plug_bore_{fingerprint(interval)[:12]}_{load_sig}"
        st.session_state[key] = saved
        st.number_input(f"Plug bore diameter (in) — {top:g}–{bottom:g} m", min_value=0.0,
                        value=None, key=key, on_change=_commit_schematic,
                        args=("plug_bore_sections", key, interval),
                        help="Actual bore diameter only; this does not create a Casing or Open Hole.")
    if "squeeze_wall_depth" in inputs:
        depth = inputs["squeeze_wall_depth"]
        wall = config.get("squeeze_wall", {})
        key = f"_schematic_squeeze_wall_{fingerprint(depth)[:12]}_{load_sig}"
        st.session_state[key] = wall.get("diameter_in") if wall.get("depth_m") == depth else None
        st.number_input(f"Squeeze wall diameter (in) — {depth:g} m", min_value=0.0,
                        value=None, key=key, on_change=_commit_schematic,
                        args=("squeeze_wall", key, depth),
                        help="Actual wall diameter for the operation marker only; no structural string is inferred.")


def _commit_profile_widget(record, field, key):
    if key not in st.session_state:
        return  # A source switch retired this widget before its queued callback.
    config = st.session_state[record]
    if record == "geothermal_config" and field == "source" and config.get(field) != st.session_state[key]:
        config["value"] = None
        for source_key in ("_w_geothermal_bhst", "_w_geothermal_gradient"):
            st.session_state.pop(source_key, None)
    config[field] = st.session_state[key]
    refresh_well_derived(st.session_state)
    invalidate_document(st.session_state)


def _profile_number(label, record, field, key, **kwargs):
    st.session_state[key] = st.session_state[record].get(field)
    st.number_input(label, value=None, key=key, on_change=_commit_profile_widget,
                    args=(record, field, key), **kwargs)


def _hardware_grade(value):
    return "" if pd.isna(value) else str(value).strip()


def _commit_hardware_grade_only(edited, previous):
    """Project a received Grade edit before navigation can skip the grid render."""
    table = st.session_state.get("hardware_table")
    if not isinstance(table, pd.DataFrame) or len(edited) != len(previous) or len(previous) != len(table):
        return edited
    changed = edited["Grade"].map(_hardware_grade) != table["Grade"].reset_index(drop=True).map(_hardware_grade)
    if not changed.any():
        return edited
    # Keep structural or other field edits in the existing unvalidated draft.
    shape = fingerprint(table.drop(columns="Grade"))
    if any(fingerprint(frame.drop(columns="Grade")) != shape for frame in (previous, edited)):
        return edited

    committed = table.copy(deep=True)
    ct_job = st.session_state.get("job_type") == materials_db.CT_JOB
    for idx in changed[changed].index:
        row = committed.iloc[idx]
        grade = edited.at[idx, "Grade"]
        if not ct_job and row["Description"] != "CT":
            grade = "-" if row["Description"] == "Open Hole Size" else _hardware_grade(grade) or "-"
        committed.at[committed.index[idx], "Grade"] = grade
        edited.at[idx, "Grade"] = grade
    if fingerprint(committed) != fingerprint(table):
        st.session_state["hardware_table"] = committed
        invalidate_document(st.session_state)
    return edited


def _render_well_profile(geometry_slot=None):
    geometry = st.session_state["well_geometry"]
    geothermal = st.session_state["geothermal_config"]
    with geometry_slot if geometry_slot is not None else st.container():
        with ui_sections.section_panel("phase2_geometry", "Well Geometry & Trajectory"):
            st.session_state["_w_geometry_type"] = geometry.get("type")
            ui_sections.subsection_heading("Well Geometry")
            st.selectbox("Well Geometry", ["Vertical", "Directional"], index=None,
                         key="_w_geometry_type", on_change=_commit_profile_widget,
                         args=("well_geometry", "type", "_w_geometry_type"))
            if geometry.get("type") == "Vertical":
                suggestion = _vertical_td_suggestion()
                if suggestion is not None:
                    st.session_state["_w_vertical_td"] = suggestion
                    _commit_profile_widget("well_geometry", "td_m", "_w_vertical_td")
                _profile_number("TD / MD (m)", "well_geometry", "td_m", "_w_vertical_td",
                                min_value=0.0, step=10.0, format="%.1f")
            elif geometry.get("type") == "Directional":
                ui_sections.subsection_heading("Directional Survey")
                st.caption("Start at MD 0; MD must increase in station order.")
                key = f"_survey_editor_{st.session_state.get('last_loaded_hash', 'new')}"
                persistent_data_editor(geometry["survey"], key=key, persist_to=("well_geometry", "survey"),
                                       num_rows="dynamic", hide_index=True,
                                       column_config={c: st.column_config.NumberColumn(
                                           "MD (m)" if c == "MD" else c + " (°)",
                                           format="%.2f", alignment="center") for c in SURVEY_COLUMNS})
            refresh_well_derived(st.session_state)
            ui_sections.subsection_heading("Trajectory Results")
            cols = st.columns(2)
            for col, field, label in zip(cols, ("geo_md", "geo_tvd"), ("MD (m)", "TVD (m)")):
                value = st.session_state[field]
                col.metric(label, "—" if value is None else f"{value:.2f}")
            if geometry.get("type") == "Directional" and not st.session_state["_survey_result"].empty:
                raw = st.session_state["_survey_result"]
                display = raw.assign(**{"DLS (deg/100 m)": raw["DLS (deg/100 m)"] * 0.3048})
                st.dataframe(display, hide_index=True,
                             column_config={column: st.column_config.NumberColumn(
                                 "DLS (deg/100 ft)" if column == "DLS (deg/100 m)" else column + " (m)",
                                 format="%.3f" if column == "DLS (deg/100 m)" else "%.2f", alignment="center")
                                 for column in ("MD", "TVD", "DLS (deg/100 m)", "North", "East", "Horizontal Departure")})
    _profile_number("Surface Temperature (°F)", "geothermal_config", "surface_temp",
                    "_w_surface_temp", step=1.0, format="%.2f")
    st.session_state["_w_temperature_source"] = geothermal.get("source")
    st.selectbox("Temperature Source", ["BHST", "Temperature Gradient"], index=None,
                 key="_w_temperature_source", on_change=_commit_profile_widget,
                 args=("geothermal_config", "source", "_w_temperature_source"))
    source = geothermal.get("source")
    if source == "BHST":
        _profile_number("BHST (°F)", "geothermal_config", "value", "_w_geothermal_bhst",
                        step=1.0, format="%.2f")
        field, label = "geo_gradient", "Gradient (°F/100ft)"
    elif source == "Temperature Gradient":
        _profile_number("Gradient (°F/100ft)", "geothermal_config", "value", "_w_geothermal_gradient",
                        step=0.01, format="%.3f")
        field, label = "bhst", "BHST (°F)"
    else:
        field, label = "bhst", "BHST (°F)"
    refresh_well_derived(st.session_state)
    value = st.session_state[field]
    st.metric(label, "—" if value is None else f"{value:.3f}")
    for issue in st.session_state["_well_profile_issues"]:
        st.warning(issue)


def hardware_number(raw):
    """Keep blank defaults separate from malformed, repairable numeric cells."""
    if raw is None or (pd.api.types.is_scalar(raw) and pd.isna(raw)) or str(raw).strip() in ("", "nan", "None"):
        return 0.0
    if isinstance(raw, bool):
        return None
    try:
        number = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _vertical_td_suggestion():
    geometry = st.session_state.get("well_geometry", {})
    if (geometry.get("type") != "Vertical" or geometry.get("td_m") is not None
            or hardware_draft_pending(st.session_state)):
        return None
    table = st.session_state.get("hardware_table")
    if not isinstance(table, pd.DataFrame):
        return None
    rows = table.loc[table["Description"] == "Open Hole Size"]
    if len(rows) != 1:
        return None
    raw = rows.iloc[0]["MD (m)"]
    scalar = hardware_number(raw)
    if scalar is not None and scalar > 0 and measured_depth(raw) == scalar:
        return scalar
    return None



def render():
    ui_sections.phase_heading("Phase II & III: Well Data")
    
    # 1. Canonical State Initialization (shadow keys — survive navigation)
    auto_fields = st.session_state.setdefault("well_auto_fields", {})
    for field in ("bhsp",):
        # Restored explicit values are manual unless saved provenance says auto.
        auto_fields.setdefault(field, field not in st.session_state)
    defaults = WELL_DATA_DEFAULTS
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val
    bounded = []
    if st.session_state.get("bhct") is not None:
        bounded.append((st.session_state, "bhct", "BHCT (°F)", 60.0, 400.0, False))
    placement = st.session_state.get("placement_config", {})
    if (placement.get("job_type") == st.session_state.get("job_type")
            and placement.get("target_row") == "__manual__"):
        bounded.append((placement, "manual_depth_m", "Measured Target Depth (m MD)", 0.0, None, False))
    if placement.get("job_type") == st.session_state.get("job_type"):
        bounded.extend((placement, field, label, 0.0, None, False)
                       for field, label, _ in EXCESS_FIELDS if placement.get(field) is not None)
    if repair_invalid_inputs(bounded, f"phase2_{st.session_state.get('last_loaded_hash', 'new')}"):
        return
    refresh_well_derived(st.session_state)
    for field in ("bhsp",):
        if auto_fields[field]:
            st.session_state[f"_w_{field}"] = st.session_state[field]
        
    # 2. Hardware Table Initialization
    # FIX (requested, round 2): the previous fix (below-still-applies) stopped
    # the table from refilling itself when the operator cleared it *during* a
    # session. But the very first time a truly new session starts (server
    # process just launched — key not in st.session_state at all yet), this
    # block still ran and seeded the same hardcoded "Previous Casing / 9 5/8 /
    # L-80 / ..." example row every single time. Since a full close-and-restart
    # of the browser/terminal always produces exactly that same fresh session,
    # this literal row reappeared and looked identical to "old data surviving
    # a restart" even though nothing was ever actually persisted to disk (no
    # file I/O exists anywhere in this app — verified). It was simply a
    # built-in starter/example row, recreated identically every fresh launch.
    # Removed: a brand-new session (or a fresh "Start New / Clear All Data")
    # now starts with a genuinely empty table. Loading a saved project is
    # unaffected — this initializer only runs when the key is fully absent,
    # and the project-load path in main.py restores hardware_table directly
    # from the JSON before this ever gets a chance to run.
    if "hardware_table" not in st.session_state or not isinstance(st.session_state["hardware_table"], pd.DataFrame):
        st.session_state["hardware_table"] = pd.DataFrame(columns=HARDWARE_COLUMNS)
    
    # TextColumn input must be normalized before the editor is mounted.
    normalize_hardware_text_columns(st.session_state["hardware_table"])
    normalize_hardware_text_columns(st.session_state.get("hardware_editor_draft"))

    numeric_columns = ("ID (in)", "Joint (m)", "Weight (ppf)", "Collapse (psi)", "Burst (psi)")
    if st.session_state.get("job_type") != materials_db.CT_JOB:
        for table in (st.session_state["hardware_table"], st.session_state.get("hardware_editor_draft")):
            if not isinstance(table, pd.DataFrame):
                continue
            for field in numeric_columns:
                table[field] = pd.Series([
                    raw if desc == "CT" or hardware_number(raw) is None else hardware_number(raw)
                    for raw, desc in zip(table[field], table["Description"])
                ], index=table.index, dtype=object)

    section_slots = [st.container() for _ in range(8)]
    # --- SECTION 1: TUBULAR AND CASING HARDWARE ---
    with section_slots[0], ui_sections.section_panel("phase2_hardware", "Tubular & Casing Hardware"):
        st.markdown("Double-click a cell to edit. For Open Hole Size, Weight is set to zero and ID equals Bit Size.")
    
        # Hold unfinished grid rows separately: an MD entered before Description
        # is a real operator edit, but must not become a hardware/export row yet.
        hardware_draft = st.session_state.get("hardware_editor_draft")
        editor_data = (hardware_draft if isinstance(hardware_draft, pd.DataFrame)
                       else st.session_state["hardware_table"])
        # Grade uses a text cell, including legacy numeric-grade drafts.
        editor_data = editor_data.assign(Grade=pd.Series(
            (None if pd.isna(value) else str(value) for value in editor_data["Grade"]),
            index=editor_data.index, dtype=object,
        ))
        hardware_revision_key = "_editor_hardware_revision"
        editor_key = f"_editor_hardware_{st.session_state.get(hardware_revision_key, 0)}"
        # A malformed restored cell needs a text editor until explicitly repaired.
        # Keep that column type stable while this widget/source remains mounted.
        source = (st.session_state.get(f"_editor_source_{editor_key}", editor_data)
                  if editor_key in st.session_state else editor_data)
        text_columns = [field for field in numeric_columns
                        if any(hardware_number(raw) is None for raw in source[field])]
        if text_columns:
            editor_data = editor_data.copy(deep=True)
            for field in text_columns:
                editor_data[field] = editor_data[field].map(lambda raw: None if pd.isna(raw) else str(raw))
        edited_df = persistent_data_editor(
            editor_data,
            persist_to=("hardware_editor_draft", None),
            normalize=_commit_hardware_grade_only,
            column_config={
                "Description": st.column_config.SelectboxColumn(
                    "Description",
                    options=[name for name in materials_db.HARDWARE_DESCRIPTIONS
                             if name != "Tubing" or source["Description"].eq("Tubing").any()]
                            + (["CT"] if st.session_state.get("job_type") == materials_db.CT_JOB else []),
                    default="Casing",
                    required=True,
                    width="medium"
                ),
                "MD (m)": st.column_config.TextColumn(
                    "MD (m)",
                    help="Single depth (e.g. 3927.0) or interval (e.g. 1200.0-2816.0)",
                    default="0.0",
                    required=True,
                    alignment="center"
                ),
                "Size (in)": st.column_config.TextColumn(
                    "Size (in)",
                    help="e.g. 20, 13 3/8, 9 5/8, 7, 5",
                    default="",
                    required=False,
                    alignment="center"
                ),
                "ID (in)": st.column_config.NumberColumn(
                    "ID (in)",
                    help="Inner Diameter with 3 decimal places (e.g. 8.535)",
                    format="%.3f",
                    step=0.001,
                    default=0.000,
                    required=False,
                    alignment="center"
                ),
                "Joint (m)": st.column_config.NumberColumn(
                    "Joint (m)",
                    help="Joint / single-pipe length in meters (e.g. 12.2). 0 for Open Hole.",
                    format="%.1f",
                    step=0.1,
                    default=None if st.session_state.get("job_type") == materials_db.CT_JOB else 12.2,
                    required=False,
                    alignment="center"
                ),
                "Weight (ppf)": st.column_config.NumberColumn(
                    "Weight (ppf)",
                    help="Linear weight in lb/ft (0 for Open Hole)",
                    format="%.1f",
                    step=0.5,
                    default=0.0,
                    required=False,
                    alignment="center"
                ),
                "Grade": st.column_config.TextColumn(
                    "Grade",
                    default="-",
                    required=False
                ),
                "Collapse (psi)": st.column_config.NumberColumn(
                    "Collapse (psi)",
                    help="Collapse rating in psi (0 / blank for Open Hole)",
                    format="%.0f",
                    step=10.0,
                    default=0.0,
                    required=False,
                    alignment="center"
                ),
                "Burst (psi)": st.column_config.NumberColumn(
                    "Burst (psi)",
                    help="Burst rating in psi (0 / blank for Open Hole)",
                    format="%.0f",
                    step=10.0,
                    default=0.0,
                    required=False,
                    alignment="center"
                ),
                **{field: st.column_config.TextColumn(field, help="Correct the unreadable numeric cell.", alignment="center")
                     for field in text_columns}
            },
            num_rows="dynamic",
            key=editor_key,
            width='stretch'
        )

        pending_rows = edited_df.copy(deep=True)
        pending_rows["Grade"] = pending_rows["Grade"].astype(object)
        cleaned_rows = []
        dimension_warnings = []
        corrected_hardware = False
        incomplete_hardware = False
    
        for idx, row in edited_df.iterrows():
            desc = str(row.get("Description") or "").strip()
            if not desc or desc in ["None", "nan"]:
                if st.session_state.get("job_type") == materials_db.CT_JOB:
                    cleaned_rows.append(row.to_dict())
                incomplete_hardware = True
                continue
            if desc == "CT" or st.session_state.get("job_type") == materials_db.CT_JOB:
                # Retained CT rows keep their edited values across job switches too.
                # The CT schematic projection validates supplied geometry without repairs.
                cleaned_rows.append(row.to_dict())
                continue

            numbers = {field: hardware_number(row.get(field)) for field in numeric_columns}
            invalid = [field for field, number in numbers.items() if number is None]
            if invalid:
                for field in invalid:
                    dimension_warnings.append(f"Row {idx+1} ({desc}): {field} is not a finite number; correct the cell.")
                incomplete_hardware = True
                invalidate_document(st.session_state)
                continue
            id_val, joint_val, wt_val, collapse_val, burst_val = (numbers[field] for field in numeric_columns)
            grade_clean = _hardware_grade(row.get("Grade")) or "-"
            size_str = str(row.get("Size (in)") or "").strip()
        
            # Guardrail: Check ID vs OD
            if desc != "Open Hole Size" and size_str:
                od_val = parse_fractional_size(size_str)
                if od_val > 0.0 and id_val is not None and id_val >= od_val:
                    dimension_warnings.append(f"Row {idx+1} ({desc}): ID ({id_val}\") is equal to or larger than Size ({size_str}\").")
        
            # Open hole specific rules
            if desc == "Open Hole Size":
                if (joint_val != 0.0 or wt_val != 0.0 or grade_clean != "-"
                        or collapse_val != 0.0 or burst_val != 0.0):
                    corrected_hardware = True
                    for column in ("Joint (m)", "Weight (ppf)", "Collapse (psi)", "Burst (psi)"):
                        pending_rows.at[idx, column] = 0.0
                    pending_rows.at[idx, "Grade"] = "-"
                wt_val = 0.0
                grade_clean = "-"
                joint_val = 0.0
                collapse_val = 0.0
                burst_val = 0.0
            
            raw_depth = row.get("MD (m)")
            cleaned_rows.append({
                "Description": desc,
                # A blank depth in an older, unfinished row is still blank. It
                # must not turn into an invented zero when this phase first opens.
                "MD (m)": "" if raw_depth is None or pd.isna(raw_depth) else str(raw_depth),
                "Size (in)": size_str,
                "ID (in)": id_val,
                "Joint (m)": joint_val,
                "Weight (ppf)": wt_val,
                "Grade": grade_clean,
                "Collapse (psi)": collapse_val,
                "Burst (psi)": burst_val
            })
        
        st.session_state["hardware_table"] = pd.DataFrame(cleaned_rows, columns=HARDWARE_COLUMNS)
        if incomplete_hardware:
            st.session_state["hardware_editor_draft"] = pending_rows
        else:
            st.session_state.pop("hardware_editor_draft", None)
        if corrected_hardware:
            # Reflect enforced Open Hole zeroes in the editor itself. Ordinary
            # edits retain the same widget identity and remain visible immediately.
            st.session_state[hardware_revision_key] = st.session_state.get(hardware_revision_key, 0) + 1
            st.rerun()

        for warn in dimension_warnings:
            st.warning(f"**Tubular Geometry:** {warn}")

    with section_slots[2], ui_sections.section_panel("phase2_placement", "Cement Placement"):
        job_type = st.session_state.get("job_type", "")
        placement = st.session_state.setdefault("placement_config", {})
        if placement.get("job_type") != job_type:
            placement.clear()
            placement["job_type"] = job_type
            st.session_state["_placement_excess_revision"] = st.session_state.get("_placement_excess_revision", 0) + 1
        load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))
        summary = summary_config_for_job(st.session_state.get("executive_summary_config"), job_type, [])
        basis_key = f"_summary_volume_basis_{fingerprint(job_type)[:10]}_{load_sig}"
        st.session_state[basis_key] = summary.get("volume_basis")
        st.selectbox("Volume Basis", ["client_request", "excess"], index=None,
                     format_func=lambda value: "Client Request" if value == "client_request" else "Actual Calculation",
                     key=basis_key, on_change=_commit_volume_basis, args=(basis_key, job_type, load_sig))
        if "_placement_widget_owner" not in st.session_state:
            st.session_state["_placement_widget_owner"] = uuid4().hex
        choice_key = _placement_widget_key("target_row")
        if job_type == materials_db.CT_JOB:
            from placement import ct_setting_depth
            try:
                st.caption(f"CT Setting Depth / RIH / circulation / Main Plug Bottom: {ct_setting_depth(st.session_state['hardware_table']):g} m MD")
            except ValueError as exc:
                st.warning(str(exc))
        else:
            targets = hardware_choices(st.session_state["hardware_table"], target_descriptions(job_type))
            options = ["", *targets, "__manual__"]
            selected = placement.get("target_row", "")
            selected = selected if selected in options else ""
            placement["target_row"] = st.selectbox(
                "Target Depth Source",
                options,
                index=options.index(selected),
                format_func=lambda token: ("Select a hardware row or enter a measured depth" if not token
                                           else "Enter measured depth manually" if token == "__manual__"
                                           else targets[token]["label"]),
                key=choice_key,
                on_change=_commit_placement, args=("target_row", choice_key),
                help="Choose the actual target row for this job. Changing its MD invalidates the previous selection."
            )
            if placement["target_row"] == "__manual__":
                manual_key = _placement_widget_key("manual_depth_m")
                placement["manual_depth_m"] = st.number_input(
                    "Measured Target Depth (m MD)", min_value=0.0, step=1.0,
                    value=float(placement.get("manual_depth_m") or 0.0),
                    key=manual_key, on_change=_commit_placement, args=("manual_depth_m", manual_key),
                    help="0 means not entered; only a measured job-specific depth is printed."
                )
        if "TIE BACK" in job_type.upper():
            hosts = hardware_choices(st.session_state["hardware_table"], HOST_DESCRIPTIONS)
            host_options = ["", *hosts]
            host = placement.get("host_row", "")
            host = host if host in host_options else ""
            host_key = _placement_widget_key("host_row")
            placement["host_row"] = st.selectbox(
                "Tie Back Host", host_options,
                index=host_options.index(host),
                format_func=lambda token: hosts[token]["label"] if token else "Select the actual host",
                key=host_key, on_change=_commit_placement, args=("host_row", host_key)
            )
        from pumping_simulation import trajectory_coverage_advisory
        try:
            coverage = trajectory_coverage_advisory(st.session_state)
        except ValueError as exc:
            st.warning(f"Pumping Simulation geometry check unavailable. {exc}")
        else:
            if coverage:
                st.warning(f"Pumping Simulation — Phase II & III: {coverage}")
        with section_slots[3]:
            if job_type == materials_db.CT_JOB:
                ui_sections.section_heading("Well Schematic")
                from well_schematic_adapter import prepare_schematic, source_signature
                try:
                    presentation = prepare_schematic(st.session_state)
                    signature = source_signature(st.session_state)
                    if st.session_state.get("_well_schematic_source") != signature:
                        invalidate_document(st.session_state)
                    st.session_state["_well_schematic_source"] = signature
                    if not presentation["available"]:
                        st.info(presentation["message"])
                        st.caption("; ".join(presentation["missing_geometry"]))
                    elif st.button("Preview Well Schematic", key="_ct_schematic_preview"):
                        from well_report import render_schematic_png
                        st.image(render_schematic_png(presentation))
                except ValueError as exc:
                    st.session_state.pop("_well_schematic_source", None)
                    invalidate_document(st.session_state)
                    st.warning(str(exc))
            else:
                _render_schematic_inputs(load_sig)
        for (field, label, _), column in zip(EXCESS_FIELDS, st.columns(2)):
            with column:
                widget_key = _placement_widget_key(field)
                st.session_state[widget_key] = placement.get(field)
                placement[field] = st.number_input(
                    label.replace(" %", " (%)"), min_value=0.0, step=0.1, value=None,
                    key=widget_key, on_change=_commit_placement, args=(field, widget_key),
                    help="Enter percentage points (25 means 25%). Leave blank if not supplied."
                )
        if job_type in materials_db.JOB_TYPES and chart_job_kind(job_type) is not None:
            widget_key = _placement_widget_key("chart_excess_mode")
            st.session_state[widget_key] = placement.get("chart_excess_mode")
            st.selectbox("Chart Capacity Excess Mode", ["apply", "ignore"], index=None,
                         format_func=lambda value: "Apply Excess" if value == "apply" else "Ignore Excess",
                         key=widget_key, on_change=_commit_placement, args=("chart_excess_mode", widget_key),
                         help="Choose explicitly. Annular capacity and modelled cement placement use this mode.")
        if job_type != materials_db.CT_JOB and placement["target_row"] == "__manual__" and measured_depth(placement.get("manual_depth_m")) is None:
            st.warning("Enter the actual target depth before citing it in the executive summary.")

    
    # --- SECTION 2: DRILLING FLUID DATA ---
    with section_slots[4], ui_sections.section_panel("phase2_drilling_fluid", "Drilling Fluid"):
    
        col_m1, col_m2, col_m3, col_m4 = st.columns(4)
        with col_m1:
            _seed("_w_mud_type", "mud_type")
            if st.session_state["_w_mud_type"] not in MUD_TYPES:
                st.session_state["_w_mud_type"] = MUD_TYPES[0]
            st.selectbox("Mud Type", MUD_TYPES, key="_w_mud_type", on_change=_commit_well_widget, args=("mud_type",))
            st.session_state["mud_type"] = st.session_state["_w_mud_type"]
        
        with col_m2:
            st.text_input(
                "Mud Weight (pcf)", 
                value=st.session_state["mud_density"], key="_w_mud_density", on_change=_commit_well_widget, args=("mud_density",),
                help="Single density (e.g. 82.0) or range (e.g. 80-82)"
            )
            # General density keeps its mean; only automatic BHSP uses the upper end.
            _eff_md = parse_effective_numeric(st.session_state["mud_density"], default=None)
            if _eff_md is not None and any(c in st.session_state["mud_density"] for c in "-/"):
                is_range = any(c in st.session_state["mud_density"] for c in "-/")
                density_caption = f"↳ Effective Mud Weight: **{_eff_md:.1f} pcf**" + (" (range mean)" if is_range else "")
                if is_range:
                    try:
                        bhsp_density = require_bhsp_density(st.session_state["mud_density"])
                    except ValueError:
                        pass  # Invalid ranges have no valid BHSP basis to display.
                    else:
                        density_caption += f"; BHSP Density Basis: **{bhsp_density:.1f} pcf** (upper end)"
                st.markdown(density_caption)
        
        with col_m3:
            st.text_input(
                "Plastic Viscosity (cP)", 
                value=st.session_state["plastic_viscosity"], key="_w_plastic_viscosity", on_change=_commit_well_widget, args=("plastic_viscosity",),
                help="e.g. 45 or 45-50"
            )
            _eff_pv = parse_effective_numeric(st.session_state["plastic_viscosity"], default=None)
            if _eff_pv is not None and any(c in st.session_state["plastic_viscosity"] for c in "-/"):
                st.markdown(f"↳ Effective: **{_eff_pv:.1f} cP**" + (" (range mean)" if any(c in st.session_state["plastic_viscosity"] for c in "-/") else ""))
        
        with col_m4:
            st.text_input(
                "Yield Point (lb/100ft²)", 
                value=st.session_state["yield_point"], key="_w_yield_point", on_change=_commit_well_widget, args=("yield_point",),
                help="e.g. 15 or 10-20"
            )
            _eff_yp = parse_effective_numeric(st.session_state["yield_point"], default=None)
            if _eff_yp is not None and any(c in st.session_state["yield_point"] for c in "-/"):
                st.markdown(f"↳ Effective: **{_eff_yp:.1f} lb/100ft²**" + (" (range mean)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))

        # Clean bridge for mathematical models downstream
        st.session_state["effective_mud_density"] = parse_effective_numeric(st.session_state["mud_density"], default=None)
        st.session_state["effective_pv"] = parse_effective_numeric(st.session_state["plastic_viscosity"], default=None)
        st.session_state["effective_yp"] = parse_effective_numeric(st.session_state["yield_point"], default=None)

        with section_slots[6], ui_sections.section_panel("phase2_formation", "Formation Pressure & BHSP"):
            if job_type in materials_db.JOB_TYPES and chart_job_kind(job_type) is not None:
                from formation_pressure_ui import render_formation_inputs
                render_formation_inputs(st.session_state, _commit_well_widget, compact=True)
            formation_panel = st.container()

    
    # --- SECTION 3: GEOTHERMAL TEMPERATURE PROFILE ---
    with section_slots[5], ui_sections.section_panel("phase2_geothermal", "Geothermal Profile"):
        _render_well_profile(section_slots[1])
        with st.container():
            _seed("_w_bhct", "bhct")
            st.number_input("BHCT (°F)", value=None, min_value=60.0, max_value=400.0,
                            step=5.0, key="_w_bhct", on_change=_commit_well_widget, args=("bhct",),
                            help="Shared well circulating temperature for every fluid and slurry.")
            suggestion = _bhct_suggestion()
            if suggestion is not None:
                tvd_m, result = suggestion
                raw = round(result["temp_degF"])
                applied = max(60, min(400, raw))
                clamp = " (clamped to 60–400 °F)" if raw != applied else ""
                st.caption(f"Suggested BHCT ≈ {raw} °F{clamp} — i-Handbook/API 10B, TVD {tvd_m * M_TO_FT:,.0f} ft.")
                st.button(f"Apply {applied} °F", key="_apply_well_bhct", on_click=_apply_bhct_suggestion,
                          help="Explicitly apply the advisory estimate to the single well BHCT input.")
            if (st.session_state["bhct"] is not None and st.session_state["bhst"] is not None
                    and st.session_state["bhct"] > st.session_state["bhst"]):
                st.error("BHCT cannot exceed BHST; correct the well temperature before Lab review.")
        with formation_panel:
            _seed("_w_bhsp", "bhsp")
            precise_pressure = hardware_number(st.session_state["bhsp"])
            if auto_fields["bhsp"] and st.session_state["bhsp"] not in (None, "") and precise_pressure is not None:
                st.session_state["_w_bhsp"] = str(math.ceil(precise_pressure))
            st.text_input("BHSP (psi)", key="_w_bhsp", on_change=_commit_well_widget, args=("bhsp",),
                          help="Automatic pressure uses canonical TVD and the upper Mud Weight range value. A manual entry remains authoritative.")
        if st.session_state["bhst"] is not None and st.session_state["bhst"] < 80:
            st.warning("⚠ **Thermal Alert:** BHST appears unusually low for deep well operations.")

        st.session_state["well_data"] = get_well_data()

        from formation_pressure_ui import render_static_security
        with section_slots[7], ui_sections.section_panel("phase2_security", "Static Well Security"):
            render_static_security(st.session_state, compact=True)
