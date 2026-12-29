# phase_4_fluids.py
import streamlit as st
from typing import Dict, Any
import materials_db
from project_state import (purge_inactive_slurries, invalidate_document,
                           available_fluid_types, reconcile_fluid_applicability, refresh_fluids,
                           refresh_mud_system_spacer)
from standalone_spacer import mud_system_spacer_density, spacer_system
from formation_pressure_ui import render_static_security
from input_guard import repair_invalid_inputs
from engineering_tools import parse_effective_numeric, require_fluid_density, require_positive_pump_rate, format_to_hr_mm, require_preflush_material_name

# Strict API & Well Execution Sequence for Fluid Train Sorting
HYDRAULIC_EXECUTION_ORDER = materials_db.HYDRAULIC_EXECUTION_ORDER
_DISPLACEMENT = "Displacement Fluid"
_DISPLACEMENT_INPUTS = (("volume", "vol_Displacement Fluid", 0.0),
                        ("pump_rate", "rate_Displacement Fluid", ""))


def _displacement_context(state):
    return state.get("last_loaded_hash"), state.get("job_type")

def _commit_fluid_selection(fluid, key):
    cfg = st.session_state["fluids_config"]
    selected = set(cfg["active"])
    if st.session_state[key] and fluid in available_fluid_types(st.session_state):
        selected.add(fluid)
    else:
        selected.discard(fluid)
    cfg["active"] = [name for name in HYDRAULIC_EXECUTION_ORDER if name in selected]
    reconcile_fluid_applicability(st.session_state)
    purge_inactive_slurries(st.session_state, cfg["active"])
    invalidate_document(st.session_state)


def build_fluid_record(
    name: str,
    material_name: str,
    volume: float,
    density_str: str,
    effective_density: float,
    pump_rate_str: str,
    min_rate: float,
    duration_min: float,
    duration_str: str,
    cumul_time_min: float,
    cumul_time_str: str
) -> Dict[str, Any]:
    """Standardized factory ensuring strict type safety for downstream consumers (Phases 5, 6, 7, 10)."""
    return {
        "name": str(name),
        "material_name": "" if material_name is None else str(material_name),
        "volume": float(volume),
        "density": str(density_str),
        "effective_density": float(effective_density),
        "pump_rate": str(pump_rate_str),
        "min_rate": float(min_rate),
        "duration_min": float(duration_min),
        "duration_str": str(duration_str),
        "cumul_time_min": float(cumul_time_min),
        "cumul_time_str": str(cumul_time_str)
    }


def _commit_fluid_widget(fluid: str, field: str, widget_key: str) -> None:
    """Commit the last edit before a phase switch skips this phase's render.

    Streamlit runs widget callbacks before rerouting. Without this callback a
    text field blurred by a navigation click is removed before render() can
    copy its new value from the widget into the project's fluid parameters.
    """
    value = st.session_state[widget_key]
    config = st.session_state.get("fluids_config", {})
    if fluid not in config.get("active", []):
        return
    if fluid == "Spacer" and field in ("material_name", "density") and spacer_system(st.session_state) == "Mud System":
        return
    displacement_input = fluid == _DISPLACEMENT and field in ("volume", "pump_rate")
    if displacement_input and st.session_state.get("_phase4_displacement_owner") != _displacement_context(st.session_state):
        return
    if config.get("params", {}).get(fluid, {}).get(field) != value:
        if displacement_input:
            st.session_state["_phase4_displacement_changed"] = True
        invalidate_document(st.session_state)
    config.setdefault("params", {}).setdefault(fluid, {})[field] = value
    if st.session_state.get("job_type") == materials_db.CT_JOB and fluid == "Main":
        st.session_state.pop("cement_note_Main", None)

    # This is the already-rendered record used by the following phase. Phase
    # IV recalculates durations and cumulative time when it renders again.
    record = st.session_state.get("fluid_data", {}).get(fluid)
    if isinstance(record, dict):
        record[field] = "" if field == "material_name" and value is None else value
        if field == "density":
            if fluid in ("Diesel", "Spacer"):
                try:
                    record["effective_density"] = require_fluid_density(fluid, value)
                except ValueError:
                    record["effective_density"] = 0.0
            else:
                record["effective_density"] = parse_effective_numeric(value, default=0.0)


