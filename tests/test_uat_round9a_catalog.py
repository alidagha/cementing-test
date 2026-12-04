"""Round 9A catalog/product foundation; no calculation, UI or project state."""
import hashlib
import importlib
import importlib.util
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import pytest

import materials_db


ROOT = Path(__file__).resolve().parents[1]
ENGINE_SHA = "b7c439d027a65345751c5baa612cd19ce7512f745659f1db9ca630ca48468bf9"
COMPANION_SHA = "68b275c0c3fd0e804a926d39e1123b451f7e22b2c5aad31f6d0ab3e8236709d4"
# Canonical JSON of the hash-verified raw owner catalog, before adding kind.
SOURCE_VALUES_SHA = "fc3cf90e38342eccf5c6f2349dac0cd1fc7cb3de9c5266440cb98214e0376d1a"


def original_companion_source(source):
    """Strict inverse of the single approved Arial stage; fixed engine pin remains."""
    approved = (b'    from chart_fonts import apply_arial\n'
                b'    apply_arial(fig, dpi=dpi)\n'
                b'    fig.savefig(output_png_path, dpi=dpi, facecolor="white")\n')
    assert source.count(approved) == 1
    original = source.replace(approved, b'    fig.savefig(output_png_path, dpi=dpi, facecolor="white")\n', 1)
    assert hashlib.sha256(original).hexdigest() == COMPANION_SHA
    return original


def adapter():
    assert importlib.util.find_spec("centralizer_adapter"), "Round 9A product adapter is absent"
    return importlib.import_module("centralizer_adapter")


def catalog():
    return adapter().load_official_catalog()


@pytest.mark.parametrize("name,expected", [
    ("centralizer_optimizer_engine.py", ENGINE_SHA),
    ("cement_charts_engine.py", COMPANION_SHA),
])
def test_certified_artifacts_are_byte_identical(name, expected):
    path = ROOT / name
    assert path.is_file(), f"Certified artifact {name} is absent"
    source = path.read_bytes()
    if name == "cement_charts_engine.py":
        source = original_companion_source(source)
    assert hashlib.sha256(source).hexdigest() == expected


def test_engine_version_and_product_contract():
    assert importlib.util.find_spec("centralizer_optimizer_engine"), "Certified engine is absent"
    engine = importlib.import_module("centralizer_optimizer_engine")
    assert engine.__version__ == "1.2.9"
    mapped = adapter().to_engine_product(catalog()[0])
    assert set(mapped) == set(engine.CentralizerProduct.__dataclass_fields__)
    product = engine.CentralizerProduct(**mapped)
    assert product.name == mapped["name"]
    assert product.kind == mapped["kind"]


def test_catalog_count_unique_nr_and_exact_classification_census():
    products = catalog()
    document = json.loads((ROOT / "ds_cent_products.json").read_text())
    assert document["n_products"] == len(document["products"]) == len(products) == 4692
    assert all(isinstance(row["nr"], int) and not isinstance(row["nr"], bool) for row in products)
    assert len({row["nr"] for row in products}) == 4692
    assert Counter(row["kind"] for row in products) == {"rigid": 3660, "spring": 1032}
    assert all(row["kind"] == adapter().official_product_kind(row) for row in products)


def test_every_original_catalog_value_metadata_and_order_is_preserved():
    document = json.loads((ROOT / "ds_cent_products.json").read_text())
    for row in document["products"]:
        assert row.pop("kind") in ("rigid", "spring")
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(canonical.encode()).hexdigest() == SOURCE_VALUES_SHA


@pytest.mark.parametrize("rf,api,expected", [
    (None, None, "rigid"), (None, 0, "rigid"), (0, None, "rigid"),
    (0, 0, "rigid"), (0.0, 0.0, "rigid"),
    (1, 0, "spring"), (0, 1, "spring"), (1, 1, "spring"),
    (None, 1, "spring"), (1, None, "spring"), (-1, 0, "spring"),
])
def test_official_rule_r_star(rf, api, expected):
    row = {"restoring_force_lbf": rf, "api_rf_lbf": api}
    assert adapter().official_product_kind(row) == expected


