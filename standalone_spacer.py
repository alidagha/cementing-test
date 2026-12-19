"""Standalone Spacer source-input projection and fixed-20°C formulation.

Reads Phase IV Spacer volume/density and independent Phase VI inputs. Returns
recomputable quantities only; no session writes or persisted recipe. The lab
projection samples the target composition. Tank identities remain owned by materials_db.
"""
from decimal import Decimal
import math

import materials_db
from engineering_tools import normalize_digits, require_fluid_density, round_half_up

CONFIG_KEY = "standalone_spacer_config"
MODES = ("Limestone", "Barite", "Ferro Bar", "Limestone + Barite")
BBL_M3 = 0.158987294928
BBL_FT3 = 42 / 7.48051948051948
KG_LB = 2.2046226218487758
R = {name: density * BBL_M3 * KG_LB for name, density in (
    ("water", 998.20675), ("brine", 1201.13), ("O-Spacer", 1620.),
    ("Surfactant", 940.), ("Defoamer", 1000.),
    ("Limestone", 2700.), ("Barite", 4200.), ("Ferro Bar", 4800.))}
DEFAULT_DOSES = {"o_spacer_dose": 10., "surfactant_dose": 2., "defoamer_dose": .5}


def validate_dose(field, value):
    """Accept only native numbers at the project dosage resolution."""
    finite = False
    if type(value) in (int, float):
        try:
            finite = math.isfinite(value)
        except OverflowError:
            pass
    if not finite or value < 0 or Decimal(str(value)).as_tuple().exponent < -3:
        raise ValueError(f"Standalone Spacer {field}: enter a finite nonnegative dosage with at most three decimal places.")


def _number(value, label, *, positive=False):
    try:
        number = float(normalize_digits(value)) if not isinstance(value, bool) else math.nan
    except (TypeError, ValueError, OverflowError):
        number = math.nan
    if not math.isfinite(number) or (number <= 0 if positive else number < 0):
        raise ValueError(f"{label}: enter a finite {'positive' if positive else 'nonnegative'} number.")
    return number


def validate_config(config, job_type):
    """Validate saved input shape, allowing explicitly unfinished operator drafts."""
    fields = {"mode", "dead_vol", "tank_name", "limestone_available_lb", "barite_available_lb"}
    if not isinstance(config, dict) or set(config) - fields - DEFAULT_DOSES.keys():
        raise ValueError("Standalone Spacer configuration must contain only formulation inputs.")
    if config.get("mode") is not None and config["mode"] not in MODES:
        raise ValueError("Standalone Spacer: select a supported Weighting Agent Mode.")
    if config.get("tank_name") is not None and config["tank_name"] not in materials_db.get_available_tanks(job_type):
        raise ValueError("Standalone Spacer: select a Mixing Tank available for this job.")
    for field in ("dead_vol", "limestone_available_lb", "barite_available_lb"):
        value = config.get(field)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Standalone Spacer {field}: must be a finite nonnegative number or null.")
            _number(value, f"Standalone Spacer {field}")
    for field in DEFAULT_DOSES:
        if config.get(field) is not None:
            validate_dose(field, config[field])


SYSTEM_CONFIG_KEY = "spacer_system_config"
SPACER_SYSTEMS = ("Spacer", "Mud System")
DEFAULT_THINNER_DOSE = 35.0


def validate_system_config(config):
    if (not isinstance(config, dict) or set(config) - {"system", "dead_vol", "thinner_dose"}
            or config.get("system") not in SPACER_SYSTEMS):
        raise ValueError("Spacer system configuration must select Spacer or Mud System and contain only preparation inputs.")
    dead = config.get("dead_vol")
    if dead is not None:
        if type(dead) not in (int, float):
            raise ValueError("Mud System Spacer Dead volume must be numeric or null.")
        _number(dead, "Mud System Spacer Dead volume")
    dose = config.get("thinner_dose")
    if dose is not None:
        validate_dose("Magneset Thinner", dose)


def spacer_system(state):
    # The operational CFW source capture carries fluids_config as a unit.
    fluids = state.get("fluids_config", {})
    if SYSTEM_CONFIG_KEY not in fluids:
        return "Spacer"
    config = fluids[SYSTEM_CONFIG_KEY]
    if not isinstance(config, dict) or config.get("system") not in SPACER_SYSTEMS:
        raise ValueError("Select Spacer or Mud System in Phase VI.")
    return config["system"]


