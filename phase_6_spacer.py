# phase_6_spacer.py
from uuid import uuid4
import streamlit as st
import pandas as pd
import materials_db
from input_guard import repair_invalid_inputs
from engineering_tools import round_half_up, clean_number, safe_float, require_fluid_density
from editor_state import persistent_data_editor
from phase_4_fluids import render_preflush_material_name
from standalone_spacer import (CONFIG_KEY, DEFAULT_DOSES, MODES, FIELD_COLUMNS, field_rows,
                              formulation_from_state, validate_dose, SYSTEM_CONFIG_KEY, SPACER_SYSTEMS,
                              DEFAULT_THINNER_DOSE, mud_system_formulation,
                              mud_system_spacer_density, spacer_system, validate_system_config)
from project_state import invalidate_document, refresh_mud_system_spacer, retire_spacer_review
import ui_sections

REQUIRED_SPACER_COLS = ["Chemical", "User Input (% or gal)", "Weighting Agent Type"]

def _go_to_fluid_configuration():
    """Select the target phase before the sidebar navigation radio is mounted."""
    st.session_state["_app_mode_key"] = "phase4"


def _commit_preflush_param(field: str, widget_key: str) -> None:
    """BUG-01 (same protection as Phase IV's _commit_fluid_widget): commit the
    last widget edit into preflush_config before a phase-switch rerun can
    garbage-collect this widget."""
    state = st.session_state
    suffix = {"type": "type_select", "nacl_multiplier": "nacl_m", "wash_multiplier": "wash_m", "dead_vol": "dead_vol"}.get(field)
    expected = f"_pf_{suffix}_{str(state.get('last_loaded_hash', 'default_project'))}"
    if ("Pre Flush" not in state.get("fluids_config", {}).get("active", [])
            or suffix is None or widget_key != expected or widget_key not in state):
        return
    config = state.setdefault("preflush_config", {})
    if config.get(field) != state[widget_key] or field not in config:
        config[field] = state[widget_key]
        invalidate_document(state)


def _commit_standalone_spacer(field, widget_key):
    state = st.session_state
    load_sig = str(state.get("last_loaded_hash", "default_project"))
    if ("Spacer" not in state.get("fluids_config", {}).get("active", [])
            or spacer_system(state) != "Spacer"
            or widget_key != f"_standalone_spacer_{field}_{load_sig}" or widget_key not in state):
        return
    config = state.setdefault(CONFIG_KEY, {})
    if config.get(field) != state[widget_key]:
        invalidate_document(state)
    config[field] = state[widget_key]


def _commit_spacer_doses(owner, field=None):
    state = st.session_state
    load_sig, generation = owner
    if ("Spacer" not in state.get("fluids_config", {}).get("active", [])
            or load_sig != str(state.get("last_loaded_hash", "default_project"))
            or owner != state.get("_standalone_spacer_dose_owner")):
        return
    config = state.setdefault(CONFIG_KEY, {})
    fields = DEFAULT_DOSES if field is None else (field,)
    changed = remount = False
    for name in fields:
        key = f"_standalone_spacer_{name}_{load_sig}_{generation}"
        default = DEFAULT_DOSES[name]
        if field is None:
            value = default
            remount |= state.get(key, default) != default
        elif key in state:
            value = state[key]
            if value is not None:
                try:
                    validate_dose(name, value)
                except ValueError:
                    # Keep an invalid widget value only in this view. The saved draft stays unfinished.
                    value = None
        else:
            return
        changed |= value != config.get(name, default)
        if value == default:
            config.pop(name, None)
        else:
            config[name] = value
    if field is None and (changed or remount):
        # A late value from a reset/replaced form cannot restore the old dose.
        state.pop("_standalone_spacer_dose_owner", None)
    if changed:
        qc = state.get("lab_qc_params", {}).get("Spacer")
        if isinstance(qc, dict):
            qc["reviewed"] = False
        state.pop("lab_payload_Spacer", None)
        state.get("lab_source_signatures", {}).pop("Spacer", None)
        invalidate_document(state)