@pytest.mark.parametrize("extra", [
    {"description": "RIGID SOLID"}, {"type": "SPRING"},
    {"bow_type": "Rigid"}, {"bows": 16}, {"bows": 0},
    {"identification": "SPRING RIGID"}, {"name": "BOW SPRING"},
    {"manufacturer": "Rigid manufacturer"}, {"max_od_in": 12, "min_od_in": 1},
])
def test_classification_ignores_all_text_bows_and_dimension_hints(extra):
    assert adapter().official_product_kind(extra) == "rigid"  # Missing forces still use R*.
    assert adapter().official_product_kind({**extra, "restoring_force_lbf": 0, "api_rf_lbf": 1}) == "spring"


@pytest.mark.parametrize("value", [True, "0", float("nan"), float("inf")])
@pytest.mark.parametrize("field", ["restoring_force_lbf", "api_rf_lbf"])
def test_malformed_authoritative_force_is_not_silently_classified(field, value):
    with pytest.raises(ValueError, match=field):
        adapter().official_product_kind({field: value})


def test_duplicate_identification_resolves_by_nr_across_json_and_reordering():
    products = catalog()
    first = adapter().resolve_official_product(products, 102)
    second = adapter().resolve_official_product(products, 105)
    assert first["identification"] == second["identification"]
    assert first["nr"] != second["nr"]
    saved = json.loads(json.dumps({"product_nr": second["nr"]}))
    restored = adapter().resolve_official_product(list(reversed(products)), saved["product_nr"])
    assert restored == second
    assert adapter().to_engine_product(first)["name"] != adapter().to_engine_product(second)["name"]
    assert adapter().to_engine_product(restored)["name"] == adapter().to_engine_product(second)["name"]


@pytest.mark.parametrize("nr", [None, True, "25", 25.0, -999])
def test_invalid_or_unrecognized_product_identity_never_selects_a_default(nr):
    with pytest.raises(ValueError, match="nr"):
        adapter().resolve_official_product(catalog(), nr)


@pytest.mark.parametrize("size,expected", [(7, 7.0), ('7"', 7.0), ("9 5/8", 9.625), (9.625, 9.625), ("2 7/8", 2.875)])
def test_numeric_pipe_size_filter_reuses_fractional_size_authority(size, expected):
    products = catalog()
    result = adapter().filter_official_products(products, size)
    assert isinstance(result, list) and len(result) > 1
    assert all(row["pipe_size_in"] == expected for row in result)
    assert result == [row for row in products if row["pipe_size_in"] == expected]


def test_pipe_filter_keeps_every_hole_size_and_returns_candidates_only():
    products = catalog()
    selected = adapter().filter_official_products(products, 7)
    assert len(selected) == 346
    assert len({row["hole_size_in"] for row in selected}) > 1
    assert adapter().filter_official_products(products, 31) == []
    assert adapter().filter_official_products([selected[0]], 7) == [selected[0]]


@pytest.mark.parametrize("size", [None, True, 0, -1, "-7", "-9 5/8", '"-7"', '"-9 5/8"', "", "not a size", float("nan"), float("inf")])
def test_invalid_pipe_size_fails_without_guessing(size):
    with pytest.raises(ValueError, match="[Pp]ipe size"):
        adapter().filter_official_products(catalog(), size)


