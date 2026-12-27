# phase_7_lab.py
import ui_sections
import streamlit as st
import pandas as pd
import re
from uuid import uuid4
from standalone_spacer import mud_system_spacer_active
import materials_db
from rheology import RPM_ORDER, RHEOLOGY_DATASETS, new_rheology_dataset, calculate_cemcade_bingham
from project_state import (invalidate_document, operational_lab_review_digest,
                           confirm_operational_lab_review, require_measured_lab_review,
                           measured_lab_qc, MUD_SYSTEM_SPACER_QC, retire_stale_mud_system_spacer_review)
from project_state import mud_lab_source
from project_state import lab_source_signature, phase7_lab_fluids, refresh_spacer_lab, spacer_lab_payload, mud_lab_source_signature, mud_lab_readings
from engineering_tools import round_half_up, build_lab_rheology, lab_review_signature, lab_temperature_valid, validate_thickening_test, validate_lab_collection_results, THICKENING_TEST_FIELDS, COMPRESSIVE_TEST_FIELDS, compressive_inputs, validate_compressive_test
from input_guard import repair_invalid_inputs
from editor_state import persistent_data_editor
from engineering_tools import (
    clean_number,
    require_positive_density,
    require_nonnegative_number,
    validate_lab_masses,
    calculate_slurry_from_components,
    resolve_additive_density,
    resolve_cement_sg,
    require_additive_identity,
    resolve_physical_state,
    normalize_additive_mix,
    is_salt_additive
)

LAB_GRID_COLUMNS = ["Material", "Concentration", "Unit", "Mass", "Lot No"]


def _bhsp_display(value):
    """Whole-psi caption only; preserve missing/manual-expression markers."""
    if value is None:
        return value
    try:
        return f"{round_half_up(value, 0):.0f}"
    except (ValueError, TypeError, OverflowError):
        return value


def _commit_lab_qc(slurry: str, field: str, widget_key: str) -> None:
    """BUG-01 (same protection as Phase IV's _commit_fluid_widget): commit the
    last widget edit into lab_qc_params before a phase-switch rerun can
    garbage-collect this widget. Critical for the free-text Thickening Time
    input, whose blurred edit is otherwise silently lost on navigation."""
    state = st.session_state
    load_sig = str(state.get("last_loaded_hash", "default_project"))
    cell = {"surface_hardened_hours": "surface_hours", "api_fl": "fl",
            "free_water": "fw", "free_water_45": "fw45"}.get(field, field)
    expected_key = f"_qc_{cell}_{get_slurry_key(slurry, 'in')}_{load_sig}"
    if (state.get("_reset_navigation_to_phase1", False) or widget_key not in state
            or widget_key != expected_key or slurry not in phase7_lab_fluids(state)):
        return
    value = state[widget_key]
    entry = state.get("lab_qc_params", {}).get(slurry)
    if isinstance(entry, dict):
        entry[field] = value
        if field in {key for key, _, _ in THICKENING_TEST_FIELDS}:
            invalidate_document(st.session_state)


def _render_thickening_test(slurry, qc, load_sig):
    with ui_sections.section_panel(get_slurry_key(slurry, "thickening_panel"), "Thickening Time & Surface Sample"):
        columns = st.columns(2)
        milestones = st.columns(3)
        hardening = st.container()
        for i, (field, label, kind) in enumerate(THICKENING_TEST_FIELDS):
            if field == "thickening_enter_time":
                hours_key = f"_qc_surface_hours_{get_slurry_key(slurry, 'in')}_{load_sig}"
                if hours_key not in st.session_state:
                    value = qc.get("surface_hardened_hours")
                    st.session_state[hours_key] = float(value) if value is not None else None
                qc["surface_hardened_hours"] = hardening.number_input(
                    "Surface Sample Hardening Time (h)",
                    min_value=0.0, step=0.25, value=None, key=hours_key,
                    on_change=_commit_lab_qc, args=(slurry, "surface_hardened_hours", hours_key),
                    help="Hours until the surface sample's hardened condition was observed; independent of Thickening Time."
                )
                continue
            column = columns[0 if field == "thickening_test_start" else 1] if i < 3 else milestones[i - 3]
            key = f"_qc_{field}_{get_slurry_key(slurry, 'in')}_{load_sig}"
            if key not in st.session_state:
                value = qc.get(field)
                st.session_state[key] = (float(value) if value is not None else None) if kind == "number" else ("" if value is None else str(value))
            args = (slurry, field, key)
            if kind == "number":
                column.number_input(label, value=None, key=key,
                                           on_change=_commit_lab_qc, args=args,
                                           help="Finite numeric cell value; no integer-only or range restriction.")
            else:
                help_text = ("Wall-clock start, 00:00–23:59 or exactly 24:00." if kind == "clock" else
                             "Elapsed test time, 00:00–24:00." if kind == "elapsed" else
                             "Elapsed milestone time, greater than 00:00 and at most 24:00.")
                column.text_input(f"{'Time to ' if kind == 'duration' else ''}{label} (HH:MM)", key=key,
                                         on_change=_commit_lab_qc, args=args, help=help_text)
        try:
            validate_thickening_test(qc)
            return True
        except ValueError as exc:
            st.caption(f"{slurry}: {exc}. Unfinished values remain saved.")
            return False

def _commit_compressive(slurry, test, field, key):
    state = st.session_state
    load_sig = str(state.get("last_loaded_hash", "default_project"))
    token = get_slurry_key(slurry, "").strip("_")
    expected_key = f"_comp_{token}_{test}_{field}_{load_sig}"
    if (state.get("_reset_navigation_to_phase1", False) or key not in state
            or key != expected_key or slurry not in phase7_lab_fluids(state)
            or test not in COMPRESSIVE_TEST_FIELDS
            or field not in ("selected", *(name for name, _ in COMPRESSIVE_TEST_FIELDS[test]))):
        return
    state["lab_qc_params"][slurry]["compressive"][test][field] = state[key]
    invalidate_document(state)


def _render_compressive(slurry, qc, load_sig, bhst, bhsp):
    with ui_sections.section_panel(get_slurry_key(slurry, "compressive_panel"), "Compressive Strength Test"):
        data = compressive_inputs(qc)
        for test, title in (("uca", "UCA"), ("crush", "Crush Test")):
            row = data[test]
            prefix = f"_comp_{get_slurry_key(slurry, '').strip('_')}_{test}_"
            key = prefix + "selected_" + load_sig
            if key not in st.session_state:
                st.session_state[key] = row["selected"]
            st.checkbox(title, key=key, on_change=_commit_compressive,
                        args=(slurry, test, "selected", key))
            if not row["selected"]:
                continue
            columns = st.columns(len(COMPRESSIVE_TEST_FIELDS[test]))
            for column, (field, label) in zip(columns, COMPRESSIVE_TEST_FIELDS[test]):
                key = prefix + field + "_" + load_sig
                if key not in st.session_state:
                    value = row[field]
                    st.session_state[key] = None if value in (None, "") else float(value)
                display_label = f"CS at {int(field[3:])} h (psi)" if test == "uca" else label
                column.number_input(display_label, value=None, key=key, format="%.17g",
                                    on_change=_commit_compressive, args=(slurry, test, field, key),
                                    help="Measured finite nonnegative value; blank is an unfinished draft.")
        try:
            payload = validate_compressive_test(qc)
            for test, title in (("uca", "UCA"), ("crush", "Crush Test")):
                if test == "crush" and payload[test]["selected"]:
                    st.info(f"Crush Strength (psi): {payload[test]['result']}")
            return payload, True
        except ValueError as exc:
            st.caption(f"{slurry}: {exc}. Unfinished values remain saved.")
            return {}, False