def mud_system_spacer_active(state):
    return ("Spacer" in state.get("fluids_config", {}).get("active", ())
            and spacer_system(state) == "Mud System")


def mud_system_spacer_dose(state):
    return state["fluids_config"][SYSTEM_CONFIG_KEY].get("thinner_dose", DEFAULT_THINNER_DOSE)


def mud_system_spacer_density(state):
    """Use the same validated range mean as Displacement Fluid."""
    raw = state.get("mud_density", state.get("well_data", {}).get("mud_density"))
    density = require_fluid_density("Displacement Fluid", raw)
    if not math.isfinite(density):
        raise ValueError("Phase II & III: enter finite Mud Weight for Mud System Spacer.")
    return density


def mud_system_formulation(state):
    """Project preparation quantities without adding dead volume to the train."""
    fluids = state.get("fluids_config", {})
    if "Spacer" not in fluids.get("active", []) or spacer_system(state) != "Mud System":
        raise ValueError("Mud System Spacer is inactive.")
    config = fluids[SYSTEM_CONFIG_KEY]
    validate_system_config(config)
    source = fluids.get("params", {}).get("Spacer", state.get("fluid_data", {}).get("Spacer", {}))
    volume = _number(source.get("volume"), "Phase IV Spacer volume", positive=True)
    density = mud_system_spacer_density(state)
    dead = _number(config.get("dead_vol"), "Mud System Spacer Dead volume")
    dose = mud_system_spacer_dose(state)
    if dose is None:
        raise ValueError("Mud System Spacer: enter Magneset Thinner dosage.")
    required_mud = volume + dead
    required_thinner = required_mud * dose
    if not all(map(math.isfinite, (required_mud, required_thinner))):
        raise ValueError("Mud System Spacer: preparation quantities must be finite.")
    return {"volume_bbl": volume, "density_pcf": density,
            "required_mud_bbl": required_mud, "required_thinner_lb": required_thinner}


def _solo(volume, density, mode, base_mass, base_volume):
    denominator = base_volume - base_mass / R[mode]
    if not math.isfinite(denominator) or denominator <= 0:
        raise ValueError("Standalone Spacer: singular mass/volume balance.")
    water = volume * (1 - density * BBL_FT3 / R[mode]) / denominator
    mass = volume * density * BBL_FT3 - base_mass * water
    return water, mass


