# phase_10_procedure.py
import streamlit as st
import ui_sections
import pandas as pd
import io
import hashlib
import math
import os
import re
import sys
import time
from collections import deque
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path
from well_report import canonical_report_source, prepared_well_report, postprocess_well_report
from centralizer_report import prepare_report as prepare_centralizer_report, NOTE_BODY as CENTRALIZER_NOTE_BODY
from centralizer_adapter import centralizer_applicable
from cement_chart_report import prepared_cement_report
from rheology import RPM_ORDER, RHEOLOGY_DATASETS
from placement import (target_depth, top_label, host_label, slurry_intervals, EXCESS_FIELDS,
                       resolve_report_excess, summary_config_for_job, hardware_choices,
                       hardware_row_metadata, target_row_metadata, hardware_context_label, summary_overlap_applies,
                       HOST_DESCRIPTIONS, SUMMARY_VERSION, TIE_BACK_ORIGINS, SQUEEZE_SCOPES)
from datetime import date, datetime
import materials_db
import pumping_simulation
from well_schematic_adapter import prepare_schematic, source_signature as schematic_source_signature
from engineering_tools import (round_half_up, clean_number, normalize_additive_mix,
                               resolve_physical_state, compute_phase_status, WORD_ADVISORY_PHASES, safe_float,
                               parse_effective_numeric, require_nonnegative_number, THICKENING_TEST_FIELDS, BBL_TO_CUFT, format_to_hr_mm, normalize_digits)
try:
    from docxtpl import DocxTemplate
except ModuleNotFoundError as exc:
    if exc.name != "docxtpl":
        raise
    # A deployment without the root requirements.txt must still let the
    # operator open Phase X and read the missing-dependency instruction.
    DocxTemplate = None
from project_filenames import cementing_program_basename
from project_state import (fingerprint, prepare_calculations, sync_report_text,
                           accept_report_text, restore_previous_text, invalidate_document)

TEMPLATE_PATH = Path(__file__).resolve().parent / "master_template.docx"

SLURRY_ARCHETYPES = materials_db.PLACEMENT_SLURRIES
REPORT_SLURRY_ORDER = ["Lead", "Lead #1", "Lead #2", "Main", "Tail"]

def _word_download_filename(doc_control):
    return cementing_program_basename(doc_control) + ".docx"


def _word_program_quantities(row):
    row = dict(row)
    for key, decimals in (("yield_cuft_sk", 3), ("solution", 1),
                          ("mix_water_bbl", 1), ("total_sacks", 1), ("total_water_bbl", 1)):
        value = safe_float(row.get(key), None)
        if value is not None:
            row[key] = f"{value:.{decimals}f}"
    return row


def _word_rheology(source_rheology):
    """Shared presentation of admitted readings/fits; never refit or edit sources."""
    rheology = {}
    for dataset, _ in RHEOLOGY_DATASETS:
        source = source_rheology.get(dataset, {})
        selected = source.get("selected", False)
        rendered = {str(rpm): "-" for rpm in RPM_ORDER}
        for rpm in RPM_ORDER:
            value = source.get("readings", {}).get(str(rpm))
            if selected and value is not None:
                rendered[str(rpm)] = f"{value:g}"
        for field, decimals in (("pv_cp", 3), ("ty_lbf_100ft2", 2), ("iod", 3)):
            value = source.get(field)
            rendered[field] = f"{value:.{decimals}f}" if selected and value is not None else "-"
        for field in ("gel_10_sec", "gel_10_min"):
            value = source.get(field, "-")
            rendered[field] = f"{value:g}" if selected and isinstance(value, (int, float)) else "-"
        rheology[dataset] = rendered
    return rheology