def _render_spacer_doses(config, load_sig):
    state = st.session_state
    owner = state.get("_standalone_spacer_dose_owner")
    if owner is None or owner[0] != load_sig:
        owner = state["_standalone_spacer_dose_owner"] = (load_sig, uuid4().hex)
    generation = owner[1]
    valid = True
    with st.expander("Additive Dosage"):
        for (field, label), column in zip((
            ("o_spacer_dose", "O-Spacer (lb/US bbl Fresh Water)"),
            ("surfactant_dose", "Surfactant (US gal/US bbl Fresh Water)"),
            ("defoamer_dose", "Defoamer (lb/US bbl Fresh Water)"),
        ), st.columns(3)):
            key = f"_standalone_spacer_{field}_{load_sig}_{generation}"
            value = config.get(field, DEFAULT_DOSES[field])
            draft = state.get(key)
            if draft is not None:
                try:
                    validate_dose(field, draft)
                except ValueError:
                    value = draft
                    valid = False
                    column.warning("Enter a finite nonnegative dosage with at most three decimal places.")
            # Seed display state on each render without giving the native clear action a numeric fallback.
            state[key] = value
            column.number_input(label, value=None, step=.001, format="%.3f", key=key,
                                on_change=_commit_spacer_doses, args=(owner, field))
        st.button("Reset to Defaults", key=f"_standalone_spacer_reset_doses_{load_sig}_{generation}",
                  on_click=_commit_spacer_doses, args=(owner,))
    return valid


def _commit_spacer_system(owner, field):
    state = st.session_state
    load_sig, generation = owner
    key = f"_spacer_system_{field}_{load_sig}_{generation}"
    fluids = state.get("fluids_config", {})
    if ("Spacer" not in fluids.get("active", []) or key not in state
            or owner != state.get("_spacer_system_owner")
            or load_sig != str(state.get("last_loaded_hash", "default_project"))):
        return
    value = state[key]
    current = spacer_system(state)
    config = fluids.get(SYSTEM_CONFIG_KEY, {})
    if field == "system":
        if value == current:
            return
        params = fluids.setdefault("params", {})
        row = state.get("fluid_data", {}).get("Spacer")
        if value == "Mud System" and "Spacer" not in params and isinstance(row, dict):
            params["Spacer"] = {name: row[name] for name in ("volume", "density", "pump_rate", "material_name")
                                if name in row}
        elif value == "Spacer" and isinstance(row, dict):
            draft = params.get("Spacer", {})
            raw = draft.get("density", "")
            try:
                density = require_fluid_density("Spacer", raw)
            except ValueError:
                density = 0.0
            row.update(density=raw, effective_density=density,
                       material_name=draft.get("material_name", materials_db.DEFAULT_MATERIAL_NAMES["Spacer"]))
        state.pop("_spacer_system_owner", None)
        state.pop("_spacer_system_lab_owner", None)
        state.pop("_standalone_spacer_dose_owner", None)
    else:
        if current != "Mud System":
            return
        try:
            validate_system_config({"system": current, field: value})
        except ValueError:
            value = None
        default = DEFAULT_THINNER_DOSE if field == "thinner_dose" else None
        if value == config.get(field, default):
            return
    fluids[SYSTEM_CONFIG_KEY] = {"system": current, **config, field: value}
    retire_spacer_review(state)
    refresh_mud_system_spacer(state)