def _mud_rpm_context(state):
    try:
        source = mud_lab_source(state)
    except ValueError:
        return None
    return state.get("last_loaded_hash", "default_project"), state.get("job_type"), source


def _owned_mud_rpm_row(state):
    name = materials_db.MUD_LAB_FLUID
    owner = state.get("_mud_rpm_owner")
    if owner is None or name not in phase7_lab_fluids(state, include_mud=True):
        return None
    if owner != _mud_rpm_context(state):
        return None
    row = state.get("lab_qc_params", {}).get(name, {}).get("rheology", {}).get("bhct_down", {})
    if (isinstance(row, dict) and isinstance(row.get("readings"), dict)
            and row.get("selected") is True):
        return row
    return None


def commit_pending_mud_rpm():
    """Save received readings after the dataset selection callback has run."""
    state = st.session_state
    _commit_pending_mud_system_rheology(state)
    row = _owned_mud_rpm_row(state)
    if row is not None:
        load_sig = state["_mud_rpm_owner"][0]
        for rpm in RPM_ORDER:
            key = f"_rheo_displacement_fluid_bhct_down_{rpm}_{load_sig}"
            raw = row["readings"].get(str(rpm))
            if key in state and state[key] != ("" if raw is None else str(raw)):
                _commit_rheology(materials_db.MUD_LAB_FLUID, "bhct_down", "readings", key, rpm)
    if state.get("_app_mode_key") != "phase7":
        state.pop("_mud_rpm_owner", None)


def _commit_pending_mud_system_rheology(state):
    """Commit a received Spacer edit if navigation interrupted its widget callback."""
    owner = state.get("_spacer_system_lab_owner")
    if (owner is None or not mud_system_spacer_active(state)
            or owner[0] != str(state.get("last_loaded_hash", "default_project"))
            or state.get("_reset_navigation_to_phase1", False)):
        return
    suffix = "_".join(owner)
    for dataset, _ in RHEOLOGY_DATASETS:
        row = measured_lab_qc(state, "Spacer").get("rheology", {}).get(dataset, {})
        prefix = f"_rheo_spacer_mud_system_{dataset}_"
        key = f"{prefix}selected_{suffix}"
        if key in state and state[key] != row.get("selected", False):
            _commit_rheology("Spacer", dataset, "selected", key, None, owner)
        if not measured_lab_qc(state, "Spacer").get("rheology", {}).get(dataset, {}).get("selected"):
            continue
        for field in ("gel_10_sec", "gel_10_min", *RPM_ORDER):
            rpm = field if isinstance(field, int) else None
            value = row.get("readings", {}).get(str(rpm)) if rpm is not None else row.get(field)
            displayed = "" if value is None or value == "-" else str(value)
            key = f"{prefix}{field}_{suffix}"
            if key in state and state[key] != displayed:
                _commit_rheology("Spacer", dataset, "readings" if rpm is not None else field, key, rpm, owner)
    if state.get("_app_mode_key") != "phase7":
        state.pop("_spacer_system_lab_owner", None)


def _commit_rheology(slurry, dataset, field, widget_key, rpm=None, mud_owner=None):
    state = st.session_state
    # Replacement clears native keys before queued callbacks have all drained.
    # Validate ownership before creating rows or retiring destination evidence.
    load_sig = str(state.get("last_loaded_hash", "default_project"))
    token = get_slurry_key(slurry, "").strip("_")
    if slurry == "Spacer":
        if mud_system_spacer_active(state) != (mud_owner is not None):
            return
        if mud_owner is not None:
            if state.get("_spacer_system_lab_owner") != mud_owner or mud_owner[0] != load_sig:
                return
            token = "spacer_mud_system"
            load_sig = "_".join(mud_owner)
    cell = str(rpm) if rpm is not None else field
    expected_key = f"_rheo_{token}_{dataset}_{cell}_{load_sig}"
    if (state.get("_reset_navigation_to_phase1", False) or widget_key not in state
            or widget_key != expected_key
            or slurry not in phase7_lab_fluids(state, include_mud=True)
            or dataset not in dict(RHEOLOGY_DATASETS)
            or (rpm is not None and (field != "readings" or rpm not in RPM_ORDER))
            or (rpm is None and field not in ("selected", "gel_10_sec", "gel_10_min"))):
        return
    qc = measured_lab_qc(state, slurry)
    row = qc.get("rheology", {}).get(dataset)
    if field != "selected" and (not isinstance(row, dict) or row.get("selected") is not True):
        return
    if slurry == materials_db.MUD_LAB_FLUID and rpm is not None:
        state = st.session_state
        row = _owned_mud_rpm_row(state)
        if row is None:
            return
        load_sig = state["_mud_rpm_owner"][0]
        if widget_key != f"_rheo_displacement_fluid_bhct_down_{rpm}_{load_sig}":
            return
        raw = row["readings"].get(str(rpm))
        value = state[widget_key]
        if value == ("" if raw is None else str(raw)):
            return
        state["lab_qc_params"][slurry]["reviewed"] = False
        invalidate_document(state)
        row.setdefault("gel_10_sec", "")
        row.setdefault("gel_10_min", "")
        row["readings"][str(rpm)] = value
        return
    if mud_owner is not None:
        qc = state.setdefault(MUD_SYSTEM_SPACER_QC, {"rheology": {}})
    else:
        qc = st.session_state["lab_qc_params"].setdefault(slurry, {})
    data = qc.setdefault("rheology", {})
    initial = new_rheology_dataset()
    row = data.setdefault(dataset, initial)
    if rpm is None:
        row[field] = st.session_state[widget_key]
    else:
        row["readings"][str(rpm)] = st.session_state[widget_key]
    if slurry == materials_db.MUD_LAB_FLUID:
        row.setdefault("gel_10_sec", "")
        row.setdefault("gel_10_min", "")
        qc["reviewed"] = False
    if mud_owner is not None:
        retire_stale_mud_system_spacer_review(state)
        return
    if slurry == "Spacer":
        st.session_state["lab_qc_params"][slurry]["reviewed"] = False
        st.session_state.pop("lab_payload_Spacer", None)
    if slurry in materials_db.RHEOLOGY_ONLY_FLUIDS:
        from project_state import OPERATIONAL_LAB_REVIEWS
        receipts = state.get(OPERATIONAL_LAB_REVIEWS, {}).get("receipts", {})
        if slurry in receipts:
            try:
                require_measured_lab_review(state, slurry)
            except ValueError:
                del receipts[slurry]
                invalidate_document(state)
    # Operational rheology-only fluids feed Word's engineering consumers only
    # through BHCT ramp-down; valid unused datasets do not retire that report.
    if (slurry not in materials_db.RHEOLOGY_ONLY_FLUIDS
            or (slurry in st.session_state.get("fluids_config", {}).get("active", [])
                and dataset == "bhct_down")):
        invalidate_document(st.session_state)