def test_engine_mapping_exact_si_fields_and_no_source_mutation():
    row = adapter().resolve_official_product(catalog(), 25)
    before = deepcopy(row)
    mapped = adapter().to_engine_product(row)
    assert mapped == {
        "name": "OFFICIAL-CENT-25", "code": "25", "kind": "spring", "bows": row["bows"],
        "max_od": row["max_od_in"] * 0.0254,
        "min_od": row["min_od_in"] * 0.0254,
        "starting_force": row["starting_force_lbf"] * 4.4482216152605,
        "running_force": row["running_force_lbf"] * 4.4482216152605,
        "restoring_force": row["restoring_force_lbf"] * 4.4482216152605,
        "rated_hole": row["hole_size_in"] * 0.0254,
        "manufacturer": row["manufacturer"], "description": row["description"],
    }
    assert row == before
    assert "api_rf_lbf" not in mapped


def test_all_engine_names_and_codes_are_unique_and_stable():
    products = catalog()
    mapped = [adapter().to_engine_product(row) for row in products]
    assert len({row["name"] for row in mapped}) == len({row["code"] for row in mapped}) == 4692
    assert [adapter().to_engine_product(row)["name"] for row in reversed(products)] == [row["name"] for row in reversed(mapped)]
    assert [row["kind"] for row in mapped] == [row["kind"] for row in products]


@pytest.mark.parametrize("mutation,message", [
    ("count", "count"), ("duplicate_nr", "nr"), ("missing_nr", "nr"),
    ("kind", "kind"), ("nonfinite_force", "restoring_force_lbf"),
])
def test_corrupt_catalog_fails_controlled_validation(tmp_path, mutation, message):
    document = json.loads((ROOT / "ds_cent_products.json").read_text())
    if mutation == "count":
        document["n_products"] -= 1
    elif mutation == "duplicate_nr":
        document["products"][1]["nr"] = document["products"][0]["nr"]
    elif mutation == "missing_nr":
        del document["products"][0]["nr"]
    elif mutation == "kind":
        document["products"][0]["kind"] = "rigid"
    else:
        document["products"][0]["restoring_force_lbf"] = float("inf")
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match=message):
        adapter().load_official_catalog(path)


@pytest.mark.parametrize("job", materials_db.JOB_TYPES)
def test_exact_current_job_applicability(job):
    assert adapter().centralizer_applicable(job) is (job not in (
        "CMT PLUG", "CMT SQUEEZE", materials_db.CT_JOB,
        'CSG 30"', 'CSG 24"', 'CSG 20"', 'CSG 18 5/8"'))


@pytest.mark.parametrize("job", ["", 'CSG 42"', 'TIE BACK LNR 9 5/8"', "NEW LINER"])
def test_unknown_jobs_are_not_inferred_from_substrings(job):
    assert adapter().centralizer_applicable(job) is False


@pytest.mark.parametrize('fault', ['missing', 'reverted', 'duplicate', 'altered', 'relocated', 'import', 'call', 'geometry', 'report'])
def test_arial_companion_inverse_rejects_unapproved_bytes(fault):
    source = (ROOT / 'cement_charts_engine.py').read_bytes()
    original = original_companion_source(source)
    import subprocess
    assert original == subprocess.check_output(['git', 'show', 'f185c0f88bdcb9fc5342dcbf5eb306dd29c0cee6:cement_charts_engine.py'])
    stage = b'    from chart_fonts import apply_arial\n    apply_arial(fig, dpi=dpi)\n'
    bad = {
        'missing': source.replace(stage, b'', 1),
        'reverted': original,
        'duplicate': source.replace(stage, stage + stage, 1),
        'altered': source.replace(b'apply_arial(fig, dpi=dpi)', b'apply_arial(fig, dpi=100)', 1),
        'relocated': source.replace(stage, b'', 1) + stage,
        'import': source + b'\nimport os as unauthorized\n',
        'call': source.replace(stage, stage + b'    fig.clear()\n', 1),
        'geometry': source.replace(b'list(AX_RECT)', b'[0., 0., 1., 1.]', 1),
        'report': source + b'\n# unauthorized report mutation\n',
    }[fault]
    assert bad != source
    with pytest.raises(AssertionError):
        original_companion_source(bad)