def _word_fluid_number(value, decimals, *, density=False):
    """Format admitted decimal text only; preserve values and range order.

    This is a terminal Word view, not a validator or engineering input parser.
    Missing/invalid markers retain their original representation.
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = normalize_digits(value).strip()
        parts = re.split(r'\s*([-/])\s*', text)
        scalar = r'(?:\d+(?:\.\d*)?|\.\d+)'
        if not density:
            scalar = r'\+?' + scalar
            if len(parts) > 3 or '/' in parts[1::2]:
                return value
        if not all(re.fullmatch(scalar, part) for part in parts[::2]):
            return value
    else:
        parts = [str(value)]
    try:
        numbers = [Decimal(part) for part in parts[::2]]
    except InvalidOperation:
        return value
    if not all(number.is_finite() and number > 0 for number in numbers):
        return value
    rendered = []
    for source, number in zip(parts[::2], numbers):
        whole, _, fraction = format(number, 'f').partition('.')
        if not density:
            fraction = fraction.rstrip('0')
        rendered.append(('+' if source.startswith('+') else '') + whole + '.' + fraction.ljust(decimals, '0'))
    result = rendered[0]
    for separator, number in zip(parts[1::2], rendered[1:]):
        result += ('–' if separator == '-' else '/') + number
    return result


def _word_fluid_rows(rows, *, for_export=True):
    """One copied HH:MM projection; previews stay editable for blocked plans."""
    rendered = deepcopy(rows)
    previous = 0
    for row in rendered:
        duration = safe_float(row.get("duration_min"), None)
        cumulative = safe_float(row.get("cumul_time_min"), None)
        if duration is None or cumulative is None:
            continue  # Incomplete previews retain existing markers/admission.
        boundary_text = format_to_hr_mm(cumulative)
        hours, minutes = map(int, boundary_text.split(":"))
        boundary = hours * 60 + minutes
        allocated = boundary - previous
        if duration > 0 and allocated == 0:
            if for_export:
                invalidate_document(st.session_state)
                raise ValueError(f"Word HH:MM cannot represent the positive pumping duration for {row.get('name', 'stage')} "
                                 "without 00:00. Adjust the pumping plan to export Word.")
            # Preview only: keep the original token; strict Word entry points reject.
        else:
            row["duration_str"] = format_to_hr_mm(allocated)
        row["cumul_time_str"] = boundary_text
        previous = boundary
    return rendered


def _word_temperature(value):
    number = safe_float(value, None)
    return f"{round_half_up(number, 1):.1f}" if number is not None else value


def _word_date(value):
    """Project complete Gregorian dates only; leave legacy tokens untouched."""
    text = value.date().isoformat() if isinstance(value, datetime) else value.isoformat() if isinstance(value, date) else value
    if isinstance(text, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        try:
            date.fromisoformat(text)
        except ValueError:
            return value
        return f"{text[:4]}/{text[8:10]}/{text[5:7]}"
    return value


def _word_quantity_context(context):
    """Format a template-only copy after report arithmetic; retain raw context."""
    slurries = []
    for slurry in context.get("slurries", []):
        row = _word_program_quantities(dict(slurry, lab=dict(slurry.get("lab", {}))))
        for key in ("base_fluid", "mix_water", "mix_fluid"):
            value = safe_float(row["lab"].get(key), None)
            if value is not None:
                row["lab"][key] = f"{value:.3f}"
        for key in ("bhct", "bhst", "uca_temp", "crush_temp"):
            if key in row["lab"]:
                row["lab"][key] = _word_temperature(row["lab"][key])
        for key in ("bhsp", "uca_pressure", "crush_pressure"):
            value = safe_float(row["lab"].get(key), None)
            if value is not None and math.isfinite(value):
                row["lab"][key] = f"{round_half_up(value, 0):.0f}"
        if "compressive" in row["lab"]:
            data = row["lab"]["compressive"]
            results = []
            for test, title, fields in (
                ("uca", "UCA", ("cs_8", "cs_12", "cs_24")),
                ("crush", "CRUSH TEST", tuple(f"force_{i}" for i in range(1, 5))),
            ):
                source = data.get(test, {})
                selected = source.get("selected", False)
                for field in fields:
                    value = source.get(field)
                    row["lab"][f"{test}_{field}"] = str(value) if selected and value is not None else "-"
                if selected:
                    results.append(f"24 hour Elapsed Time & Total Compressive Strength is {source['result']} psi ({title})")
            row["lab"]["compressive_result"] = _escape_xml_special_chars("; ".join(results))
        if "thickening_cell" in row["lab"]:
            cell = row["lab"]["thickening_cell"]
            row["lab"]["thickening_cell"] = str(cell) if isinstance(cell, (int, float)) else "-"
        # Terminal Rheology presentation only; canonical readings/fits stay numeric.
        if "rheology" in row["lab"]:
            row["lab"]["rheology"] = _word_rheology(row["lab"]["rheology"])
        slurries.append(row)
    rendered = dict(context, slurries=slurries)
    for key in ("date", "request_date", "prepared_date", "checked_date", "approved_date", "revision_date"):
        if key in context:
            rendered[key] = _word_date(context[key])
    if "well_data" in context:
        rendered["well_data"] = dict(context["well_data"])
        if "bhst" in rendered["well_data"]:
            rendered["well_data"]["bhst"] = _word_temperature(rendered["well_data"]["bhst"])
    if "fluids_train" in context:
        rendered["fluids_train"] = _word_fluid_rows(context["fluids_train"])
        for row in rendered["fluids_train"]:
            if row.get("name") == "Displacement Fluid":
                volume = safe_float(row.get("volume"), None)
                if type(row.get("volume")) is not bool and volume is not None and math.isfinite(volume) and volume >= 0:
                    row["volume"] = str(row["volume"]) + "*"
            for key, decimals in (("pump_rate", 1), ("density", 1)):
                if key in row:
                    row[key] = _word_fluid_number(row[key], decimals, density=key == "density")
    if rendered.get("fluids_train") and "total_pump_time_hhmm" in context:
        rendered["total_pump_time_hhmm"] = rendered["fluids_train"][-1].get("cumul_time_str", context["total_pump_time_hhmm"])
    if context.get("has_scavenger"):
        rendered["scavenger"] = _word_program_quantities(context["scavenger"])
    if context.get("has_spacer"):
        spacer = dict(context["standalone_spacer"], lab=dict(context["standalone_spacer"]["lab"]))
        if "bhct" in spacer["lab"]:
            spacer["lab"]["bhct"] = _word_temperature(spacer["lab"]["bhct"])
        spacer["lab"]["rheology"] = _word_rheology(spacer["lab"]["rheology"])
        spacer["lab_rows"] = []
        for row in context["standalone_spacer"]["lab_rows"]:
            concentration, mass = float(row["Concentration"]), float(row["Mass"])
            water = row["Code"] == "Fresh Water"
            spacer["lab_rows"].append(dict(row, **{
                "Concentration": "1.0" if water else (f"{concentration:.3f}" if round(concentration, 2) != concentration else f"{concentration:.2f}"),
                "Design Unit": "1.0" if water else "FW " + row["Design Unit"].split()[0],
                "Mass": f"{mass:.1f}" if water or mass >= 10 else f"{mass:.2f}",
            }))
        spacer["lab_mass_g"] = f"{spacer['lab_mass_g']:.1f}"
        rendered["standalone_spacer"] = spacer
    return rendered


def active_slurry_names(active_fluids):
    """Slurry members of the active fluid train (case/space-insensitive
    archetype match). Extracted so the F3 unreadable-volume gate at the top
    of build_master_context and the slurry payload section below share ONE
    matcher instead of two divergent copies."""
    return [f for f in active_fluids
            if any(f.replace(" ", "").lower() == s.replace(" ", "").lower()
                   for s in SLURRY_ARCHETYPES)]

class NoteCounter:
    """
    Assigns sequential NOTE numbers as notes are generated, in the exact order
    they will appear in the final Word document. NEVER hardcode a "NOTE N:"
    number anywhere else in this codebase or in the Word template — every
    number must come from calling .next() on an instance of this class, in
    document order. This is the fix for the numbering drift/collisions found
    in real NIDC reference documents (e.g. CSG 20" silently skips numbers 5-6;
    LNR 7" issues two different notes both labeled "NOTE 8", corrupting every
    note number after it). A single running counter makes both classes of
    error structurally impossible.
    """
    def __init__(self, reserved_numbers=()):
        self.n = 0
        self.reserved_numbers = set(reserved_numbers)

    def next(self, body_text: str) -> str:
        """Consumes the next sequence number and returns the full 'NOTE N: ...' string."""
        self.n += 1
        while self.n in self.reserved_numbers:
            self.n += 1
        return f"NOTE {self.n}: {body_text}"


class StepCounter:
    """
    Marks top-level procedure steps and numbers them in printed order.

    Why this exists: verified against all 8 real reference documents that 7
    of the 8 job-type families (everything except CMT SQUEEZE) number their
    steps using Word's own invisible list auto-numbering (no digit characters
    are actually present in the paragraph text — confirmed via each
    document's own <w:numPr> XML), while CMT SQUEEZE instead types the
    number as literal text ("1. Clean up..."). The exported Word document is
    built from ONE single template paragraph that gets cloned once per
    generated procedure line (see the {%p for line in procedure_steps %}
    construct in master_template.docx) — a single template paragraph can't
    switch numbering styles per job type, so every branch must now emit the
    same, unambiguous convention: a literal "N. " prefix on every real step,
    with numbering restarting at 1 for each new procedure. Multi-line blocks
    (the additive mixing instructions) and inline Notes are NOT steps and
    must never consume a number — insert them into the `lines` list as plain
    strings, without going through this counter at all, exactly as
    `mixing_proc_text`, `rot_note`, `shoe_track_note`, and `bumping_note` do
    in every branch below.
    """
    _MARKER = "\ue000CMT_STEP\ue001"

    def __init__(self):
        self.n = 0

    def next(self, body_text: str) -> str:
        """Defer numbering until pump steps are inserted in their final place."""
        return self._MARKER + body_text

    def finalize(self, procedure: str) -> str:
        """Number only marked lines, leaving explanatory notes unnumbered."""
        def replace(match):
            self.n += 1
            return f"{self.n}. "
        return re.sub(r"(?m)^" + re.escape(self._MARKER), replace, procedure)


def build_ordered_notes(
    job_type: str,
    well_data: dict,
    total_pump_time_min: float,
    slurries_payload: list,
    has_open_hole_notes: bool,
    freshwater_note_style: str = "total hardness",
    scavenger_payload: dict = None,
    is_vertical: bool = False,
    spacer_payload: dict = None,
    orientation: str = None
) -> dict:
    """
    Generates every NOTE in this report, in the single validated order found
    consistently across the real reference documents (CSG 9 5/8", CSG 13 3/8",
    LNR 5", LNR 7", Tie Back, Squeeze, Plug):

        1        Geothermal (True Vertical Depth)
        2-4      Densities / Max Pumping Time / Displacement Volume  (always)
        5-6      Hydrostatic Pressure / Pore & Frac Pressure          (only if has_open_hole_notes)
        next..   One "Mix above Additives" note per active slurry, in slurry order
        next..   Optional Spacer and Scavenger mixing notes, in table order
        next..   Per slurry (same order): Fresh Water composition, Rheology
                 (Bingham Model), surface-sample hardening observation

    Mutates and returns `slurries_payload` with a new "note_mix" string on each
    slurry dict, and "note_freshwater" / "note_rheology" / "note_thickening"
    added inside each slurry's "lab" sub-dict. Also returns the fixed/global
    notes and a flat "all_notes" list (document order) for convenience.
    """
    # Existing direct callers retain their Vertical-only compatibility contract.
    # Canonical exports supply the validated geometry explicitly for both kinds.
    if orientation is not None and (orientation not in ("Vertical", "Directional")
                                    or is_vertical != (orientation == "Vertical")):
        raise ValueError("Report orientation must match the validated well geometry.")
    orientation = orientation or ("Vertical" if is_vertical else None)
    counter = NoteCounter()
    notes = {}

    # --- Notes 1-4: always present ---
    notes["note_geothermal"] = counter.next("The Calculated Temperature is based on True Vertical Depth.")

    notes["note_densities"] = counter.next("Densities are Displayed at P=1 atmosphere and T=70 degF.")

    # Owner-authorized factor applies only to this note, never to the schedule.
    try:
        pump_time = clean_number(total_pump_time_min)
        if pump_time <= 0:
            raise ValueError("Phase IV pumping time is not set")
        reported_pump_time = f"{round_half_up(pump_time * 1.25, 0):.0f} min"
    except (ValueError, TypeError, OverflowError):
        reported_pump_time = ".... min [PUMP TIME NOT SET IN PHASE IV]"
    notes["note_maxpump"] = counter.next(
        # NOTE: plain "&" here is correct and intentional. It used to be
        # hand-escaped to "&amp;" as a one-off patch (docxtpl silently drops
        # a bare "&" from any rendered value), but that risk is now handled
        # once, globally, for the whole context — see _escape_xml_special_chars()
        # right before build_master_context()'s return. Escaping it again
        # here would double-escape it into "&amp;amp;".
        f"Max Pumping Time for Slurry & Displacement with Safety Factor is {reported_pump_time}"
    )

    notes["note_dispvol"] = counter.next("The Volume of Displacement Should Be Calculated at Rig Site.")

    # --- Notes 5-6: conditional on job type (CSG/LNR/Tie Back only, not Plug/Squeeze/CSG 20") ---
    if has_open_hole_notes:
        notes["note_hydrostatic"] = counter.next("The Hydrostatic Pressure is Based on Mud Weight Density.")
        notes["note_porefrac"] = counter.next("The Pore and Frac Pressure is Based on Mud Weight Density.")
    else:
        notes["note_hydrostatic"] = ""
        notes["note_porefrac"] = ""

    # --- One "Mix Additives" note per active slurry, in slurry order ---
    for s in slurries_payload:
        if job_type == materials_db.CT_JOB and s.get("name") == "Main":
            projection = s["ct_mixing_water"]
            count = projection["count"]
            stage_label = {1: "One stage", 2: "Two stages", 3: "Three stages"}[count]
            water = [f"{volume:.1f}" for volume in projection["water_bbl"]]
            if count == 1:
                detail = f"{stage_label}: {water[0]} bbl. fresh water."
            elif len(set(water)) == 1:
                detail = f"{stage_label} and each stage {water[0]} bbl. fresh water."
            else:
                detail = f"{stage_label}: {_summary_join(water)} bbl. fresh water."
            mix_note = (f"Mix above Additives in {projection['display_water_bbl']:.1f} bbl. fresh water "
                        f"at {projection['tank_name']}. ({detail})")
        else:
            tank = s.get("mixing_tank") or "Mud Reserve Tanks"
            total_water = s.get("total_water_bbl", 0.0)
            mix_note = f"Mix above Additives in {round_half_up(total_water, 1):.1f} bbl Fresh Water at {tank}."
        s["note_mix"] = counter.next(mix_note)

    if spacer_payload is not None:
        spacer_payload["note_mix"] = counter.next(spacer_payload["note_body"])

    if scavenger_payload is not None:
        tank = scavenger_payload.get("mixing_tank") or "Mud Reserve Tanks"
        water = round_half_up(scavenger_payload["total_water_bbl"], 1)
        scavenger_payload["note_mix"] = counter.next(f"Mix above Additives in {water:.1f} bbl Fresh Water at {tank}.")

    # --- Per slurry (same order): Fresh Water / Rheology / Thickening Time ---
    fw_phrase = (
        "Fresh water means total hardness in the 400 ppm range and salt in the 3000 ppm range."
        if freshwater_note_style == "total hardness"
        else "Fresh water means calcium in the 400 ppm range and salt in the 3000 ppm range."
    )
    for s in slurries_payload:
        lab = s.setdefault("lab", {})
        lab["note_freshwater"] = counter.next(fw_phrase)
        lab["note_rheology"] = counter.next("The Result of Rheology Test is based on Bingham Model.")
        hours = require_nonnegative_number(lab.get("surface_hardened_hours"), "Surface Sample Hours")
        hours_text = str(int(hours)) if hours.is_integer() else str(hours)
        lab["note_thickening"] = counter.next(f"The Surface Sample Exhibited Hardening After {hours_text} Hours")

    # Keep the transient slot/call shape; it now carries either orientation NOTE.
    notes["note_vertical"] = counter.next(f"The Well is Considered {orientation}") if orientation else ""
    notes["note_centralizer"] = counter.next(CENTRALIZER_NOTE_BODY) if centralizer_applicable(job_type) else ""
    notes["slurries"] = slurries_payload
    notes["all_notes"] = (
        [notes["note_geothermal"], notes["note_densities"], notes["note_maxpump"], notes["note_dispvol"]]
        + ([notes["note_hydrostatic"], notes["note_porefrac"]] if has_open_hole_notes else [])
        + [s["note_mix"] for s in slurries_payload]
        + ([spacer_payload["note_mix"]] if spacer_payload is not None else [])
        + ([scavenger_payload["note_mix"]] if scavenger_payload is not None else [])
        + [x for s in slurries_payload for x in (s["lab"]["note_freshwater"], s["lab"]["note_rheology"], s["lab"]["note_thickening"])]
        + ([notes["note_vertical"]] if notes["note_vertical"] else [])
        + ([notes["note_centralizer"]] if notes["note_centralizer"] else [])
    )
    return notes


def parse_shoe_depth_from_hardware(hw_df, default_md=None, job_type="", placement_config=None):
    """Resolve a selected job-specific target; never infer it from row order or geo-MD."""
    return target_depth(hw_df, job_type, placement_config or {})


def _placement_excess_values(config, job_type, summary_config=None, slurry=None):
    """Display the same resolved report-only values in Summary and placement cells."""
    try:
        values = resolve_report_excess(job_type, config, summary_config, slurry)
    except ValueError:
        return {key: "...." for _, _, key in EXCESS_FIELDS}  # Existing export gate blocks invalid inputs.
    return {key: "N/A" if value is None else str(value).removesuffix(".0") + "%"
            for key, value in values.items()}


def _summary_placement_intervals(placements, cement_params, job_type, target):
    """Copy planned narrative boundaries; leave calculated placement untouched."""
    chained = job_type.startswith("CSG ") or job_type.startswith("LNR ")
    projected, previous_planned_top = {}, None
    for slurry, interval in placements.items():
        row = dict(interval)
        label, depth = top_label((cement_params or {}).get(slurry, {}), job_type, target)
        if depth is not None:
            row.update(top=label, top_depth=depth)
            if chained and previous_planned_top is not None:
                row.update(bottom_depth=previous_planned_top, bottom=f"{previous_planned_top:.1f} m MD")
        projected[slurry] = row
        previous_planned_top = depth
    return projected


def _attach_placement_fields(payload, slurry_params, hw_df, job_type, placement_config, interval=None, summary_config=None):
    """Use shared intervals and resolved report-only excess values in Word."""
    if interval is None:
        interval = slurry_intervals(hw_df, job_type, placement_config or {},
                                    [payload["name"]], {payload["name"]: slurry_params})[payload["name"]]
    if job_type not in ("CMT PLUG", "CMT SQUEEZE"):
        override, depth = top_label(slurry_params, job_type)
        if depth is not None:
            interval = {**interval, "top": override, "top_depth": depth}
        if (slurry_params.get("top_job_type") in (None, job_type)
                and slurry_params.get("report_bottom_depth") is not None):
            depth = require_nonnegative_number(slurry_params["report_bottom_depth"], "Word Bottom override")
            interval = {**interval, "bottom_depth": depth}
    bottom_depth = interval["bottom_depth"]
    payload["top"] = interval["top"] if interval["top_depth"] is not None else "...."
    payload["bottom"] = f"{bottom_depth:.1f} m MD" if bottom_depth is not None else "...."
    payload.update(_placement_excess_values(placement_config, job_type, summary_config, payload["name"]))
    return payload

def separate_lab_tables(lab_grid_df: pd.DataFrame, phase5_df: pd.DataFrame = None):
    """
    Separates Phase VII lab grid into:
    1. lab_conventional: Cement (100% BWOB) + Dry Blend Powders + Total mass row
    2. lab_additives: Chemical Additives + Water (1.0 BWOW) + Total mass row
    """
    if lab_grid_df is None or not isinstance(lab_grid_df, pd.DataFrame) or lab_grid_df.empty:
        return [], []

    # Match repeated display names in occurrence order, as Phase VII does.
    material_rows = {}
    if isinstance(phase5_df, pd.DataFrame):
        for _, row in phase5_df.iterrows():
            kind = str(row.get("Material Type", "") or "").strip()
            name = str(row.get("Name", "") or "").strip()
            display_name = name if name and name.upper() != "OTHER (CUSTOM)" else kind
            if display_name and kind:
                material_rows.setdefault(display_name.casefold(), deque()).append(row)
    
    conv_rows = []
    adds_rows = []
    total_conv_mass = 0.0
    total_adds_mass = 0.0
    has_conv_mass = False
    has_adds_mass = False
    
    for _, r in lab_grid_df.iterrows():
        mat = str(r.get("Material", "")).strip()
        conc = str(r.get("Concentration", "")).strip()
        unit = str(r.get("Unit", "")).strip()
        mass_str = str(r.get("Mass", "")).strip()
        lot = str(r.get("Lot No", "")).strip()
        
        if not mat or mat in ["None", "nan"]:
            continue
            
        m_val = 0.0 if mass_str.lower() in ("", "-", "none", "nan") else clean_number(mass_str)
        mat_lower = mat.strip().lower()
        is_conventional = (
            "cement" in mat_lower or 
            "delijan" in mat_lower or 
            any(mat_lower == str(n).strip().lower() for n in materials_db.FORCED_DRY_BLEND_NAMES) or
            unit == "BWOB"
        )
        
        material_type = "Cement" if "cement" in mat_lower or "delijan" in mat_lower else mat
        occurrences = material_rows.get(mat.casefold())
        source = occurrences.popleft() if occurrences else None
        known = materials_db.resolve_known_material(mat)
        if source is not None and known is None and mat_lower != "base water":
            material_type = str(source["Material Type"]).strip()
            state = resolve_physical_state(material_type, source.get("Physical State"))
            _, is_conventional = normalize_additive_mix(state, source.get("Mix Method"), mat, material_type)
        elif material_type != "Cement" and mat_lower != "base water":
            material_type = str(source["Material Type"]).strip() if source is not None else (known[1] if known else mat)

        is_cup_water = mat == "Base Water" and unit == "BWOW"
        row_dict = {
            "Material Type": "Water" if is_cup_water else material_type,
            "Name": mat,
            "Code": "Fresh Water" if is_cup_water else mat,
            "Lot Number": lot if lot and lot != "-" else "-",
            "Concentration": conc,
            "Design Unit": unit,
            "Mass": mass_str if mass_str else "-"
        }
        
        if is_conventional:
            conv_rows.append(row_dict)
            if m_val > 0:
                total_conv_mass += m_val
                has_conv_mass = True
        else:
            adds_rows.append(row_dict)
            if m_val > 0:
                total_adds_mass += m_val
                has_adds_mass = True
                
    if has_conv_mass:
        conv_rows.append({
            "Material Type": "",
            "Name": "",
            "Code": "",
            "Lot Number": "",
            "Concentration": "",
            "Design Unit": "",
            "Mass": f"{total_conv_mass:.1f}"
        })
        
    if has_adds_mass:
        adds_rows.append({
            "Material Type": "",
            "Name": "",
            "Code": "",
            "Lot Number": "",
            "Concentration": "",
            "Design Unit": "",
            "Mass": f"{total_adds_mass:.1f}"
        })
        
    return conv_rows, adds_rows

def parse_tieback_host_label(hw_df, default_label=None, job_type="", placement_config=None):
    """Resolve the explicitly selected existing tubular; no nearest-depth guess."""
    return host_label(hw_df, job_type, placement_config or {})

def get_slurry_display_values(fluid_data: dict, slurry_name: str) -> tuple:
    """
    Returns (vol_str, den_str) for a slurry — plain, ready-to-embed display
    strings that already carry their unit (e.g. "41.0 bbl", "118 pcf").

    FIX: generate_executive_summary() previously read volume/density with
    Python dict.get() fallbacks like .get("volume", 41.0) or
    .get("density", "118"). Those numbers were only meant as function-default
    placeholders, but whenever the job type's expected slurry (almost always
    "Main") wasn't actually configured in Phase IV — wrong job type picked,
    slurry renamed, or simply not filled in yet — the exported Word document
    would silently print that fabricated number as if it were a real,
    deliberately entered design value, with no way for the reviewing engineer
    to tell the difference. This now returns an explicit "NOT SET IN PHASE IV"
    flag instead of inventing a plausible-looking number.
    """
    info = fluid_data.get(slurry_name)
    vol = info.get("volume") if info else None
    den = info.get("density") if info else None
    # F3 (P1-03): this display helper runs EARLY in build_master_context (via
    # synchronize_report_texts) for every fluid in the train — a malformed
    # volume (hostile project JSON) used to raise a raw float() ValueError
    # here, before the dedicated unreadable-volume gate further down ever got
    # a chance to speak. Junk now degrades to the honest ".... [NOT SET]"
    # marker (same convention as everywhere else); the real verdict comes
    # from the unreadable-volume gate, which blocks the export with a message
    # naming the offending fluid.
    vol_num = safe_float(vol, None)
    vol_str = f"{vol_num:.1f} bbl" if vol_num is not None and vol_num > 0 else ".... bbl [VOLUME NOT SET IN PHASE IV]"
    den_str = f"{den} pcf" if den not in (None, "") else ".... pcf [DENSITY NOT SET IN PHASE IV]"
    return vol_str, den_str

def _summary_join(parts):
    return " and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _summary_volume_sentences(job_type, fluid_data, active_slurries, placement_config, config, hw_df):
    groups = []
    for slurry in REPORT_SLURRY_ORDER:
        if slurry not in active_slurries:
            continue
        record = config.get("per_slurry", {}).get(slurry, {})
        basis = config.get("volume_basis", record.get("volume_basis", "auto"))
        if job_type == materials_db.CT_JOB and basis == "client_request" and "volume_basis" not in config:
            basis = "auto"
        try:
            excess = resolve_report_excess(job_type, placement_config, config or None, slurry)
        except ValueError:
            return ".... [INVALID PLACEMENT EXCESS IN PHASE II/III]"
        clauses = [f'{str(value).removesuffix(".0")}% excess for {label}' for key, label in
                   (("excess_oh", "OH-CSG"), ("excess_csg", "CSG-CSG"))
                   if (value := excess[key]) is not None]
        reason = ("client request" if basis == "client_request" else
                  _summary_join(clauses) if basis in ("auto", "unspecified", "excess") else "")
        qualifiers = []
        if job_type != materials_db.CT_JOB and record.get("wet_stands") is not None:
            host = hardware_context_label(hw_df, record.get("wet_inside_host_row"))
            qualifiers.append(f'with {record["wet_stands"]:g} stands wet' + (f" inside {host}" if host else ""))
        if job_type != materials_db.CT_JOB and record.get("liner_lap_m") is not None:
            host = hardware_context_label(hw_df, record.get("liner_lap_host_row"))
            qualifiers.append(f'{record["liner_lap_m"]:.1f} m liner lap' + (f" inside {host}" if host else ""))
        if summary_overlap_applies(job_type) and record.get("overlap_m") is not None:
            qualifiers = [f'{record["overlap_m"]:.1f} m overlap',
                          *(part.removeprefix("with ") for part in qualifiers)]
            qualifier = "with " + _summary_join(qualifiers)
        else:
            qualifier = _summary_join(qualifiers)
        group_key = (reason, qualifier)
        volume = f"{get_slurry_display_values(fluid_data, slurry)[0]} for {slurry.lower()} slurry"
        if groups and groups[-1][0] == group_key:
            groups[-1][1].append(volume)
        else:
            groups.append((group_key, [volume]))
    sentences = []
    for (reason, qualifier), volumes in groups:
        ct_client_basis = job_type == materials_db.CT_JOB and reason == "client request"
        if reason and not ct_client_basis:
            suffix = (" " if qualifier.startswith("with ") else " and ") + qualifier if qualifier else ""
            sentences.append(f"The calculated cement volume is based on {reason}{suffix}, giving {_summary_join(volumes)}.")
        else:
            suffix = f", {qualifier}" if qualifier else ""
            # Direct single-slurry references state the volume without a basis claim.
            value = volumes[0].split(" for ")[0] if len(active_slurries) == 1 else _summary_join(volumes)
            basis_text = " based on client request" if ct_client_basis else ""
            sentences.append(f"The calculated cement volume is {value}{basis_text}{suffix}.")
    return " ".join(sentences)


def _ct_summary_walls(payload, top, bottom):
    """Describe the walls in contact with the plug using validated schematic sections."""
    from engineering_tools import parse_fractional_size
    from well_schematic_adapter import format_size

    walls = [(section["top_md"], section["shoe_md"], section["size_in"],
              "tie back liner" if pipe["type"] == "tieback" else pipe["type"])
             for pipe in payload["casings"] for section in pipe.get("sections", [pipe])]
    walls += [(hole["top_md"], hole["bottom_md"], hole["hole_size_in"], "open hole")
              for hole in payload["open_holes"]]
    depths = sorted({top, bottom, *(md for start, end, _, _ in walls
                                   for md in (start, end) if top < md < bottom)}, reverse=True)
    labels = []
    for end, start in zip(depths, depths[1:]):
        covering = [wall for wall in walls if wall[0] <= start and end <= wall[1]]
        if not covering:
            return []
        _, _, size, kind = min(covering, key=lambda wall: (wall[3] == "open hole", wall[2]))
        size_label = format_size(size)
        if parse_fractional_size(size_label) != size:
            size_label = f'{size}"'
        label = f"{size_label} {kind}"
        if label not in labels:
            labels.append(label)
    return labels


def generate_executive_summary(
    job_type: str,
    fluid_data: dict,
    active_fluids: list,
    additives_dfs: dict,
    hw_df: pd.DataFrame = None,
    geo_md: float = 3000.0,
    cement_params: dict = None,
    placement_config: dict = None,
    executive_summary_config: dict = None
) -> str:
    """Locked preamble/safety paragraphs and a deterministic report-only narrative."""
    from project_state import require_ct_report_implementation
    require_ct_report_implementation(st.session_state, job_type)
    if job_type == materials_db.CT_JOB:
        state = st.session_state
        fluid_data = state["fluid_data"]
        active_fluids = state["fluids_config"]["active"]
        additives_dfs = state.get("cement_additives_dfs", {})
        hw_df = state["hardware_table"]
        cement_params = state["cement_params"]
        placement_config = state.get("placement_config", {})
        executive_summary_config = state.get("executive_summary_config")
    p1 = ("Enclosed are our recommendations for NIDC Cement Engineering and Planning Department intervention "
          "on the referenced well. The proposal includes well data, materials and resources requirements.")

    p2 = ("NIDC has established a safety policy to which all NIDC personnel must adhere. A pre-job safety meeting "
          "will be held with client representatives and other on location personnel to familiarize everyone with existing "
          "hazards and safety procedures. We would appreciate close cooperation between the client representative and "
          "the NIDC representative to ensure a safe operation.")

    active_slurries = active_slurry_names(active_fluids)
    config = summary_config_for_job(executive_summary_config, job_type, active_slurries)
    placement_config = placement_config or {}
    target = target_depth(hw_df, job_type, placement_config)
    target_text = f"{target:.1f} m MD" if target is not None else ".... m MD [TARGET DEPTH NOT SELECTED IN PHASE II/III]"
    placements = slurry_intervals(hw_df, job_type, placement_config, active_slurries, cement_params or {}, fluid_data)
    placements = _summary_placement_intervals(placements, cement_params, job_type, target)
    # Classification is per slurry: wet additives do not turn a dry design into two designs.
    dry_designs = []
    for slurry in active_slurries:
        frame = additives_dfs.get(slurry)
        dry_designs.append(any(normalize_additive_mix(
            resolve_physical_state(row.get("Material Type", ""), row.get("Physical State")),
            row.get("Mix Method"), row.get("Name", ""), row.get("Material Type", ""))[1]
            for _, row in frame.iterrows()) if isinstance(frame, pd.DataFrame) else False)
    design = ("Dry blend and neat" if any(dry_designs) and not all(dry_designs) else
              "Dry blend" if any(dry_designs) else "Neat") + " cement design will be used"
    if job_type == materials_db.CT_JOB:
        from ct_stages import ct_stage_projection

        geometry = prepare_schematic(state)
        top = placements["Main"]["top_depth"]
        walls = _ct_summary_walls(geometry["payload"], top, target) if geometry["available"] else []
        environment = f" to cement {_summary_join(walls)};" if walls else "."
        _, density = get_slurry_display_values(fluid_data, "Main")
        volumes = _summary_volume_sentences(job_type, fluid_data, active_slurries, placement_config, config, hw_df)
        p3 = (f"Cement plug will be set at {target_text}. {design}{environment} "
              f"{density} Main cement slurry will be cemented from {target:.1f} m to {top:.1f} m. {volumes}")
        stages = {1: "one stage", 2: "a minimum of two stages", 3: "three stages"}
        stage_text = stages[ct_stage_projection(state)["count"]]
        important = ("Important: Due to the anticipated cement slurry volume, as well as the requirement to perform "
                     "the cementing operation through Coiled Tubing (CT), "
                     f"the operation shall be conducted in {stage_text}.")
        return f"{p1}\n\n{p2}\n\n{p3}\n\n{important}"

    # Parse only a complete supported taxonomy form; host size is never the job size.
    match = re.fullmatch(r'(?:CSG|LNR|TIE BACK LNR) (\d+(?: \d+/\d+)?)"', job_type)
    size = match.group(1) if match else None
    contexts = [label for token in config.get("placement_context_rows", [])
                if (label := hardware_context_label(hw_df, token))]
    job = job_type.upper()
    origin = config.get("tie_back_origin", "Target depth")
    if "TIE BACK" in job:
        verb = "set" if origin == "Target depth" else "done"
        opening = f'{size}" Tie Back cementing will be {verb} at {target_text}.'
        environment = "this tie back"
    elif "PLUG" in job:
        opening = f"Cement plug will be set at {target_text}."
        environment = "inside " + (_summary_join(contexts) if contexts else "casing / open hole")
    elif "SQUEEZE" in job:
        scope = config.get("squeeze_scope", "")
        row = (hardware_row_metadata(hw_df, config["squeeze_context_row"])
               if config.get("squeeze_context_row") else target_row_metadata(hw_df, job_type, placement_config))
        if scope and row and row["size"]:
            operation = f'{row["size"]}" {scope}'
            opening = (f"{operation} Squeeze will be cemented at {target_text}." if scope == "Liner Lap" else
                       f"{operation} will be squeeze cemented at {target_text}.")
            environment = "this " + scope.lower()
        else:
            opening = f"Cement squeeze will be performed at {target_text}."
            environment = "this zone"
    else:
        kind = "Liner" if "LNR" in job else "Casing"
        opening = f'{size}" {kind} will be set and cemented at {target_text}.'
        environment = "inside " + _summary_join(contexts) if contexts else "this " + kind.lower()
    chain = []
    for index, (slurry, interval) in enumerate(placements.items()):
        _, density = get_slurry_display_values(fluid_data, slurry)
        subject = f"{density} {slurry.lower()} cement slurry will be cemented"
        bottom = f'{interval["bottom_depth"]:.1f} m' if interval["bottom_depth"] is not None else interval["bottom"]
        if "SQUEEZE" in job:
            chain.append(f"{subject} at {target_text}" +
                         (f", with top of cement at {interval['top']}" if interval["top_depth"] is not None else ""))
            continue
        if index == 0 and ("CSG" in job or ("LNR" in job and "TIE BACK" not in job)):
            bottom = "the shoe at " + bottom
        elif "TIE BACK" in job and origin != "Target depth":
            bottom = ("the Tie Back Sleeve at " if origin == "Tie Back Sleeve" else "the shoe at ") + bottom
        chain.append(f"{subject} from {bottom} to {interval['top']}")
    chain_text = _summary_join(chain) if chain else "[NO CEMENT SLURRY CONFIGURED IN PHASE IV]"
    volumes = _summary_volume_sentences(job_type, fluid_data, active_slurries, placement_config, config, hw_df)
    p3 = f"{opening} {design} to cement {environment}; {chain_text}." + (f" {volumes}" if volumes else "")
    return f"{p1}\n\n{p2}\n\n{p3}"

def build_additives_mixing_procedure(slurry_name: str, additives_df: pd.DataFrame) -> str:
    """
    Constructs company-standard additive mixing instructions for mix water solution.

    Timing rule (confirmed against all 8 real reference procedures): every
    additive mixes for 10 min. by default, EXCEPT Defoamer/Anti Foam (5 min.)
    and Salt/NaCl, Bentonite, or CaCl2 (45 min.) — regardless of that
    material's position in the list. Whichever additive is *last* in the row
    order always gets "until the cement operation will finish." instead of a
    timed duration, overriding any of the above. "to Fresh Water" is attached
    to whichever additive is *first* in the row order (the app's convention
    is to always place Defoamer first, but this is now a positional rule,
    not a name-based one, so it stays correct even if a slurry has no
    Defoamer at all, or the rows are ever reordered).
    """
    if additives_df is None or not isinstance(additives_df, pd.DataFrame) or additives_df.empty:
        return ""
    
    valid_adds = []
    for _, r in additives_df.iterrows():
        name = str(r.get("Name") or "").strip()
        mat_type = str(r.get("Material Type") or "").strip()
        display_name = name if name and name != "Other (Custom)" else mat_type
        if not display_name or display_name in ["None", "nan", "Other (Custom)"]:
            continue
        valid_adds.append(display_name)
            
    if not valid_adds:
        return f"{slurry_name} Cement Solution mixing procedure:\n           Mix neat cement slurry without chemical additives."
        
    lines = [f"{slurry_name} Cement Solution mixing procedure:"]
    for i, add_name in enumerate(valid_adds):
        is_first = (i == 0)
        is_last = (i == len(valid_adds) - 1)
        name_lower = add_name.lower()
        
        if "defoam" in name_lower or "anti foam" in name_lower or "antifoam" in name_lower:
            mix_time = "5 min."
        elif "cacl2" in name_lower or "salt" in name_lower or "nacl" in name_lower or "bentonite" in name_lower:
            mix_time = "45 min."
        else:
            mix_time = "10 min."

        to_water = "to Fresh Water " if is_first else ""
            
        if is_last:
            lines.append(f"           Add {add_name} {to_water}and allow mixing until the cement operation will finish.")
        else:
            lines.append(f"           Add {add_name} {to_water}and allow mixing for {mix_time}")
            
    return "\n".join(lines)

def _ct_procedure(state):
    """Report projection only: canonical placement, stage allocation and fluids."""
    from placement import ct_setting_depth
    from ct_stages import ct_stage_projection, stage_note
    bottom = ct_setting_depth(state["hardware_table"])
    projection = ct_stage_projection(state)
    p = state["cement_params"]["Main"]
    interval = slurry_intervals(state["hardware_table"], materials_db.CT_JOB,
        state.get("placement_config", {}), ["Main"], state["cement_params"])["Main"]
    sc = StepCounter()
    lines = ["IX. Cementing Procedure",
        sc.next("Rig up Coiled Tubing and the cement line; record wellhead pressure."),
        sc.next("Hold a pre-job safety meeting with involved personnel and coordinate drilling-fluid and cement loss/gain monitoring with the mud engineer."),
        sc.next("Test cement line to 3000 psi."),
        sc.next(f"RIH Coiled Tubing to {bottom:.1f} m MD, monitoring pressure and circulating fresh water."),
        sc.next(f"Prepare {p['tank_name']} with {projection['display_water_bbl']:.1f} bbl Fresh Water (Main Mix Water plus Dead Volume). " + stage_note(projection)),
        sc.next("With Company Man approval, mix the actual Main additives as listed in the Cement Program, using the following mixing procedure:"),
        build_additives_mixing_procedure("Main", state.get("cement_calc_Main")),
        sc.next(f"At the same CT Setting Depth ({bottom:.1f} m MD), circulate at least one CT internal capacity. Stop and calibrate DAQ against the Cement Unit."),
    ]
    for name in state["fluids_config"]["active"]:
        record = state["fluid_data"][name]
        volume = _word_fluid_number(record["volume"], 1)
        material = record["material_name"] or name.lower()
        if name == "Main":
            count = projection["count"]
            stages = {1: "One stage", 2: "Two stages", 3: "Three stages"}[count]
            amounts = [_word_fluid_number(amount, 1) for amount in projection["cement_bbl"]]
            if count > 1 and len(set(amounts)) == 1:
                detail = f"{stages} and each stage {amounts[0]} bbl."
            else:
                detail = f"{stages}: {_summary_join(amounts)} bbl."
            instruction = f"Mix and pump {volume} bbl Main cement slurry ({record['density']} pcf). ({detail})"
        elif name == "Displacement Fluid":
            instruction = f"Displace cement slurry with {volume} bbl {material} (planned; confirm final volume at rig site)."
        else:
            role = f" as {name.lower()}" if material.casefold() != name.casefold() else ""
            instruction = f"Pump {volume} bbl {material}{role}."
        lines.append(sc.next(instruction))
    lines += [
        sc.next("Displacement Volume: Calculate at rig site. The Phase IV Displacement Fluid volume and time are planning values; confirm the final field displacement at the rig."),
        sc.next(f"POOH Coiled Tubing to at least 30 m above Main TOC ({interval['top_depth']:.1f} m MD); confirm the withdrawal position at rig site."),
        sc.next("Circulate, recover Coiled Tubing to surface, close the well and WOC."),
        "CT capacity: measure and confirm the actual CT internal capacity at rig site before circulation; no capacity is assumed from missing dimensions.",
        "Monitor wellhead and circulating pressures throughout RIH, pumping, circulation and recovery."
    ]
    return sc.finalize("\n".join(line for line in lines if line.strip()))


def _preflush_report_payload(fluid_data, cached):
    """Project current canonical sources; only older projects use the cache."""
    config = st.session_state.get("preflush_config")
    if "preflush_config" not in st.session_state:
        if not isinstance(cached, dict):
            return {}
        # Word consumes these quantities too; unreadable legacy fields must
        # not reach its historical zero defaults as if they were measurements.
        for key in ("volume_bbl", "water_bbl", "wash_gal", "nacl_lbs",
                    "nacl_multiplier", "wash_multiplier"):
            if key in cached and safe_float(cached[key], None) is None:
                return {}
        return cached
    info = fluid_data.get("Pre Flush", {})
    if not isinstance(config, dict) or not isinstance(info, dict):
        return {}
    if not isinstance(config.get("type"), str):
        return {}
    kind = {"Chemical Wash": "Water + Chemical Wash",
            "Combined / Custom": "Combined (Water + NaCl + Wash)"}.get(config.get("type"), config.get("type"))
    if kind not in {"Fresh Water Only", "Brine (Water + NaCl)",
                    "Water + Chemical Wash", "Combined (Water + NaCl + Wash)"}:
        return {}
    quantities = [info.get("volume")]
    if "dead_vol" in config:
        quantities.append(config["dead_vol"])
    if kind in {"Brine (Water + NaCl)", "Combined (Water + NaCl + Wash)"}:
        quantities.append(config.get("nacl_multiplier", 126.0))
    if kind in {"Water + Chemical Wash", "Combined (Water + NaCl + Wash)"}:
        quantities.append(config.get("wash_multiplier", 3.0))
    values = [safe_float(value, None) for value in quantities]
    if any(value is None or value < 0 for value in values) or values[0] <= 0:
        return {}
    try:
        from engineering_tools import require_positive_density
        from phase_6_spacer import compute_preflush_payload
        require_positive_density(info.get("density"))
        if "effective_density" in info:
            density = safe_float(info["effective_density"], None)
            if density is None or density <= 0:
                return {}
        return compute_preflush_payload(config, info)
    except (TypeError, ValueError, ArithmeticError):
        return {}


def generate_official_procedure(
    job_type: str, 
    fluid_data: dict, 
    active_fluids: list, 
    cement_params: dict, 
    additives_dfs: dict, 
    preflush_calc: dict, 
    geo_md: float = 3000.0,
    pump_time_min: float = 0.0,
    placement_config: dict = None
) -> str:
    """
    Constructs the 100% authentic, company-standard cementing procedure
    matching the exact template archetype for the selected job_type.
    """
    from project_state import require_ct_report_implementation
    require_ct_report_implementation(st.session_state, job_type)
    if job_type == materials_db.CT_JOB:
        return _ct_procedure(st.session_state)
    job_upper = str(job_type).upper()
    sc = StepCounter()

    def numbered_block(items):
        """Numbers each real line in a list individually, in order, via the
        shared step counter; joined back into one newline-separated block."""
        return "\n".join(sc.next(x) for x in items if x)
    
    slurry_archetypes = materials_db.CEMENT_FORMULATION_FLUIDS
    active_slurries = [
        f for f in active_fluids 
        if any(f.replace(" ", "").lower() == s.replace(" ", "").lower() for s in slurry_archetypes)
    ]
    
    first_slurry = active_slurries[0] if active_slurries else "Main"
    tank_name = cement_params.get(first_slurry, {}).get("tank_name") or "[MIXING TANK NOT SET IN PHASE V]"
        
    # FIX (confirmed against LNR_5_in.docx / LNR_7_in.docx): standalone LNR
    # jobs omit the "Main:" prefix on this single-slurry water line ("21.0
    # bbl", not "Main: 21.0 bbl"), unlike SQUEEZE/CSG-surface/TIE BACK LNR
    # which all keep it. Deliberately checks "TIE BACK" not in job_upper too
    # — job_type for a tie-back liner (e.g. 'TIE BACK LNR 7"') also contains
    # the substring "LNR", but TB_LNR_7_in.docx confirms it must KEEP
    # "Main: 110.0 bbl", so a bare `"LNR" in job_upper` check would have
    # wrongly stripped the prefix from tie-back jobs too.
    is_standalone_lnr = "LNR" in job_upper and "TIE BACK" not in job_upper

    water_parts = []
    tank_water = {}
    for s in active_slurries:
        p_s = cement_params.get(s, {})
        mw = round_half_up(float(p_s.get("mix_water") or 0.0) + float(p_s.get("dead_vol") or 0.0), 1)
        water = f"{mw:.1f} bbl" if mw > 0 else ".... bbl [MIX WATER NOT SET IN PHASE V]"
        selected_tank = p_s.get("tank_name")
        if selected_tank not in materials_db.get_available_tanks(job_type):
            selected_tank = "[MIXING TANK NOT SET IN PHASE V]"
        tank_water.setdefault(selected_tank, []).append((s, water))
        if len(active_slurries) > 1:
            water_parts.append(f"{s}: {water}")
        else:
            no_main_prefix = ("PLUG" in job_upper) or is_standalone_lnr
            water_parts.append(water if no_main_prefix else f"{s}: {water}")
    water_vols_str = " & ".join(water_parts) if water_parts else ".... bbl [MIX WATER NOT SET IN PHASE V]"
    if tank_water:
        tank_name = " & ".join(tank_water)
    cleanup_line = f"Clean up {tank_name} and preparing chemicals for mixing fluid."
    fill_line = (f"Fill up {tank_name} with {water_vols_str} fresh water for mixing fluid."
                 if "PLUG" in job_upper else
                 f"Fill up {tank_name} with Fresh water ({water_vols_str}) for mixing fluids.")
    if len(tank_water) > 1:
        cleanup_line = f"Clean up {tank_name} and prepare chemicals for mixing fluids."
        fill_line = "Fill up " + " and ".join(
            tank + " with " + " & ".join(f"{water} Fresh Water ({slurry})" for slurry, water in portions)
            for tank, portions in tank_water.items()) + "."
    
    mixing_blocks = []
    for s in active_slurries:
        df_adds = st.session_state.get(f"cement_calc_{s}")
        block = (build_additives_mixing_procedure(s, df_adds) if isinstance(df_adds, pd.DataFrame)
                 else f"{s}: [ADDITIVES NOT CALCULATED IN PHASE V]")
        if block:
            mixing_blocks.append(block)
    mixing_proc_text = "\n".join(mixing_blocks)
    
    pf_line = ""
    if "Pre Flush" in active_fluids:
        preflush_calc = _preflush_report_payload(fluid_data, preflush_calc)
        pf_vol = safe_float(preflush_calc.get("volume_bbl"), None) if isinstance(preflush_calc, dict) else None
        wash_amt = safe_float(preflush_calc.get("base_wash_gal", preflush_calc.get("wash_gal", 0.0)), None) if isinstance(preflush_calc, dict) else None
        if pf_vol is None or pf_vol <= 0 or wash_amt is None:
            # Keep Phase X repairable; the existing marked-input gate blocks
            # both generated and manually preserved text before Word export.
            invalidate_document(st.session_state)
            pf_line = "[VOLUME OR WASH QUANTITY INVALID FOR Pre Flush - REVIEW PHASE VI]"
        else:
            pf_den = str(preflush_calc.get("density_pcf") or ".... [DENSITY NOT SET IN PHASE IV]")
            pf_type = str(preflush_calc.get("type", "Combined (Water + NaCl + Wash)"))

            if pf_type == "Fresh Water Only":
                pf_line = f"Pump {pf_vol:.1f} bbl fresh water as pre flush."
            elif pf_type == "Brine (Water + NaCl)":
                pf_line = f"Pump {pf_vol:.1f} bbl Salt Saturated water as pre flush.({pf_den} pcf)"
            elif pf_type == "Water + Chemical Wash":
                pf_line = f"Pump {pf_vol:.1f} bbl fresh water mix with {wash_amt:.0f} gal chemical wash as preflush.({pf_den} pcf)"
            else:
                pf_line = f"Pump {pf_vol:.1f} bbl salt saturated water mix with {wash_amt:.0f} gal chemical wash as preflush." if "13" in job_upper else f"Pump {pf_vol:.1f} bbl salt saturated water mix {wash_amt:.0f} gal chemical wash as preflush.({pf_den} pcf)"
            
    word_rows = ({row["name"]: row for row in _word_fluid_rows(
        [dict(fluid_data[name], name=name) for name in active_fluids if name in fluid_data], for_export=False)}
        if any(name in active_fluids for name in ("Spacer Ahead", "Spacer Behind")) else {})
    spacer_lines = {}
    slurry_lines = {}
    diesel_line = ""
    for name in active_fluids:
        volume, density = get_slurry_display_values(fluid_data, name)
        if name == "Diesel":
            diesel_line = f"Pump {volume} Diesel as pre flush.({density})"
        elif name in {"Spacer Ahead", "Spacer Behind"}:
            record = word_rows.get(name, fluid_data.get(name, {}))
            spacer_lines[name] = (f"Pump {volume} {record.get('material_name', '')} as {name} ({density}) "
                f"at {_word_fluid_number(record.get('pump_rate', record.get('min_rate', '....')), 1)} bpm; "
                f"duration {record.get('duration_str', '....')} (HH:MM).")
        elif name == "Spacer":
            spacer_lines[name] = f"Pump {volume} as {name} ({density})."
        elif name in slurry_archetypes:
            slurry_lines[name] = f"Mix and pump {volume} {name} cement slurry ({density})."
    # Do not group spacers: a behind spacer must follow all preceding slurries.
    pump_lines = [(diesel_line if name == "Diesel" else pf_line if name == "Pre Flush" else
                   spacer_lines.get(name) or slurry_lines.get(name))
                  for name in active_fluids]
    pump_lines = [line for line in pump_lines if line]
    pump_steps = numbered_block(pump_lines)

    if "PLUG" in job_upper:
        plug_depth = target_depth(st.session_state.get("hardware_table", pd.DataFrame()), job_type, placement_config or {})
        target_label = f"{plug_depth:.1f} m MD" if plug_depth is not None else ".... m MD [TARGET DEPTH NOT SELECTED IN PHASE II/III]"
        # FIX: p_time and min_r used to fall back to hardcoded literals (150 min,
        # 4.0 bbl/min) that were never derived from anything the user entered —
        # a field engineer reading the exported document couldn't tell these
        # apart from a real, deliberately calculated value. p_time now only
        # renders a real number when pump_time_min was actually computed from
        # Phase IV; min rate is now the minimum of the actually-configured
        # pump rates (Phase IV's own "min_rate" per fluid) instead of an
        # invented constant. Both fall back to an explicit "NOT SET" flag.
        p_time_str = f"{int(round(pump_time_min))} min." if pump_time_min > 0 else ".... min. [PUMP TIME NOT SET IN PHASE IV]"
        configured_rates = [
            clean_number(fluid_data[f].get("min_rate"))
            for f in active_fluids
            if f in fluid_data and fluid_data[f].get("min_rate") not in (None, "", 0.0)
        ]
        if configured_rates:
            rate_display = (_word_fluid_number(min(configured_rates), 1) if job_type == "CMT PLUG"
                            else f"{min(configured_rates):.0f}")
            min_rate_str = f"{rate_display} bbl/ min."
        else:
            min_rate_str = ".... bbl/ min. [PUMP RATE NOT SET IN PHASE IV]"
        lines = [
            "IX. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next('Before running 5" & 31/2" drill pipe finished; with Company man approval, start mixing cement additives and prepare mixing fluid according below cement mixing procedure:'),
            mixing_proc_text,
            sc.next(f"After running drill pipe to {target_label}, install circulating cement head (swage), start circulation at least one drill pipe cap volume."),
            sc.next("Pre job safety meeting with involved personnel and arrange with mud engineer to measure drilling fluid & cement loss/gain during cement job."),
            sc.next("Test cement line W/ 3000 psi"),
            pump_steps,
            sc.next("Displace cement with … bbl drilling fluid. (calculate at rig site)"),
            sc.next(f"Max time for Mix and pump slurry / displacement, {p_time_str}"),
            sc.next(f"Min rate for pump slurry / displacement, {min_rate_str}"),
            sc.next("POOH ... stand drill pipe. flush string, then 5 stand drill pipe , then close well and hold ... psi pressure on top of the cement until cement sets."),
            sc.next("wait for cement to get hard.(12 hours).")
        ]
        return sc.finalize("\n".join([l for l in lines if l.strip()]))

    elif "SQUEEZE" in job_upper:
        clean_mix = mixing_proc_text
        clean_mix = re.sub(r'(?im)^\s*[^\n:]+ Cement Solution mixing procedure:\s*', '', clean_mix).strip()
        lines = [
            "VIII. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next('Before finished 5 & 3 1/2 in Drill Pipe with Co. man approval, start mixing cement additives and preparing mixing fluids according to below.'),
            "Squeeze Cement mixing procedure:",
            clean_mix,
            sc.next("After running drill pipe and RTTS packer , install circulating cement head (swage), start circulation at least one drill pipe cap volume."),
            sc.next("Pre job safety meeting with involved personnel and arrange with mud engineer to measure drilling fluid during cement job."),
            sc.next("Setting RTTS packer to …. m, and mud circulation by circulating valve."),
            sc.next("Test cements line W/ 4000 psi."),
            sc.next("Close circulating valve, if injectivity pressure up to 3000 psi, just monitor the annulus, for more than 3000 psi close pipe rams and apply 1000 psi in annulus.(on the packer)."),
            sc.next("Perform injectivity test with drilling fluid by pump truck."),
            sc.next("Maximum pressure is.… and maximum rate is …. ."),
            sc.next("Release string pressure and record volume of returned mud in the displace tank pump truck."),
            sc.next("Release pressure on the packer and open circulating valve and circulate mud."),
            pump_steps,
            sc.next("Displaced 70% of the internal volume of string(Calculate at rig), close circulating valve, continue displaced and inject cement with…. bbl drilling fluid with maximum rate and pressure. (displace cement to …. meters under RTTS packer). (Calculate at rig)."),
            sc.next("Close the cement line valve on top of the string and release cement line pressure."),
            sc.next("wait on Cement to get Hard.")
        ]
        return sc.finalize("\n".join(lines))

    elif "TIE BACK" in job_upper:
        tb_sz = {'TIE BACK LNR 7"': '7"', 'TIE BACK LNR 5"': '5"',
                 'TIE BACK LNR 4 1/2"': '4 1/2"'}.get(
                     job_type, '7"' if "7" in job_upper else '5"')
        lines = [
            "X. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next(f'Before finished running {tb_sz} Tie Back with Co.man approval, start mixing cement additives and preparing mixing fluids according to below.'),
            mixing_proc_text,
            sc.next("Before running Liner, check Plug Dropping Head assembly Specially Pump down Plug release Handle."),
            sc.next(f'After Tie Back assembly reach {tb_sz} liner lap, prepare circulation at least one annular volume.'),
            sc.next(f'When the Tie Back assembly reached {tb_sz} liner lap, connected plug dropping and arrange with mud engineer to measure drilling fluid & cement loss/gain during cement job.'),
            sc.next("prepare pre job safety meeting with involved personnel and arrange with mud engineer to measure drilling fluid & cement loss/gain during cement job."),
            sc.next("Stop circulation, connect cement line, set the data acquisition system and calibrate it with cement unit."),
            sc.next("Tests cement line W/ 3500 psi."),
            pump_steps,
            sc.next("Release pump down plug."),
            sc.next("Displace cement with .... bbl. drilling fluid, slow pump rate down to 3 bbl/ minute, last 10 bbl of displacement volume."),
            sc.next("Select down Tie Back seal assembly into Tie Back sleeve."),
            sc.next("Bleed off pressure and monitor U-Tube return."),
            sc.next("Rig down cement line."),
            sc.next("Wait on cement.")
        ]
        return sc.finalize("\n".join([l for l in lines if l.strip()]))

    elif "LNR" in job_upper:
        lnr_sz = job_type.removeprefix("LNR ").removesuffix('"') + " in"
        has_rot_note = job_type == 'LNR 7"'
        hold_psi = "100" if has_rot_note else "150"
        # FIX (confirmed): these three notes must number sequentially as a
        # single run — for 7" (rotation note present) they are Note1/Note2/
        # Note3; for 5" (no rotation note) they are Note1/Note2. The rotation
        # note used to be hardcoded as "Note1" while the shoe-track note
        # below was ALSO always hardcoded as "Note1" regardless of whether
        # the rotation note was present, so the 7" case produced a document
        # with two different "Note1"s and no "Note3" at all — confirmed
        # against LNR_7_in.docx, which numbers all three sequentially.
        _n = 1
        rot_note = ""
        if has_rot_note:
            rot_note = f"Note{_n}: During cementing operation,the liner string should be raised and lowered with a 7 in liner, as well as the rotational movement of the string."
            _n += 1
        shoe_track_note = f"Note{_n}: If plug does not bump, do not displace more than %25 of the calculated shoe track."
        _n += 1
        bumping_note = f"Note{_n}: If observed bumping, increase pressure to 3000 psi and hold for 15 min due to liner integrity test.(Optional)"
        lines = [
            "X. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next(f"Before finished running {lnr_sz} Liner with Co. man approval, start mixing cement additives and preparing mixing fluids according to below."),
            mixing_proc_text,
            sc.next("Before running Liner, check Plug Dropping Head Assembly Specially Pump down Plug Release Handle."),
            sc.next("Before Liner shoe reach open hole, prepare circulation at least one annular volume."),
            sc.next("When the Liner shoe reached the bottom, connected Plug dropping head assembly then start circulation at least one annular volume."),
            sc.next("pre job safety meeting with involved personnel and arrange with mud engineer to measure drilling fluid & cement loss/gain during cement job."),
            sc.next("Stop circulation, connect cement line, set the data acquisition system and calibrate it with cement unit."),
            sc.next("Test cement line W/ 3500 psi."),
            pump_steps,
            sc.next("Release pump down plug."),
            sc.next("Displace cement with…….bbl drilling fluid, If does not observe bumping pressure, you will pump additional displacement liquid (Drilling Fluid) Max 25% Shoe track volume.(calculate at rig site)"),
            rot_note,
            sc.next("Watch for indication of drill pipe plug latching into liner, wiper plug on pressure gauge."),
            sc.next("If this pressure indication is seen, recalculate total displacement volume. The new displacement volume will be the actual displacement volume for drill pipe plus the calculated liner volume."),
            sc.next("Slow  pump rate down to 3 bbl/ minute, last 10 bbl of displacement volume."),
            shoe_track_note,
            bumping_note,
            sc.next("Bleed off pressure and monitor U-Tube return."),
            sc.next("Monitoring return line for checking float collar and float shoe."),
            sc.next(f"Pull out .... drill pipe stands or above the top of the cement, flush string, then pull out .... drill pipe stands, shut off the well, and hold {hold_psi} psi pressure on top of the cement to prevent gas migration until cement sets."),
            sc.next("Rig down cement line and Wait on cement to get hard.")
        ]
        return sc.finalize("\n".join([l for l in lines if l.strip()]))

    elif any(s in job_upper for s in ["20", "24", "30", "18"]):
        # FIX (confirmed): this branch is shared by CSG 20"/24"/30"/18-5/8",
        # but the procedure text used to hardcode "20"" literally regardless
        # of which of the four was actually selected. The casing size is now
        # read straight from job_type itself (e.g. 'CSG 24"' -> '24"',
        # 'CSG 18 5/8"' -> '18 5/8"') instead of being a fixed string.
        csg_size = job_type.replace("CSG ", "").strip()
        lines = [
            "X. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next("Before finished running casings with Co. man approval, start mixing cement additives and preparing mixing fluids according to below."),
            mixing_proc_text,
            sc.next(f'Before running {csg_size} casing, check the stinger and stab-in shoe & Install stab-in shoe to end of second casing.'),
            sc.next(f'After running {csg_size} casing install stinger to end of first 5 " drill pipe.'),
            sc.next('RIH to bottom with 5 " drill pipe, Circulate mud before setting the stinger.'),
            sc.next("Set the stinger & circulate mud again. If you observe mud flowing in casing, try again to set the stinger."),
            sc.next('Hang 5 " drill pipe.'),
            sc.next("Pre job safety meeting with involved personnel."),
            sc.next("Stop circulation, connect cement line, set the data acquisition system and calibrate it with cement unit."),
            sc.next("Tests cement line W/ 3500 psi."),
            # FIX (found during bug hunt): this fell back to a specific,
            # plausible-looking hardcoded volume ("60.0 bbl") whenever Pre
            # Flush wasn't actually configured in Phase IV — the exact same
            # "looks real but was never entered" issue already fixed
            # elsewhere in this file (see get_slurry_display_values and the
            # PLUG branch's min-rate/pump-time fallbacks). Standardized to
            # the same explicit "NOT CONFIGURED" convention.
            pump_steps,
            "Note: If cement slurry returns to surface during operation, stop pumping slurry and displace cement slurry with … bbl drilling fluid (3 bbl short of calculated displacement volume).",
            sc.next("Sting out and check for float valve working."),
            sc.next(f'Circulate to clean out {csg_size} casing & Inner string..'),
            sc.next("At the same time the cementer to wash pump truck and cement line & other things."),
            sc.next("Pull out inner string and lay down stinger."),
            sc.next("Wait on cement.")
        ]
        return sc.finalize("\n".join([l for l in lines if l.strip()]))

    else:
        bump_psi = 1500 if "13" in job_upper else 3000
        test_psi = 3000
        woc_str = "Wait on cement."
        lines = [
            "X. Cementing Procedure",
            sc.next(cleanup_line),
            sc.next(fill_line),
            sc.next("Before finished running casings with Co. man approval, start mixing cement additives and preparing mixing fluids according to below."),
            mixing_proc_text,
            sc.next("Before running casing, check cement head specially plunger of released cement plug and put the Top & Bottom plug."),
            sc.next("After running Casing, install circulating swage, start circulation at least one casing cap volume."),
            sc.next("Pre job safety meeting with involved personnel and arrange with mud engineer to measure drilling fluid & cement loss/gain during cement job."),
            sc.next("Stop circulation, connect cement line, set the data acquisition system and calibrate it with cement unit."),
            sc.next(f"Test cement line W/ {test_psi} psi"),
            pump_steps,
            sc.next("Release Top plug while pump 2.0 bbl Water by cement unit."),
            sc.next("Displace cement with…….bbl drilling fluid, If does not observe bumping pressure, you will pump additional displacement liquid (Drilling Fluid) Max 25% Shoe track volume.(calculate at rig site)"),
            f"                    NOTE: If observed Bumping to {bump_psi} psi while displacing cement slurry,hold pressure for  ",
            "                                15 minute. and assume bumping pressure as Casing integrity test.",
            sc.next("Release Casing Pressure."),
            sc.next("Monitoring return line for checking Float Collar and Float Shoe."),
            sc.next("Rig down Cement Line."),
            sc.next(woc_str)
        ]
        return sc.finalize("\n".join([l for l in lines if l.strip()]))

def _escape_xml_special_chars(value):
    """
    Recursively walks a context value (dict/list/str/anything else) and
    escapes "&", "<", and ">" in every string found, leaving non-string
    values untouched. Order matters: "&" must be escaped first, or escaping
    "<"/">" first would corrupt the "&" inside the "&lt;"/"&gt;" entities
    just introduced (turning them into "&amp;lt;"/"&amp;gt;").

    Why: confirmed via an isolated minimal-template test that the installed
    docxtpl version silently DROPS a bare "&" or "<" from any rendered value
    rather than erroring or escaping it — e.g. "Slurry & Displacement" renders
    as "Slurry  Displacement" and "Depth < 3000m" renders as "Depth  3000m",
    both with the character simply gone. ">" alone was fine, but is escaped
    too here for symmetry — costs nothing and removes any doubt. This affects
    any free-text field anywhere in the app that could contain these
    characters (Well Name, Client, Rig Name, a custom Material Name, a
    manually-typed note, ...), not just the Cementing Procedure text. Applied
    once, here, to the whole context right before it reaches docxtpl, rather
    than patching individual f-strings throughout the codebase one at a time.
    (Previously named _escape_ampersands — renamed since it now also covers
    "<"/">", not just "&".)
    """
    if isinstance(value, str):
        return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if isinstance(value, dict):
        return {k: _escape_xml_special_chars(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_escape_xml_special_chars(v) for v in value]
    return value


def synchronize_report_texts():
    state = st.session_state
    from project_state import require_ct_report_implementation
    require_ct_report_implementation(state)
    job = state.get("job_type", 'CSG 20"')
    active = state.get("fluids_config", {}).get("active", [])
    fluids = state.get("fluid_data", {})
    params = state.get("cement_params", {})
    additives = state.get("cement_additives_dfs", {})
    hardware = state.get("hardware_table", pd.DataFrame())
    depth = state.get("geo_md")
    preflush = (_preflush_report_payload(fluids, state.get("preflush_calc"))
                if "Pre Flush" in active else None)
    pump_time = state.get("total_pump_time_min", 0.0)
    placement = state.get("placement_config", {})
    summary_config = summary_config_for_job(state.get("executive_summary_config"), job, active_slurry_names(active))
    summary_active = [name for name in active if name not in ("Scavenger", "Diesel")]
    summary_fluids = {name: dict(value) for name, value in fluids.items() if name not in ("Scavenger", "Diesel")}
    if any(name in active for name in ("Scavenger", "Diesel")):
        # Summary sources must describe the train without these operational fluids.
        cumulative = 0.0
        for name in summary_active:
            row = summary_fluids.get(name)
            if row is None or "duration_min" not in row:
                continue  # Incomplete trains retain controlled Phase-IV feedback.
            cumulative += row["duration_min"]
            row.update(cumul_time_min=cumulative, cumul_time_str=format_to_hr_mm(cumulative))
    summary_params = {name: value for name, value in params.items() if name != "Scavenger"}
    summary_additives = {name: value for name, value in additives.items() if name != "Scavenger"}
    summary_source = [job, summary_active, summary_fluids, summary_params, summary_additives,
                      hardware, depth, placement, summary_config]
    procedure_source = [job, active, fluids, params, additives, preflush, depth, pump_time, placement,
                        {name: state.get(f"cement_calc_{name}") for name in active}]
    if job != materials_db.CT_JOB:
        procedure_source.append({"uat23_b1_word_procedure_revision": 2})
    if any(name in active for name in ("Spacer Ahead", "Spacer Behind")):
        procedure_source.append({"operational_spacers_contract": 1 if job == materials_db.CT_JOB else 2})
    if job == "CMT PLUG":
        procedure_source.append({"plug_numeric_display_revision": 2})
    if job == materials_db.CT_JOB:
        from placement import ct_setting_depth
        from ct_stages import ct_stage_projection
        stage_projection = ct_stage_projection(state)
        summary_source += [stage_projection, {"ct_summary_presentation_revision": 1}]
        procedure_source += [ct_setting_depth(hardware), stage_projection,
                             {"ct_numeric_display_revision": 1, "ct_pumping_presentation_revision": 1}]
    specs = {
        "exec_summary_text": {
            "generated": generate_executive_summary(job, fluids, active, additives, hardware, depth, params, placement, summary_config or None),
            "signature": fingerprint([2, summary_source]),
        },
        "procedure_text": {
            "generated": generate_official_procedure(job, fluids, active, params, additives, preflush, depth, pump_time, placement),
            "signature": fingerprint([1, procedure_source]),
        },
    }
    for key, spec in specs.items():
        meta = state.get("report_text_state", {}).get(key)
        if ((job in ("CMT PLUG", materials_db.CT_JOB) or any(name in active for name in ("Spacer Ahead", "Spacer Behind")))
                and key == "procedure_text" and state.get(key) is not None
                and (not meta or meta.get("generated") is None or not meta.get("source_signature"))):
            # Unknown provenance is not proof of auto ownership, even if the text matches.
            spec["pending"] = True
        else:
            spec["pending"] = sync_report_text(state, key, spec["generated"], spec["signature"])
    return specs


def validate_manual_numbering(state, specs, generated_notes):
    """Reject collisions in reviewed edits without rewriting the engineer's text."""
    reserved = {int(n) for note in generated_notes
                for n in re.findall(r"(?mi)^\s*NOTE\s+(\d+)\s*:", note)}
    added_notes = set()
    for key, label in (("exec_summary_text", "Executive summary"),
                       ("procedure_text", "Cementing procedure")):
        current = state.get(key, "")
        generated = specs[key]["generated"]
        if current == generated:
            continue
        if key == "procedure_text":
            steps = [int(n) for n in re.findall(r"(?m)^\s*(\d+)\.\s+", current)]
            if steps and steps != list(range(1, len(steps) + 1)):
                raise ValueError("Cementing procedure: manually numbered steps must run from 1 in order without duplicates")
        original = re.findall(r"(?mi)^\s*NOTE\s+(\d+)\s*:", generated)
        original_counts = {n: original.count(n) for n in set(original)}
        for token in re.findall(r"(?mi)^\s*NOTE\s+(\d+)\s*:", current):
            if original_counts.get(token, 0):
                original_counts[token] -= 1
                continue
            number = int(token)
            if number in reserved or number in added_notes:
                raise ValueError(f"{label}: NOTE {number} conflicts with another numbered note in the report")
            added_notes.add(number)