def _render_rheology(slurry, qc, load_sig, *, mud_owner=None):
    data = qc.setdefault("rheology", {})
    token = get_slurry_key(slurry, "").strip("_") if mud_owner is None else "spacer_mud_system"
    if mud_owner is not None:
        load_sig = "_".join(mud_owner)
    with ui_sections.section_panel(f"rheology_{token}_panel", "Rheology Test"):
        result_slots = {}
        for dataset, label in RHEOLOGY_DATASETS:
            initial = new_rheology_dataset()
            row = data.setdefault(dataset, initial)
            if slurry == "Diesel":
                for field in ("gel_10_sec", "gel_10_min"):
                    row.setdefault(field, "")
            prefix = f"_rheo_{token}_{dataset}_"
            key = prefix + "selected_" + load_sig
            if key not in st.session_state:
                st.session_state[key] = row.get("selected", False)
            with ui_sections.dataset_band(f"{token}_{dataset}"):
                st.checkbox(label, key=key, on_change=_commit_rheology,
                            args=(slurry, dataset, "selected", key, None, mud_owner))
            if not row.get("selected", False):
                continue
            readings = row.setdefault("readings", {})
            for speeds in (RPM_ORDER[:4], RPM_ORDER[4:]):
                for column, rpm in zip(st.columns(len(speeds)), speeds):
                    key = prefix + str(rpm) + "_" + load_sig
                    if key not in st.session_state:
                        value = readings.get(str(rpm), "")
                        st.session_state[key] = "" if value is None else str(value)
                    column.text_input(f"{rpm} RPM", key=key,
                                      on_change=_commit_rheology,
                                      args=(slurry, dataset, "readings", key, rpm, mud_owner))
            columns = st.columns(2)
            for column, field, gel_label in zip(columns, ("gel_10_sec", "gel_10_min"), ("10 s Gel", "10 min Gel")):
                key = prefix + field + "_" + load_sig
                if key not in st.session_state:
                    value = row.get(field, "")
                    st.session_state[key] = "" if value is None or value == "-" else str(value)
                column.text_input(gel_label, key=key,
                                  on_change=_commit_rheology,
                                  args=(slurry, dataset, field, key),
                                  help="Enter a finite measured number. Both Gel fields are required for a selected dataset.")
            result_slots[dataset] = st.container()
        try:
            result, issues = build_lab_rheology(qc, slurry)
        except ValueError as exc:
            st.warning(str(exc))
            return {}, [str(exc)]
        for dataset, label in RHEOLOGY_DATASETS:
            row = result[dataset]
            if row["selected"] and row["pv_cp"] is not None:
                columns = result_slots[dataset].columns(2)
                for column, title, field, decimals in zip(columns, ("PV (cP)", "Ty (lbf/100 ft²)"),
                                                           ("pv_cp", "ty_lbf_100ft2"), (3, 2)):
                    column.metric(title, f"{row[field]:.{decimals}f}")
        for issue in issues:
            st.warning(issue)
        return result, issues


def _render_mud_lab(load_sig):
    """Measured source and ordinary Bingham display only; never HB or Word admission."""
    name = materials_db.MUD_LAB_FLUID
    # An unselected empty form is not an operator-created measured record.
    with ui_sections.section_panel("mud_rheology_panel", "Rheology Test"):
        qc = st.session_state["lab_qc_params"].get(name, {})
        data = qc.get("rheology", {})
        row = data.get("bhct_down", new_rheology_dataset())
        if not isinstance(row, dict) or not isinstance(row.get("readings"), dict):
            st.warning("Mud requires a canonical BHCT Ramp-Down measurement record; reload/correct the invalid draft.")
            return
        prefix = f"_rheo_displacement_fluid_bhct_down_"
        selected_key = prefix + "selected_" + load_sig
        if selected_key not in st.session_state:
            st.session_state[selected_key] = row.get("selected", False)
        st.checkbox("BHCT — Ramp-Down", key=selected_key,
                    on_change=_commit_rheology, args=(name, "bhct_down", "selected", selected_key))
        if row.get("selected") is True:
            for speeds in (RPM_ORDER[:4], RPM_ORDER[4:]):
                for column, rpm in zip(st.columns(len(speeds)), speeds):
                    key = prefix + str(rpm) + "_" + load_sig
                    if key not in st.session_state:
                        value = row["readings"].get(str(rpm), "")
                        st.session_state[key] = "" if value is None else str(value)
                    column.text_input(f"{rpm} RPM", key=key)
            for column, field, label in zip(st.columns(2), ("gel_10_sec", "gel_10_min"), ("10 s Gel", "10 min Gel")):
                key = prefix + field + "_" + load_sig
                if key not in st.session_state:
                    value = row.get(field, "")
                    st.session_state[key] = "" if value is None or value == "-" else str(value)
                column.text_input(label, key=key,
                                  on_change=_commit_rheology, args=(name, "bhct_down", field, key),
                                  help="Measured lbf/100 ft². Both numeric Gel values are required for confirmation; ordinary Bingham display is unchanged.")
        try:
            mud_lab_readings(st.session_state)
            current = mud_lab_source_signature(st.session_state)
            values = calculate_cemcade_bingham((rpm, row["readings"].get(str(rpm))) for rpm in RPM_ORDER)
            if not values["is_valid_bingham"]:
                raise ValueError(values["validation_message"])
        except (ValueError, TypeError, OverflowError) as exc:
            st.warning(str(exc))
            return
        columns = st.columns(2)
        columns[0].metric("PV (cP)", f"{values['pv_cp']:.3f}")
        columns[1].metric("Ty (lbf/100 ft²)", f"{values['ty_lbf_100ft2']:.2f}")
        try:
            _, gel_issues = build_lab_rheology(qc, name)
        except ValueError as exc:
            gel_issues = [str(exc)]
        if gel_issues:
            st.warning("Enter both numeric measured Gel values before confirming Mud lab results.")
    with ui_sections.section_panel("mud_review_panel", "Lab Review"):
        signatures = st.session_state.setdefault("lab_source_signatures", {})
        if (not gel_issues and qc.get("reviewed") is True and signatures.get(name) == current
                and qc.get("review_signature") == lab_review_signature(qc, None)):
            st.success("Lab Results Reviewed")
            st.caption("Measured Mud BHCT Ramp-Down readings reviewed for the current Mud context; physical instrument provenance remains unverified.")
        elif st.button("Confirm Measured Lab Results", key="_confirm_mud_lab_" + load_sig,
                       help="Confirm these seven actual measured dials and both numeric Gel values; physical instrument provenance remains unverified.",
                       disabled=bool(gel_issues)):
            signatures[name] = current
            qc["reviewed"] = True
            qc["review_signature"] = lab_review_signature(qc, None)
            st.rerun()


