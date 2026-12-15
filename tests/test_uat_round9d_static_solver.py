"""Round 9D explicit zones and frozen-engine Static execution only."""
import ast
import hashlib
import pickle
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pandas as pd
import pytest

import centralizer_adapter as adapter
import centralizer_optimizer_engine as engine
from test_uat_round9c_fluid_snapshot import fluid_state


ENGINE_SHA = "6b5c67eacca09715591ce5aec746fca128a05634c044aa7c2c1b3356ff5a6797"
LADDER = ("1/4", "1/3", "1/2", "2/3", "3/4", "1/1", "4/3", "3/2", "2/1", "3/1", "4/1")


@pytest.fixture(scope="module")
def catalog():
    return adapter.load_official_catalog()


def zones_for(catalog, kind="casing", *, density="1/3", target=70.):
    pipe = 9.625 if kind == "casing" else 7.
    product = next(p for p in adapter.filter_official_products(catalog, pipe) if p["kind"] == "rigid")
    return [{"top_md": 400. if kind == "liner" else 0., "bottom_md": 1000.,
             "density": density, "target_standoff_pct": target, "product_nr": product["nr"]}]


def payload(state, zones, catalog, **kwargs):
    assert callable(getattr(adapter, "build_static_payload", None)), "Round 9D Static payload is absent"
    return adapter.build_static_payload(state, zones, catalog, **kwargs)


def solve(state, zones, catalog, *, mode="direct", **kwargs):
    assert callable(getattr(adapter, "solve_static", None)), "Round 9D Static solver adapter is absent"
    return adapter.solve_static(state, zones, catalog, mode=mode, **kwargs)


def forbidden(*args, **kwargs):
    pytest.fail("Forbidden solver/side effect was invoked")


def test_certified_engine_and_ladder_identity():
    assert hashlib.sha256(Path(engine.__file__).read_bytes()).hexdigest() == ENGINE_SHA
    assert tuple(f"{p}/{q}" for p, q in engine._DENSITY_LADDER) == LADDER


@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_real_static_execution_and_exact_engine_diagnostics(catalog, kind, mode):
    state = fluid_state(kind, **{"Displacement Fluid": 200., "Tail": 150., "Spacer": 50.})
    zones = zones_for(catalog, kind)
    wd = payload(state, zones, catalog)
    official = (engine.compute_standoff_profile(wd) if mode == "direct" else engine.optimize_placement(wd))
    result = solve(state, zones, catalog, mode=mode)
    assert result["mode"] == mode
    assert result["profile"] == official
    assert result["profile"]["centralizer_md"]
    row = result["zones"][0]
    assert row["top_md"] == zones[0]["top_md"] and row["bottom_md"] == 1000.
    assert row["density_design"] == "1/3" and row["target"] == .7
    assert row["product_nr"] == zones[0]["product_nr"]
    assert row["product_name"] == wd["zones"][0]["product_name"] == wd["products"][0]["name"]
    assert row["product_kind"] == "rigid"
    if mode == "direct":
        assert row["density_computed"] == "1/3"
        assert row["min_stdf"] == official["zones_min"][0]["min_stdf"]
        assert row["min_depth"] == official["zones_min"][0]["min_depth"]
        assert row["meets_target"] == (row["min_stdf"] >= row["target"])
    else:
        raw = official["zones"][0]
        for field in ("density_computed", "count", "min_stdf", "meets_target"):
            assert row[field] == raw[field]
        assert row["min_stdf"] == official["zones_min"][0]["min_stdf"]
        assert row["min_depth"] == raw["min_depth"] == official["zones_min"][0]["min_depth"]
        assert row["meets_target"] == (row["min_stdf"] >= row["target"] - 1e-9)
        assert Fraction(row["density_computed"]) >= Fraction(row["density_design"])


