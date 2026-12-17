"""Private per-invocation AGCO worker. The application does not call it yet."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import pandas as pd

import centralizer_adapter as adapter
from cement_chart_model import FRAC_FIELD, PORE_FIELD

_ROOT = Path(__file__).resolve().parent
_PACKAGE = _ROOT / "agco_r7"
_MANIFEST_SHA = "03fb1958a81f292f90568e1bf0b61509341e755a7b2a99c6fb7a84cea520657f"
_CATALOG_SHA = "837010c1a67a7a9252317f4b2e9b8f08b29f39f431cc8e45cfcc5eb6c94a1329"
_LIMIT = 4 * 1024 * 1024
_WORKER_TIMEOUT = 300
_STATE_FIELDS = {
    "job_type", "hardware_table", "placement_config", "well_geometry",
    "mud_density", "well_data", "fluids_config", "fluid_data",
    "formation_pressure_config", PORE_FIELD, FRAC_FIELD,
}


class AGCOError(ValueError):
    """Typed boundary failure, with no placement or result attached."""

    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def runtime_identity():
    manifest = (_PACKAGE / "SHA256_MANIFEST.txt").read_bytes()
    if _sha(manifest) != _MANIFEST_SHA:
        raise AGCOError("RUNTIME_INTEGRITY", "AGCO manifest identity changed.")
    entries = dict((name, digest) for digest, name in
                   (line.split() for line in manifest.decode().splitlines()))
    if set(entries) != {p.name for p in _PACKAGE.glob("*.py")}:
        raise AGCOError("RUNTIME_INTEGRITY", "AGCO runtime source membership changed.")
    for name, digest in entries.items():
        path = _PACKAGE / name
        if path.is_symlink() or _sha(path.read_bytes()) != digest:
            raise AGCOError("RUNTIME_INTEGRITY", f"AGCO source identity changed: {name}")
    if _sha(adapter.CATALOG_PATH.read_bytes()) != _CATALOG_SHA:
        raise AGCOError("RUNTIME_INTEGRITY", "AGCO catalog identity changed.")
    live_sources = ("centralizer_adapter.py", "centralizer_optimizer_engine.py",
                    "cement_chart_model.py", "installed_geometry.py", "well_profile.py",
                    "engineering_tools.py", "placement.py", "project_state.py",
                    "materials_db.py", "rheology.py")
    source_hashes = {name: _sha((_ROOT / name).read_bytes()) for name in live_sources}
    return _sha(_bytes([_MANIFEST_SHA, _CATALOG_SHA, source_hashes,
                        _sha(Path(__file__).read_bytes())]))


def _frame_payload(frame):
    if not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique:
        raise AGCOError("INVALID_INPUT", "AGCO requires an unambiguous measured table.")
    return {"columns": frame.columns.tolist(), "dtypes": [str(t) for t in frame.dtypes],
            "data": frame.astype(object).where(frame.notna(), None).values.tolist()}


def _frame(value):
    columns, types = value["columns"], value["dtypes"]
    if len(set(columns)) != len(columns) or len(columns) != len(types):
        raise AGCOError("INVALID_INPUT", "Invalid measured table transport.")
    return pd.DataFrame(value["data"], columns=columns).astype(dict(zip(columns, types)))


def _snapshot(state):
    data = {k: state[k] for k in _STATE_FIELDS if k in state}
    data["hardware_table"] = _frame_payload(state.get("hardware_table"))
    data["well_geometry"] = dict(state.get("well_geometry", {}))
    if "survey" in data["well_geometry"]:
        data["well_geometry"]["survey"] = _frame_payload(data["well_geometry"]["survey"])
    if "well_data" in data:
        data["well_data"] = {k: v for k, v in data["well_data"].items()
                             if k in {"mud_density", PORE_FIELD, FRAC_FIELD}}
    for field in ("fluids_config", "fluid_data"):
        if field in data:
            # Only the native static snapshot's consumed stage values travel.
            rows = data[field]["params"] if field == "fluids_config" else data[field]
            if isinstance(rows, dict):
                rows = {k: {f: row[f] for f in ("volume", "density") if f in row}
                        if isinstance(row, dict) else row for k, row in rows.items()}
                data[field] = ({"active": data[field]["active"], "params": rows}
                               if field == "fluids_config" else rows)
    # Detach the engineering snapshot before invoking either derivation.
    return json.loads(_bytes(data))


def _restore(data):
    state = dict(data)
    if set(state) - _STATE_FIELDS:
        raise AGCOError("INVALID_INPUT", "Invalid AGCO measured-state fields.")
    state["hardware_table"] = _frame(data["hardware_table"])
    state["well_geometry"] = dict(data["well_geometry"])
    if "survey" in state["well_geometry"]:
        state["well_geometry"]["survey"] = _frame(state["well_geometry"]["survey"])
    return state


def _derive(state, plan, custom_records):
    """Construct exact seed zones and independently bind their actual source rows."""
    if not isinstance(plan, dict) or set(plan) != {"mode", "regions"} or plan["mode"] not in ("single", "dual"):
        raise AGCOError("INVALID_INPUT", "Select Single or Dual AGCO.")
    geometry = adapter.to_engine_geometry(state)
    if geometry is None:
        raise AGCOError("NOT_APPLICABLE", "AGCO is not applicable to this job.")
    wb = geometry["wellbore"]
    top, seam, shoe = (wb[k] for k in ("string_top", "prev_shoe_depth", "string_shoe"))
    edges = [top, seam, shoe] if top < seam < shoe else [top, shoe]
    bounds = list(zip(edges, edges[1:]))
    mode = plan["mode"]
    if mode == "dual" and len(bounds) != 2:
        raise AGCOError("INVALID_INPUT", "Dual requires genuine cased and open-hole regions.")
    selections = plan["regions"]
    if not isinstance(selections, list) or len(selections) != (1 if mode == "single" else 2):
        raise AGCOError("INVALID_INPUT", "Select one product and target for each required entry.")
    adapter.validate_custom_products(custom_records)
    products = adapter.load_official_catalog()
    customs = {p["custom_id"]: p for p in custom_records}
    official = {row["nr"]: row for row in adapter.filter_official_products(
        products, geometry["casing"]["od"] / adapter.INCH_TO_M)}
    od = geometry["casing"]["od"] / adapter.INCH_TO_M
    regions, rows, zones = [], [], []
    for i, (start, end) in enumerate(bounds):
        selected = selections[0 if mode == "single" else i]
        if (not isinstance(selected, dict) or set(selected) != {"product", "target"}
                or not isinstance(selected["product"], dict)):
            raise AGCOError("INVALID_INPUT", "Malformed AGCO selection.")
        ref = selected["product"]
        source = ref.get("source")
        nr = cid = None
        if source == "official" and set(ref) == {"source", "nr"} and type(ref["nr"]) is int:
            nr = ref["nr"]
            row = official.get(nr)
            name = f"OFFICIAL-CENT-{nr}"
        elif source == "custom" and set(ref) == {"source", "custom_product_id"} and isinstance(ref["custom_product_id"], str):
            cid = ref["custom_product_id"]
            row = customs.get(cid)
            name = f"CUSTOM-CENT-{cid}"
            if row and abs(adapter._positive_pipe_size(row["pipe_size_in"]) - od) > 1e-9:
                row = None
        else:
            raise AGCOError("INVALID_INPUT", "Malformed AGCO product identity.")
        target = adapter._number(selected["target"], "AGCO target")
        if row is None or not 0 < target <= 1:
            raise AGCOError("INVALID_INPUT", "Select a compatible product and a target in (0, 1].")
        regions.append({"region_index": i, "top_md": start, "bottom_md": end,
                        "product": ref, "target": target})
        rows.append({"engine_name": name, "row_digest": _sha(json.dumps(
            row, sort_keys=True, allow_nan=False).encode())})
        zones.append({"top_md": start, "bottom_md": end, "density": "1/4",
                      "target_standoff_pct": target * 100, "product_nr": nr, "custom_product_id": cid})
    payload = adapter.build_static_payload(state, zones, products, custom_products=custom_records)
    descriptor = {"schema": "agco-native-plan-v1", "domain": [top, shoe], "mode": mode,
                  "job_type": payload["job_type"], "mud_density": payload["fluids"]["mud_density"],
                  "regions": regions, "product_records": rows}
    descriptor["case_id"] = _sha(_bytes(descriptor))
    return descriptor, payload


def _request(state, plan, custom_records):
    snapshot = _snapshot(state)
    descriptor, payload = _derive(state, plan, custom_records)
    native = {"state": snapshot, "plan": plan, "custom_products": list(custom_records)}
    return {"invocation": uuid4().hex, "native": native, "runtime": runtime_identity(),
            "binding": _sha(_bytes([descriptor, payload]))}


def run_optimize(state, plan, *, custom_products=(), cancelled=None):
    """Evaluate one request. Targets are fractions and product references are typed."""
    try:
        request = _request(state, plan, custom_products)
    except AGCOError:
        raise
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise AGCOError("INVALID_INPUT", str(exc)) from exc
    except OSError as exc:
        raise AGCOError("RUNTIME_FAILURE", "Could not read the AGCO runtime.") from exc
    encoded = _bytes(request)
    if len(encoded) > _LIMIT:
        raise AGCOError("INVALID_INPUT", "AGCO measured input exceeds its transport bound.")
    # Avoid loading stale bytecode after verifying the worker's source package.
    cache_prefix = _ROOT / ".agco-unused-cache" / request["invocation"]
    command = [sys.executable, "-E", "-s", "-B", "-X", f"pycache_prefix={cache_prefix}",
               "-m", "agco_runtime"]
    deadline = time.monotonic() + _WORKER_TIMEOUT
    try:
        with subprocess.Popen(command, cwd=_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as worker:
            try:
                while True:
                    if cancelled is not None and cancelled():
                        raise AGCOError("CANCELLED", "AGCO calculation was cancelled.")
                    if time.monotonic() >= deadline:
                        raise AGCOError("RUNTIME_FAILURE", "AGCO worker exceeded its execution limit.")
                    try:
                        output, _ = worker.communicate(encoded, timeout=0.25)
                        break
                    except subprocess.TimeoutExpired:
                        encoded = None
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.communicate()
    except OSError as exc:
        raise AGCOError("RUNTIME_FAILURE", "Could not start the AGCO worker.") from exc
    if cancelled is not None and cancelled():
        raise AGCOError("CANCELLED", "AGCO calculation was cancelled.")
    if worker.returncode or len(output) > _LIMIT:
        raise AGCOError("RUNTIME_FAILURE", "AGCO worker did not return a bounded result.")
    try:
        reply = json.loads(output)
        if any(reply[key] != request[key] for key in ("invocation", "runtime", "binding")):
            raise ValueError("foreign worker reply")
        if "error" in reply:
            raise AGCOError(reply["error"], reply["message"])
        result = reply["result"]
        if result["status"] not in ("ACHIEVED", "TARGET_NOT_ACHIEVED", "NO_ELIGIBLE_DIAGNOSTIC"):
            raise ValueError("unknown worker result")
    except AGCOError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise AGCOError("RUNTIME_FAILURE", "Invalid AGCO worker response.") from exc
    try:
        current = _request(state, plan, custom_products)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise AGCOError("STALE_INPUT", "AGCO measured inputs changed while calculating.") from exc
    if current["binding"] != request["binding"] or current["runtime"] != request["runtime"]:
        raise AGCOError("STALE_INPUT", "AGCO measured inputs changed while calculating.")
    return {**result, "source_identity": reply["binding"], "runtime_identity": reply["runtime"]}


def _replay(ctx, payload, plan, zones, density, label, replay_lane="certification"):
    from agco_r7 import r2a_common as common, r6g_region_lane as lane

    mds, _ = common.place_zones(payload, zones, density=density)
    mds = sorted(mds, reverse=True)
    outcome = lane.plan_bind_and_verify(
        ctx, payload, zones, mds, lane.resolved_pairs_for(mds, plan), density=density,
        label=label, lane=replay_lane, plan=plan)
    if outcome.get("status") != "ADMITTED":
        raise AGCOError("VERIFICATION_FAILURE", "AGCO fresh whole-string replay was refused.")
    verified = lane.verify_plan_receipt(
        outcome["receipt"], ctx, plan, payload=payload, result=outcome["raw"],
        zones=zones, density=density, mds=mds, common=outcome["common"])
    if not verified["full_result_verified"]:
        raise AGCOError("VERIFICATION_FAILURE", f"AGCO replay did not verify: {verified['problems']}")
    return outcome, verified, mds


def _run_plan(ctx, payload, plan, state):
    from agco_r7 import r3_search, r4_pools, r6e_exact_lookup, r6g_completion, r6g_diagnostic
    from agco_r7 import r6g_region_lane as lane

    with lane.PlanRunScope(r3_search, plan):
        try:
            r6e_exact_lookup.apply(lane.eng)
            pool = r4_pools.mechanics_pool(ctx, payload, max_points=8)
            seam = r6g_completion.run_bounded_search(
                ctx, payload, plan=plan, optional_pool=pool, max_evals=250,
                label="AGCO", feature_seeds=True, seed_vectors=None, staged_allocation=False,
                native_baseline=True, native_state_ref=state, case_ref=json.loads(ctx.case_bytes))
            run = seam["run"]
            if any(row["status"] in ("EVALUATOR_FAILURE", "EVALUATOR_RESULT_INVALID")
                   for row in run.seen.values()):
                raise AGCOError("RUNTIME_FAILURE", "AGCO encountered a failed mechanical evaluation.")
            native = seam["res"]["native_baseline"]
            comparator = {"status": native["status"], "reason": native.get("why")}
            if native["status"] in ("no_comparator_state_mismatch", "no_comparator_unavailable_state"):
                raise AGCOError("VERIFICATION_FAILURE", "AGCO native comparator state did not match.")
            bound = lane.PlanCertContext.from_context(ctx, plan)
            if native["status"] == "feasible_comparator":
                native_out, _, native_mds = _replay(
                    bound, payload, plan, native["zones"], native["density_vector"], "AGCO:comparator_replay")
                if not native_out["common"]["feasible"] or len(native_mds) != native["supports"]:
                    raise AGCOError("VERIFICATION_FAILURE", "AGCO native incumbent did not replay.")
                comparator["supports"] = len(native_mds)
            if run.incumbent:
                zones, density = (run.incumbent[k] for k in ("zones", "density_vector"))
                out, _, mds = _replay(bound, payload, plan, zones, density, "AGCO:final_replay")
                if (not out["common"]["feasible"] or len(mds) != run.incumbent["supports"]
                        or out["receipt"]["result_digest"] != run.incumbent["raw"]["receipt"]["result_digest"]
                        or len(mds) > comparator.get("supports", len(mds))):
                    raise AGCOError("VERIFICATION_FAILURE", "AGCO incumbent failed its fresh replay.")
                return {"status": "ACHIEVED", "comparator": comparator, "zones": zones,
                        "density_vector": density, "profile": out["raw"],
                        "region_rows": out["common"]["rows"],
                        "per_md_product": lane.resolved_pairs_for(mds, plan)}
            best = r6g_diagnostic.best_candidate(run, list(ctx.required_regions), list(plan.targets()))
            if best is None:
                return {"status": "NO_ELIGIBLE_DIAGNOSTIC", "comparator": comparator}
            out, verified, _ = _replay(bound, payload, plan, best["zones"], best["dvec"], "AGCO:diagnostic_replay")
            diagnostic = r6g_diagnostic.diagnostic_record(
                seam["handle_id"], replay_outcome=out, replay_handle_id=verified["verification_handle"],
                run=run)["r6f_diagnostic"]
            if diagnostic["classification"] != "TARGET_NOT_ACHIEVED" or not diagnostic["consumption"]["ok"]:
                raise AGCOError("VERIFICATION_FAILURE", "AGCO bounded miss did not verify.")
            return {"status": "TARGET_NOT_ACHIEVED", "comparator": comparator, "diagnostic": diagnostic}
        finally:
            r6e_exact_lookup.revert(lane.eng)


def _calculate(request):
    if request["runtime"] != runtime_identity():
        raise AGCOError("RUNTIME_INTEGRITY", "AGCO parent and worker identities differ.")
    from agco_r7 import r2a_contract as contract, r6g_region_lane as lane

    native = request["native"]
    state = _restore(native["state"])
    plan_draft, customs = native["plan"], native["custom_products"]

    def derive():
        return _derive(state, plan_draft, customs)

    descriptor, payload = derive()
    if request["binding"] != _sha(_bytes([descriptor, payload])):
        raise AGCOError("STALE_INPUT", "AGCO worker payload does not match the admitted input.")
    ctx = contract.finalize_contract(descriptor, payload, contract.contract_spec(descriptor),
                                     native_derivation=derive)
    plan = lane.validate_region_plan(
        {"schema": lane.PLAN_SCHEMA, "mode": descriptor["mode"], "regions": descriptor["regions"],
         "product_records": descriptor["product_records"], "custom_records": customs}, ctx, payload)
    return _run_plan(ctx, payload, plan, state)


def _serve():
    encoded = sys.stdin.buffer.read(_LIMIT + 1)
    if len(encoded) > _LIMIT:
        raise AGCOError("INVALID_INPUT", "AGCO measured input exceeds its transport bound.")
    request = json.loads(encoded)
    reply = {k: request[k] for k in ("invocation", "runtime", "binding")}
    try:
        reply["result"] = _calculate(request)
    except AGCOError as exc:
        reply.update(error=exc.code, message=str(exc))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        reply.update(error="RUNTIME_FAILURE", message=str(exc))
    encoded = _bytes(reply)
    if len(encoded) > _LIMIT:
        raise AGCOError("RUNTIME_FAILURE", "AGCO result exceeds its transport bound.")
    sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    _serve()
