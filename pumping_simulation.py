"""Current-project dispatch for frozen legacy and CFW128 prediction engines."""
from copy import deepcopy
import math
import os

import pandas as pd

from app_build_identity import current_app_build_identity
import cement_chart_model as chart_model
import fluids_charts_module_v1_4_2 as fcm
import materials_db
import installed_geometry
from centralizer_adapter import (spacer_bhct_down, preflush_readings, centralizer_applicable,
                                 SHALLOW_CASING_JOBS, SHALLOW_CASING_NOT_APPLICABLE)
from engineering_tools import parse_effective_numeric
from placement import HOST_DESCRIPTIONS, hardware_choices, measured_depth, target_depth, target_descriptions
from project_state import fingerprint, refresh_fluids
import rheology


_PREDICTION_SOURCE_KEYS = (
    'job_type', 'hardware_table', 'hardware_editor_draft', 'placement_config',
    'well_geometry', 'formation_pressure_config', chart_model.PORE_FIELD, chart_model.FRAC_FIELD,
    'well_data', 'mud_density', 'mud_type', 'bhct', 'bhst', 'fluids_config', 'fluid_data',
    'cement_params', 'cement_additives_dfs', 'material_property_schema',
    'lab_qc_params', 'lab_grid_dfs', 'lab_source_signatures', 'standalone_spacer_config',
)

SIMULATION_PREFERENCE = '_include_cfw128_simulation'
SIMULATION_OMITTED = 'Pumping simulation charts: Not included.'


def include_simulation(state):
    """Private export preference; detached callers preserve the default lane."""
    selected = state.get(SIMULATION_PREFERENCE, True)
    if type(selected) is not bool:
        raise ValueError('Simulation export preference must be ON or OFF.')
    return selected


def simulation_applicable(job):
    """Pumping capability is independent of Centralizer applicability."""
    return chart_model.chart_job_kind(job) is not None


def _omitted_simulation(state):
    return {'applicable': False, 'omitted': True, 'message': SIMULATION_OMITTED,
            'inputs': None, 'warnings': [], 'source_signature': fingerprint([
                'PUMPING_EXPORT_OMITTED_V1',
                {key: state[key] for key in _PREDICTION_SOURCE_KEYS if key in state}])}


def _prediction_enabled(state):
    # Only an explicit detached reference scope honors the historical rollback.
    from cfw128_method_context import _REFERENCE_METHOD
    if _REFERENCE_METHOD.get():
        flag = os.environ.get('CFW128_DESIGN_PREDICTION', '1')
        if flag not in ('0', '1'):
            raise ValueError('Historical prediction flag must be 0 or 1')
        if flag == '0':
            return False
    # Detached calculation and research snapshots retain their existing lane.
    import streamlit as st
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    return state is st.session_state and get_script_run_ctx(suppress_warning=True) is not None


def _prediction_request(state):
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    context = get_script_run_ctx(suppress_warning=True)
    if context is None:
        raise ValueError('Live App session required for CFW128 Design/Prediction.')
    scope = dict(expected_app_source_sha=current_app_build_identity(),
                 session_scope=context.session_id)
    from standalone_spacer import mud_system_spacer_active, mud_system_spacer_density
    keys = _PREDICTION_SOURCE_KEYS
    mud_spacer = mud_system_spacer_active(state)
    if mud_spacer:
        from project_state import MUD_SYSTEM_SPACER_QC, OPERATIONAL_LAB_REVIEWS
        keys = (*keys, MUD_SYSTEM_SPACER_QC, OPERATIONAL_LAB_REVIEWS)
    source = {key: state[key] for key in keys if key in state}
    if mud_spacer:
        from decimal import Decimal
        config = source["fluids_config"]
        params = config.get("params", {})
        draft = params.get("Spacer", source.get("fluid_data", {}).get("Spacer"))
        if isinstance(draft, dict):
            try:
                density = format(Decimal(str(mud_system_spacer_density(state))), "f")
            except ValueError:
                density = None  # The existing preflight diagnoses invalid Mud Weight.
            source["fluids_config"] = {
                **config, "params": {**params, "Spacer": {**draft, "material_name": "Mud", "density": density}}}
    return source, scope


class PredictionInputHold(ValueError):
    """Carry the rejected source receipt without changing the technical exception contract."""

    def __init__(self, preflight):
        super().__init__('CFW128 Design/Prediction input HOLD: ' + repr(preflight.issues))
        self.issues = preflight.issues
        self.composition_evaluated = preflight.composition_identity is not None