def calculate_spacer(volume_bbl, density_pcf, mode, dead_vol_bbl,
                     limestone_available_lb=None, barite_available_lb=None, *,
                     o_spacer_dose=DEFAULT_DOSES["o_spacer_dose"],
                     surfactant_dose=DEFAULT_DOSES["surfactant_dose"],
                     defoamer_dose=DEFAULT_DOSES["defoamer_dose"]):
    """One full-precision mass/volume solve; Dead Volume scales its composition."""
    volume = _number(volume_bbl, "Spacer volume", positive=True)
    density = require_fluid_density("Spacer", density_pcf)
    dead = _number(dead_vol_bbl, "Spacer Dead Volume")
    if mode not in MODES:
        raise ValueError("Standalone Spacer: select a Weighting Agent Mode.")
    low, high = (100, 125) if mode == MODES[3] else (75, {"Limestone": 100, "Barite": 125, "Ferro Bar": 160}[mode])
    if not low <= density <= high:
        raise ValueError(f"Standalone Spacer {mode}: target density must be {low}–{high} pcf.")
    for field, value in (("o_spacer_dose", o_spacer_dose), ("surfactant_dose", surfactant_dose),
                         ("defoamer_dose", defoamer_dose)):
        validate_dose(field, value)
    base_mass = R["water"] + 126 + o_spacer_dose + surfactant_dose / 42 * R["Surfactant"] + defoamer_dose
    base_volume = ((R["water"] + 126) / R["brine"] + o_spacer_dose / R["O-Spacer"]
                   + surfactant_dose / 42 + defoamer_dose / R["Defoamer"])
    if not all(math.isfinite(value) for value in (base_mass, base_volume, volume * density * BBL_FT3)):
        raise ValueError("Standalone Spacer: nonfinite mass/volume balance.")
    solids = {}
    inventory = {}
    if mode != MODES[3]:
        water, mass = _solo(volume, density, mode, base_mass, base_volume)
        solids[mode] = mass
    else:
        available_l = _number(limestone_available_lb, "Available Limestone inventory", positive=True)
        available_b = _number(barite_available_lb, "Available Barite inventory", positive=True)
        _, cap = _solo(volume, 100., "Limestone", base_mass, base_volume)
        if not math.isfinite(cap) or cap <= 0:
            raise ValueError("Standalone Spacer: no positive Limestone meets the 100 pcf Mix cap.")
        denominator = base_volume - base_mass / R["Barite"]
        if not math.isfinite(denominator) or denominator <= 0:
            raise ValueError("Standalone Spacer: singular mass/volume balance.")
        a = volume * (1 - density * BBL_FT3 / R["Barite"]) / denominator
        b = (1 / R["Barite"] - 1 / R["Limestone"]) / denominator

        def candidate(limestone):
            w = a + b * limestone
            if not math.isfinite(w) or w <= 0:
                raise ValueError("Standalone Spacer: nonpositive freshwater in Mix balance.")
            barite = volume * density * BBL_FT3 - base_mass * w - limestone
            return w, barite, 1 + dead / w

        # W=a+bL, b<0: gross L=L(1+Dead/W) increases strictly.
        # Gross Barite decreases on the approved 100–125 pcf band. Therefore
        # the largest Limestone allowed by cap/stock also minimizes Barite use.
        limestone = min(cap, available_l)
        if candidate(limestone)[2] * limestone > available_l:
            lo, hi = 0., limestone
            for _ in range(80):
                mid = (lo + hi) / 2
                if candidate(mid)[2] * mid <= available_l:
                    lo = mid
                else:
                    hi = mid
            limestone = lo
        water, barite, scale = candidate(limestone)
        if density == 100 and limestone == cap:
            raise ValueError("Standalone Spacer: zero-Barite result is not a true Mix; select Limestone-only.")
        if limestone <= 0 or barite <= 0:
            raise ValueError("Standalone Spacer: a true Mix requires positive Limestone and Barite.")
        if scale * barite > available_b:
            raise ValueError(f"Standalone Spacer: Barite inventory shortage; need {scale * barite:.6f} lb, "
                             f"available {available_b:g} lb, deficit {scale * barite - available_b:.6f} lb.")
        solids = {"Limestone": limestone, "Barite": barite}
        inventory = {name: {"available_lb": stock, "used_lb": scale * solids[name],
                            "remaining_lb": stock - scale * solids[name]}
                     for name, stock in (("Limestone", available_l), ("Barite", available_b))}

    if (not math.isfinite(water) or water <= 0
            or any(not math.isfinite(m) or m < 0 for m in solids.values()) or sum(solids.values()) <= 0):
        raise ValueError("Standalone Spacer: invalid freshwater or weighting mass balance.")
    scale = (water + dead) / water
    mixed = scale * volume
    # Dissolved salt occupies the working-brine model, never crystalline SG.
    o_spacer_mass = o_spacer_dose * water
    surfactant_bbl = surfactant_dose / 42 * water
    defoamer_mass = defoamer_dose * water
    components = [
        {"name": "Working brine", "mass_lb": (R["water"] + 126) * water,
         "volume_bbl": (R["water"] + 126) * water / R["brine"]},
        {"name": "O-Spacer", "mass_lb": o_spacer_mass, "volume_bbl": o_spacer_mass / R["O-Spacer"]},
        {"name": "Surfactant", "mass_lb": surfactant_bbl * R["Surfactant"], "volume_bbl": surfactant_bbl},
        {"name": "Defoamer", "mass_lb": defoamer_mass, "volume_bbl": defoamer_mass / R["Defoamer"]},
        *[{"name": name, "mass_lb": mass, "volume_bbl": mass / R[name]} for name, mass in solids.items()],
    ]
    mass = math.fsum(c["mass_lb"] for c in components)
    actual_volume = math.fsum(c["volume_bbl"] for c in components)
    closure = {"mass_lb": mass - density * BBL_FT3 * volume,
               "volume_bbl": actual_volume - volume,
               "density_pcf": mass / (actual_volume * BBL_FT3) - density}
    if not all(math.isfinite(n) for n in (scale, mixed, mass, actual_volume, *closure.values())) or any((
        abs(closure["mass_lb"]) > 1e-9 * max(1, mass),
        abs(closure["volume_bbl"]) > 1e-9 * max(1, volume), abs(closure["density_pcf"]) > 1e-8)):
        raise ValueError("Standalone Spacer: mass/volume/density closure failed.")
    materials = [
        ("Salt", "NaCl", 126 * water, "lb", 126., "freshwater"),
        ("O-Spacer", "Spacer", o_spacer_mass, "lb", o_spacer_dose, "freshwater"),
        ("Surfactant", "Surfactant", surfactant_dose * water, "gal", surfactant_dose, "freshwater"),
        ("Defoamer", "Anti Foam", defoamer_mass, "lb", defoamer_dose, "freshwater"),
        *[(name, "Weighting Agent", mass, "lb", mass / water, "freshwater") for name, mass in solids.items()],
    ]
    return {"volume_bbl": volume, "density_pcf": density, "mode": mode,
            "water_base_bbl": water, "water_total_bbl": water + dead,
            "scale": scale, "mixed_volume_bbl": mixed, "pumped_volume_bbl": volume,
            "solids_lb": solids, "inventory": inventory, "components": components, "closure": closure,
            "weighting_pct": {name: 100 * mass / sum(solids.values()) for name, mass in solids.items()},
            "materials": [{"name": name, "material_type": kind, "base": base,
                           "gross": base * scale, "unit": unit, "dose": dose, "basis": basis}
                          for name, kind, base, unit, dose, basis in materials]}