def _store_report_edit(text_key, widget_key):
    st.session_state[text_key] = st.session_state[widget_key]


def _render_report_editor(key, spec, label, height, widget_key, regenerate_label):
    if spec["pending"]:
        st.warning("Inputs changed or text is from an older project. Your text is preserved; review, keep or regenerate before export.")
        with st.expander("Preview Text Generated From Current Inputs"):
            st.text(spec["generated"])
    if st.button(regenerate_label, key=f"_regenerate_{key}",
                 help="Replace this text with the current generated version. A manual version is retained for Restore previous text."):
        accept_report_text(st.session_state, key, spec["generated"], spec["signature"], replace=True)
        st.session_state[widget_key] = st.session_state[key]
        st.rerun()
    if spec["pending"] and st.button("Keep Reviewed Text", key=f"_keep_{key}",
                                     help="Confirm that your current text applies to the changed inputs."):
        accept_report_text(st.session_state, key, spec["generated"], spec["signature"])
        st.rerun()
    if st.session_state.get("report_text_state", {}).get(key, {}).get("history"):
        if st.button("Restore Previous Manual Text", key=f"_restore_{key}"):
            restore_previous_text(st.session_state, key)
            st.session_state[widget_key] = st.session_state[key]
            st.rerun()
    # Callback captures typing before synchronization; canonical text survives navigation.
    st.session_state[widget_key] = st.session_state[key]
    st.text_area(label, height=height, key=widget_key, label_visibility="collapsed",
                 on_change=_store_report_edit, args=(key, widget_key))