class PumpingPreflightIssue(str):
    """A prepare_calculations issue with source evidence for the Phase X display."""

    def __new__(cls, hold):
        issue = super().__new__(cls, f'Pumping Simulation: {hold}')
        issue.hold = hold
        return issue

    def operator_messages(self):
        messages = []
        for subject, code, detail in self.hold.issues:
            if code == 'EFFECTIVE_STAGE_NOT_EVALUATED' and not self.hold.composition_evaluated:
                continue
            if subject == 'geometry' and code in {
                'TRAJECTORY_INVALID', 'APP_GEOMETRY_INVALID', 'PLACEMENT_INCOMPLETE', 'HARDWARE_MISSING',
                'HARDWARE_DRAFT_PENDING', 'HARDWARE_INCOMPLETE', 'NONCANONICAL_HARDWARE',
                'TARGET_NOT_SELECTED', 'HOST_NOT_SELECTED',
            }:
                if code == 'TRAJECTORY_INVALID' and detail.startswith('Well trajectory ends at '):
                    message = detail.splitlines()[0]
                else:
                    message = f'{detail} Review the actual well trajectory and committed Hardware/placement.'
                messages.append(('phase2_3', f'Pumping Simulation — Phase II & III: {message}'))
            elif code in {'MATERIAL_SOURCE_MISSING', 'RATE_SOURCE_INVALID', 'FLUID_SELECTION_MISSING_OR_INVALID',
                          'NONCANONICAL_FLUID_IDENTITY', 'ACTIVE_FLUIDS_INVALID', 'FLUID_NOT_ELIGIBLE'}:
                action = ('Review the selected fluid and its current material source.' if code == 'MATERIAL_SOURCE_MISSING'
                          else 'Review the current fluid selection and inputs.')
                messages.append(('phase4', f'Pumping Simulation — Phase IV, {subject}: {detail} {action}'))
            elif code in {'LAB_SOURCE_MISSING', 'MUD_SOURCE_MISSING', 'RHEOLOGY_SOURCE_MISSING',
                          'BHCT_DOWN_NOT_SELECTED', 'RPM_MISSING', 'DIAL_MISSING', 'DIAL_INVALID', 'DIAL_NONFINITE',
                          'DIAL_NEGATIVE', 'DIAL_FRACTIONAL', 'DIAL_BOOLEAN', 'DIAL_TYPE', 'DIAL_SYNTAX',
                          'LAB_NOT_REVIEWED', 'FORMULATION_SIGNATURE_MISMATCH',
                          'REVIEW_SIGNATURE_MISMATCH', 'SPACER_SOURCE_OR_REVIEW_INVALID'}:
                action = ('Review the Lab data against the current formulation and confirm the actual measurements.'
                          if code in {'LAB_NOT_REVIEWED', 'FORMULATION_SIGNATURE_MISMATCH', 'REVIEW_SIGNATURE_MISMATCH',
                                      'SPACER_SOURCE_OR_REVIEW_INVALID'}
                          else 'Enter and review the actual BHCT Ramp-Down measurements.')
                messages.append(('phase7', f'Pumping Simulation — Phase VII, {subject}: {detail} {action}'))
            elif code == 'EFFECTIVE_STAGE_NOT_EVALUATED':
                messages.append((None, f'Pumping Simulation could not validate the effective stage for {subject}. '
                                       'See the technical details.'))
            else:
                messages.append((None, f'Pumping Simulation could not validate {subject} ({code}). '
                                       'See the technical details.'))
        return tuple(dict.fromkeys(messages)) or ((None, 'Pumping Simulation input validation is incomplete. '
                                                        'See the technical details.'),)


def trajectory_coverage_advisory(state):
    """Use only the read-only geometry snapshot for eligible live ON projects."""
    job = state.get('job_type')
    if job not in materials_db.JOB_TYPES or not simulation_applicable(job) or not include_simulation(state):
        return None
    if not _prediction_enabled(state):
        return None
    from cfw128_preflight import snapshot_trajectory_coverage_advisory
    source, scope = _prediction_request(state)
    return snapshot_trajectory_coverage_advisory(source, expected_app_source_sha=scope['expected_app_source_sha'])


def _prepare_prediction(state):
    from cfw128_preflight import preflight_project
    from cfw128_er03_numeric_adapter import prepare_app_prediction
    source, scope = _prediction_request(state)
    preflight = preflight_project(source, expected_app_source_sha=scope['expected_app_source_sha'])
    if not preflight.inputs_complete:
        raise PredictionInputHold(preflight)
    prepare_app_prediction(source, **scope)
    return {'applicable': True, 'inputs': None, 'warnings': [], 'prediction': True}