@pytest.fixture
def validation_memo_source(tmp_path, monkeypatch):
    """Fresh disposable content at the existing read boundary; tracked bytes untouched."""
    module = adapter()
    document = json.loads(module.CATALOG_PATH.read_text(encoding='utf-8'))
    document['products'][0]['ownership_probe'] = {'values': [1, {'nested': 2}]}
    target = tmp_path / 'catalog.json'
    target.write_text(json.dumps(document), encoding='utf-8')
    original_read = Path.read_bytes
    def read(path):
        return original_read(target if path == module.CATALOG_PATH else path)
    monkeypatch.setattr(Path, 'read_bytes', read)
    monkeypatch.setattr(module, '_official_catalog_validation_digest', None)
    return module, target, document


def test_apro03_success_memo_skips_only_validation_and_returns_fresh_nested_data(validation_memo_source, monkeypatch):
    module, target, document = validation_memo_source
    calls = []
    original = module.to_engine_product
    def validate(row):
        calls.append(row['nr'])
        return original(row)
    monkeypatch.setattr(module, 'to_engine_product', validate)
    first = module.load_official_catalog()
    assert len(calls) == 4692
    second = module.load_official_catalog()
    assert len(calls) == 4692 and first == second == document['products']
    assert first is not second and first[0] is not second[0]
    first[0]['ownership_probe']['values'][1]['nested'] = -1
    assert second[0]['ownership_probe']['values'][1]['nested'] == 2
    assert module.load_official_catalog()[0]['ownership_probe']['values'][1]['nested'] == 2
    assert type(module._official_catalog_validation_digest) is bytes
    assert len(module._official_catalog_validation_digest) == 32
    assert module._official_catalog_validation_digest == hashlib.sha256(target.read_bytes()).digest()
    # Explicit alternate path remains a full validation on every call.
    module.load_official_catalog(target); module.load_official_catalog(target)
    assert len(calls) == 3 * 4692