@st.cache_data(show_spinner=False)
def _load_template_bytes(template_path: str, mtime: float) -> bytes:
    """BUG-28: master_template.docx used to be re-read and re-hashed on every
    Phase X rerun (and again on each Build). Cache the bytes keyed by
    path+mtime — replacing the template file changes its mtime and the cache
    invalidates naturally."""
    with open(template_path, "rb") as handle:
        return handle.read()


def document_signature(context, template_path):
    _word_fluid_rows(context.get("fluids_train", []))
    mtime = os.path.getmtime(template_path) if os.path.exists(template_path) else 0.0
    template_hash = hashlib.sha256(_load_template_bytes(str(template_path), mtime)).hexdigest()
    return fingerprint({"context": {k: v for k, v in context.items()
                                   if k not in ("generated_timestamp", "well_profile_report")},
                        "template": template_hash, "word_output_revision": "UAT23-B3"})


# BUG-32: the single source of truth for "which bracketed tokens mark an
# unresolved operational input". The optional VOLUME BASIS explanation is
# deliberately excluded (VOLUME(?! BASIS)) — both the export gate and the
# Phase X pre-render warning must consume THIS pattern so they can never
# contradict each other again.
UNRESOLVED_INPUT_TOKEN = re.compile(
    r"\[(?:TOP|TARGET DEPTH|HOST|VOLUME(?! BASIS)|MIX WATER|MIXING TANK|PUMP|ADDITIVES|DENSITY)[^\]]*\]",
    flags=re.IGNORECASE,
)