def formulation_from_state(state):
    """Read current sources only; never trust legacy generic Spacer or a recipe cache."""
    cfg = state.get("fluids_config", {})
    if "Spacer" not in cfg.get("active", []):
        raise ValueError("Standalone Spacer is inactive.")
    if spacer_system(state) == "Mud System":
        raise ValueError("Mud System Spacer does not use a conventional Spacer formulation or lab cup.")
    source = cfg.get("params", {}).get("Spacer", state.get("fluid_data", {}).get("Spacer", {}))
    config = state.get(CONFIG_KEY, {})
    job = state.get("job_type", 'CSG 20"')
    validate_config(config, job)
    if config.get("tank_name") not in materials_db.get_available_tanks(job):
        raise ValueError("Standalone Spacer: select a Mixing Tank.")
    result = calculate_spacer(source.get("volume"), source.get("density"), config.get("mode"),
                              config.get("dead_vol"), config.get("limestone_available_lb"),
                              config.get("barite_available_lb"),
                              **{field: config.get(field, default) for field, default in DEFAULT_DOSES.items()})
    result["note"] = (f"Mix above Additives in {round_half_up(result['water_total_bbl'], 1):.1f} bbl "
                      f"Fresh Water at {config['tank_name']}.")
    return result


FIELD_COLUMNS = ["Item", "Name", "Material Type", "lbs or gal", "lbs / bbl or gal / bbl",
                 "lbs or gal\n(with dead Vol.)"]


def field_rows(recipe):
    """Display-only rounding; values never feed back into the calculation."""
    return [dict(zip(FIELD_COLUMNS, (index, row["name"], row["material_type"],
                f"{round_half_up(row['base'], 1):.1f} {row['unit']}",
                f"{round_half_up(row['dose'], 1):.1f} {row['unit']}/bbl",
                f"{round_half_up(row['gross'], 1):.1f} {row['unit']}")))
            for index, row in enumerate(recipe["materials"], 1)]


def lab_sample(recipe):
    """600 mL of finished target Spacer, never the Dead-Volume field extension.

    Read the canonical target-batch masses/volumes; only unit conversion and
    sample scaling belong here. Dissolved salt volume stays in working brine.
    """
    factor = 600. / (recipe["volume_bbl"] * BBL_M3 * 1e6)
    components = {row["name"]: row for row in recipe["components"]}
    water_mass = R["water"] * recipe["water_base_bbl"]
    rows = [{"Material": "Fresh Water", "Concentration": recipe["water_base_bbl"] * BBL_M3 * 1e6 * factor,
             "Unit": "mL/600 mL finished Spacer", "Mass": water_mass * 453.59237 * factor, "Lot No": ""}]
    for material in recipe["materials"]:
        mass = material["base"] if material["unit"] == "lb" else components[material["name"]]["mass_lb"]
        rows.append({"Material": material["name"], "Concentration": material["dose"],
                     "Unit": f"{material['unit']}/bbl {material['basis']}",
                     "Mass": mass * 453.59237 * factor, "Lot No": ""})
    mass_g = math.fsum(row["Mass"] for row in rows)
    volume_ml = math.fsum(row["volume_bbl"] for row in components.values()) * BBL_M3 * 1e6 * factor
    return {"rows": rows, "mass_g": mass_g, "volume_ml": volume_ml,
            "density_pcf": (mass_g / 453.59237) / (volume_ml / (BBL_M3 * 1e6) * BBL_FT3)}