@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
def test_payload_reuses_geometry_snapshot_and_locks_static_settings(catalog, kind):
    state = fluid_state(kind, Tail=300.)
    wd = payload(state, zones_for(catalog, kind, target=100.), catalog)
    geometry = adapter.to_engine_geometry(state)
    assert {key: wd[key] for key in geometry} == geometry
    assert wd["fluids"] == adapter.build_fluid_snapshot(state)["fluids"]
    assert wd["settings"] == {"calculation_mode": "static", "include_hydrostatic": True}
    assert wd["zones"][0]["target_standoff"] == 1.
    assert "circulation" not in wd["fluids"]
    engine.validate_well_data(wd)


@pytest.mark.parametrize("percent", [.001, 33.3, 67., 99.99999, 100.])
def test_percent_is_converted_exactly_once_and_engine_target_never_exceeds_one(catalog, percent):
    wd = payload(fluid_state(), zones_for(catalog, target=percent), catalog)
    assert wd["zones"][0]["target_standoff"] == percent / 100.
    assert 0 < wd["zones"][0]["target_standoff"] <= 1.


def test_unrelated_state_cannot_override_static_settings_or_inject_dynamic_inputs(catalog):
    state = fluid_state()
    state.update(settings={"calculation_mode": "dynamic_circulating", "include_hydrostatic": False},
                 products=[{"name": "unselected"}], zones=[{"density": "invalid"}],
                 fluids={"circulation": {"pump_rate_m3_s": 100.}})
    wd = payload(state, zones_for(catalog), catalog)
    assert wd["settings"] == {"calculation_mode": "static", "include_hydrostatic": True}
    assert "circulation" not in wd["fluids"] and wd["products"][0]["name"].startswith("OFFICIAL-CENT-")


def test_direct_calls_only_compute_and_keeps_design_density(catalog, monkeypatch):
    real = engine.compute_standoff_profile
    calls = []
    def compute(wd):
        calls.append(deepcopy(wd))
        return real(wd)
    monkeypatch.setattr(engine, "compute_standoff_profile", compute)
    monkeypatch.setattr(engine, "optimize_placement", forbidden)
    monkeypatch.setattr(engine, "run_full_analysis", forbidden)
    result = solve(fluid_state(), zones_for(catalog, density="2/3"), catalog)
    assert len(calls) == 1 and calls[0]["zones"][0]["density"] == "2/3"
    assert result["zones"][0]["density_computed"] == "2/3"


def test_optimize_calls_engine_optimizer_and_its_certified_walk(catalog, monkeypatch):
    optimize, candidates = engine.optimize_placement, engine._density_candidates
    optimizer_calls, ladder_calls = [], []
    def optimizer(wd):
        optimizer_calls.append(deepcopy(wd))
        return optimize(wd)
    def walk(density):
        ladder_calls.append(density)
        return candidates(density)
    monkeypatch.setattr(engine, "optimize_placement", optimizer)
    monkeypatch.setattr(engine, "_density_candidates", walk)
    monkeypatch.setattr(engine, "run_full_analysis", forbidden)
    result = solve(fluid_state(), zones_for(catalog, density="3/4"), catalog, mode="optimize")
    assert len(optimizer_calls) == 1 and ladder_calls == ["3/4"]
    assert Fraction(result["zones"][0]["density_computed"]) >= Fraction("3/4")


@pytest.mark.parametrize("density", LADDER)
@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_all_certified_design_densities_work_without_sparsifying(catalog, density, mode):
    result = solve(fluid_state(), zones_for(catalog, density=density), catalog, mode=mode)
    row = result["zones"][0]
    assert row["density_design"] == density
    assert Fraction(row["density_computed"]) >= Fraction(density)
    if mode == "direct":
        assert row["density_computed"] == density


INVALID_FIELDS = [
    ("target_standoff_pct", 0), ("target_standoff_pct", -1), ("target_standoff_pct", 100.1),
    ("target_standoff_pct", True), ("target_standoff_pct", "70"),
    ("target_standoff_pct", float("nan")), ("target_standoff_pct", float("inf")),
    ("target_standoff_pct", 5e-324),
    ("top_md", True), ("top_md", None), ("top_md", "0"), ("top_md", -1),
    ("top_md", 1000), ("top_md", 1001), ("top_md", float("nan")),
    ("bottom_md", False), ("bottom_md", 0), ("bottom_md", -1), ("bottom_md", 1000.001),
    ("bottom_md", float("inf")), ("bottom_md", "1000"),
    ("density", None), ("density", True), ("density", 1), ("density", []),
    ("density", "1/5"), ("density", "2/2"), ("density", "0/1"), ("density", "1/0"),
    ("density", " 1/1"), ("density", "1/1/2"),
    ("product_nr", None), ("product_nr", True), ("product_nr", 911.),
    ("product_nr", "911"), ("product_nr", -99999),
]