def commit_pending_displacement_inputs():
    """Recover received Phase IV drafts before navigation can unmount them."""
    state = st.session_state
    config = state.get("fluids_config", {})
    owned = state.get("_phase4_displacement_owner") == _displacement_context(state)
    if owned and _DISPLACEMENT in config.get("active", []):
        params = config.get("params", {}).get(_DISPLACEMENT, {})
        for field, key, default in _DISPLACEMENT_INPUTS:
            current = params.get(field, default)
            shown = str(current) if field == "pump_rate" else current
            if key in state and state[key] != shown:
                _commit_fluid_widget(_DISPLACEMENT, field, key)
        if state.get("_phase4_displacement_changed"):
            try:
                refresh_fluids(state)
            except ValueError:
                # Keep the raw draft. Dependent calculation admission validates it again.
                pass
    state.pop("_phase4_displacement_changed", None)
    if state.get("_app_mode_key") != "phase4":
        state.pop("_phase4_displacement_owner", None)


def _commit_preflush_name(widget_key: str, selector: bool = False) -> None:
    value = st.session_state[widget_key]
    name = "" if selector and value == "Custom" else value
    config = st.session_state["fluids_config"]
    params = config["params"]["Pre Flush"]
    if params.get("material_name") != name and "Pre Flush" in config.get("active", []):
        invalidate_document(st.session_state)
    params["material_name"] = name


def render_preflush_material_name(*, title_case=False) -> None:
    """Both phases edit the same canonical name; selector mode is transient."""
    params = st.session_state["fluids_config"].setdefault("params", {}).setdefault("Pre Flush", {})
    name = params.setdefault("material_name", materials_db.DEFAULT_MATERIAL_NAMES["Pre Flush"])
    options = materials_db.PREFLUSH_MATERIAL_NAMES
    mode = name if name in options[:-1] else "Custom"
    choice_key, text_key = "_w_preflush_name_choice", "_w_preflush_name_custom"
    # Callbacks commit before rerouting; seed from canonical state before mount.
    st.session_state[choice_key] = mode
    st.selectbox("Material Name" if title_case else "Material name", options, key=choice_key,
                 on_change=_commit_preflush_name, args=(choice_key, True))
    if mode == "Custom":
        st.session_state[text_key] = name if isinstance(name, str) and name != "Custom" else ""
        st.text_input("Custom Material Name" if title_case else "Custom material name", key=text_key,
                      on_change=_commit_preflush_name, args=(text_key,))
    try:
        require_preflush_material_name(name)
    except ValueError as exc:
        st.warning(str(exc))


import ui_sections