def get_slurry_key(slurry_name: str, prefix: str) -> str:
    sanitized = "".join(c if c.isalnum() else "_" for c in str(slurry_name)).lower()
    return f"{prefix}_{sanitized}"

def has_legacy_salt_basis(phase5_df: pd.DataFrame, lab_df: pd.DataFrame) -> bool:
    """Flag old salt lab rows on load even when the transient sync hash is absent."""
    if not isinstance(lab_df, pd.DataFrame):
        return False
    salt_names = set()
    if isinstance(phase5_df, pd.DataFrame):
        for _, row in phase5_df.iterrows():
            material_type = str(row.get("Material Type", "")).strip()
            name = str(row.get("Name", "")).strip()
            if is_salt_additive(material_type, name):
                display_name = name if name and name.upper() != "OTHER (CUSTOM)" else material_type
                salt_names.add(display_name.casefold())
    return any(
        (str(row.get("Material", "")).strip().casefold() in salt_names
         or is_salt_additive(material_name=row.get("Material", "")))
        and str(row.get("Unit", "")).strip() != "% BWOW"
        for _, row in lab_df.iterrows()
    )

def build_lab_df_from_phase5(
    phase5_df: pd.DataFrame, 
    base_cement: str = "CEMENT G DELIJAN", 
    slurry_weight_pcf: float = 118.0,
    slurry_volume_bbl: float = 50.0,
    cmt_sg: float = 3.2,
    water_density_pcf: float = 62.4,
    existing_df: pd.DataFrame = None,
    recalculate_mass: bool = False
) -> pd.DataFrame:
    """
    Translates Phase V slurry formulation into pure API Lab specifications (600 mL cup).
    Uses the exact NIDC CMT Calculator mass-balance engine (Cell O7, O8, O9 and P formulas).
    When recalculate_mass=True, it refreshes all Mass fields with live calculated values.
    """
    existing_meta = {}
    existing_by_name = {}
    if existing_df is not None and isinstance(existing_df, pd.DataFrame) and not existing_df.empty:
        for _, r in existing_df.iterrows():
            mat = str(r.get("Material", "")).strip().upper()
            if mat:
                meta = {
                    "Mass": str(r.get("Mass", "") or "").strip(),
                    "Lot No": str(r.get("Lot No", "") or "").strip(),
                    "Unit": str(r.get("Unit", "") or "").strip()
                }
                existing_meta[mat] = meta
                existing_by_name.setdefault(mat, []).append(meta)
    
    # Parse Phase V items into powders and liquids for calculation engine
    powders = []
    liquids = []
    salt_pct = 0.0

    if phase5_df is not None and isinstance(phase5_df, pd.DataFrame) and not phase5_df.empty:
        for _, row in phase5_df.iterrows():
            mat_type, display_name = require_additive_identity(row)
                
            state = resolve_physical_state(mat_type, row.get("Physical State"))
            # FIX: resolved through normalize_additive_mix (engineering_tools.py) —
            # the same single source of truth Phase V uses for this row. Previously
            # this loop re-derived the Dry Blend/In Mix Water decision on its own,
            # so a Liquid+"Dry Blend" row (nothing prevents that combination in the
            # Phase V editor) could be classified as a dry powder here for the lab
            # gram-mass calculation while Phase V's own table showed it dissolved in
            # water — same input, two disagreeing numbers across the two phases.
            mix_m, is_dry_blend = normalize_additive_mix(state, row.get("Mix Method"), display_name, mat_type)
            user_val = require_nonnegative_number(row.get("User Input"), display_name)
            if mat_type.casefold() == "cement":
                raise ValueError(f"{display_name}: cement added as a separate additive requires a reviewed blend design")
            
            if is_salt_additive(mat_type, display_name):
                salt_pct += user_val
            elif state.lower() == "powder" or is_dry_blend:
                den = resolve_additive_density(display_name, "Powder", row.get("Density"),
                                               require_measured=materials_db.resolve_known_material(display_name) is None)
                powders.append({
                    "name": display_name.upper(),
                    "percent": user_val,
                    "density_pcf": den,
                    "in_solution": not is_dry_blend
                })
            else:
                den_ppg, fac = resolve_additive_density(display_name, "Liquid", row.get("Density"),
                                                        require_measured=materials_db.resolve_known_material(display_name) is None)
                liquids.append({
                    "name": display_name.upper(),
                    "gal_per_sk": user_val,
                    "density_ppg": den_ppg,
                    "lab_factor": fac
                })

    # Run authentic CMT Calculator mass balance
    calc = calculate_slurry_from_components(
        slurry_weight_pcf=slurry_weight_pcf,
        slurry_volume_bbl=slurry_volume_bbl,
        cmt_sg=cmt_sg,
        water_density_pcf=water_density_pcf,
        salt_pct=salt_pct,
        powders=powders,
        liquids=liquids
    )

    powder_masses = iter(p["lab_gr"] for p in calc["lab_powders"])
    liquid_masses = iter(l["lab_gr"] for l in calc["lab_liquids"])
    additive_occurrences = {}

    lab_rows = []

    # 1. Base Cement Row (100% BWOB, mass = lab_cmt_gr)
    c_name = str(base_cement).strip().upper() or "CEMENT G DELIJAN"
    cement_prev = existing_meta.get(c_name, existing_meta.get("CEMENT G DELIJAN", {}))
    calc_cmt_mass = f"{calc['lab_cmt_gr']:.1f}"
    
    prev_c_mass = cement_prev.get("Mass", "")
    if recalculate_mass or not prev_c_mass or prev_c_mass == "-":
        final_c_mass = calc_cmt_mass
    else:
        final_c_mass = prev_c_mass

    lab_rows.append({
        "Material": c_name,
        "Concentration": "100.0%",
        "Unit": "BWOB",
        "Mass": final_c_mass,
        "Lot No": cement_prev.get("Lot No", "")
    })
    
    # 2. Additives from Phase V formulation
    if phase5_df is not None and isinstance(phase5_df, pd.DataFrame) and not phase5_df.empty:
        for _, row in phase5_df.iterrows():
            mat_type, display_name = require_additive_identity(row)
                
            state = resolve_physical_state(mat_type, row.get("Physical State"))
            # FIX: same shared classifier as above, so the "% BWOC vs gal/sk" unit
            # shown here always agrees with which bucket (powder vs liquid) the
            # mass-balance engine actually placed this row into.
            mix_m, is_dry_blend = normalize_additive_mix(state, row.get("Mix Method"), display_name, mat_type)
            user_val = require_nonnegative_number(row.get("User Input"), display_name)
            
            is_salt = is_salt_additive(mat_type, display_name)
            unit = "% BWOW" if is_salt else ("% BWOC" if (state.lower() == "powder" or is_dry_blend) else "gal/sk")
            conc_str = f"{user_val:.3f}" if round(user_val, 2) != user_val else f"{user_val:.2f}"
            
            d_upper = display_name.upper()
            if is_salt:
                # Same water basis as calc['salt_lab_gr']; using this row's
                # percentage also supports separate NaCl rows without duplication.
                m_val = calc['lab_water_gr'] * user_val / 100.0
            elif state.lower() == "powder" or is_dry_blend:
                m_val = next(powder_masses)
            else:
                m_val = next(liquid_masses)

            mass_str = f"{m_val:.2f}" if m_val < 10 else f"{m_val:.1f}"
            occurrence = additive_occurrences.get(d_upper, 0)
            additive_occurrences[d_upper] = occurrence + 1
            previous_rows = existing_by_name.get(d_upper, [])
            prev = previous_rows[occurrence] if occurrence < len(previous_rows) else {}
            prev_m = prev.get("Mass", "")
            
            legacy_salt_basis = is_salt and prev.get("Unit") != "% BWOW"
            if recalculate_mass or legacy_salt_basis or not prev_m or prev_m == "-":
                final_add_mass = mass_str
            else:
                final_add_mass = prev_m

            lab_rows.append({
                "Material": display_name,
                "Concentration": conc_str,
                "Unit": unit,
                "Mass": final_add_mass,
                "Lot No": prev.get("Lot No", "")
            })
            
    # 3. Base Water Row (1.0 BWOW, mass = lab_water_gr)
    water_prev = existing_meta.get("BASE WATER", {})
    calc_water_mass = f"{calc['lab_water_gr']:.1f}"
    prev_w_mass = water_prev.get("Mass", "")
    
    if recalculate_mass or not prev_w_mass or prev_w_mass == "-":
        final_w_mass = calc_water_mass
    else:
        final_w_mass = prev_w_mass

    lab_rows.append({
        "Material": "Base Water",
        "Concentration": "1.0",
        "Unit": "BWOW",
        "Mass": final_w_mass,
        "Lot No": water_prev.get("Lot No", "Lab Sample")
    })
    
    return pd.DataFrame(lab_rows)