def test_apro03_same_size_same_mtime_changed_content_validates(validation_memo_source, monkeypatch):
    import os
    module, target, document = validation_memo_source
    original = module.to_engine_product; calls = []
    def validate(row):
        calls.append(row['nr']); return original(row)
    monkeypatch.setattr(module, 'to_engine_product', validate)
    first = module.load_official_catalog(); metadata = target.stat()
    old = target.read_bytes(); document['products'][0]['max_od_in'] = 6.0
    changed = json.dumps(document).encode(); assert len(changed) == len(old) and changed != old
    target.write_bytes(changed); os.utime(target, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    assert target.stat().st_size == metadata.st_size and target.stat().st_mtime_ns == metadata.st_mtime_ns
    second = module.load_official_catalog()
    assert second[0]['max_od_in'] == 6.0
    assert first[0]['max_od_in'] == json.loads(old)['products'][0]['max_od_in']
    assert len(calls) == 2 * 4692


@pytest.mark.parametrize('fault', ['json','encoding','root','products','count','object','duplicate','nr','kind','bows','number'])
def test_apro03_failed_content_never_reuses_success_and_repair_recovers(validation_memo_source, fault):
    module, target, document = validation_memo_source
    module.load_official_catalog(); good_digest = module._official_catalog_validation_digest
    bad = deepcopy(document)
    if fault == 'root': bad = []
    elif fault == 'products': bad['products'] = {}
    elif fault == 'count': bad['n_products'] = True
    elif fault == 'object': bad['products'][0] = 4
    elif fault == 'duplicate': bad['products'][1]['nr'] = bad['products'][0]['nr']
    elif fault == 'nr': bad['products'][0]['nr'] = True
    elif fault == 'kind': bad['products'][0]['kind'] = 'unknown'
    elif fault == 'bows': bad['products'][0]['bows'] = 2.5
    elif fault == 'number': bad['products'][0]['max_od_in'] = float('inf')
    raw = b'{' if fault == 'json' else b'\xff' if fault == 'encoding' else json.dumps(bad).encode()
    target.write_bytes(raw)
    # Uncached original validation path is the independent error-semantics oracle.
    with pytest.raises((ValueError, UnicodeError)) as explicit:
        module.load_official_catalog(target)
    with pytest.raises(type(explicit.value)) as default:
        module.load_official_catalog()
    assert str(default.value) == str(explicit.value)
    assert module._official_catalog_validation_digest == good_digest
    target.write_text(json.dumps(document), encoding='utf-8')
    assert module.load_official_catalog() == document['products']


def test_apro03_io_failures_newlines_and_alternate_paths_remain_independent(validation_memo_source, monkeypatch):
    module, target, document = validation_memo_source
    expected = module.load_official_catalog()
    target.write_bytes(json.dumps(document, indent=2).replace('\n','\r\n').encode())
    assert module.load_official_catalog() == expected
    target.unlink()
    with pytest.raises(FileNotFoundError): module.load_official_catalog()
    target.write_text(json.dumps(document), encoding='utf-8')
    assert module.load_official_catalog() == expected
    original = Path.read_bytes
    def denied(path):
        if path == module.CATALOG_PATH: raise PermissionError('disposable permission denial')
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', denied)
    with pytest.raises(PermissionError, match='disposable permission denial'): module.load_official_catalog()
    assert module.load_official_catalog(target) == expected


@pytest.mark.parametrize('invalid_second', [False, True])
def test_apro03_interleaved_content_is_fail_closed_without_shared_products(validation_memo_source, monkeypatch, invalid_second):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, local
    module, target, document = validation_memo_source
    other = deepcopy(document); other['products'][0]['max_od_in'] = float('inf') if invalid_second else 6
    snapshots = [json.dumps(document).encode(), json.dumps(other).encode()]
    barrier = Barrier(2); worker = local(); original = module.to_engine_product
    def read(path):
        if path == module.CATALOG_PATH: return snapshots[worker.index]
        return target.read_bytes()
    def validate(row):
        if row['nr'] == document['products'][0]['nr']: barrier.wait(timeout=10)
        return original(row)
    monkeypatch.setattr(Path, 'read_bytes', read); monkeypatch.setattr(module, 'to_engine_product', validate)
    def load(index):
        worker.index = index
        return module.load_official_catalog()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = [pool.submit(load, i) for i in range(2)]
        first = a.result(); assert first == document['products']
        if invalid_second:
            with pytest.raises(ValueError, match='finite'): b.result()
            assert module._official_catalog_validation_digest == hashlib.sha256(snapshots[0]).digest()
        else:
            second = b.result(); assert second == other['products'] and second is not first
            assert module._official_catalog_validation_digest in {hashlib.sha256(raw).digest() for raw in snapshots}
            first[0]['ownership_probe']['values'].append('first-only')
            assert second[0]['ownership_probe']['values'] == [1, {'nested': 2}]


def test_apro03_adapter_change_does_not_bypass_build_identity_tamper_detection(tmp_path, monkeypatch):
    import app_build_identity as build
    from shutil import copyfile
    identity = build.current_app_build_identity()
    extracted = tmp_path / 'App'
    extracted.mkdir()
    for path in build._APP_ROOT.iterdir():
        if path.is_file() and (path.suffix == '.py' or path.name in (
                'ds_cent_products.json', 'master_template.docx', 'requirements.txt')):
            copyfile(path, extracted / path.name)
    with monkeypatch.context() as moved:
        moved.setattr(build, '_APP_ROOT', extracted)
        assert build.current_app_build_identity() == identity
        source = extracted / 'centralizer_adapter.py'
        source.write_bytes(source.read_bytes() + b'\n# External tamper control\n')
        assert build._build_identity(extracted) != identity
        with pytest.raises(ValueError, match='App build files changed'):
            build.current_app_build_identity()