def _render_spacer_system(load_sig):
    state = st.session_state
    owner = state.get("_spacer_system_owner")
    if owner is None or owner[0] != load_sig:
        owner = state["_spacer_system_owner"] = (load_sig, uuid4().hex)
    generation = owner[1]
    system = spacer_system(state)
    key = f"_spacer_system_system_{load_sig}_{generation}"
    state[key] = system
    st.radio("Spacer system", SPACER_SYSTEMS, horizontal=True, key=key,
             on_change=_commit_spacer_system, args=(owner, "system"))
    if system == "Spacer":
        _render_standalone_spacer(load_sig)
        return

    fluids = state["fluids_config"]
    config = fluids[SYSTEM_CONFIG_KEY]
    source = fluids.get("params", {}).get("Spacer", state.get("fluid_data", {}).get("Spacer", {}))
    volume = safe_float(source.get("volume"), None)
    programmed = "Not set" if volume is None else f"{round_half_up(volume, 1):,.1f} bbl"
    st.markdown(f"Programmed volume: **{programmed}** (Phase IV)")
    try:
        weight = mud_system_spacer_density(state)
    except ValueError:
        st.warning("Enter valid Mud Weight in Phase II & III.")
    else:
        st.markdown(f"Mud weight: **{weight:g} pcf** (Phase II & III)")
    for column, field, label, default in zip(
            st.columns(2), ("dead_vol", "thinner_dose"), ("Dead volume (bbl)", "Magneset Thinner (lb/bbl)"),
            (None, DEFAULT_THINNER_DOSE)):
        key = f"_spacer_system_{field}_{load_sig}_{generation}"
        value = config.get(field, default)
        draft = state.get(key)
        try:
            validate_system_config({"system": system, field: draft})
        except ValueError as exc:
            value = draft
            column.warning(str(exc))
        state[key] = value
        column.number_input(label, value=None, step=.001, format="%.3f", key=key,
                            on_change=_commit_spacer_system, args=(owner, field),
                            help="Dispersant, per barrel of Mud" if field == "thinner_dose" else None)
    try:
        recipe = mud_system_formulation(state)
    except ValueError as exc:
        st.warning(str(exc))
    else:
        st.markdown(f"Required Mud: **{round_half_up(recipe['required_mud_bbl'], 1):,.1f} bbl**")
        st.markdown(f"Required Magneset Thinner: **{round_half_up(recipe['required_thinner_lb'], 1):,.1f} lb**")


def _standalone_field_display(recipe):
    """Cement field presentation rules; keep the shared Word projection intact."""
    rows = field_rows(recipe)
    for row, material in zip(rows, recipe["materials"]):
        for source, column in (("base", FIELD_COLUMNS[3]), ("gross", FIELD_COLUMNS[5])):
            amount = round_half_up(material[source], 1 if material["unit"] == "lb" else 2)
            precision = 2 if material["unit"] == "gal" and round(amount, 1) != amount else 1
            row[column] = f"{amount:.{precision}f} {material['unit']}"
        row[FIELD_COLUMNS[4]] = f"{round_half_up(material['dose'], 3):.3f} {material['unit']}/bbl"
    return rows


def _render_standalone_spacer(load_sig):
    """Operator inputs only; quantities are a fresh projection of current sources."""
    config = st.session_state.setdefault(CONFIG_KEY, {})
    job = st.session_state.get("job_type", 'CSG 20"')
    config.setdefault("tank_name", materials_db.get_tank_name(job))
    specs = [(config, field, label, 0., None, False) for field, label in (
        ("dead_vol", "Spacer Dead Volume"), ("limestone_available_lb", "Available Limestone inventory"),
        ("barite_available_lb", "Available Barite inventory")) if config.get(field) is not None]
    if repair_invalid_inputs(specs, f"standalone_spacer_{load_sig}"):
        invalidate_document(st.session_state)
        return
    choices = {"mode": MODES, "tank_name": materials_db.get_available_tanks(job)}
    for field, label in (("mode", "Weighting agent mode"), ("tank_name", "Mixing tank")):
        key = f"_standalone_spacer_{field}_{load_sig}"
        if config.get(field) is not None and config[field] not in choices[field]:
            config[field] = None
            st.session_state[key] = None
            invalidate_document(st.session_state)
        if key not in st.session_state:
            st.session_state[key] = config.get(field)
        options = choices[field]
        config[field] = st.selectbox(label, options, index=None, key=key,
                                    on_change=_commit_standalone_spacer, args=(field, key))
    fields = [("dead_vol", "Dead volume (bbl)")]
    if config.get("mode") == "Limestone + Barite":
        fields += [("limestone_available_lb", "Available limestone (lb)"),
                   ("barite_available_lb", "Available barite (lb)")]
    for field, label in fields:
        key = f"_standalone_spacer_{field}_{load_sig}"
        if key not in st.session_state:
            st.session_state[key] = config.get(field)
        config[field] = st.number_input(label, min_value=0., value=None, step=1., key=key,
                                        on_change=_commit_standalone_spacer, args=(field, key))
    if not _render_spacer_doses(config, load_sig):
        return
    try:
        recipe = formulation_from_state(st.session_state)
    except ValueError as exc:
        invalidate_document(st.session_state)
        st.warning(str(exc))
        return
    ui_sections.subsection_heading("Spacer additives data")
    st.write(f"Volume: {recipe['volume_bbl']:.1f} bbl | Weight: {recipe['density_pcf']:g} pcf")
    st.write(f"Fresh water: {recipe['water_base_bbl']:.2f} bbl (target batch); "
             f"{recipe['water_total_bbl']:.2f} bbl (incl. dead volume).")
    with st.container(key="b8_static_spacer_additives", border=False, gap=None):
        st.table(pd.DataFrame(_standalone_field_display(recipe)))
    if recipe["inventory"]:
        inventory_headers = {
            "available_lb": "Available (lb)",
            "used_lb": "Used (lb)",
            "remaining_lb": "Remaining (lb)",
        }
        with st.container(key="b8_static_spacer_inventory", border=False, gap=None):
            st.table(pd.DataFrame([{"Material": name, **{inventory_headers.get(key, key): f"{round_half_up(value, 1):.1f}"
                                 for key, value in values.items()}} for name, values in recipe["inventory"].items()]))
        st.markdown("Weighting solids: " + "; ".join(f"{name}: {pct:.2f}%" for name, pct in recipe["weighting_pct"].items()))
    st.info(f"**Generated Note:** {recipe['note']}")