def render():
    ui_sections.phase_heading("Phase IV: Fluids Sequence")

    # 1. Dynamic Reference to Phase II Drilling Fluid Data (Live Sync)
    # BUG-31 (residual): an unset Phase II mud density used to DISPLAY here
    # as "80.0 pcf" — a fabricated number that looked like entered data. The
    # export path already rejects an empty mud density (phase status +
    # require_positive_density); the screen no longer pretends one exists.
    _raw_mud_density = st.session_state.get("mud_density")
    _mud_density_set = _raw_mud_density is not None and str(_raw_mud_density).strip() not in ("", "nan", "None")
    live_mud_density_display = str(_raw_mud_density).strip() if _mud_density_set else ""
    live_effective_mud_density = (float(st.session_state.get("effective_mud_density") or 0.0)
                                  if _mud_density_set else 0.0)

    # 2. Canonical State Initialization
    if "fluids_config" not in st.session_state:
        st.session_state["fluids_config"] = {
            "active": ["Displacement Fluid"],
            "params": {
                f: {
                    "volume": 0.0,
                    "density": "",
                    "pump_rate": ""
                } for f in materials_db.FLUID_TYPES if f != "Displacement Fluid"
            }
        }
    
    cfg = st.session_state["fluids_config"]
    reconcile_fluid_applicability(st.session_state)
    if "params" not in cfg:
        cfg["params"] = {}
    # Earlier project files kept the fluid train in fluid_data and did not
    # always include a params entry for every active fluid. Restore only the
    # missing fields before bounded widgets or defaults can overwrite them.
    legacy_fluids = st.session_state.get("fluid_data", {})
    if isinstance(legacy_fluids, dict):
        for fluid in cfg.get("active", []):
            legacy = legacy_fluids.get(fluid)
            if not isinstance(legacy, dict):
                continue
            params = cfg["params"].setdefault(fluid, {})
            if isinstance(params, dict):
                fields = ("volume", "density", "pump_rate", "material_name")
                if fluid == "Spacer" and spacer_system(st.session_state) == "Mud System":
                    fields = ("volume", "pump_rate")  # Projected Mud properties cannot seed the conventional draft.
                for field in fields:
                    if field not in params and field in legacy:
                        params[field] = legacy[field]
    bounded = []
    for fluid in cfg.get("active", []):
        params = cfg["params"].get(fluid, {})
        if isinstance(params, dict) and "volume" in params:
            bounded.append((params, "volume", f"Volume (bbl) - {fluid}", 0.0, None, False))
    if repair_invalid_inputs(bounded, f"phase4_{st.session_state.get('last_loaded_hash', 'new')}"):
        return

    # 3. Fluid Selection Checklist with SSOT Reconcile
    with ui_sections.section_panel("phase4_fluid_selection", "Fluid Selection"):
        cols = st.columns(5)
        selected_fluids = []
        active_set = set(cfg.get("active", []))
    
        for i, fluid in enumerate(available_fluid_types(st.session_state)):
            col = cols[i % 5]
            chk_key = f"chk_fluid_{fluid}"
        
            # Automatically initialized from SSOT (cfg['active']) upon first load or clean-slate restore
            if chk_key not in st.session_state:
                st.session_state[chk_key] = fluid in active_set
            
            checked = col.checkbox("Pre-flush" if fluid == "Pre Flush" else fluid, key=chk_key, on_change=_commit_fluid_selection, args=(fluid, chk_key))
            if checked:
                selected_fluids.append(fluid)
            
        # Strict Hydraulic Sort: Order selected fluids according to well physics
        active_fluids_list = sorted(
            selected_fluids,
            key=lambda x: HYDRAULIC_EXECUTION_ORDER.index(x) if x in HYDRAULIC_EXECUTION_ORDER else 999
        )
    
        cfg["active"] = active_fluids_list
        if _DISPLACEMENT not in active_fluids_list:
            st.session_state.pop("_phase4_displacement_owner", None)
        purge_inactive_slurries(st.session_state, active_fluids_list)
        st.session_state["active_fluids"] = {f: (f in active_fluids_list) for f in materials_db.FLUID_TYPES}
        inactive_drafts = st.session_state.get("inactive_slurry_drafts", {})
        if inactive_drafts:
            names = ", ".join(sorted(inactive_drafts))
            st.info(f"Saved inactive slurry drafts: {names}. Re-select to restore; review Phase VII lab results before Word export.")

    # 4. Operational Parameters
    ui_sections.section_heading("Pumping Parameters")
    
    if not active_fluids_list:
        st.warning("Select at least one fluid to continue.")
        st.session_state["total_pump_time_min"] = 0.0
        st.session_state["total_pump_time_hhmm"] = "00:00"
        st.session_state["fluid_data"] = {}
        
        # Clean-up all downstream caches if fluid train is empty
        # FIX (requested): the same orphaned-state class this whole block
        # exists to prevent was still open for Spacer — spacer_dfs[name] and
        # its entry in spacer_initialized_names (both owned by
        # phase_6_spacer.py) were never cleared when a spacer type was
        # deselected here, unlike the slurry keys above.
        all_spacers = ["Spacer"]  # Operational sibling drafts are retained, never consumed.
        for sp in all_spacers:
            st.session_state.get("spacer_dfs", {}).pop(sp, None)
            if sp in st.session_state.get("spacer_initialized_names", []):
                st.session_state["spacer_initialized_names"].remove(sp)

        # FIX (requested): same class of bug again, for Pre Flush specifically
        # this time — preflush_calc (the dict build_master_context() reads
        # straight into the exported Word doc's "Pre Flush Data" section) was
        # only ever reset to None inside phase_6_spacer.py's own render(), so
        # deselecting "Pre Flush" here had no effect on it unless the user
        # happened to revisit Phase VI afterward. Since the template has no
        # {% if %} gating this section on has_preflush, a stale preflush_calc
        # left over from before a deselect would keep silently appearing in
        # every exported document. Resetting it here the moment "Pre Flush"
        # leaves active_fluids_list closes that gap regardless of navigation.
        st.session_state["preflush_calc"] = None
        with ui_sections.section_panel("phase4_static_security", "Static Well Security"):
            render_static_security(st.session_state, compact=True)
        return

    cumulative_time_min = 0.0
    cumulative_time_valid = True
    fluid_data_payload = {}

    # Iterates strictly in sorted hydraulic execution order
    for stage_number, fluid in enumerate(active_fluids_list, start=1):
        stage_label = "Pre-flush" if fluid == "Pre Flush" else fluid
        if fluid == "Spacer" and spacer_system(st.session_state) == "Mud System":
            stage_label += " — Mud System"
        ui_sections.subsection_heading(f"{stage_number}. {stage_label}")
        
        if fluid == "Displacement Fluid":
            p = cfg["params"].setdefault(fluid, {"volume": 0.0, "pump_rate": ""})
            st.session_state["_phase4_displacement_owner"] = _displacement_context(st.session_state)
            disp_density_text = live_mud_density_display
            disp_effective_density = live_effective_mud_density
        else:
            p = cfg["params"].setdefault(
                fluid,
                {
                    "volume": 0.0,
                    "density": "",
                    "pump_rate": ""
                }
            )
            disp_density_text = str(p.get("density", ""))

        mud_spacer = fluid == "Spacer" and spacer_system(st.session_state) == "Mud System"
        if mud_spacer:
            try:
                mud_spacer_density = mud_system_spacer_density(st.session_state)
            except ValueError:
                mud_spacer_density = None

        # Material Name — the Fluids Sequence table's "Name" column (e.g. "Cement
        # Slurry", "Salt Saturated Water", "Mud"), distinct from the "Type" column
        # (the stage label, e.g. "Lead #1"). Prefilled from materials_db defaults,
        # editable since a rig may use a different base fluid for a given stage.
        if mud_spacer:
            st.markdown("Material Name: **Mud**")
        elif fluid == "Diesel":
            p["material_name"] = materials_db.DEFAULT_MATERIAL_NAMES[fluid]
        elif fluid == "Pre Flush":
            render_preflush_material_name(title_case=True)
        else:
            material_name = p.get("material_name", materials_db.DEFAULT_MATERIAL_NAMES.get(fluid, ""))
            widget_key = f"matname_{fluid}"
            st.session_state[widget_key] = "" if material_name is None else str(material_name)
            entered_name = st.text_input(
                "Material Name",
                help="Descriptive fluid name shown in the 'Name' column (e.g. 'Cement Slurry', 'Salt Saturated Water', 'Mud').",
                key=f"matname_{fluid}",
                on_change=_commit_fluid_widget,
                args=(fluid, "material_name", f"matname_{fluid}")
            )
            # A blank widget is a projection of null, not an operator edit.
            if material_name is not None or entered_name:
                p["material_name"] = entered_name

        col1, col2, col3, col4, col5 = st.columns([1.2, 1.2, 1.2, 1.2, 1.2])
        
        # Volume Input
        with col1:
            p["volume"] = st.number_input(
                "Programmed Volume (bbl)",
                min_value=0.0,
                step=1.0,
                value=float(p.get("volume", 0.0)),
                key=f"vol_{fluid}",
                on_change=_commit_fluid_widget,
                args=(fluid, "volume", f"vol_{fluid}")
            )
            
        # Density Input
        with col2:
            if mud_spacer:
                st.text_input("Density (pcf)",
                              value="Not set or invalid" if mud_spacer_density is None else f"{mud_spacer_density:.1f}",
                              disabled=True, help="Follows Mud Weight in Phase II & III.")
                if mud_spacer_density is None:
                    st.warning("Enter valid Mud Weight in Phase II & III for Mud System Spacer.")
            elif fluid == "Displacement Fluid":
                st.text_input(
                    "Density (pcf)",
                    value=disp_density_text if _mud_density_set else "Not set in Phase II & III",
                    disabled=True,
                    help=(f"Dynamic reference to Phase II & III (Effective: {disp_effective_density:.1f} pcf)"
                          if _mud_density_set
                          else "Dynamic reference to Phase II & III — set Mud Weight there first."),
                    key="den_disp_live"
                )
                st.caption("Density source: Phase II & III.")
                if _mud_density_set and any(c in disp_density_text for c in "-/"):
                    try:
                        require_fluid_density(fluid, disp_density_text)
                    except ValueError:
                        pass  # Invalid source stays visible; no range-mean claim.
                    else:
                        st.markdown(f"↳ Effective: **{disp_effective_density:.1f} pcf** (range mean)")
            else:
                p["density"] = st.text_input(
                    "Density (pcf)",
                    value=disp_density_text,
                    help=("Enter a single density between 51 and 54 pcf; ranges are not accepted."
                          if fluid == "Diesel" else "Enter one positive finite density in pcf; ranges are not accepted."
                          if fluid == "Spacer" else "Enter density in pcf (e.g. 118.0 or range 115-118)"),
                    key=f"den_{fluid}",
                    on_change=_commit_fluid_widget,
                    args=(fluid, "density", f"den_{fluid}")
                )
                try:
                    disp_effective_density = require_fluid_density(fluid, p["density"])
                except ValueError as exc:
                    st.error(f"{fluid}: {exc}. Correct the density before exporting the report.")
                    # Keep the invalid input visible without presenting a
                    # fabricated 80 pcf value as an actual calculation.
                    disp_effective_density = 0.0
                else:
                    # FIX (requested, Level 1 #4): same transparency caption as
                    # Phase II's range fields — shows the single number this
                    # text actually resolves to for every downstream calculation,
                    # without changing the free-text range-input behavior itself.
                    if any(c in p["density"] for c in "-/"):
                        st.markdown(f"↳ Effective: **{disp_effective_density:.1f} pcf** (range mean)")

                # FIX (found by testing): the Mass Balance formula (Phase V)
                # has a denominator that approaches zero as slurry weight
                # approaches fresh-water density (~62.4 pcf), which is not
                # obviously wrong-looking on its own — an implausible density
                # here (typo'd digit, wrong field) can silently produce a
                # wildly wrong or a deceptively "0 sacks needed" result two
                # phases later with no warning anywhere. This field is free
                # text with no min/max (unlike Volume), so catch it here at
                # the source instead.
                # FIX (requested): range aligned to 75-180 pcf to match Phase
                # V's own plausibility check on the same slurries (Main/Lead/
                # Tail) — previously this used 80-300, so the exact same
                # density (e.g. 200 pcf) could pass silently here yet trigger
                # a warning one phase later, which read as contradictory/
                # confusing rather than as two independent checks.
                if disp_effective_density > 0 and fluid in materials_db.CEMENT_FORMULATION_FLUIDS and not (75.0 <= disp_effective_density <= 180.0):
                    st.warning(
                        f"{fluid} density is {disp_effective_density:.1f} pcf, outside the typical cement-slurry range (~75–180 pcf). "
                        "Verify the entered value; an implausible density can produce incorrect or zero Phase V yield/sack results."
                    )
                
        # Pump Rate Input
        with col3:
            p["pump_rate"] = st.text_input(
                "Pump Rate (bpm)",
                value=str(p.get("pump_rate", "")),
                help="Single value (e.g. 4.0) or range (e.g. 3-5). Calculations use minimum value.",
                key=f"rate_{fluid}",
                on_change=_commit_fluid_widget,
                args=(fluid, "pump_rate", f"rate_{fluid}")
            )

        # Keep earlier rate messages with their divider so their appearance
        # cannot move and remount the focused Displacement inputs below.
        rate_feedback = st.container() if fluid != _DISPLACEMENT and _DISPLACEMENT in active_fluids_list else st
        try:
            min_rate = require_positive_pump_rate(p["pump_rate"])
            duration_min = float(p["volume"]) / min_rate
            duration_str = format_to_hr_mm(duration_min)
        except (ValueError, OverflowError) as exc:
            rate_feedback.error(f"{fluid}: {exc}. Correct the rate before exporting the report.")
            min_rate = 0.0
            duration_min = 0.0
            duration_str = "INVALID RATE"
            cumulative_time_valid = False
        cumulative_time_min += duration_min

        cumul_str = format_to_hr_mm(cumulative_time_min) if cumulative_time_valid else "INVALID RATE"

        with col4, st.container(key=f"phase4_time_duration_{fluid}", gap=None):
            st.markdown("Duration (hr:mm)")
            if duration_str == "INVALID RATE":
                st.error("**INVALID RATE**")
            else:
                st.info(f"**{duration_str}**")
        with col5, st.container(key=f"phase4_time_cumulative_{fluid}", gap=None):
            st.markdown("Cumulative Time (hr:mm)")
            if not cumulative_time_valid:
                if duration_str == "INVALID RATE":
                    st.error("**INVALID RATE**")
                else:
                    st.error("**UNAVAILABLE**\n\nAn earlier stage has an invalid pump rate.")
            else:
                st.info(f"**{cumul_str}**")

        fluid_data_payload[fluid] = build_fluid_record(
            name=fluid,
            material_name=p.get("material_name", materials_db.DEFAULT_MATERIAL_NAMES.get(fluid, "")),
            volume=float(p["volume"]),
            density_str=disp_density_text if fluid == "Displacement Fluid" else str(p.get("density", "")),
            effective_density=0.0 if mud_spacer else disp_effective_density,
            pump_rate_str=str(p["pump_rate"]),
            min_rate=min_rate,
            duration_min=duration_min,
            duration_str=duration_str,
            cumul_time_min=cumulative_time_min,
            cumul_time_str=cumul_str
        )
            
        rate_feedback.divider()

    st.session_state["fluid_data"] = fluid_data_payload
    refresh_mud_system_spacer(st.session_state)
    st.session_state["total_pump_time_min"] = cumulative_time_min
    st.session_state["total_pump_time_hhmm"] = format_to_hr_mm(cumulative_time_min) if cumulative_time_valid else "INVALID RATE"

    # FIX (requested): mirror the same cleanup for Spacer, which previously
    # had none at all — spacer_dfs[name] and spacer_initialized_names kept
    # a deselected spacer's formulation forever, so re-checking the same
    # spacer type later would silently show the old leftover table instead
    # of starting fresh (unlike slurries, which now reset correctly above).
    all_spacer_keys = ["Spacer"]
    for sp in all_spacer_keys:
        if sp not in active_fluids_list:
            st.session_state.get("spacer_dfs", {}).pop(sp, None)
            if sp in st.session_state.get("spacer_initialized_names", []):
                st.session_state["spacer_initialized_names"].remove(sp)

    # FIX (requested): reset preflush_calc the moment "Pre Flush" leaves
    # active_fluids_list — see the matching comment in the empty-fluid-train
    # branch above for why this can't be left to phase_6_spacer.py alone.
    if "Pre Flush" not in active_fluids_list:
        st.session_state["preflush_calc"] = None

    with ui_sections.section_panel("phase4_static_security", "Static Well Security"):
        render_static_security(st.session_state, compact=True)