def _run_prediction(state):
    from cfw128_er03_numeric_adapter import run_app_prediction, render_app_prediction
    from cfw128_c2e8_post_pull_review import assess_native_end_state
    source, scope = _prediction_request(state)
    result = run_app_prediction(source, **scope)
    source, scope = _prediction_request(state)
    assessment = assess_native_end_state(source, result, conditions=_post_pull_conditions(), **scope)
    figure = render_app_prediction(source, result, **scope)
    try:
        report = {'applicable': True, 'figure': figure, 'result': result, 'end_state': assessment,
                  'warnings': list(assessment.holds), 'prediction': True}
        report['prediction_description'] = _prediction_description(assessment)
        validate_pumping_report(state, report)
        return report
    except Exception:
        fcm.plt.close(figure)
        raise


def _post_pull_conditions():
    from cfw128_c2e8_post_pull_review import PostPullConditions
    # H09/H12/H14 nominal design assumptions. The B3 model still checks
    # actual simulated DP occupancy and retains withdrawal/field HOLDs.
    return PostPullConditions(surface_connected=True, lossless=True, full_dp_mud_recovery=True)


def _prediction_description(assessment):
    top = assessment.review.achieved_cement_top_md
    toc = ('Conditional cement top unavailable' if top is None else
           f'Conditional cement top: {top:g} m MD ({assessment.review.region})')
    holds = ', '.join(dict.fromkeys((*assessment.case_holds, 'FIELD_PRESSURE_DATUM_NOT_CERTIFIED',
                                   'INV014_FAIL_WITH_OWNER_EXCEPTION', 'FINAL_FIELD_TOC_NOT_GRANTED')))
    displacement = next(row[2] for row in assessment.review.eod_balances if row[0] == 'Displacement Fluid')
    return (f'CFW128 Design/Prediction. Model displacement: {displacement:g} bbl from the '
            f'active shoe minus 25 m target. Qout = annular mouth plus pipe head. {toc}. '
            f'Terminal: {assessment.terminal_status}. HOLDs: {holds}.')


def validate_pumping_report(state, report):
    """Verify result lineage before the current Phase X transaction publishes."""
    applicable = simulation_applicable(state.get('job_type'))
    if applicable and not include_simulation(state):
        if report != {**_omitted_simulation(state), 'figure': None, 'result': None}:
            raise ValueError('Omitted simulation differs from the current export selection/source.')
        return
    if report.get('omitted') or report.get('applicable') is not applicable:
        raise ValueError('Pumping report does not match the current export selection/job.')
    if not applicable:
        return
    if bool(report.get('prediction')) != _prediction_enabled(state):
        raise ValueError('Pumping engine selection changed during the Word build.')
    if report.get('prediction'):
        from cfw128_c2e8_post_pull_review import validate_native_end_state
        source, scope = _prediction_request(state)
        end_state = report['end_state']
        validate_native_end_state(source, report['result'], end_state, conditions=_post_pull_conditions(), **scope)
        if report['prediction_description'] != _prediction_description(end_state):
            raise ValueError('CFW128 prediction description differs from native assessment.')