def _cement_lab_display(grid):
    view = grid.copy()
    water = pd.Series(False, index=view.index, dtype="boolean")
    if {"Material", "Unit"}.issubset(view.columns):
        water = (view["Material"].eq("Base Water") & view["Unit"].eq("BWOW")).astype("boolean")
        view.loc[water, "Material"] = "Fresh Water"
    view["_cement_base_water"] = water
    return view


def _canonical_cement_lab_grid(edited, previous):
    # Only the original water row has a presentation alias. New rows and
    # edits to other materials keep the exact names entered by the operator.
    water = previous["_cement_base_water"].reindex(edited.index).fillna(False)
    grid = edited.drop(columns="_cement_base_water")
    if water.any():
        grid.loc[water & grid["Material"].eq("Fresh Water"), "Material"] = "Base Water"
    return grid


def _spacer_lab_display(grid):
    """UI aliases only; canonical ingredient names, units and precision stay raw."""
    view = grid.copy(deep=True)
    for index, row in grid.iterrows():
        concentration, mass = float(row["Concentration"]), float(row["Mass"])
        view.at[index, "Concentration"] = (f"{concentration:.3f}" if round(concentration, 2) != concentration
                                            else f"{concentration:.2f}")
        view.at[index, "Mass"] = (f"{mass:.1f}" if row["Material"] == "Fresh Water" or mass >= 10
                                 else f"{mass:.2f}")
    view.loc[view["Material"].eq("O-Spacer"), "Material"] = "Spacer"
    view["Unit"] = view["Unit"].replace({"lb/bbl freshwater": "lb/bbl Fresh Water",
                                         "gal/bbl freshwater": "gal/bbl Fresh Water",
                                         "mL/600 mL finished Spacer": "mL/600 mL Finished Spacer"})
    return view


def _commit_spacer_lots(edited, previous):
    """Editor callback: only manual metadata can change; retire its review."""
    grid = st.session_state["lab_grid_dfs"]["Spacer"]
    # Only manual Lots may cross the display/source boundary. Never publish
    # the rounded, disabled numeric cells returned by the editor.
    saved = grid.copy(deep=True)
    # Fixed rows retain their canonical ingredient identity. A disabled cell
    # cannot redirect a lot to another ingredient or publish a display alias.
    lots = {}
    for index, material in enumerate(grid["Material"]):
        label = "Spacer" if material == "O-Spacer" else material
        if (index < len(edited) and index < len(previous)
                and previous.iloc[index]["Material"] == label
                and edited.iloc[index]["Material"] == label):
            lots[material] = edited.iloc[index]["Lot No"]
    saved["Lot No"] = [lots.get(material, value) for material, value in zip(saved["Material"], saved["Lot No"])]
    if not saved.equals(grid):
        st.session_state["lab_qc_params"]["Spacer"]["reviewed"] = False
        st.session_state.pop("lab_payload_Spacer", None)
        invalidate_document(st.session_state)
    return saved