@pytest.mark.parametrize("field,value", INVALID_FIELDS)
@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_invalid_explicit_zone_blocks_before_any_solver(catalog, monkeypatch, field, value, mode):
    for name in ("compute_standoff_profile", "optimize_placement", "run_full_analysis"):
        monkeypatch.setattr(engine, name, forbidden)
    zones = zones_for(catalog)
    zones[0][field] = value
    with pytest.raises(ValueError):
        solve(fluid_state(), zones, catalog, mode=mode)


@pytest.mark.parametrize("field", ["top_md", "bottom_md", "density", "product_nr"])
def test_missing_required_zone_value_has_no_default(catalog, field, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    zones = zones_for(catalog)
    del zones[0][field]
    with pytest.raises(ValueError):
        solve(fluid_state(), zones, catalog)


@pytest.mark.parametrize("target_present", [True, False])
def test_uat22b_optimize_rejects_no_target_before_solver(catalog, monkeypatch, target_present):
    monkeypatch.setattr(engine, "optimize_placement", forbidden)
    zones = zones_for(catalog, target=None)
    if not target_present:
        del zones[0]["target_standoff_pct"]
    with pytest.raises(ValueError, match="Target Standoff is required for Optimize"):
        solve(fluid_state(), zones, catalog, mode="optimize")


@pytest.mark.parametrize("zones", [None, [], (), {}, "zones", [None], [[]], ["zone"]])
def test_malformed_or_empty_zone_collection_blocks(catalog, zones):
    with pytest.raises(ValueError):
        solve(fluid_state(), zones, catalog)


@pytest.mark.parametrize("bounds", [[(0., 600.), (500., 1000.)], [(500., 1000.), (0., 400.)]])
def test_overlap_and_disordered_zones_are_not_sorted_or_repaired(catalog, bounds, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    original = zones_for(catalog)[0]
    zones = [{**original, "top_md": top, "bottom_md": bottom} for top, bottom in bounds]
    before = deepcopy(zones)
    with pytest.raises(ValueError):
        solve(fluid_state(), zones, catalog)
    assert zones == before


@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
def test_zone_gaps_and_shared_boundaries_allowed_without_changing_bounds(catalog, kind):
    original = zones_for(catalog, kind)[0]
    top = original["top_md"]
    zones = [{**original, "top_md": top, "bottom_md": 600.},
             {**original, "top_md": 700., "bottom_md": 850.},
             {**original, "top_md": 850., "bottom_md": 1000.}]
    for mode in ("direct", "optimize"):
        result = solve(fluid_state(kind), tuple(zones), catalog, mode=mode)
        assert [(z["top_md"], z["bottom_md"]) for z in result["zones"]] == [
            (z["top_md"], z["bottom_md"]) for z in zones]


def test_liner_zones_above_mechanical_hanger_are_blocked(catalog):
    zones = zones_for(catalog, "liner")
    zones[0]["top_md"] = 399.999
    with pytest.raises(ValueError):
        solve(fluid_state("liner"), zones, catalog)


def test_duplicate_catalog_nr_blocks_without_selection(catalog, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    zones = zones_for(catalog)
    product = adapter.resolve_official_product(catalog, zones[0]["product_nr"])
    with pytest.raises(ValueError, match="ambiguous"):
        solve(fluid_state(), zones, [product, deepcopy(product)])


@pytest.mark.parametrize("products", [None, {}, "catalog", [None], [{}], [{"nr": True}]])
def test_malformed_catalog_cannot_reach_solver(catalog, monkeypatch, products):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    with pytest.raises(ValueError):
        solve(fluid_state(), zones_for(catalog), products)


def test_every_zone_is_validated_before_solver_execution(catalog, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    zones = zones_for(catalog)
    zones[0]["bottom_md"] = 500.
    zones.append({**zones[0], "top_md": 500., "bottom_md": 1000., "product_nr": -99999})
    with pytest.raises(ValueError, match="missing or ambiguous"):
        solve(fluid_state(), zones, catalog)


def test_nr_binding_ignores_duplicate_identification_and_deduplicates_reused_nr(catalog):
    by_label = {}
    for product in adapter.filter_official_products(catalog, 9.625):
        by_label.setdefault(product["identification"], []).append(product)
    pair = next(products[:2] for products in by_label.values() if len(products) > 1)
    assert pair[0]["nr"] != pair[1]["nr"]
    zones = [{"top_md": top, "bottom_md": bottom, "density": "1/1", "target_standoff_pct": 70.,
              "product_nr": product["nr"]} for top, bottom, product in
             [(0., 400., pair[0]), (400., 700., pair[1]), (700., 1000., pair[0])]]
    wd = payload(fluid_state(), zones, catalog)
    assert len(wd["products"]) == 2
    assert [p["name"] for p in wd["products"]] == [f"OFFICIAL-CENT-{p['nr']}" for p in pair]
    assert [z["product_name"] for z in wd["zones"]] == [
        f"OFFICIAL-CENT-{z['product_nr']}" for z in zones]
    result = solve(fluid_state(), zones, catalog)
    assert [z["product_nr"] for z in result["zones"]] == [z["product_nr"] for z in zones]


@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_different_product_kinds_across_zones(catalog, mode):
    products = [next(p for p in adapter.filter_official_products(catalog, 9.625) if p["kind"] == kind)
                for kind in ("rigid", "spring")]
    zones = [{"top_md": top, "bottom_md": bottom, "density": "1/1", "target_standoff_pct": 70.,
              "product_nr": product["nr"]} for top, bottom, product in
             [(0., 500., products[0]), (500., 1000., products[1])]]
    result = solve(fluid_state(), zones, catalog, mode=mode)
    assert [z["product_kind"] for z in result["zones"]] == ["rigid", "spring"]


@pytest.mark.parametrize("mode", ["direct", "optimize"])
@pytest.mark.parametrize("kind", ["casing", "liner", "tieback"])
def test_tier2_static_forwards_columns_and_bypasses_bad_tier1(catalog, mode, kind):
    state = fluid_state(kind)
    state["fluids_config"] = "intentionally invalid Tier-1"
    override = {"inside_fluids": [(800., 1700.), (0., 1200.)],
                "annulus_fluids": [[500., 1600.], [0., 1300.]]}
    before = deepcopy(override)
    wd = payload(state, zones_for(catalog, kind), catalog, override=override)
    assert wd["fluids"]["inside_fluids"] == override["inside_fluids"]
    assert wd["fluids"]["annulus_fluids"] == override["annulus_fluids"]
    assert wd["fluids"]["mud_density"] == adapter.build_fluid_snapshot(state, override=override)["fluids"]["mud_density"]
    assert solve(state, zones_for(catalog, kind), catalog, mode=mode, override=override)["profile"]["centralizer_md"]
    assert override == before


@pytest.mark.parametrize("override", [
    {"inside_fluids": [[0., 1200.]]},
    {"inside_fluids": [[0., 1200.]], "annulus_fluids": [[1001., 1200.]]},
    {"inside_fluids": [[0., 1200.]], "annulus_fluids": [[0., 0.]]},
])
def test_invalid_tier2_blocks_static_before_engine(catalog, override, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    with pytest.raises(ValueError):
        solve(fluid_state(), zones_for(catalog), catalog, override=override)


def test_invalid_tier1_volume_blocks_static_before_engine(catalog, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    with pytest.raises(ValueError, match="volume"):
        solve(fluid_state(Tail=-1.), zones_for(catalog), catalog)


@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_actual_low_standoff_is_successful_and_target_miss_preserved(catalog, mode):
    state = fluid_state(Tail=200.)
    state["well_geometry"] = {"version": 1, "type": "Directional", "survey": pd.DataFrame(
        {"MD": [0., 1200.], "Deviation": [60., 60.], "Azimuth": [0., 0.]})}
    result = solve(state, zones_for(catalog, target=100.), catalog, mode=mode)
    row = result["zones"][0]
    assert result["profile"]["centralizer_md"]
    assert row["min_stdf"] < 1. and row["meets_target"] is False
    if mode == "optimize":
        assert row["density_computed"] == "4/1"


@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_input_state_zones_products_and_snapshot_are_not_mutated(catalog, mode, monkeypatch):
    state, zones, products = fluid_state(Tail=100.), zones_for(catalog), deepcopy(catalog)
    geometry = adapter.to_engine_geometry(state)
    snapshot = adapter.build_fluid_snapshot(state)
    before = pickle.dumps((state, zones, products, geometry, snapshot))
    monkeypatch.setattr(adapter, "to_engine_geometry", lambda state: geometry)
    monkeypatch.setattr(adapter, "build_fluid_snapshot", lambda state, **kwargs: snapshot)
    solve(state, zones, products, mode=mode)
    assert pickle.dumps((state, zones, products, geometry, snapshot)) == before
    # Payload is independently writable; source helpers/rows are not shadow state.
    wd = payload(state, zones, products)
    wd["survey"]["md"][0] = -100.
    wd["fluids"]["inside_fluids"][0][1] = -1.
    wd["zones"][0]["top_md"] = -1.
    wd["products"][0]["name"] = "changed"
    assert pickle.dumps((state, zones, products, geometry, snapshot)) == before


@pytest.mark.parametrize("mode", ["direct", "optimize"])
def test_prevalidated_product_records_are_not_loaded_from_disk_or_using_session(catalog, monkeypatch, mode):
    import builtins
    import socket
    import streamlit as st
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(Path, "write_bytes", forbidden)
    monkeypatch.setattr(Path, "write_text", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    class NoSession:
        def __getattr__(self, name):
            forbidden()
        def __getitem__(self, key):
            forbidden()
        def __setitem__(self, key, value):
            forbidden()
    monkeypatch.setattr(st, "session_state", NoSession())
    assert solve(fluid_state(), zones_for(catalog), catalog, mode=mode)["profile"]["centralizer_md"]


@pytest.mark.parametrize("mode", [None, "dynamic", "direct_check", "", True])
def test_unknown_execution_mode_blocks(catalog, mode, monkeypatch):
    monkeypatch.setattr(engine, "compute_standoff_profile", forbidden)
    monkeypatch.setattr(engine, "optimize_placement", forbidden)
    with pytest.raises(ValueError):
        solve(fluid_state(), zones_for(catalog), catalog, mode=mode)


@pytest.mark.parametrize("job", ["CMT PLUG", "CMT SQUEEZE"])
def test_not_applicable_job_never_executes_or_requires_zones(catalog, job, monkeypatch):
    for name in ("compute_standoff_profile", "optimize_placement", "run_full_analysis"):
        monkeypatch.setattr(engine, name, forbidden)
    state = {"job_type": job}
    assert payload(state, [], catalog) is None
    assert solve(state, [], catalog) is None


def test_adapter_contains_no_optimizer_physics_or_dynamic_state():
    tree = ast.parse(Path(adapter.__file__).read_text())
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in
                 ("build_static_payload", "solve_static")]
    assert len(functions) == 2
    forbidden_names = {"_density_candidates", "place_zone_centralizers", "run_full_analysis", "_WellModel",
                       "_beam_reaction", "standoff_fraction", "get_contract_template", "session_state",
                       "calculate_cemcade_bingham", "compute_phase_status", "fingerprint"}
    for function in functions:
        references = {node.attr if isinstance(node, ast.Attribute) else node.id for node in ast.walk(function)
                      if isinstance(node, (ast.Attribute, ast.Name))}
        assert not references & forbidden_names


def cent_b1_original_engine(source):
    """Verify both fixed versions and the exact boundary of the approved edit."""
    import subprocess

    assert hashlib.sha256(source).hexdigest() == ENGINE_SHA
    original = subprocess.check_output(
        ['git', 'show', '6e0fed85e983ea9d166ee973414f64c9bb3b9f93'])
    assert hashlib.sha256(original).hexdigest() == (
        'b7c439d027a65345751c5baa612cd19ce7512f745659f1db9ca630ca48468bf9')

    def protected_bytes(data):
        lines = data.splitlines(keepends=True)
        for node in reversed(ast.parse(data).body):
            if isinstance(node, ast.FunctionDef) and node.name in {
                '_assign_product', 'compute_standoff_profile', 'optimize_placement',
            }:
                end = node.end_lineno
                if node.name == '_assign_product':
                    assert lines[end:end + 2] == [b'\n', b'\n']
                    end += 2
                del lines[node.lineno - 1:end]
        return b''.join(lines)

    assert protected_bytes(source) == protected_bytes(original)
    return original


def test_cent_b1_engine_identity_rejects_mutated_or_reverted_bytes():
    source = Path(engine.__file__).read_bytes()
    original = cent_b1_original_engine(source)
    for altered in (original, source.replace(b'key = round(md, 6)', b'key = round(md, 5)', 1),
                    source + b'\n# unrelated change\n'):
        assert altered != source
        with pytest.raises(AssertionError):
            cent_b1_original_engine(altered)


def cent_b1_fixture(force, targets):
    well = engine.create_mock_project('casing')
    template = well['products'][0]
    well['products'] = [
        dict(template, name=name, code=str(code), restoring_force=restoring, rated_hole=.31115)
        for code, (name, restoring) in enumerate((('A', 6000), ('B', force)), 1)
    ]
    for zone, product, target in zip(well['zones'], well['products'], targets, strict=True):
        zone.update(product_name=product['name'], target_standoff=target)
    well['settings']['include_hydrostatic'] = True
    return well


@pytest.mark.parametrize('force,targets,final_minimum', [
    (1000, (.55, .58), .4095546539261724),
    (2000, (.60, .60), .5005233392963238),
])
def test_cent_b1_optimization_keeps_product_identity_and_reports_final_target(
        monkeypatch, force, targets, final_minimum):
    well = cent_b1_fixture(force, targets)
    products = {p['name']: engine.CentralizerProduct(**p) for p in well['products']}
    compute = engine.compute_standoff_profile
    probes = []
    def observe(payload, centralizer_mds=None, products=None):
        probes.append((payload, centralizer_mds, products))
        return compute(payload, centralizer_mds, products)

    monkeypatch.setattr(engine, 'compute_standoff_profile', observe)
    result = engine.optimize_placement(well)
    deepest = {md: products['B'] for md in result['zones'][1]['centralizer_md']}
    shallow_probes = [(mds, mapping) for payload, mds, mapping in probes
                      if len(payload['zones']) == 1 and payload['zones'][0]['top_md'] == 8]
    assert shallow_probes
    for mds, mapping in shallow_probes:
        assert set(mapping) == set(mds)
        assert mapping == {md: deepest.get(md, products['A']) for md in mds}
    assigned = {md: products[z['product_name']] for z in result['zones'] for md in z['centralizer_md']}
    assert set(assigned) == set(result['centralizer_md'])
    assert all(md == round(md, 6) for md in assigned)
    assert probes[-1][2] == assigned
    assert result['stdf_at'] == compute(well, list(assigned), assigned)['stdf_at']
    projected = adapter._normalized_solver_result(well, result, 'optimize')
    for native, final, row in zip(result['zones'], result['zones_min'], projected['zones'], strict=True):
        assert native['min_stdf'] == final['min_stdf'] == row['min_stdf']
        assert native['min_depth'] == final['min_depth'] == row['min_depth']
        assert native['meets_target'] is row['meets_target']
    assert [r['meets_target'] for r in projected['zones']] == [True, False]
    assert projected['zones'][1]['min_stdf'] == pytest.approx(final_minimum)
    assert projected['zones'][1]['min_depth'] == 900.174


@pytest.mark.parametrize('kind', ['spring', 'rigid'])
def test_cent_b1_fractional_md_preserves_product_in_direct_and_explicit_profiles(kind):
    well = cent_b1_fixture(1000, (.55, .58))
    well['zones'] = well['zones'][:1]
    well['products'][0].update(kind=kind, max_od=.28)
    product = engine.CentralizerProduct(**well['products'][0])
    generated = engine.compute_standoff_profile(well)
    canonical = generated['centralizer_md']
    raw = [md + .0000002 for md in canonical]
    aliases = dict.fromkeys(raw, product)
    expected = engine.compute_standoff_profile(well, canonical, dict.fromkeys(canonical, product))
    assert generated == expected == engine.compute_standoff_profile(well, raw, aliases)
    assert set(aliases) == set(raw)
    assert generated['stdf_at'] != engine.compute_standoff_profile(well, raw)['stdf_at']
    other = engine.CentralizerProduct(**well['products'][1])
    with pytest.raises(ValueError, match='Conflicting Centralizer products at canonical MD'):
        engine.compute_standoff_profile(well, raw, {**aliases, canonical[0]: other})


def test_cent_b1_unsampled_zone_keeps_numeric_standalone_export(tmp_path):
    well = engine.create_mock_project('casing')
    well['zones'][0]['top_md'] = 500.
    well['zones'].insert(0, dict(top_md=475., bottom_md=475.01, density='1/3', target_standoff=.6))
    result = engine.optimize_placement(well)
    empty = result['zones'][0]
    assert empty['min_stdf'] == result['zones_min'][0]['min_stdf'] == 2.
    assert empty['min_depth'] == result['zones_min'][0]['min_depth']
    assert empty['meets_target'] is False
    path = tmp_path / 'standalone.csv'
    engine.export_centralizer_table(engine.run_full_analysis(well), str(path))
    assert '475.0,475.01,1/3,1/1,0,0.0,2.0,False' in path.read_text()


def _agco_custom_plan(mode, *, target=0.25):
    from test_uat_round9f_phase9 import custom

    products = [custom("shallow"), custom("deep", max_od_in=11.5, min_od_in=11.5)]
    regions = [{"product": {"source": "custom", "custom_product_id": "shallow"},
                "target": target}]
    if mode == "dual":
        regions.append({"product": {"source": "custom", "custom_product_id": "deep"},
                        "target": 0.30})
    return {"mode": mode, "regions": regions}, products


@pytest.mark.parametrize("mode", ["single", "dual"])
def test_agco_custom_only_matches_independent_native_profile(mode):
    from agco_runtime import run_optimize

    state = fluid_state(**{"Displacement Fluid": 50., "Tail": 20.})
    plan, selected = _agco_custom_plan(mode)
    before = pickle.dumps(state)
    result = run_optimize(state, plan, custom_products=selected)
    assert pickle.dumps(state) == before
    assert result["status"] == "ACHIEVED"
    assert result["comparator"]["status"] == "feasible_comparator"
    by_id = {p["custom_id"]: engine.CentralizerProduct(**adapter.to_engine_custom_product(p))
             for p in selected}
    choices = [(0., 500., 0.25, "shallow"),
               (500., 1000., 0.30 if mode == "dual" else 0.25,
                "deep" if mode == "dual" else "shallow")]
    expected_md = {}
    for md, product in result["per_md_product"]:
        expected = choices[md >= 500.][3]
        assert product == expected
        expected_md[md] = by_id[expected]
    assert list(expected_md) == result["profile"]["centralizer_md"]
    assert len(expected_md) <= result["comparator"]["supports"]
    assert {md >= 500. for md in expected_md} == {False, True}
    zones = []
    for (lo, hi), density in zip(result["zones"], result["density_vector"], strict=True):
        _, _, target, product = choices[lo >= 500.]
        zones.append({"top_md": lo, "bottom_md": hi, "density": density,
                      "target_standoff_pct": target * 100, "custom_product_id": product})
    native = adapter.build_static_payload(state, zones, [], custom_products=selected)
    independent = engine.compute_standoff_profile(native, list(expected_md), expected_md)
    assert result["profile"] == independent
    points = list(zip(independent["centralizer_md"], independent["stdf_at"], strict=True))
    points += list(zip(independent["between_md"], independent["between_stdf"], strict=True))
    for (lo, hi, target, _), region in zip(choices, result["region_rows"], strict=True):
        values = [value for md, value in points if lo - 1e-6 <= md <= hi + 1e-6]
        assert min(values) == region["min"] >= target
        assert region["target"] == target
        assert region["samples"] == len(values)


def test_agco_custom_provenance_edge_and_receipt_are_verified():
    from agco_runtime import _derive, _replay
    from agco_r7 import r2a_contract as contract, r3_search, r6g_region_lane as lane

    state = fluid_state()
    plan, selected = _agco_custom_plan("dual")

    def derive():
        return _derive(state, plan, selected)

    desc, seed = derive()
    ctx = contract.finalize_contract(desc, seed, contract.contract_spec(desc), native_derivation=derive)
    assert ctx.product_nr is None
    changed = deepcopy(desc)
    changed["product_records"][0]["row_digest"] = "0" * 64
    with pytest.raises(contract.ContractError, match="native_descriptor_mismatch"):
        contract.finalize_contract(changed, seed, contract.contract_spec(changed), native_derivation=derive)
    bound = lane.validate_region_plan(
        {"schema": lane.PLAN_SCHEMA, "mode": "dual", "regions": desc["regions"],
         "product_records": desc["product_records"], "custom_records": selected}, ctx, seed)
    scope_ctx = lane.PlanCertContext.from_context(ctx, bound)
    assert bound.product_ref_at_md(500.)["custom_product_id"] == "deep"
    assert bound.product_ref_at_md(499.999999)["custom_product_id"] == "shallow"
    with pytest.raises(contract.ContractError, match="canonical_md_conflict"):
        lane.resolve_support_products([500., 499.9999999], bound, scope_ctx)

    zones = [[0., 500.], [500., 1000.]]
    density = ["1/4", "1/4"]
    with lane.PlanRunScope(r3_search, bound):
        replay, verified, mds = _replay(scope_ctx, seed, bound, zones, density, "custom-proof")
        assert verified["full_result_verified"]
        assert "catalog_row_digest" not in replay["receipt"]
        for mutation in ("wrong", "missing", "legacy"):
            receipt = deepcopy(replay["receipt"])
            if mutation == "wrong":
                receipt["native_plan_row_digests"]["CUSTOM-CENT-deep"] = "0" * 64
            elif mutation == "missing":
                del receipt["native_plan_row_digests"]
            else:
                receipt["catalog_row_digest"] = "0" * 64
            report = lane.verify_plan_receipt(
                receipt, scope_ctx, bound, payload=seed, result=replay["raw"], zones=zones,
                density=density, mds=mds, common=replay["common"])
            assert not report["full_result_verified"]
            assert report["problems"]
    assert lane.active_scope() is None


def test_agco_completed_miss_is_diagnostic_and_has_no_native_floor():
    from agco_runtime import run_optimize

    state = fluid_state()
    state["well_geometry"] = {
        "type": "Directional",
        "survey": pd.DataFrame({"MD": [0., 250., 800., 1200.],
                                "Deviation": [0., 20., 60., 70.],
                                "Azimuth": [0., 15., 30., 50.]}),
    }
    plan, products = _agco_custom_plan("single", target=1.0)
    products[0]["min_od_in"] = products[0]["max_od_in"] = 9.9
    result = run_optimize(state, plan, custom_products=products)
    assert result["status"] == "TARGET_NOT_ACHIEVED"
    assert result["comparator"]["status"] == "no_floor_claim"
    assert "profile" not in result and "zones" not in result
    diagnostic = result["diagnostic"]
    best = diagnostic["best_observed"]
    assert diagnostic["not_approved"] and diagnostic["consumption"]["ok"]
    assert best["search_provenance_verified"] and best["per_product_counts_reconciled"]
    assert any(row["achieved_min"] < row["target"] for row in best["regions"])
    assert best["diagnostic_positions"]["positions_verified"]