def _record(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a canonical record.")
    return value


def _mud_rheology(state):
    message = "Phase II Mud rheology: Pumping Simulation requires finite PV > 0 cP and YP > 0 lbf/100ft²."
    try:
        well = _record(state.get("well_data", {}), "Phase II Well Data")
        values = [state.get(field, well.get(field)) for field in ("plastic_viscosity", "yield_point")]
        if any(isinstance(value, bool) for value in values):
            raise ValueError(message)
        pv, yp = (parse_effective_numeric(value, default=None) for value in values)
        if any(value is None or not math.isfinite(value) or value <= 0 for value in (pv, yp)):
            raise ValueError(message)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(message) from None
    return pv, yp


def _tieback_paths(rows, table, config, resolved):
    """Selected-host annulus plus the certified old-liner continuation; no host inference."""
    tie_in = resolved["shoe_md"]
    strings = installed_geometry.physical_strings(rows, chart_model._segments,
        {"Previous Casing", "Casing", "Previous Liner Shoe", "Liner Shoe"})
    receiver = installed_geometry.receiving_liner(strings, tie_in)
    # Hanger-inferred Top is sufficient for drawing, not hydraulic admission.
    if not any(top is not None and top <= tie_in < bottom
               for top, bottom in (installed_geometry.md_bounds(row.get("MD (m)"))
                                   for row in receiver["rows"])):
        raise ValueError("Tie Back Pumping Simulation requires an explicit old-liner interval containing the tie-in and continuing to its shoe.")
    shoe = receiver["shoe_md"]
    continuation = [{**sec, "top_md": max(tie_in, sec["top_md"])}
                    for sec in receiver["sections"] if sec["bottom_md"] > tie_in]
    active = [*resolved["active_string"], *continuation]
    outer = installed_geometry.enclosing_path(rows, strings, active, shoe, chart_model._segments,
                                              excluded=receiver["indices"], excluded_below=tie_in, running=resolved["active_string"])
    return active, outer, shoe


def _geometry(state, kind):
    table = state.get("hardware_table")
    config = _record(state.get("placement_config", {}), "placement_config")
    job = state.get("job_type")
    if not isinstance(table, pd.DataFrame) or config.get("job_type") != job:
        raise ValueError("Pumping Simulation requires current Hardware and placement target selection.")
    rows = table.to_dict("records")
    selected = [i for i, row in enumerate(rows) if config.get("target_row") in
                hardware_choices(pd.DataFrame([row]), target_descriptions(job))]
    if len(selected) != 1 or target_depth(table, job, config) is None:
        raise ValueError("Pumping Simulation requires one explicitly selected Hardware target row; do not guess a string from manual depth.")
    resolved = chart_model.resolve_chart_geometry(state)
    active, outer = resolved["active_string"], resolved["enclosing_string"]
    flow_shoe = resolved["shoe_md"]
    intervals = [(s["top_md"], s["bottom_md"]) for s in resolved["capacity_segments"]]
    if kind == "tieback":
        active, outer, flow_shoe = _tieback_paths(rows, table, config, resolved)
        bounds = sorted({s[key] for s in active+outer for key in ("top_md", "bottom_md")})
        intervals = list(zip(bounds, bounds[1:]))
    pipes = [fcm.PipeSection(s["top_md"], s["bottom_md"], s["id_in"], s["od_in"])
             for s in active]
    annulus = []
    for top, bottom in intervals:
        inside = chart_model._at(active, (top+bottom)/2)
        outside = chart_model._at(outer, (top+bottom)/2)
        diameter = outside["od_in"] if outside["description"] == "Open Hole Size" else outside["id_in"]
        if kind == "tieback" and annulus and (annulus[-1].do_in, annulus[-1].di_in) == (diameter, inside["od_in"]):
            annulus[-1].z_bot = bottom
        else:
            annulus.append(fcm.AnnSection(top, bottom, diameter, inside["od_in"]))
    return fcm.GeometrySpec(td_m=flow_shoe, track_depth_m=resolved["shoe_md"],
        hole_id_in=annulus[-1].do_in, pipe_od_in=pipes[-1].od_in, pipe_id_in=pipes[-1].id_in,
        ann_sections=annulus, pipe_sections=pipes), []


def prepare_pumping_simulation(state):
    """Validate/rebuild consumed inputs only; no simulation or project writes.

    Nominal Hardware dimensions feed the frozen GeometrySpec. Round-8 adjusted
    capacities/final-static placement are neither reused as simulation physics
    nor altered. Report-only placement overrides never enter this projection.
    """
    kind = chart_model.chart_job_kind(state.get("job_type"))
    if not simulation_applicable(state.get("job_type")):
        message = "Not applicable (Plug/Squeeze)."
        return {"applicable": False, "message": message, "inputs": None, "warnings": []}
    if not include_simulation(state):
        return _omitted_simulation(state)
    if _prediction_enabled(state):
        return _prepare_prediction(state)
    mud = _mud_rheology(state)
    geometry, warnings = _geometry(state, kind)
    projected = deepcopy({key: state[key] for key in ("fluids_config", "fluid_data", "mud_density", "mud_type", "well_data") if key in state})
    refresh_fluids(projected)
    fluid_data = projected["fluid_data"]
    lab_results = {}
    for name in fluid_data:
        if name == "Spacer":
            try:
                fit = spacer_bhct_down(state)["fit"]
            except ValueError as exc:
                raise ValueError(f"Phase VII Spacer: Pumping Simulation requires current reviewed bhct_down rheology. {exc}") from None
            fluid_data[name].update(pv_cp=fit["pv_cp"], yp_lbf100ft2=fit["ty_lbf_100ft2"])
        elif name in ("Spacer Ahead", "Spacer Behind"):
            try:
                lab = _record(state.get("lab_qc_params", {}), "Phase VII Lab")
                qc = _record(lab.get(name, {}), f"Phase VII {name}")
                data = _record(qc.get("rheology", {}), f"Phase VII {name} rheology")
                row = _record(data.get("bhct_down", {}), f"Phase VII {name} bhct_down")
                if set(qc) - {"rheology"} or set(row) - {"selected", "readings", "gel_10_sec", "gel_10_min"}:
                    raise ValueError("Use the actual Phase VII rheology record without foreign provenance claims.")
                if row.get("selected") is not True:
                    raise ValueError("Select Phase VII BHCT — Ramp-Down explicitly.")
                source = row.get("readings")
                if not isinstance(source, dict) or set(source) != {str(rpm) for rpm in rheology.RPM_ORDER}:
                    raise ValueError("Complete exactly all seven RPM readings.")
                points = [(rpm, rheology._numeric(source[str(rpm)])) for rpm in rheology.RPM_ORDER]
                if any(value is None or value <= 0 for _, value in points):
                    raise ValueError("All seven readings must be finite and positive.")
                fit = rheology.calculate_cemcade_bingham(points)
                if fit["is_valid_bingham"] is not True:
                    raise ValueError(fit["validation_message"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"Phase VII {name}: Pumping Simulation requires complete valid seven-RPM bhct_down rheology. {exc}") from None
            # Preserve the original spacer PV/YP handoff. Gel admission belongs
            # to CFW128; it does not enter this legacy Pumping projection.
            fluid_data[name].update(pv_cp=fit["pv_cp"], yp_lbf100ft2=fit["ty_lbf_100ft2"])
        elif name in materials_db.PHASE7_LAB_FLUIDS and name != "Pre Flush":
            try:
                lab = _record(state.get("lab_qc_params", {}), "Phase VII Lab")
                qc = _record(lab.get(name, {}), f"Phase VII {name}")
                data = _record(qc.get("rheology", {}), f"Phase VII {name} rheology")
                source = data.get("bhct_down", {})
                result, issues = rheology.build_rheology({"rheology": {"bhct_down": source}})
                if issues or not result["bhct_down"]["selected"] or not result["bhct_down"]["is_valid_bingham"]:
                    raise ValueError("; ".join(issues) or "Select a valid Bingham dataset.")
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"Phase VII {name}: Pumping Simulation requires valid bhct_down Bingham rheology. {exc}") from None
            lab_results[name] = result
        elif name in fcm.SPACER_TYPES:
            try:
                config = _record(state.get("centralizer_config", {}), "Phase IX inputs")
                auxiliaries = _record(config.get("aux_rheology", {}), "Phase IX auxiliary rheology")
                source = preflush_readings(state) if name == "Pre Flush" else auxiliaries.get(name)
                if not isinstance(source, dict) or set(source) != {str(rpm) for rpm in rheology.RPM_ORDER}:
                    raise ValueError("Complete exactly all seven RPM readings.")
                points = [(rpm, rheology._numeric(source[str(rpm)])) for rpm in rheology.RPM_ORDER]
                if any(value is None or value <= 0 for _, value in points):
                    raise ValueError("All seven readings must be finite and positive.")
                fit = rheology.calculate_cemcade_bingham(points)
                if fit["is_valid_bingham"] is not True:
                    raise ValueError(fit["validation_message"])
            except (TypeError, ValueError, OverflowError) as exc:
                current_preflush = name == "Pre Flush" and name in state.get("lab_qc_params", {})
                label = "Phase VII Pre Flush" if current_preflush else f"Phase IX {name}"
                dataset = "BHCT — Ramp-Down" if current_preflush else "auxiliary"
                raise ValueError(f"{label}: Pumping Simulation requires complete valid seven-RPM {dataset} rheology. {exc}") from None
            fluid_data[name].update(pv_cp=fit["pv_cp"], yp_lbf100ft2=fit["ty_lbf_100ft2"])
    fitted = fcm.rheology_from_lab(lab_results)
    explicit = {name: entry for name, entry in fitted.items() if name not in fcm.SLURRY_TYPES}
    slurries = {name: fitted[name] for name in fcm.SLURRY_TYPES if name in fitted}
    stages, stage_warnings = fcm.stages_from_fluid_data(fluid_data)
    _, rheology_warnings, frictionless = fcm._build_fluids(stages,
        fluid_data["Displacement Fluid"]["effective_density"],
        mud_pv_yp=mud, slurry_rheology=slurries, rheology=explicit)
    if frictionless or rheology_warnings:
        raise ValueError("Pumping Simulation requires complete rheology; hydrostatic-only fallback is not permitted.")
    well = state.get("well_data", {})
    bhsp = state.get("bhsp", well.get("bhsp"))
    fcm.parse_bhsp_psi(bhsp)
    return {"applicable": True, "inputs": dict(fluid_data=fluid_data, geometry=geometry,
        mud_pv_yp=mud, slurry_rheology=slurries, rheology=explicit, bhsp=bhsp, options=fcm.ChartOptions()),
        "warnings": [*warnings, *stage_warnings]}


def source_signature(state):
    """Fingerprint canonical consumed inputs, never a simulation or its output."""
    job = state.get("job_type")
    if not simulation_applicable(job):
        return fingerprint({"job": job})
    if not include_simulation(state):
        return _omitted_simulation(state)['source_signature']
    if _prediction_enabled(state):
        from cfw128_er03_numeric_adapter import app_prediction_signature
        source, scope = _prediction_request(state)
        return app_prediction_signature(source, **scope)
    well = _record(state.get("well_data", {}), "Phase II Well Data")
    config = _record(state.get("fluids_config", {}), "Phase IV fluid train")
    params = _record(config.get("params", {}), "Phase IV fluid inputs")
    old = _record(state.get("fluid_data", {}), "Phase IV fluid data")
    active = sorted(config.get("active", []), key=materials_db.HYDRAULIC_EXECUTION_ORDER.index)
    fluids, lab, auxiliaries = {}, {}, {}
    for name in active:
        row = _record(params.get(name, old.get(name, {})), f"Phase IV {name}")
        fields = ("volume", "pump_rate", "material_name") if name == "Displacement Fluid" else ("volume", "density", "pump_rate", "material_name")
        fluids[name] = {key: row.get(key) for key in fields}
        if name == "Spacer":
            from standalone_spacer import mud_system_spacer_active, mud_system_spacer_density
            if mud_system_spacer_active(state):
                fluids[name].update(density=mud_system_spacer_density(state), material_name="Mud")
            lab[name] = spacer_bhct_down(state)["source"]
        elif name == "Pre Flush":
            readings = preflush_readings(state)
            auxiliaries[name] = ({key: rheology._numeric(value) for key, value in readings.items()}
                                 if isinstance(readings, dict) else readings)
        elif name in materials_db.PHASE7_LAB_FLUIDS:
            qc = state.get("lab_qc_params", {}).get(name, {})
            lab[name] = qc.get("rheology", {}).get("bhct_down", {})
        elif name in fcm.SPACER_TYPES:
            auxiliaries[name] = state.get("centralizer_config", {}).get("aux_rheology", {}).get(name, {})
    table = state.get("hardware_table")
    hardware = table.reindex(columns=["Description", "MD (m)", "Size (in)", "ID (in)"]) if isinstance(table, pd.DataFrame) else table
    placement = state.get("placement_config", {})
    return fingerprint({"job": job, "hardware": hardware,
        "placement": {key: placement.get(key) for key in ("job_type", "target_row", "host_row", "tie_back_liner_lap_m", "chart_excess_mode", "excess_csg_oh_pct", "excess_csg_csg_pct")},
        "well": {key: state.get(key, well.get(key)) for key in ("plastic_viscosity", "yield_point", "bhsp", chart_model.PORE_FIELD, chart_model.FRAC_FIELD)},
        "mud_density": state.get("mud_density") or well.get("mud_density"),
        "fluids": fluids, "lab": lab, "aux_rheology": auxiliaries})


def run_pumping_simulation(state):
    """Execute once from freshly prepared inputs; caller owns the returned figure."""
    prepared = prepare_pumping_simulation(state)
    if not prepared["applicable"]:
        return {**prepared, "figure": None, "result": None}
    if prepared.get('prediction'):
        return _run_prediction(state)
    figure, result, warnings = fcm.build_three_charts(**prepared["inputs"])
    from matplotlib.figure import Figure
    if isinstance(figure, Figure):
        from chart_fonts import apply_arial
        apply_arial(figure, dpi=200)
    return {"applicable": True, "figure": figure, "result": result,
            "warnings": [*prepared["warnings"], *warnings]}