def _render_spacer_lab(load_sig, bhct, bhst):
    try:
        grid = refresh_spacer_lab(st.session_state)
    except ValueError as exc:
        st.error(f"Spacer: {exc}. Complete the current formulation in Phase VI.")
        return
    qc = st.session_state["lab_qc_params"]["Spacer"]
    with ui_sections.section_panel("spacer_blend_panel", "Blend & Additives (600 mL Cup)"):
        st.markdown("Calculated sample; all masses in g, including liquids. Only Lot No. is editable.")
        key = f"_editor_lab_tbl_spacer_{load_sig}_{st.session_state.get('_lab_grid_revision_Spacer', 0)}"
        persistent_data_editor(
            _spacer_lab_display(grid), persist_to=("lab_grid_dfs", "Spacer"), normalize=_commit_spacer_lots,
            key=key, num_rows="fixed", width="stretch", hide_index=True,
            disabled=["Material", "Concentration", "Unit", "Mass"],
            column_config={column: st.column_config.TextColumn("Mass (g)" if column == "Mass" else
                                                             "Lot No." if column == "Lot No" else "Unit / Basis" if column == "Unit" else column,
                                                             alignment={"Material": "center", "Concentration": "center", "Unit": "center", "Mass": "center", "Lot No": "center"}[column])
                           for column in LAB_GRID_COLUMNS})
        edited = st.session_state["lab_grid_dfs"]["Spacer"]
        from standalone_spacer import formulation_from_state, lab_sample
        sample = lab_sample(formulation_from_state(st.session_state))
        st.markdown(f"Total Sample Mass (g): **{sample['mass_g']:.1f}**")
    _, issues = _render_rheology("Spacer", qc, load_sig)
    with ui_sections.section_panel("spacer_review_panel", "Lab Review"):
        temperature_valid = lab_temperature_valid(bhct, bhst)
        try:
            payload = spacer_lab_payload(st.session_state)
        except ValueError:
            st.session_state.pop("lab_payload_Spacer", None)
            if st.button("Confirm Measured Lab Results", key=f"_confirm_lab_btn_spacer_{load_sig}",
                         disabled=bool(issues) or not temperature_valid):
                qc["reviewed"] = True
                qc["review_signature"] = lab_review_signature(qc, edited)
                st.rerun()
            st.warning("Confirm measured Spacer rheology for the current formulation; computed cup masses are not lab measurements.")
            if not temperature_valid:
                st.caption("Correct BHCT/BHST in Phase II & III before confirming.")
        else:
            st.session_state["lab_payload_Spacer"] = payload
            st.success("Lab Results Reviewed")