def unresolved_export_inputs(specs):
    """Find missing operational data in generated or manually reviewed text.

    A volume-basis explanation is optional when no excess was specified.
    Target depth, slurry top and the other marked operational inputs are
    required to issue a complete Word procedure.
    """
    found = {
        match.group(0)
        for key, spec in specs.items()
        for content in (spec["generated"], st.session_state.get(key, ""))
        for match in UNRESOLVED_INPUT_TOKEN.finditer(content)
    }
    return sorted(found)


def build_master_context(*, calculations_prepared=False) -> dict:
    """
    Consolidates state from Phases I through VII into a unified dictionary
    ready for template rendering via docxtpl with full separation of
    Blend Data vs Additives Data, Conventional vs Additives Lab, and Pre-flush rows.
    """
    # The export screen has already refreshed calculations this rerun; direct
    # callers still get a fresh validation by default.
    from project_state import require_ct_report_implementation
    require_ct_report_implementation(st.session_state)
    issues = [] if calculations_prepared else prepare_calculations(st.session_state)
    if issues:
        raise ValueError(" | ".join(issues))
    if not any(name in materials_db.PLACEMENT_SLURRIES
               for name in st.session_state.get("fluids_config", {}).get("active", [])):
        invalidate_document(st.session_state)
        raise ValueError("Phase IV: select at least one cement slurry before Word export.")
    # Read the two state sources the F3 gate needs BEFORE any report-text
    # synchronization consumes the volumes — the gate must be the first to
    # speak so its message can name the offending fluid.
    from standalone_spacer import mud_system_spacer_active, mud_system_formulation, mud_system_spacer_dose
    from project_state import require_measured_lab_review, operational_lab_review_digest, refresh_fluids
    mud_spacer = None
    if mud_system_spacer_active(st.session_state):
        try:
            require_measured_lab_review(st.session_state, "Spacer")
            recipe = mud_system_formulation(st.session_state)
            if calculations_prepared:
                refresh_fluids(st.session_state)
            pumping_simulation.prepare_pumping_simulation(st.session_state)
            dose = mud_system_spacer_dose(st.session_state)
            mud_spacer = {
                "source_signature": fingerprint([recipe, dose, operational_lab_review_digest(st.session_state, "Spacer")]),
                "volume": f"{round_half_up(recipe['volume_bbl'], 1):.1f}",
                "weight": f"{recipe['density_pcf']:g}",
                "rows": [
                    {"Name": "Mud", "Material Type": "Mud System",
                     "amount": f"{round_half_up(recipe['required_mud_bbl'], 1):.1f} bbl", "ratio": "-"},
                    {"Name": "Magneset Thinner", "Material Type": "Dispersant",
                     "amount": f"{round_half_up(recipe['required_thinner_lb'], 1):.1f} lb",
                     "ratio": f"{round_half_up(dose, 1):.1f}"},
                ],
            }
        except ValueError:
            invalidate_document(st.session_state)
            raise
    fluid_data = st.session_state.get("fluid_data", {})
    active_fluids = st.session_state.get("fluids_config", {}).get("active", [])
    active_slurries = active_slurry_names(active_fluids)
    # F3 (P1-03, owner-approved 2026-09-29): one unreadable numeric volume in
    # any fluid that feeds this report must surface as a CONTROLLED
    # export-block naming the offender — never as a raw float() ValueError
    # from inside the payload layer (uncaught crash screen) and never as a
    # silent 0.0 bbl row (fabricated report). Reachable only via a malformed
    # project JSON (Phase IV's own widgets always emit floats); same
    # philosophy as the placement '....' gate further below.
    unreadable_volumes = []
    params = st.session_state.get("fluids_config", {}).get("params", {})
    for name in dict.fromkeys(active_fluids):
        record = fluid_data.get(name)
        # A canonical entry owns its inputs; only its absence permits legacy
        # fluid_data fallback. Prepared records must also have a readable volume.
        source = params.get(name, record)
        for candidate in (source, record):
            raw = candidate.get("volume") if isinstance(candidate, dict) else None
            if safe_float(raw, None) is None:
                unreadable_volumes.append(f"{name} → volume ({raw!r})")
                break
    unreadable_volumes.sort()
    if unreadable_volumes:
        invalidate_document(st.session_state)
        raise ValueError("Unreadable numeric volume in Phase IV fluid data — "
                         "open Phase IV to repair it: "
                         + ", ".join(unreadable_volumes))
    if calculations_prepared:
        from engineering_tools import require_spacer_material_name
        for fluid in active_fluids:
            if fluid == "Pre Flush":
                continue  # Its established admission and error remain below.
            record = fluid_data[fluid]  # F3 has already validated these records.
            source = params.get(fluid, record)
            default_name = materials_db.DEFAULT_MATERIAL_NAMES.get(fluid, "")
            material_name = source.get("material_name", default_name)
            try:
                if fluid == "Spacer" and mud_spacer is not None:
                    name = "Mud"
                elif fluid == "Diesel":
                    name = default_name  # Diesel keeps its fixed identity authority.
                else:
                    if fluid in ("Spacer Ahead", "Spacer Behind"):
                        require_spacer_material_name(fluid, material_name)
                    name = "" if material_name is None else str(material_name)
                if name != record.get("material_name", default_name):
                    raise ValueError(f"Phase IV: {fluid} material identity changed; "
                                     "refresh calculations before Word export.")
            except ValueError:
                invalidate_document(st.session_state)
                raise
        if "Pre Flush" in active_fluids:
            from engineering_tools import require_preflush_material_name
            record = fluid_data.get("Pre Flush", {})
            source = st.session_state.get("fluids_config", {}).get("params", {}).get("Pre Flush", record)
            default_name = materials_db.DEFAULT_MATERIAL_NAMES["Pre Flush"]
            try:
                name = require_preflush_material_name(
                    source.get("material_name", default_name) if isinstance(source, dict) else None)
                if not isinstance(record, dict) or name != record.get("material_name", default_name):
                    raise ValueError("Phase IV: Pre Flush material identity changed; "
                                     "refresh calculations before Word export.")
            except ValueError:
                invalidate_document(st.session_state)
                raise
    _word_fluid_rows([dict(fluid_data[name], name=name) for name in active_fluids if name in fluid_data])
    if "Pre Flush" in active_fluids and "preflush_config" in st.session_state:
        from project_state import preflush_payload
        try:
            preflush_payload(st.session_state["preflush_config"], fluid_data.get("Pre Flush"))
        except (ValueError, TypeError, ArithmeticError):
            invalidate_document(st.session_state)
            raise
    if calculations_prepared:
        from project_state import refresh_lab_payloads
        issues = refresh_lab_payloads(st.session_state)
        if issues:
            raise ValueError(" | ".join(issues))
    standalone_spacer = None
    if "Spacer" in active_fluids and mud_spacer is None:
        from standalone_spacer import formulation_from_state, field_rows, lab_sample, FIELD_COLUMNS
        from project_state import spacer_lab_payload
        try:
            # Rebuild at the report boundary even for calculations_prepared=True.
            # Neither the legacy chemical editor nor a cached lab view is authority.
            recipe = formulation_from_state(st.session_state)
            lab = spacer_lab_payload(st.session_state)
            # Keep A3's applicable hydraulic admission at this trust boundary;
            # a prepared caller cannot leave old bytes authoritative on failure.
            pumping_simulation.prepare_pumping_simulation(st.session_state)
            rows = field_rows(recipe)
            for row, material in zip(rows, recipe["materials"]):
                row[FIELD_COLUMNS[4]] = (f"{round_half_up(material['dose'], 1):.1f}"
                                       + (" gal/bbl" if material["unit"] == "gal" else ""))
            material_types = {material["name"]: material["material_type"] for material in recipe["materials"]}
            standalone_spacer = {
                "source_signature": fingerprint(recipe),
                "volume": f"{round_half_up(recipe['pumped_volume_bbl'], 1):.1f}",
                "density": f"{recipe['density_pcf']:g}",
                "rows": rows,
                "note_body": recipe["note"] + f" Preparation includes {round_half_up(st.session_state['standalone_spacer_config']['dead_vol'], 1):.1f} bbl Dead Volume.",
                "lab_rows": [dict(row, **{
                    "Material Type": "Water" if row["Material"] == "Fresh Water" else material_types[row["Material"]],
                    "Code": row["Material"], "Lot Number": row["Lot No"], "Design Unit": row["Unit"],
                }) for row in lab["grid"].to_dict(orient="records")],
                "lab_mass_g": lab_sample(recipe)["mass_g"],
                "lab": {key: value for key, value in lab.items() if key != "grid"},
            }
        except ValueError:
            invalidate_document(st.session_state)
            raise
    specs = synchronize_report_texts()
    if any(spec["pending"] for spec in specs.values()):
        invalidate_document(st.session_state)
        raise ValueError("Review the preserved manual report text before export.")
    missing = unresolved_export_inputs(specs)
    if missing:
        invalidate_document(st.session_state)
        raise ValueError("Complete the marked operational inputs before Word export: "
                         + ", ".join(missing))
    doc_ctrl = st.session_state.get("doc_control", {})
    if st.session_state.get("job_type") == materials_db.CT_JOB:
        doc_ctrl = dict(doc_ctrl, job_type=materials_db.CT_JOB,
                        cementing_method=materials_db.get_cementing_method(materials_db.CT_JOB))
    well_data = st.session_state.get("well_data", {})
    # fluid_data / active_fluids / active_slurries were already read above the
    # F3 unreadable-volume gate.
    job_type = st.session_state.get("job_type", "CSG 20\"")
    
    # 1. Hardware Table Serialization
    hw_df = st.session_state.get("hardware_table", pd.DataFrame())
    hardware_list = hw_df.map(lambda value: "-" if pd.isna(value) or
        (isinstance(value, str) and not value.strip()) else value).to_dict(orient="records") if not hw_df.empty else []
    for row in hardware_list:
        try:
            scalar_md = float(row.get("MD (m)"))
        except (TypeError, ValueError, OverflowError):
            pass  # Valid intervals and unfinished text retain their existing representation.
        else:
            if math.isfinite(scalar_md):
                row["MD (m)"] = f"{scalar_md:.1f}"
        if row.get("Description") == "Open Hole Size":
            for field in ("Joint (m)", "Weight (ppf)", "Grade", "Collapse (psi)", "Burst (psi)"):
                row[field] = "-"
    
    # 2. Fluids Train Sequence Serialization
    fluids_train = [fluid_data[f] for f in active_fluids if f in fluid_data]
            
    # 3. Cement Slurry Payloads (Segregated Blend Data & Additives Data)
    # active_slurries comes from active_slurry_names() above the F3 gate.
    slurries_payload = []
    placements = slurry_intervals(hw_df, job_type, st.session_state.get("placement_config", {}),
                                 active_slurries, st.session_state.get("cement_params", {}), fluid_data)

    # Document order is independent of the deepest-first placement traversal.
    for s in (name for name in REPORT_SLURRY_ORDER if name in placements):
        p = st.session_state.get("cement_params", {}).get(s, {})
        vol = float(fluid_data.get(s, {}).get("volume", 0.0))
        yd = float(p.get("yield", 1.18))
        total_sacks = float(p.get("total_sacks") or ((vol * BBL_TO_CUFT) / yd if yd > 0 else 0.0))

        # A) Blend Data (سیمان پایه G Delijan + پودرهای خشک بلِند)
        blend_df = st.session_state.get(f"cement_blend_{s}", pd.DataFrame())
        blend_rows = blend_df.to_dict(orient="records") if not blend_df.empty else []
        
        # B) Additives Data (فقط مواد محلول در آب اختلاط)
        adds_df = st.session_state.get(f"cement_calc_{s}", pd.DataFrame())
        adds_rows = adds_df.to_dict(orient="records") if not adds_df.empty else []
        
        # C) Lab Data (تفکیک دقیق Conventional از Additives)
        lab_info = st.session_state.get(f"lab_payload_{s}", {})
        lab_grid_df = lab_info.get("grid", pd.DataFrame())
        lab_rows = lab_grid_df.to_dict(orient="records") if isinstance(lab_grid_df, pd.DataFrame) and not lab_grid_df.empty else []
        conv_rows, lab_adds_rows = separate_lab_tables(
            lab_grid_df, st.session_state.get("cement_additives_dfs", {}).get(s))

        # Both selected tests share the same freshly rebuilt Test Basic Data.
        compressive = lab_info.get("compressive", {})
        def condition(test, field):
            return lab_info.get(field, "-") if compressive.get(test, {}).get("selected", False) else "-"
        uca_temp, uca_pressure = condition("uca", "bhst"), condition("uca", "bhsp")
        crush_temp, crush_pressure = condition("crush", "bhst"), condition("crush", "bhsp")

        slurries_payload.append({
            "name": s,
            "volume_bbl": vol,
            "density_pcf": fluid_data.get(s, {}).get("density", ""),
            "yield_cuft_sk": yd,
            "mix_water_bbl": float(p.get("mix_water", 0.0)),
            "dead_vol_bbl": float(p.get("dead_vol", 0.0)),
            "total_water_bbl": float(p.get("mix_water", 0.0)) + float(p.get("dead_vol", 0.0)),
            "mixing_tank": p.get("tank_name", ""),
            "base_cement": p.get("base_cement", "Cement G Delijan"),
            "total_sacks": total_sacks,
            "solution": p.get("solution", ""),
            "blends": blend_rows,
            "additives": adds_rows,
            # The locked template's Material Type cells use .Name; .Code
            # retains the material name. Nested lab rows keep both semantics.
            "lab_conventional": [dict(row, Name=row["Material Type"]) for row in conv_rows],
            "lab_additives": [dict(row, Name=row["Material Type"]) for row in lab_adds_rows],
            "lab": {
                "bhct": lab_info.get("bhct", "-"),
                "rheology": lab_info.get("rheology", {}),
                "bhst": lab_info.get("bhst", "-"),
                **{field: lab_info.get(field, "-") for field, _, _ in THICKENING_TEST_FIELDS},
                "fluid_loss": lab_info.get("api_fl", "-"),
                "api_fl_collected": lab_info.get("api_fl_collected", "-"),
                "free_water": lab_info.get("free_water", "-"),
                "free_water_45": lab_info.get("free_water_45"),
                "surface_hardened_hours": lab_info.get("surface_hardened_hours"),
                "compressive": compressive,
                "grid": lab_rows,
                "conventional": conv_rows,
                "additives": lab_adds_rows,
                "bhsp": lab_info.get("bhsp", ""),
                "mix_fluid": lab_info.get("mix_fluid", ""),
                "mix_water": lab_info.get("mix_water", ""),
                "base_fluid": lab_info.get("base_fluid", ""),
                "solution_density": lab_info.get("solution_density", ""),
                "uca_temp": uca_temp,
                "uca_pressure": uca_pressure,
                "crush_temp": crush_temp,
                "crush_pressure": crush_pressure
            }
        })
        if job_type == materials_db.CT_JOB:
            from ct_stages import ct_stage_projection
            projection = ct_stage_projection(st.session_state)
            slurries_payload[-1]["ct_mixing_water"] = {
                key: projection[key] for key in ("count", "water_bbl", "display_water_bbl", "tank_name")
            }
        # BUG-04: populate the four placement keys the template's per-slurry
        # placement block consumes (top/bottom/excess_oh/excess_csg).
        _attach_placement_fields(slurries_payload[-1], p, hw_df, job_type,
                                 st.session_state.get("placement_config", {}), placements[s],
                                 st.session_state.get("executive_summary_config"))

    # BUG-19 (merged BUG-04 scope): a bare standardized '....' in any of the
    # four placement cells is now an explicit export blocker instead of
    # silently printing into the Word placement table.
    unresolved_placement = sorted({
        f"{payload['name']} → {field}"
        for payload in slurries_payload
        for field in ("top", "bottom", "excess_oh", "excess_csg")
        if payload.get(field) == "...."
    })
    if unresolved_placement:
        invalidate_document(st.session_state)
        raise ValueError("Complete the placement table inputs before Word export: "
                         + ", ".join(unresolved_placement))

    # Scavenger is a Section-VI program payload, never a placement/Lab slurry.
    scavenger_payload = None
    if "Scavenger" in active_fluids:
        p = st.session_state["cement_params"]["Scavenger"]
        scavenger_payload = {
            "name": "Scavenger", "volume_bbl": fluid_data["Scavenger"]["volume"],
            "density_pcf": fluid_data["Scavenger"]["density"],
            "yield_cuft_sk": p["yield"], "solution": p["solution"],
            "mix_water_bbl": p["mix_water"], "total_sacks": p["total_sacks"],
            "total_water_bbl": p["mix_water"] + (p.get("dead_vol") or 0.0),
            "mixing_tank": p["tank_name"],
            "blends": st.session_state["cement_blend_Scavenger"].to_dict("records"),
            "additives": st.session_state["cement_calc_Scavenger"].to_dict("records"),
        }

    # 4. Pre-flush Data Serialization with Structured Rows (جدول سطری Pre-flush)
    # F1 (P0-01, owner-approved 2026-09-29): preflush_calc is a Phase-VI render
    # byproduct and goes STALE when Phase IV volume/density edits are followed
    # by direct sidebar navigation to Phase X (live-proven: the report printed
    # 80 bbl while the fluid truth was 25 bbl, readiness checklist still 'ok').
    # The report payload is therefore RECOMPUTED here, at consumption time,
    # from the source of truth (preflush_config + fluid_data) via the same
    # pure semantics Phase VI applies. The cached preflush_calc remains only
    # as a fallback for projects saved before preflush_config existed.
    preflush_data = {}
    if "Pre Flush" in active_fluids:
        preflush_data = dict(_preflush_report_payload(
            fluid_data, st.session_state.get("preflush_calc")))
    preflush_rows = []
    if preflush_data and safe_float(preflush_data.get("volume_bbl", 0.0)) > 0:
        w_bbl = safe_float(preflush_data.get("water_bbl", 0.0))
        nacl_lbs = safe_float(preflush_data.get("nacl_lbs", 0.0))
        nacl_m = safe_float(preflush_data.get("nacl_multiplier", 0.0))
        wash_gal = safe_float(preflush_data.get("wash_gal", 0.0))
        wash_m = safe_float(preflush_data.get("wash_multiplier", 0.0))
        
        preflush_rows.append({
            "Item": 1,
            "Name": "Fresh Water",
            "Material Type": "Water",
            "amount": f"{w_bbl:.1f} bbl",
            "ratio": "-"
        })
        if nacl_lbs > 0:
            preflush_rows.append({
                "Item": len(preflush_rows) + 1,
                "Name": "Salt",
                "Material Type": "NaCl",
                "amount": f"{nacl_lbs:.1f} lb",
                "ratio": f"{nacl_m:.1f}"
            })
        if wash_gal > 0:
            preflush_rows.append({
                "Item": len(preflush_rows) + 1,
                "Name": "Chemical Wash",
                "Material Type": "Wash",
                "amount": f"{wash_gal:.1f} gal",
                "ratio": f"{wash_m:.1f}"
            })
    preflush_data["rows"] = preflush_rows
    # FIX (confirmed via live docxtpl render test): the Word template's
    # "Pre Flush Data" header expects {{ preflush.volume }} and
    # {{ preflush.weight }}, but this dict only ever carried "volume_bbl"
    # and "density_pcf" (the names used consistently everywhere else in the
    # codebase — generate_official_procedure, phase_6_spacer.py, etc.). Since
    # those two other keys are relied on elsewhere and shouldn't be renamed,
    # add "volume"/"weight" here as plain aliases just for the template, at
    # the one place this dict is actually handed to docxtpl.
    preflush_data["volume"] = preflush_data.get("volume_bbl", 0.0)
    preflush_data["weight"] = preflush_data.get("density_pcf", "")

    # Operational siblings have no active chemical source. Retain the existing
    # density/volume summary from Phase IV, independent of historical drafts.
    spacers_payload = [dict(name=name,
        volume_bbl=fluid_data.get(name, {}).get("volume", 0.0),
        density_pcf=fluid_data.get(name, {}).get("density", ""))
        for name in ("Spacer Ahead", "Spacer Behind") if name in active_fluids]
    spacer_rows = []
    spacer_volume_bbl = round_half_up(
        sum(safe_float(sp.get("volume_bbl", 0.0)) for sp in spacers_payload), 1)
    # F4 (P2-01, owner-approved 2026-09-29): densities are free-text ('115-118'
    # is a legal Phase IV entry — the field's own help example), so the note
    # must order them NUMERICALLY. Plain sorted() ordered them lexically
    # ('100.0, 95.0'); the critique's raw key=float would have crashed on
    # '115-118'. parse_effective_numeric handles ranges (mean 116.5) and
    # returns the +inf default for non-numeric junk, which sorts last and
    # never raises; the string itself breaks ties deterministically.
    spacer_densities = ", ".join(sorted(
        {str(sp.get("density_pcf", "") or "").strip()
         for sp in spacers_payload if str(sp.get("density_pcf", "") or "").strip()},
        key=lambda s: (parse_effective_numeric(s, default=float("inf")), s)))
    spacer_density_note = spacer_densities or "-"  # The Word cell supplies pcf.

    has_spacer = standalone_spacer is not None
    has_preflush = "Pre Flush" in active_fluids
    # BUG-14 (confirmed): 'CSG 18 5/8"' takes the surface stab-in inner-string
    # procedure branch above (grouped with 20"/24"/30"), so it must also be
    # excluded from centralizer and open-hole content — previously it got
    # stab-in steps AND centralizer/open-hole notes in the same document.
    has_centralizer = centralizer_applicable(job_type)
    # Notes 5-6 (Hydrostatic / Pore & Frac) follow the exact same job-type
    # grouping as has_centralizer — validated against all 8 real reference
    # documents: present for CSG 13-3/8"/9-5/8"/7", LNR, and Tie Back; absent
    # for Plug, Squeeze, and the shallow surface strings (18-5/8"/20"/24"/30").
    has_open_hole_notes = has_centralizer

    # 5.5 Sequential NOTE numbering (never hardcode "NOTE N:" anywhere else)
    note_ctx = build_ordered_notes(
        job_type=job_type,
        well_data=well_data,
        total_pump_time_min=st.session_state.get("total_pump_time_min", 0.0),
        slurries_payload=slurries_payload,
        has_open_hole_notes=has_open_hole_notes,
        scavenger_payload=scavenger_payload,
        is_vertical=st.session_state.get("well_geometry", {}).get("type") == "Vertical",
        spacer_payload=standalone_spacer,
        orientation=st.session_state.get("well_geometry", {}).get("type")
    )

    proc_text = st.session_state.get("procedure_text", "")
    exec_summary_text = st.session_state.get("exec_summary_text", "")
    validate_manual_numbering(st.session_state, specs, note_ctx["all_notes"])

    # Splits proc_text into individual lines for the Word template's
    # {%p for line in procedure_steps %} paragraph loop (see master_template.docx),
    # dropping only a recognized heading: manually reviewed procedure text
    # may start directly with an instruction, which must remain in Word.
    # &/</>-escaping is handled once, globally, by _escape_xml_special_chars() below.
    _proc_all_lines = [l for l in proc_text.split("\n") if l.strip()]
    if _proc_all_lines and re.fullmatch(
        r"\s*(?:(?:VIII|IX|X)\.\s*)?Cementing Procedure\s*:?\s*",
        _proc_all_lines[0], flags=re.IGNORECASE
    ):
        _proc_all_lines = _proc_all_lines[1:]
    procedure_steps = _proc_all_lines

    centralizer_report = prepare_centralizer_report(st.session_state)
    centralizer_report["note"] = note_ctx["note_centralizer"]
    gradient = safe_float(well_data.get("geo_gradient"), None)
    context = {
        "job_type": doc_ctrl.get("job_type", ""),
        "hole_size": doc_ctrl.get("hole_size", ""),
        "field": doc_ctrl.get("field", ""),
        "well_location": doc_ctrl.get("well_location", ""),
        "well_name": doc_ctrl.get("well_name", ""),
        "rig_name": doc_ctrl.get("rig_name", ""),
        "client": doc_ctrl.get("client", ""),
        "contract_number": doc_ctrl.get("contract_number", ""),
        "proposal_number": doc_ctrl.get("proposal_number", ""),
        "cementing_method": doc_ctrl.get("cementing_method", "Primary Cementing"),
        "date": ("" if "date" in doc_ctrl and doc_ctrl["date"] is None
                 else doc_ctrl.get("date", datetime.today().strftime("%Y-%m-%d"))),
        "district_phone": doc_ctrl.get("district_phone", ""),
        "made_by": doc_ctrl.get("made_by", ""),
        # FIX (requested): approval chain + revision marker, threaded through
        # so the data is available to the template as soon as it gets
        # matching tags (not done here — see the note on this in chat: the
        # current master_template.docx wasn't part of this turn's upload,
        # so it isn't touched blindly without being able to verify it first).
        "prepared_by": doc_ctrl.get("prepared_by", ""),
        "checked_by": doc_ctrl.get("checked_by", ""),
        "approved_by": doc_ctrl.get("approved_by", ""),
        "revision_no": doc_ctrl.get("revision_no", "0"),

        "hardware": hardware_list,
        "well_data": dict(well_data, geo_gradient=(
            f"{gradient:.2f}" if gradient is not None else well_data.get("geo_gradient"))),
        
        "fluids_train": fluids_train,
        "total_pump_time_min": st.session_state.get("total_pump_time_min", 0.0),
        "total_pump_time_hhmm": st.session_state.get("total_pump_time_hhmm", "00:00"),
        
        "slurries": note_ctx["slurries"],
        "has_scavenger": scavenger_payload is not None,
        "scavenger": scavenger_payload,
        "preflush": preflush_data,
        "spacers": spacer_rows,
        "standalone_spacer": standalone_spacer,
        **({"mud_system_spacer": mud_spacer} if mud_spacer is not None else {}),
        "spacer_volume_bbl": spacer_volume_bbl,
        "spacer_density_note": spacer_density_note,
        
        "has_spacer": has_spacer,
        "has_preflush": has_preflush,
        "has_centralizer": has_centralizer,
        "has_open_hole_notes": has_open_hole_notes,

        # Global sequentially-numbered notes — reference these directly in the
        # Word template (e.g. {{ note_geothermal }}) instead of typing "NOTE 1:" etc.
        "note_geothermal": note_ctx["note_geothermal"],
        "note_densities": note_ctx["note_densities"],
        "note_maxpump": note_ctx["note_maxpump"],
        "note_dispvol": note_ctx["note_dispvol"],
        "note_hydrostatic": note_ctx["note_hydrostatic"],
        "note_porefrac": note_ctx["note_porefrac"],
        "all_notes": note_ctx["all_notes"],
        "note_vertical": note_ctx["note_vertical"],
        "well_profile_source": fingerprint(canonical_report_source(st.session_state)),
        "well_profile_report": prepared_well_report(st.session_state),
        "cement_chart_report": prepared_cement_report(st.session_state),
        "centralizer_report": centralizer_report,
        "note_centralizer": note_ctx["note_centralizer"],
        "pumping_simulation_source": pumping_simulation.source_signature(st.session_state),
        "well_schematic_source": schematic_source_signature(st.session_state),
        
        "executive_summary": exec_summary_text,
        "exec_summary": exec_summary_text,
        "procedure": proc_text,
        "procedure_text": proc_text,
        "procedure_steps": procedure_steps,
        "generated_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    # Optional fields must never inherit another well's sample details.
    for key in (
        "prepared_by", "checked_by", "approved_by", "revision_no",
        "request_date", "request_number", "request_description",
        "prepared_date", "prepared_phone", "checked_date", "checked_phone",
        "approved_date", "approved_phone", "revision_date", "revision_description"
    ):
        value = doc_ctrl.get(key, "")
        context[key] = str(value).strip() if value is not None and str(value).strip() else "-"
    return _escape_xml_special_chars(context)

def _go_to_phase(phase_key):
    """BUG-02 deep-link callback: retarget the sidebar navigation radio
    before it remounts (same mechanism as _go_to_fluid_configuration)."""
    st.session_state["_app_mode_key"] = phase_key


# Longest/most-specific tokens first: "Phase VI" is a substring of
# "Phase VII", and "Phase V" of both.
_PHASE_DEEP_LINK_ORDER = (
    ("Phase IX", "phase9"),
    ("Phase II & III", "phase2_3"), ("Phase VII", "phase7"),
    ("Phase VI", "phase6"), ("Phase IV", "phase4"), ("Phase V", "phase5"),
    ("Phase II", "phase2_3"), ("Phase III", "phase2_3"), ("Phase I:", "phase1"),
)


def _phase_for_issue(issue):
    """Map a prepare_calculations issue message to the phase that owns it."""
    text = str(issue)
    for token, key in _PHASE_DEEP_LINK_ORDER:
        if token in text:
            return key
    return None


def _commit_summary_metadata(widget_key, field, slurry=None, overlap_owner=None):
    """Commit shadow widgets before navigation can unmount them."""
    state = st.session_state
    job = state.get("job_type", 'CSG 20"')
    if field == "overlap_m" and (
            overlap_owner is None or overlap_owner != (job, state.get("_summary_overlap_owner"))
            or widget_key not in state or not summary_overlap_applies(job)
            or slurry not in active_slurry_names(state.get("fluids_config", {}).get("active", []))):
        return
    stored = state.get("executive_summary_config")
    config = dict(stored) if stored and stored.get("job_type") == job else {"version": SUMMARY_VERSION, "job_type": job}
    value = state[widget_key]
    if slurry is None:
        config[field] = value
    else:
        records = dict(config.get("per_slurry", {}))
        records[slurry] = {**records.get(slurry, {}), field: value}
        config["per_slurry"] = records
    state["executive_summary_config"] = config
    invalidate_document(state)


def _render_summary_metadata(job_type, active_fluids, hw_df, load_sig):
    active = active_slurry_names(active_fluids)
    config = summary_config_for_job(st.session_state.get("executive_summary_config"), job_type, active)
    rows = hardware_choices(hw_df, HOST_DESCRIPTIONS | {"Open Hole Size", "Tie Back Liner Shoe"})
    hosts = hardware_choices(hw_df, HOST_DESCRIPTIONS)
    revision = fingerprint([job_type, load_sig, list(rows)])[:16]

    def widget(field, label, record, slurry=None, options=None, number=False, tokens=None, multiple=False):
        key = f"_summary_{revision}_{slurry or 'job'}_{field}"
        callback_args = (key, field, slurry)
        if field == "overlap_m":
            from uuid import uuid4
            if "_summary_overlap_owner" not in st.session_state:
                st.session_state["_summary_overlap_owner"] = uuid4().hex
            owner = st.session_state["_summary_overlap_owner"]
            key = f"{key}_{owner}"
            callback_args = (key, field, slurry, (job_type, owner))
        default = record.get(field)
        if tokens is not None:
            options = list(tokens) if multiple else ["", *tokens]
            default = [token for token in (default or []) if token in tokens] if multiple else default if default in tokens else ""
        elif options is not None:
            default = default if default in options else options[0]
        if key not in st.session_state:
            st.session_state[key] = default
        args = dict(key=key, on_change=_commit_summary_metadata, args=callback_args)
        if number:
            st.number_input(label, min_value=0.0, step=1.0 if field == "wet_stands" else 0.1, **args)
        elif multiple:
            st.multiselect(label, options, format_func=lambda token: tokens[token]["label"], **args)
        else:
            st.selectbox(label, options, format_func=(lambda token: tokens[token]["label"] if token else "Not specified")
                         if tokens is not None else (lambda value: "Target Depth" if value == "Target depth" else str(value)), **args)

    with st.expander("Report Details (Optional)"):
        st.markdown("Report wording only. Volumes, densities, targets and slurry intervals remain engineering inputs in their existing phases.")
        widget("placement_context_rows", "Placement Context Rows", config, tokens=rows, multiple=True)
        if "SQUEEZE" in job_type:
            widget("squeeze_scope", "Squeeze Scope", config, options=SQUEEZE_SCOPES)
            widget("squeeze_context_row", "Squeeze Context Row", config, tokens=rows)
        if "TIE BACK" in job_type:
            widget("tie_back_origin", "Tie Back Origin", config, options=TIE_BACK_ORIGINS)
        for slurry in REPORT_SLURRY_ORDER:
            if slurry not in active:
                continue
            record = config.get("per_slurry", {}).get(slurry, {})
            ui_sections.subsection_heading(slurry)
            columns = st.columns(2)
            for i, (field, label, _) in enumerate(EXCESS_FIELDS):
                with columns[i]:
                    widget(field, label.replace(" %", " (%)"), record, slurry, number=True)
            if "LNR" in job_type:
                if summary_overlap_applies(job_type):
                    widget("overlap_m", "Overlap (m)", record, slurry, number=True)
                widget("wet_stands", "Wet Stands", record, slurry, number=True)
                widget("wet_inside_host_row", "Wet Stands Host", record, slurry, tokens=hosts)
                if "TIE BACK" not in job_type:
                    widget("liner_lap_m", "Liner Lap (m)", record, slurry, number=True)
                    widget("liner_lap_host_row", "Liner Lap Host", record, slurry, tokens=hosts)


def _export_simulation_stage(state):
    if not pumping_simulation.simulation_applicable(state.get('job_type')):
        return 'Simulation not applicable'
    if not pumping_simulation.include_simulation(state):
        return 'Simulation omitted'
    if not pumping_simulation._prediction_enabled(state):
        return 'Running simulation (legacy)'
    # Admission already established this process's runtime. Never bootstrap for UI.
    from cfw128_method_context import _REFERENCE_METHOD
    if _REFERENCE_METHOD.get():
        from cfw128_accelerator_bootstrap import current_runtime
        return 'Running reference simulation — Runtime: ' + {'ON':'Accelerated','OFF':'Original','FALLBACK':'Fallback'}[current_runtime().mode]
    from cfw128_r4a_integration import runtime
    return 'Running CFW128 simulation — Runtime: ' + runtime().mode


def _pumping_ui_text(value):
    """Project known engine display names; retain raw technical/source evidence."""
    return re.sub(r"\b(?:CFW128 Design/Prediction|CFW128|R4A_COMPILED|R4A)\b",
                  "Pumping Simulation", str(value))


def _export_stage_label(stage):
    if stage.startswith("Running "):
        return "Running Pumping Simulation"
    return {"Preparing export": "Preparing Export", "Rendering Word document": "Rendering Word Document",
            "Final validation": "Final Validation", "Simulation omitted": "Simulation Omitted",
            "Simulation not applicable": "Simulation Not Applicable"}.get(stage, _pumping_ui_text(stage))


def _export_build_summary(signature):
    summary = st.session_state.get('_export_ui_summary')
    if (summary is None or signature is None
            or st.session_state.get('_compiled_doc_signature') != signature
            or '_compiled_doc_bytes' not in st.session_state
            or summary['signature'] != signature
            or summary['bytes'] != len(st.session_state['_compiled_doc_bytes'])):
        st.session_state.pop('_export_ui_summary', None)
        return
    st.success("Document Generated")
    seconds = int(summary['seconds'])
    st.caption(f"Build Time: {seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d} | "
               f"File Size: {summary['bytes'] / 1_000_000:.2f} MB")


def _commit_simulation_selection():
    selected = st.session_state['_include_simulation_widget']
    if selected != pumping_simulation.include_simulation(st.session_state):
        st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = selected
        invalidate_document(st.session_state)


def render():
    from cfw128_method_context import RuntimeUnavailable
    ui_sections.phase_heading("Phase X: Procedure & Export")
    readiness_slot = st.container()
    summary_slot = st.container()
    procedure_slot = st.container()
    logistics_slot = st.container()
    word_slot = st.container()
    unavailable = st.session_state.pop('_cfw128_runtime_unavailable', None)
    if (type(unavailable) is tuple and len(unavailable) == 2
            and unavailable[0] == st.session_state.get('last_loaded_hash')
            and not pumping_simulation.include_simulation(st.session_state)):
        readiness_slot.warning('Pumping Simulation unavailable: '+_pumping_ui_text(unavailable[1])+
                   '. Simulation disabled; build Word without simulation charts.')
    if pumping_simulation.simulation_applicable(st.session_state.get('job_type')):
        from cfw128_method_context import _REFERENCE_METHOD
        if pumping_simulation.include_simulation(st.session_state) and not _REFERENCE_METHOD.get():
            from cfw128_r4a_integration import qualify_runtime
            from cfw128_method_context import RuntimeUnavailable
            try:
                qualify_runtime()
            except RuntimeUnavailable as exc:
                st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False
                invalidate_document(st.session_state)
                st.session_state.pop('_export_ui_summary', None)
                readiness_slot.warning('Pumping Simulation unavailable: '+_pumping_ui_text(exc)+
                           '. Simulation has been disabled. Build Word without simulation charts.')
        st.session_state['_include_simulation_widget'] = pumping_simulation.include_simulation(st.session_state)
        with word_slot:
            with ui_sections.section_panel("phase10_word_export", "Word Export"):
                ui_sections.subsection_heading("Pumping Simulation")
                selected = st.toggle('Include Pumping Simulation', key='_include_simulation_widget',
                                     on_change=_commit_simulation_selection)
                st.caption('Three pumping simulation charts will be included in the generated Word document.' if selected else
                           'Pumping simulation charts: Not included.')
                word_build_slot = st.container()
    if st.session_state.get("job_type") == materials_db.CT_JOB:
        from project_state import require_ct_report_implementation
        try:
            require_ct_report_implementation(st.session_state)
        except ValueError as exc:
            st.warning(str(exc))
            return

    if not pumping_simulation.simulation_applicable(st.session_state.get('job_type')):
        with word_slot:
            with ui_sections.section_panel("phase10_word_export", "Word Export"):
                word_build_slot = st.container()

    # FIX (requested): before this, the first sign of an incomplete project
    # (e.g. a slurry picked in Phase IV with no additives ever set in Phase
    # V) was an incomplete-looking Word document after export — nothing
    # warned the operator beforehand. This reuses the exact same
    # compute_phase_status() the sidebar markers use (see main.py), so the
    # two can never disagree about what "ready" means; shown collapsed by
    # default once required phases are complete. An unselected optional
    # Pre-flush/Spacer phase is neutral, not an export-readiness problem.
    issues = prepare_calculations(st.session_state)
    _status = compute_phase_status(st.session_state)
    _phase_names = {
        "phase1": "I: Document Control", "phase2_3": "II & III: Well Data",
        "phase4": "IV: Fluids Sequence", "phase5": "V: Cement Program",
        "phase6": "VI: Pre-flush & Spacer", "phase7": "VII: Lab Report",
        "phase9": "IX: Centralizer",
    }
    _selected_fluids = st.session_state.get("fluids_config", {}).get("active", [])
    _phase6_optional = not any(name in _selected_fluids
                               for name in ("Pre Flush", "Spacer"))
    _not_ok = [(k, v) for k, v in _status.items()
               if v["level"] != "ok" and not (k == "phase6" and _phase6_optional)]
    _icon = "✅" if not (_not_ok or issues) else ("⚠️" if issues or any(v["level"] == "warning" for _, v in _not_ok) else "⚪")
    with readiness_slot:
        ui_sections.section_heading("Export Readiness")
        with st.expander(f"{_icon} Phase Readiness Checklist", expanded=bool(_not_ok or issues)):
            for key, name in _phase_names.items():
                v = _status[key]
                optional = key == "phase6" and _phase6_optional
                not_applicable = key == "phase9" and v["level"] == "ok" and v["message"].startswith("Not applicable (")
                label = ("Not Applicable" if not_applicable else
                         "Complete" if v["level"] == "ok" else
                         "Advisory / Needs Review" if key == "phase9" else
                         "Needs Review" if v["level"] == "warning" else "Not Started")
                reason = v["message"]
                if optional:
                    if _status["phase4"]["level"] == "ok":
                        label = "Not Applicable"
                        reason = "No Pre-flush or Spacer is selected in Phase IV."
                    else:
                        label = "Not Started"
                        reason = "Complete Fluid Selection in Phase IV to determine applicability."
                elif not_applicable:
                    if reason == "Not applicable (Plug/Squeeze).":
                        job = st.session_state.get("job_type")
                        if job == materials_db.CT_JOB:
                            reason = "CT job."
                        elif job in ("CMT PLUG", "CMT SQUEEZE"):
                            reason = "Plug or Squeeze job."
                    elif reason == "Not applicable (shallow casing).":
                        reason = "Shallow casing job."
                elif key == "phase9" and reason == "Needs Review: Centralizer is not executed, incomplete or stale. Execute current inputs in Phase IX.":
                    config = st.session_state.get("centralizer_config")
                    mode = config.get("placement_mode") if isinstance(config, dict) else None
                    action = ("click Calculate Placement" if mode == "direct" else
                              "click Optimize Placement" if mode == "optimize" else "run the current placement mode")
                    reason = f"Centralizer placement is not calculated, incomplete or stale. Open Phase IX and {action}."
                elif label == "Advisory / Needs Review":
                    reason = reason.removeprefix("Needs Review: ")
                else:
                    reason = reason.removeprefix(f"{label}: ")
                line = f"**Phase {name}** — {label}: {reason}"
                if v["level"] == "warning" and not (optional or not_applicable):
                    st.warning(line)
                else:
                    st.markdown(line)

        # Phase IX retains its warning and repair deep-link without blocking Word alone.
        if _status["phase9"]["level"] != "ok":
            st.button("→ Phase IX", on_click=_go_to_phase, args=("phase9",), key="_rescue_phase9")

        if issues:
            # BUG-02 (confirmed): the early return here used to hide the whole
            # Phase X UI on the first validation failure, stranding the operator
            # on a near-empty screen with no way to reach the editors or the
            # checklist. Render each issue with a deep-link button to the
            # responsible phase instead, and keep rendering — the controls below
            # still reflect the last refresh and remain editable while the
            # problems are being fixed.
            messages = []
            technical = []
            for issue in issues:
                if isinstance(issue, pumping_simulation.PumpingPreflightIssue):
                    messages.extend(issue.operator_messages())
                    technical.extend(issue.hold.issues)
                else:
                    messages.append((_phase_for_issue(issue), issue))
            for _, message in dict.fromkeys(messages):
                st.error(_pumping_ui_text(message))
            if technical:
                with st.expander("Pumping Simulation Technical Details"):
                    for subject, code, detail in dict.fromkeys(technical):
                        st.text(f"{subject} | {code} | {detail}")
            _rescue_phases = sorted({phase for phase, _ in messages} - {None} -
                                    ({"phase9"} if _status["phase9"]["level"] != "ok" else set()))
            if _rescue_phases:
                st.markdown("Open the responsible phase to correct the issue. The controls below remain available.")
                _rescue_cols = st.columns(len(_rescue_phases))
                for _col, _phase_key in zip(_rescue_cols, _rescue_phases):
                    with _col:
                        st.button(f"→ Phase {_phase_names[_phase_key].split(':')[0]}",
                                  on_click=_go_to_phase, args=(_phase_key,),
                                  key=f"_rescue_{_phase_key}")

    load_sig = str(st.session_state.get("last_loaded_hash", "default_project"))
    job_type = st.session_state.get("job_type", "CSG 20\"")
    active_fluids = st.session_state.get("fluids_config", {}).get("active", [])
    fluid_data = st.session_state.get("fluid_data", {})
    pump_time = st.session_state.get("total_pump_time_min", 0.0)
    cement_params = st.session_state.get("cement_params", {})
    additives_dfs = st.session_state.get("cement_additives_dfs", {})
    preflush_calc = st.session_state.get("preflush_calc", {})
    hw_df = st.session_state.get("hardware_table", pd.DataFrame())

    with summary_slot:
        with ui_sections.section_panel("phase10_exec_summary", "Executive Summary"):
            _render_summary_metadata(job_type, active_fluids, hw_df, load_sig)
            summary_editor_slot = st.container()
    specs = synchronize_report_texts()
    # BUG-32 (new finding, this audit): this pre-render warning regex used to
    # omit the "(?! BASIS)" lookahead that unresolved_export_inputs() carries,
    # so the OPTIONAL VOLUME BASIS token was flagged here as a problem while
    # the export gate itself correctly treats it as optional — the two
    # warnings contradicted each other on the same screen. Reuse the export
    # gate's own pattern so they can never disagree again.
    if any(UNRESOLVED_INPUT_TOKEN.search(spec["generated"]) for spec in specs.values()):
        readiness_slot.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II & III and the slurry tops in Phase V.")
    with summary_editor_slot:
        _render_report_editor("exec_summary_text", specs["exec_summary_text"],
                              "Executive Summary Text", 240,
                              f"_exec_summary_editor_area_{load_sig}", "Regenerate Executive Summary")
    with procedure_slot:
        with ui_sections.section_panel("phase10_procedure", "Rig Execution Procedure"):
            _render_report_editor("procedure_text", specs["procedure_text"],
                                  "Procedure Text", 400,
                                  f"_proc_editor_area_{load_sig}", "Regenerate Procedure")

    # 3. Executive Logistics & Material Summary
    with logistics_slot, ui_sections.section_panel("phase10_logistics", "Material & Logistics Summary"):
    
        slurry_archetypes = materials_db.CEMENT_FORMULATION_FLUIDS
        active_slurries = [
            f for f in active_fluids 
            if any(f.replace(" ", "").lower() == s.replace(" ", "").lower() for s in slurry_archetypes)
        ]
    
        summary_cards = []
        total_well_sacks = 0.0
        total_slurry_vol = 0.0
        # F-01 (system audit 2026-09-29, owner-approved): these cards used to read
        # fluid volumes with a raw float() — OUTSIDE the F3 unreadable-volume gate
        # in build_master_context. A malformed project JSON can carry a textual
        # fluid_data volume (the loader number-checks only fluids_config.params,
        # not fluid_data), and whenever refresh_fluids aborts on the same junk the
        # stale payload survives into this render: the page died with a raw
        # ValueError crash screen. Same philosophy as F3: a controlled,
        # offender-naming gate — never a crash, never a fabricated 0.0 bbl row;
        # unreadable cells render as honest N/A (same convention as the blank
        # volume-basis fix) and Build stays blocked via invalidate_document.
        unreadable_card_volumes = []
        for s in active_slurries:
            p = cement_params.get(s, {})
            record = fluid_data.get(s)
            vol_raw = record.get("volume") if isinstance(record, dict) else None
            vol = safe_float(vol_raw, None)
            if vol is None:
                unreadable_card_volumes.append(f"{s} → volume ({vol_raw!r})")
            yd = float(p.get("yield", 1.18))
            sacks = safe_float(p["total_sacks"], None) if p.get("total_sacks") else None
            if sacks is None and vol is not None:
                sacks = (vol * BBL_TO_CUFT) / yd if yd > 0 else 0.0
            if vol is not None:
                total_slurry_vol += vol
            if sacks is not None:
                total_well_sacks += sacks
            summary_cards.append({
                "Slurry": s,
                "Programmed Volume (bbl)": f"{vol:.1f}" if vol is not None else "N/A",
                "Cement Sacks": f"{sacks:.1f}" if sacks is not None else "N/A",
                "Fresh Water (bbl)": f"{float(p.get('mix_water', 0.0)):.2f}",
                "Dead Volume (bbl)": f"{float(p['dead_vol']):.1f}" if p.get("dead_vol") is not None else "N/A",
                "Mixing Tank": p.get("tank_name", "-")
            })

        if unreadable_card_volumes:
            # Controlled F3-style gate naming the offender, so the operator sees
            # exactly which fluid record is broken; the compiled document is
            # invalidated so a stale download can never outlive the broken input.
            invalidate_document(st.session_state)
            st.error("Unreadable numeric volume in Phase IV fluid data — open Phase IV to repair it: "
                     + ", ".join(unreadable_card_volumes))
        
        if summary_cards:
            with st.container(key="b8_static_logistics", border=False, gap=None):
                st.table(pd.DataFrame(summary_cards))
            if not unreadable_card_volumes:
                columns = st.columns(3)
                columns[0].metric("Total Slurry Volume (bbl)", f"{total_slurry_vol:.1f}")
                columns[1].metric("Total Cement Sacks", f"{total_well_sacks:.1f}")
                columns[2].metric("Total Cement Mass (MT)", f"{total_well_sacks * 0.05:.1f}")
        else:
            st.warning("No cement slurries are active in the fluid train.")

    # FIX (requested): the full checklist expander lives at the top of this
    # page, which can be scrolled past by the time the operator reaches the
    # Build button further down. A compact restatement right here — at the
    # actual point of action — catches it either way, without repeating the
    # full expander a second time.
    _status_pre_build = compute_phase_status(st.session_state)
    _unresolved = [v["message"] for k, v in _status_pre_build.items()
                   if k not in WORD_ADVISORY_PHASES and v["level"] != "ok"
                   and not (k == "phase6" and _phase6_optional)]
    _unresolved.extend(issues)
    if _unresolved:
        with word_build_slot:
            st.warning("Before building: Resolve the required items above.")
            already_visible = {v["message"] for v in _status.values()} | {str(issue) for issue in issues}
            for reason in dict.fromkeys(str(item) for item in _unresolved if str(item) not in already_visible):
                st.warning(_pumping_ui_text(reason))
        # Do not leave a previously compiled document downloadable when the
        # operator has made a required phase incomplete.
        invalidate_document(st.session_state)

    # 4. Document Generation & In-Memory Streaming
    with word_build_slot:
        if DocxTemplate is None:
            invalidate_document(st.session_state)
            st.error("Word export requires docxtpl. Deploy requirements.txt beside main.py, then reboot the Streamlit app.")
            return

        template_path = str(TEMPLATE_PATH)
        template_exists = os.path.exists(template_path)

        if not template_exists:
            invalidate_document(st.session_state)
            st.error(f"✕ Template file `{template_path}` not found in the application root. Place `master_template.docx` in the project directory.")
        else:
            master_context = None
            current_doc_signature = None
            if any(spec["pending"] for spec in specs.values()):
                st.warning("Review the preserved report text above before building the document.")
            elif not issues:
                try:
                    master_context = build_master_context(calculations_prepared=True)
                    current_doc_signature = document_signature(master_context, template_path)
                except Exception as exc:
                    st.error(f"Cannot prepare a current report: {_pumping_ui_text(exc)}")
            if current_doc_signature is None or st.session_state.get("_compiled_doc_signature") != current_doc_signature:
                invalidate_document(st.session_state)
            col_gen, col_down = st.columns([1.5, 2.5])
            with col_gen:
                if st.button("Build Word Document", type="primary",
                             disabled=master_context is None or bool(_unresolved)):
                    invalidate_document(st.session_state)
                    st.session_state.pop('_export_ui_summary', None)
                    started = time.monotonic()
                    stage = 'Preparing export'
                    stage_view = st.empty()
                    pumping = None
                    stage_view.info('Current stage: ' + _export_stage_label(stage) + '\n\nKeep this tab open until the download appears.')
                    try:
                        with st.spinner("Generating Word document…", show_time=True):
                            stage = _export_simulation_stage(st.session_state)
                            stage_view.info('Current stage: ' + _export_stage_label(stage) + '\n\nKeep this tab open until the download appears.')
                            pumping = pumping_simulation.run_pumping_simulation(st.session_state)
                            pumping_simulation.validate_pumping_report(st.session_state, pumping)
                            stage = 'Rendering Word document'
                            stage_view.info('Current stage: ' + _export_stage_label(stage) + '\n\nKeep this tab open until the download appears.')
                            schematic = prepare_schematic(st.session_state)
                            # BUG-28: render from the cached template bytes instead
                            # of re-reading the 650 KB file on every Build.
                            _tpl_mtime = os.path.getmtime(template_path) if os.path.exists(template_path) else 0.0
                            doc = DocxTemplate(io.BytesIO(_load_template_bytes(str(template_path), _tpl_mtime)))
                            doc.render(_word_quantity_context(master_context))
                        
                            doc_io = io.BytesIO()
                            doc.save(doc_io)
                            doc_io.seek(0)
                        
                            filename = _word_download_filename(st.session_state.get("doc_control", {}))
                        
                            final_bytes = postprocess_well_report(doc_io.getvalue(), master_context["well_profile_report"],
                                                                  master_context["note_vertical"], master_context["cement_chart_report"],
                                                                  master_context["centralizer_report"], pumping_report=pumping,
                                                                  schematic_report=schematic,
                                                                  section_vi_programs={
                                                                      **{key: master_context[key] for key in
                                                                         ("has_preflush", "has_spacer", "has_scavenger")},
                                                                      **({"has_mud_system_spacer": True}
                                                                         if "mud_system_spacer" in master_context else {}),
                                                                  })
                            stage = 'Final validation'
                            stage_view.info('Current stage: ' + _export_stage_label(stage) + '\n\nKeep this tab open until the download appears.')
                            pumping_simulation.validate_pumping_report(st.session_state, pumping)
                            if (
                                    pumping_simulation.source_signature(st.session_state)
                                    != master_context["pumping_simulation_source"]):
                                raise ValueError("Pumping export selection/source changed during the Word build.")
                            st.session_state["_compiled_doc_bytes"] = final_bytes
                            st.session_state["_compiled_doc_filename"] = filename
                            st.session_state["_compiled_doc_signature"] = current_doc_signature
                            st.session_state['_export_ui_summary'] = {
                                'signature': current_doc_signature, 'seconds': time.monotonic() - started,
                                'bytes': len(final_bytes), 'message':
                                "✓ Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")
                                else "✓ Document generated."}
                            stage_view.empty()
                    except RuntimeUnavailable as e:
                        stage_view.empty()
                        st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False
                        invalidate_document(st.session_state)
                        st.session_state.pop('_export_ui_summary', None)
                        st.session_state['_cfw128_runtime_unavailable'] = (st.session_state.get('last_loaded_hash'), str(e))
                        st.rerun()
                    except Exception as e:
                        stage_view.empty()
                        st.error(f"Word export failed during {_export_stage_label(stage)}: {_pumping_ui_text(e)}")
                    finally:
                        if pumping is not None and pumping.get("figure") is not None:
                            pumping_simulation.fcm.plt.close(pumping["figure"])

            _export_build_summary(current_doc_signature)
            with col_down:
                if "_compiled_doc_bytes" in st.session_state:
                    st.download_button(
                        label="Download Word Document (.docx)",
                        data=st.session_state["_compiled_doc_bytes"],
                        file_name=st.session_state["_compiled_doc_filename"],
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"_btn_download_doc_{load_sig}"
                    )