def get_spacer_key(name: str, prefix: str) -> str:
    sanitized = "".join(c if c.isalnum() else "_" for c in str(name)).lower()
    return f"{prefix}_{sanitized}"

def compute_preflush_payload(preflush_config: dict, pf_info: dict) -> dict:
    """Compatibility entry to the single current preparation authority."""
    from project_state import preflush_payload
    return preflush_payload(preflush_config, pf_info)


def render():
    ui_sections.phase_heading("Phase VI: Pre-flush & Spacer")

    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))
    
    # 1. Strict SSOT Derivation from Phase IV
    active_pipeline = st.session_state.get("fluids_config", {}).get("active", [])
    fluid_data = st.session_state.get("fluid_data", {})
    
    has_preflush = "Pre Flush" in active_pipeline
    spacer_archetypes = ["Spacer"]
    active_spacers = [f for f in active_pipeline if f in spacer_archetypes]
    
    # Invalidate stale Pre-flush state if deselected upstream
    if not has_preflush:
        st.session_state["preflush_calc"] = None

    if not has_preflush and not active_spacers:
        st.info("Spacer Ahead/Behind are operational fluids configured in Phase IV; no chemical formulation is required.")
        if any(name in active_pipeline for name in ("Spacer Ahead", "Spacer Behind")):
            return
        st.warning("⚠ Neither Pre-flush nor Spacer was selected in Phase IV.")
        st.button("→ Go to Phase IV to select fluids", type="primary",
                  on_click=_go_to_fluid_configuration)
        return

    # Canonical State Initializations
    if "preflush_config" not in st.session_state:
        st.session_state["preflush_config"] = {
            "type": "Combined (Water + NaCl + Wash)",
            "nacl_multiplier": 126.0,
            "wash_multiplier": 3.0, "dead_vol": None
        }
    if "spacer_dfs" not in st.session_state:
        st.session_state["spacer_dfs"] = {}
    if "spacer_initialized_names" not in st.session_state:
        st.session_state["spacer_initialized_names"] = []
    if has_preflush:
        config = st.session_state["preflush_config"]
        kind = config.get("type", "Combined (Water + NaCl + Wash)")
        bounded = []
        if kind in ("Brine (Water + NaCl)", "Combined (Water + NaCl + Wash)", "Combined / Custom") and "nacl_multiplier" in config:
            bounded.append((config, "nacl_multiplier", "Preflush salt ratio", 0.0, None, False))
        if kind in ("Water + Chemical Wash", "Chemical Wash", "Combined (Water + NaCl + Wash)", "Combined / Custom") and "wash_multiplier" in config:
            bounded.append((config, "wash_multiplier", "Preflush wash ratio", 0.0, None, False))
        if config.get("dead_vol") is not None:
            bounded.append((config, "dead_vol", "Pre Flush Dead Volume", 0.0, None, False))
        if repair_invalid_inputs(bounded, f"phase6_{load_sig}"):
            return

    # -------------------------------------------------------------
    # 1. PRE-FLUSH CONFIGURATION
    # -------------------------------------------------------------
    if has_preflush:
        with ui_sections.section_panel("phase6_preflush", "Pre-flush formulation"):
            with st.tabs(["Pre-flush"], key="_phase6_preflush_tabs")[0]:
                pf_info = fluid_data.get("Pre Flush", {})
                pf_vol = safe_float(pf_info.get("volume"), None) if isinstance(pf_info, dict) else None
                try:
                    if pf_vol is None or pf_vol < 0:
                        raise ValueError("Pre Flush volume must be a finite nonnegative number.")
                    pf_eff_density = require_fluid_density("Pre Flush", pf_info.get("density"))
                except (TypeError, ValueError, OverflowError) as exc:
                    invalidate_document(st.session_state)
                    st.error(f"Phase IV: {exc} Review the Pre Flush source before formulation.")
                    st.button("→ Go to Phase IV to repair Pre Flush", on_click=_go_to_fluid_configuration)
                    return
                # Effective density is a projection, never a second measured source.
                pf_info["effective_density"] = pf_eff_density
                pf_density_str = str(pf_info["density"])
                render_preflush_material_name()

                st.info(
                    f"**Phase IV — Volume:** {pf_vol:.1f} bbl | **Target density:** {pf_density_str} pcf"
                )

                pf_cfg = st.session_state["preflush_config"]
                pf_types = [
                    "Fresh Water Only",
                    "Water + Chemical Wash",
                    "Brine (Water + NaCl)",
                    "Combined (Water + NaCl + Wash)"
                ]
        
                cur_type = pf_cfg.get("type", "Combined (Water + NaCl + Wash)")
                if cur_type in ["Chemical Wash", "Water + Chemical Wash"]:
                    cur_type = "Water + Chemical Wash"
                elif cur_type in ["Combined / Custom", "Combined (Water + NaCl + Wash)"]:
                    cur_type = "Combined (Water + NaCl + Wash)"

                type_idx = pf_types.index(cur_type) if cur_type in pf_types else 3
        
                # Transient key starts with '_' to avoid JSON bloat
                selected_type = st.selectbox(
                    "Fluid Type",
                    options=pf_types,
                    index=type_idx,
                    key=f"_pf_type_select_{load_sig}",
                    on_change=_commit_preflush_param,
                    args=("type", f"_pf_type_select_{load_sig}")
                )
                pf_cfg["type"] = selected_type

                # Engineering Physical Guardrail
                if selected_type == "Fresh Water Only" and pf_eff_density > 65.0:
                    st.warning(
                        f"**Engineering Note:** Pure fresh water has a physical density of ~62.4 pcf. "
                        f"Your Phase IV design density is **{pf_eff_density:.1f} pcf**. "
                        "Consider using Brine (Water + NaCl) if density maintenance is required."
                    )

                dead_key = f"_pf_dead_vol_{load_sig}"
                if dead_key not in st.session_state:
                    st.session_state[dead_key] = pf_cfg.get("dead_vol", 0.0)
                st.number_input("Dead volume (bbl)", min_value=0.0, value=None, step=1.0, key=dead_key,
                                on_change=_commit_preflush_param, args=("dead_vol", dead_key),
                                help="Additional Fresh Water for preparation; the programmed pumped volume is unchanged.")
                payload = None
                try:
                    payload = compute_preflush_payload(pf_cfg, pf_info)
                except (ValueError, TypeError, ArithmeticError) as exc:
                    st.session_state["preflush_calc"] = None
                    invalidate_document(st.session_state)
                    st.warning(str(exc))
                if payload is not None:
                    nacl_mult = payload["nacl_multiplier"]
                    wash_mult = payload["wash_multiplier"]
                    nacl_amt = payload["nacl_lbs"]
                    wash_amt = payload["wash_gal"]
                    water_amt = payload["water_bbl"]

                if selected_type == "Fresh Water Only":
                    if payload is not None:
                        st.info(f"**Water volume required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")
                    if payload is not None:
                        st.info(f"**Generated Note:** Pump **{pf_vol:.1f} bbl** Fresh Water ahead as mechanical wash.")

                elif selected_type == "Water + Chemical Wash":
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        if payload is not None:
                            st.info(f"**Preparation water:**\n\n**{water_amt:.1f}** bbl")
                    with col2:
                        wash_mult = st.number_input(
                            "Wash ratio (gal/bbl water)",
                            min_value=0.0,
                            step=0.5,
                            value=float(pf_cfg.get("wash_multiplier", 3.0)),
                            key=f"_pf_wash_m_{load_sig}",
                            on_change=_commit_preflush_param,
                            args=("wash_multiplier", f"_pf_wash_m_{load_sig}")
                        )
                        pf_cfg["wash_multiplier"] = wash_mult
                    with col3:
                        if payload is not None:
                            wash_amt = payload["wash_gal"]
                        if payload is not None:
                            st.info(f"**Chemical wash amount:**\n\n**{wash_amt:.1f}** gal")
                    if payload is not None:
                        st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")

                elif selected_type == "Brine (Water + NaCl)":
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        if payload is not None:
                            st.info(f"**Preparation water:**\n\n**{water_amt:.1f}** bbl")
                    with col2:
                        nacl_mult = st.number_input(
                            "NaCl ratio (lb/bbl water)",
                            min_value=0.0,
                            step=1.0,
                            value=float(pf_cfg.get("nacl_multiplier", 126.0)),
                            key=f"_pf_nacl_m_{load_sig}",
                            on_change=_commit_preflush_param,
                            args=("nacl_multiplier", f"_pf_nacl_m_{load_sig}")
                        )
                        pf_cfg["nacl_multiplier"] = nacl_mult
                    with col3:
                        if payload is not None:
                            nacl_amt = payload["nacl_lbs"]
                        if payload is not None:
                            st.info(f"**NaCl amount:**\n\n**{nacl_amt:.1f}** lb")
                    if payload is not None:
                        st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")

                else:  # Combined (Water + NaCl + Wash)
                    col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, 1.2])
                    with col1:
                        if payload is not None:
                            st.info(f"**Preparation water:**\n\n**{water_amt:.1f}** bbl")
                    with col2:
                        nacl_mult = st.number_input(
                            "NaCl (lb/bbl)",
                            min_value=0.0,
                            step=1.0,
                            value=float(pf_cfg.get("nacl_multiplier", 126.0)),
                            key=f"_pf_nacl_m_{load_sig}",
                            on_change=_commit_preflush_param,
                            args=("nacl_multiplier", f"_pf_nacl_m_{load_sig}")
                        )
                        pf_cfg["nacl_multiplier"] = nacl_mult
                        if payload is not None:
                            nacl_amt = payload["nacl_lbs"]
                        if payload is not None:
                            st.info(f"**NaCl:** {nacl_amt:.1f} lb")
                    with col3:
                        wash_mult = st.number_input(
                            "Wash (gal/bbl)",
                            min_value=0.0,
                            step=0.5,
                            value=float(pf_cfg.get("wash_multiplier", 3.0)),
                            key=f"_pf_wash_m_{load_sig}",
                            on_change=_commit_preflush_param,
                            args=("wash_multiplier", f"_pf_wash_m_{load_sig}")
                        )
                        pf_cfg["wash_multiplier"] = wash_mult
                        if payload is not None:
                            wash_amt = payload["wash_gal"]
                        if payload is not None:
                            st.info(f"**Wash:** {wash_amt:.1f} gal")
                    with col4:
                        if payload is not None:
                            st.metric("Preparation water", f"{water_amt:.1f} bbl")
                    if payload is not None:
                        st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")

                # Transient view of the current canonical preparation.
                st.session_state["preflush_calc"] = payload

            st.markdown("---")

    # -------------------------------------------------------------
    # 2. SPACER CONFIGURATION
    # -------------------------------------------------------------
    if active_spacers:
        with ui_sections.section_panel("phase6_spacer", "Spacer formulation"):
            tabs = st.tabs(active_spacers, key="_phase6_spacer_tabs")

            for i, spacer_name in enumerate(active_spacers):
                with tabs[i]:
                    if spacer_name == "Spacer":
                        _render_spacer_system(load_sig)
                        continue