def render():
    """Main render entrypoint called by main.py."""
    ui_sections.phase_heading("Phase VII: Lab Report")
    
    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))
    
    # 1. Strict SSOT Tab Derivation from Phase IV sequence
    active_slurries = phase7_lab_fluids(st.session_state, include_mud=True)
    if not active_slurries:
        st.warning("No applicable Lab fluids were selected in Phase IV.")
        return
        
    bhst = st.session_state.get("well_data", {}).get("bhst", st.session_state.get("bhst"))
    fluid_data = st.session_state.get("fluid_data", {})
    bhct = st.session_state.get("well_data", {}).get("bhct", st.session_state.get("bhct"))

    # Canonical State Initializations
    if "lab_qc_params" not in st.session_state:
        st.session_state["lab_qc_params"] = {}
    if "lab_grid_dfs" not in st.session_state:
        st.session_state["lab_grid_dfs"] = {}
    if "lab_initialized_slurries" not in st.session_state:
        st.session_state["lab_initialized_slurries"] = []

    bounded = []
    for slurry in active_slurries:
        if slurry not in materials_db.PLACEMENT_SLURRIES:
            continue
        qc = st.session_state["lab_qc_params"].get(slurry, {})
        for field, label, low, high, integer in (
            ("api_fl", "Filtrate @ 30 min (ml)", 0.0, None, False),
            ("free_water", "Free water (ml)", 0.0, None, False),
            ("free_water_45", "Free Water Collected (45° angle) (ml)", 0.0, None, False),
            ("surface_hardened_hours", "Surface Sample Hardening Time (h)", 0.0, None, False),
        ):
            if field in qc and not (qc[field] is None and
                    field in ("free_water_45", "surface_hardened_hours")):
                bounded.append((qc, field, f"{label} - {slurry}", low, high, integer))
    if repair_invalid_inputs(bounded, f"phase7_{load_sig}"):
        return
    with ui_sections.section_panel("phase7_well_references", "Well References"):
        def reference(value):
            return "—" if value is None or (isinstance(value, str) and not value.strip()) else value

        cement_references = any(s in materials_db.CEMENT_FORMULATION_FLUIDS for s in active_slurries)
        reference_columns = st.columns(3 if cement_references else 2)
        reference_columns[0].metric("BHCT (°F)", str(reference(bhct)))
        reference_columns[1].metric("BHST (°F)", str(reference(bhst)))
        if cement_references:
            pressure = _bhsp_display(st.session_state.get("well_data", {}).get("bhsp", ""))
            reference_columns[2].metric("BHSP (psi)", str(reference(pressure)))
        st.caption("Source: Phase II & III")
    tabs = st.tabs(["Displacement Fluid (Mud)" if s == materials_db.MUD_LAB_FLUID else
                    "Pre-flush" if s == "Pre Flush" else
                    "Spacer — Mud System" if s == "Spacer" and mud_system_spacer_active(st.session_state) else s
                    for s in active_slurries],
                   key="_phase7_fluid_tabs")
    
    for i, slurry in enumerate(active_slurries):
        with tabs[i]:
            mud_spacer = slurry == "Spacer" and mud_system_spacer_active(st.session_state)
            operational = mud_spacer or slurry in materials_db.RHEOLOGY_ONLY_FLUIDS
            
            if slurry == materials_db.MUD_LAB_FLUID:
                st.session_state["_mud_rpm_owner"] = _mud_rpm_context(st.session_state)
                _render_mud_lab(load_sig)
                continue
            full_lab = slurry in materials_db.PLACEMENT_SLURRIES
            if slurry == "Pre Flush" and slurry not in st.session_state["lab_qc_params"]:
                from centralizer_adapter import preflush_readings, _dynamic_fann
                readings = preflush_readings(st.session_state)
                try:
                    _dynamic_fann(readings, slurry)
                except ValueError:
                    pass  # No valid historical measurement to import; show an unfinished draft.
                else:
                    from copy import deepcopy
                    st.session_state["lab_qc_params"][slurry] = {"rheology": {"bhct_down": {
                        "selected": True, "readings": deepcopy(readings),
                        "gel_10_sec": "", "gel_10_min": ""}}}
            # An untouched empty editor is not a current measured record. The
            # callback owns its first canonical write; valid legacy data can
            # still be imported before that first operator event.
            qc = (measured_lab_qc(st.session_state, slurry) if slurry == "Pre Flush" or mud_spacer
                  else st.session_state["lab_qc_params"].setdefault(slurry, {}))
            if slurry == "Spacer" and not mud_spacer:
                _render_spacer_lab(load_sig, bhct, bhst)
                continue
            if operational:
                owner = None
                if mud_spacer:
                    owner = st.session_state.get("_spacer_system_lab_owner")
                    if owner is None or owner[0] != load_sig:
                        owner = st.session_state["_spacer_system_lab_owner"] = (load_sig, uuid4().hex)
                _render_rheology(slurry, qc, load_sig, mud_owner=owner)
                with ui_sections.section_panel(get_slurry_key(slurry, "review_panel"), "Lab Review"):
                    try:
                        require_measured_lab_review(st.session_state, slurry)
                    except ValueError:
                        try:
                            operational_lab_review_digest(st.session_state, slurry)
                        except ValueError as exc:
                            problem = str(exc)
                        else:
                            problem = ""
                        if st.button("Confirm Measured Lab Results",
                                     key=f"_confirm_lab_{get_slurry_key(slurry, 'btn')}_{load_sig}"
                                         + ("" if owner is None else "_mud_system_" + owner[1]),
                                     help="Confirm the values above are measured and checked for the current well and formulation.",
                                     disabled=bool(problem)):
                            confirm_operational_lab_review(st.session_state, slurry)
                            st.rerun()
                        if problem:
                            st.markdown(problem)
                        else:
                            st.warning("Lab QC has not been confirmed for this fluid; defaults are not measured results.")
                    else:
                        st.success("Lab Results Reviewed")
                continue
            if full_lab:
                qc.setdefault("api_fl", 0.0)
                qc.setdefault("free_water", 0.0)
                qc.setdefault("free_water_45", None)
                qc.setdefault("surface_hardened_hours", None)
                for field, _, kind in THICKENING_TEST_FIELDS:
                    qc.setdefault(field, None if kind == "number" else "")

            # Fetch parameters from Phase V and Phase IV
            p_cement = st.session_state.get("cement_params", {}).get(slurry, {}).get("base_cement", "Cement G Delijan")
            try:
                p_cmt_sg = clean_number(resolve_cement_sg(st.session_state.get("cement_params", {}).get(slurry, {})))
                slurry_vol = clean_number(fluid_data.get(slurry, {}).get("volume"))
                if slurry_vol <= 0:
                    raise ValueError("Phase IV slurry volume must be positive")
                slurry_den = require_positive_density(fluid_data.get(slurry, {}).get("density"))
                # BUG-13: the Phase VII-side gate. An implausible density must be
                # rejected here — before lab quantities are built — with a message
                # that names the problem instead of showing negative gram rows.
                if not (75.0 <= slurry_den <= 180.0):
                    raise ValueError(
                        f"slurry density {slurry_den:.1f} pcf is outside the realistic "
                        "75-180 pcf range for a cement slurry")
            except ValueError as exc:
                st.error(f"{slurry}: invalid input from Phase IV or Phase V ({exc}). Correct it before syncing lab quantities.")
                continue
            
            phase5_df = st.session_state.get("cement_additives_dfs", {}).get(slurry, pd.DataFrame())
            
            current_p5_sig = lab_source_signature(st.session_state, slurry)
            signatures = st.session_state.setdefault("lab_source_signatures", {})

            # Initial generation guard
            if slurry not in st.session_state["lab_grid_dfs"]:
                try:
                    st.session_state["lab_grid_dfs"][slurry] = build_lab_df_from_phase5(
                        phase5_df, base_cement=p_cement,
                        slurry_weight_pcf=slurry_den, slurry_volume_bbl=slurry_vol,
                        cmt_sg=p_cmt_sg, recalculate_mass=True
                    )
                except ValueError as exc:
                    st.error(f"{slurry}: {exc}. Correct the formulation in Phase V before syncing lab quantities.")
                    continue
                st.session_state["lab_initialized_slurries"].append(slurry)
                signatures[slurry] = current_p5_sig
            
            if slurry not in st.session_state["lab_initialized_slurries"]:
                st.session_state["lab_initialized_slurries"].append(slurry)
            last_synced_sig = signatures.get(slurry)
            # FIX (requested, Level 1 #3): computed once here (rather than
            # inline at each of the two use sites below) so the warning
            # text and the button styling can never disagree about whether
            # drift is actually active.
            current_lab_df = st.session_state["lab_grid_dfs"].get(slurry, pd.DataFrame(columns=LAB_GRID_COLUMNS))
            legacy_salt_basis = has_legacy_salt_basis(phase5_df, current_lab_df)
            drifted = (last_synced_sig != current_p5_sig) or legacy_salt_basis
            
            # 1. Additives Section with Reactive Drift Warning
            with ui_sections.section_panel(get_slurry_key(slurry, "blend_panel"), "Blend & Additives (600 mL Cup)"):
                col_h1, col_h2 = st.columns([3, 1])
                with col_h1:
                    if legacy_salt_basis:
                        st.warning("Salt lab rows use the old concentration basis. Use Sync With Phase V to recalculate on % BWOW; Lot No. is preserved.")
                    elif drifted:
                        st.warning("Formulation review required: quantities or well references changed. Sync quantities, or keep existing Lab entries and review the measurements.")
                with col_h2:
                    sync_key = f"_sync_{get_slurry_key(slurry, 'btn')}_{load_sig}"
                    # FIX (requested, Level 1 #3): when the values on screen are
                    # known-stale (drifted), Sync is the one action that matters
                    # on this tab — primary styling reflects that instead of
                    # looking identical to every other secondary button here.
                    if st.button("Sync With Phase V", key=sync_key, type="primary" if drifted else "secondary", help="Re-calculates lab gram quantities using CMT Calculator engine while preserving Lot No."):
                        current_df = st.session_state["lab_grid_dfs"].get(slurry, pd.DataFrame())
                        try:
                            st.session_state["lab_grid_dfs"][slurry] = build_lab_df_from_phase5(
                                phase5_df, base_cement=p_cement,
                                slurry_weight_pcf=slurry_den, slurry_volume_bbl=slurry_vol,
                                cmt_sg=p_cmt_sg, existing_df=current_df,
                                recalculate_mass=True
                            )
                        except ValueError as exc:
                            st.error(f"{slurry}: {exc}. Correct the formulation in Phase V before syncing.")
                            continue
                        signatures[slurry] = current_p5_sig
                        qc["reviewed"] = False
                        revision_key = f"_lab_grid_revision_{slurry}"
                        st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
                        st.rerun()

                if drifted and not legacy_salt_basis:
                    if st.button("Keep Existing Lab Entries", key=f"_keep_lab_{slurry}_{load_sig}",
                                 help="Keep manual entries for review; measured results still require explicit confirmation."):
                        signatures[slurry] = current_p5_sig
                        qc["reviewed"] = False
                        st.rerun()

                current_lab_df = st.session_state["lab_grid_dfs"].get(slurry, pd.DataFrame(columns=LAB_GRID_COLUMNS))
                editor_key = f"_editor_lab_{get_slurry_key(slurry, 'tbl')}_{load_sig}_{st.session_state.get(f'_lab_grid_revision_{slurry}', 0)}"
            
                edited_lab_df = persistent_data_editor(
                    _cement_lab_display(current_lab_df),
                    persist_to=("lab_grid_dfs", slurry),
                    normalize=_canonical_cement_lab_grid,
                    column_config={
                        "_cement_base_water": None,
                        # Allow an unfinished row to reach session state as soon as
                        # its first cell is edited. Completeness is checked by the
                        # phase status and export guard when the user is done.
                        "Material": st.column_config.TextColumn("Material", alignment="center"),
                        "Concentration": st.column_config.TextColumn("Concentration", alignment="center"),
                        "Unit": dict(st.column_config.SelectboxColumn(
                            "Unit / Basis", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"],
                            default="% BWOC"), alignment="center"),
                        "Mass": st.column_config.TextColumn("Mass (g)", default="", alignment="center"),
                        "Lot No": st.column_config.TextColumn("Lot No.", default="", alignment="center")
                    },
                    num_rows="dynamic",
                    key=editor_key,
                    width='stretch'
                )
            
                edited_lab_df = st.session_state["lab_grid_dfs"][slurry]

                # Defensive validation against deleted rows
                if edited_lab_df is None:
                    edited_lab_df = pd.DataFrame(columns=LAB_GRID_COLUMNS)
                else:
                    for c in LAB_GRID_COLUMNS:
                        if c not in edited_lab_df.columns:
                            edited_lab_df[c] = ""
                        
                st.session_state["lab_grid_dfs"][slurry] = edited_lab_df
            
            rheology, rheology_issues = _render_rheology(slurry, qc, load_sig)
            if full_lab:
                with ui_sections.section_panel(get_slurry_key(slurry, "flfw_panel"), "Fluid Loss & Free Water"):
                    ui_sections.subsection_heading("Fluid Loss")
                    col2 = st.container()
                    ui_sections.subsection_heading("Free Water")
                    col3 = st.container()
                    with col2:
                        fl_key = f"_qc_fl_{get_slurry_key(slurry, 'in')}_{load_sig}"
                        qc["api_fl"] = st.number_input(
                            "Collected Filtrate (mL)",
                            min_value=0.0,
                            step=1.0,
                            value=float(qc.get("api_fl", 0.0)),
                            key=fl_key,
                            on_change=_commit_lab_qc,
                            args=(slurry, "api_fl", fl_key),
                            help="API Fluid Loss is twice the measured collected filtrate (30-min test)."
                        )
                        calc_fl = qc["api_fl"] * 2.0
                        st.info(f"API Fluid Loss (mL/30 min): **{calc_fl:.1f}**")
                
                    with col3:
                        water_columns = st.columns(2)
                        fw_key = f"_qc_fw_{get_slurry_key(slurry, 'in')}_{load_sig}"
                        qc["free_water"] = water_columns[0].number_input(
                            "Free Water (90°) (mL)",
                            min_value=0.0,
                            step=0.1,
                            value=float(qc.get("free_water", 0.0)),
                            key=fw_key,
                            on_change=_commit_lab_qc,
                            args=(slurry, "free_water", fw_key), help="Collected Free Water from the existing 250 mL sample basis."
                        )
                        fw45_key = f"_qc_fw45_{get_slurry_key(slurry, 'in')}_{load_sig}"
                        if fw45_key not in st.session_state:
                            st.session_state[fw45_key] = float(qc["free_water_45"]) if qc["free_water_45"] is not None else None
                        qc["free_water_45"] = water_columns[1].number_input(
                            "Free Water (45°) (mL)",
                            min_value=0.0, step=0.1, value=None, key=fw45_key,
                            on_change=_commit_lab_qc, args=(slurry, "free_water_45", fw45_key), help="Collected Free Water from the existing 250 mL sample basis."
                        )
                
                tt_valid = _render_thickening_test(slurry, qc, load_sig)
                compressive, comp_valid = _render_compressive(slurry, qc, load_sig, bhst, st.session_state.get("well_data", {}).get("bhsp", ""))

            else:
                compressive, comp_valid, tt_valid = {}, True, True

            try:
                validate_lab_masses(edited_lab_df)
                masses_valid = True
            except ValueError as exc:
                masses_valid = False
                st.error(f"{slurry}: {exc}. Correct the lab mass before confirming or exporting.")
            collection_valid = True
            if full_lab:
                try:
                    validate_lab_collection_results(qc)
                    collection_valid = True
                except ValueError as exc:
                    collection_valid = False
                    st.markdown(f"{slurry}: {exc}. Enter both Free Water measurements and Surface Sample Hardening Time (h) before confirming.")
            temperature_valid = lab_temperature_valid(bhct, bhst)
            with ui_sections.section_panel(get_slurry_key(slurry, "review_panel"), "Lab Review"):
                review_matches = (comp_valid and temperature_valid and tt_valid and masses_valid and collection_valid and not rheology_issues
                                  and qc.get("reviewed", False)
                                  and qc.get("review_signature") == lab_review_signature(qc, edited_lab_df)
                                  and signatures.get(slurry) == current_p5_sig)
                if review_matches:
                    st.success("Lab Results Reviewed")
                elif st.button("Confirm Measured Lab Results", key=f"_confirm_lab_{get_slurry_key(slurry, 'btn')}_{load_sig}",
                               disabled=not comp_valid or bool(rheology_issues) or drifted or not temperature_valid or not tt_valid or not masses_valid or not collection_valid,
                               help="Confirm the values above are measured and checked for the current well and formulation."):
                    qc["reviewed"] = True
                    qc["review_signature"] = lab_review_signature(qc, edited_lab_df)
                    st.rerun()
                elif not masses_valid:
                    st.markdown("Correct the lab masses before confirming the lab results; unfinished entries remain saved.")
                elif drifted:
                    st.markdown("Sync or keep existing Lab entries before confirming their measured results.")
                elif not temperature_valid:
                    st.markdown("Correct BHCT/BHST before confirming the lab results.")
                elif not tt_valid:
                    st.markdown("Complete the Thickening Time Test fields before confirming the lab results.")
                else:
                    st.warning("Lab QC has not been confirmed for this slurry; defaults are not measured results.")

            # Pull Lab Test Basic Data fields that don't have their own Phase VII
            # widget: BHSP comes from Phase III (shared well property, same as
            # BHST); Base Fluid / Mix Fluid come from Phase V's mass-balance
            # engine (same slurry, lab-basis water requirement); Solution
            # Density is a fixed reference constant (see materials_db.py).
            well_data = st.session_state.get("well_data", {})
            slurry_cement_params = st.session_state.get("cement_params", {}).get(slurry, {})

            # Expose consolidated clean lab payload for Phase X Word export
            payload = {
                "grid": edited_lab_df, "rheology": rheology, "bhct": bhct, "bhst": bhst,
                "bhsp": well_data.get("bhsp", ""),
                "base_fluid": slurry_cement_params.get("base_fluid_gal_sk", ""),
                "mix_water": slurry_cement_params.get("mix_water_gal_sk", ""),
                "mix_fluid": slurry_cement_params.get("mix_fluid_gal_sk", ""),
                "solution_density": materials_db.SOLUTION_DENSITY_PCF,
            }
            if full_lab:
                payload.update(api_fl=qc["api_fl"] * 2.0, api_fl_collected=qc["api_fl"],
                               free_water=qc["free_water"], free_water_45=qc["free_water_45"],
                               surface_hardened_hours=qc["surface_hardened_hours"], compressive=compressive,
                               **{field: qc[field] for field, _, _ in THICKENING_TEST_FIELDS})
            st.session_state[f"lab_payload_{slurry}"] = payload
