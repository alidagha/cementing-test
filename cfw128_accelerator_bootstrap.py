"""Process-fixed, default-enabled CFW07E binding; no simulation, UI or persistent state.

Reads pinned sources and installed versions once. Owns only the two event-vertical
kernel bindings. Normal module import serializes supported adapter startup.
"""
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
from importlib.util import find_spec
from importlib.metadata import version as distribution_version
import json
import os
import platform
import struct
import sys

ROOT = Path(__file__).resolve().parent
FLAG = 'CFW128_ACCELERATED_RUNTIME'
PINS = {
 'DOC58_SI_CANDIDATE_03_TF2R_ER03.py': '79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f',
 'DOC58_G2D1_DIR_SCRATCH_01_ER03.py': '2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61',
 'cfw128_er03_event_aligned_vertical.py': '0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993',
 'cfw128_er03_event_aligned_directional.py': 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f',
 'cfw128_hb03t_frozen.py': 'e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f',
}
CANDIDATE_SHA = '51f2d101867f7f3276a20abbc56a67a94d9686c3a83b26f4cc67bea53424cc1b'
KERNELS = ('_pipe_stage1', '_pipe_terms', '_slot_stage1', '_slot_terms')
QUALIFIED = ('3.12.16', '2.1.3', '0.61.2', '0.44.0')


class IntegrityFailure(RuntimeError):
    """Invalid source, binding or process policy; never an availability fallback."""


@dataclass(frozen=True)
class Runtime:
    mode: str
    flag: str
    fingerprint: str
    diagnostic: str
    versions: tuple
    originals: tuple
    bound: tuple
    engine: object
    candidate: object = None
    dispatchers: tuple = ()
    setter: object = None


def _check_module(module, name):
    path = Path(module.__file__).resolve()
    if path != ROOT / name or sha256(path.read_bytes()).hexdigest() != PINS[name]:
        raise IntegrityFailure('Loaded canonical engine differs: ' + name)


def _record(mode, flag, versions, original, engine, diagnostic='', candidate=None, dispatchers=(), setter=None):
    facts = ('CFW09_RUNTIME_V1', mode, CANDIDATE_SHA if flag == '1' else '', versions,
             platform.system(), platform.machine(), 'WHEEL_PROVENANCE_NOT_VERIFIED')
    fingerprint = sha256(json.dumps(facts, separators=(',', ':')).encode()).hexdigest()
    bound = original if candidate is None else (candidate._hb_q_pipe_p2, candidate._hb_q_slot_p2)
    return Runtime(mode, flag, fingerprint, diagnostic, versions, original, bound, engine,
                   candidate, dispatchers, setter)


def _initialize():
    existing = globals().get('_RECORD')
    if existing is not None:
        return _validate(existing)
    flag = os.environ.get(FLAG, '1')
    if flag not in ('0', '1'):
        raise ValueError(FLAG + ' must be 0 or 1')
    for name, digest in PINS.items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise IntegrityFailure('Frozen source mismatch: ' + name)
    import cfw128_er03_event_aligned_vertical as engine
    import cfw128_er03_event_aligned_directional as directional
    # The adapter's ordinary imports load all five authorities before this hook.
    # Standalone startup probes verify canonical resolution for not-yet-loaded modules.
    for name in PINS:
        module = sys.modules.get(name[:-3])
        if module is not None:
            _check_module(module, name)
        elif Path(find_spec(name[:-3]).origin).resolve() != ROOT / name:
            raise IntegrityFailure('Canonical source resolution differs: ' + name)
    original = (engine._hb_q_pipe, engine._hb_q_slot)
    for fn, name in zip(original, ('_hb_q_pipe', '_hb_q_slot')):
        if (fn.__globals__ is not engine.__dict__ or fn.__module__ != engine.__name__
                or fn.__code__.co_name != name or Path(fn.__code__.co_filename).resolve() != Path(engine.__file__).resolve()):
            raise IntegrityFailure('Pristine callable role/origin mismatch: ' + name)
    if directional.fric_col_pa.__globals__ is not engine.__dict__:
        raise IntegrityFailure('Directional hydraulic helpers do not resolve the canonical engine')
    if flag == '0':
        return _record('OFF', flag, (), original, engine)
    path = ROOT / 'p2_kernels_cfw07e.py'
    if sha256(path.read_bytes()).hexdigest() != CANDIDATE_SHA:
        raise IntegrityFailure('Candidate bytes differ; fallback forbidden')
    # Only genuinely absent top-level packages are diagnosed unavailability.
    for name in ('numba', 'llvmlite'):
        if find_spec(name) is None:
            return _record('FALLBACK', flag, (), original, engine, 'Missing package: ' + name)
    # Diagnose known incompatibility before importing a JIT package that may
    # reject that stack. Package metadata is version evidence, not wheel trust.
    import numpy
    versions = (platform.python_version(), numpy.__version__,
                distribution_version('numba'), distribution_version('llvmlite'))
    if versions != QUALIFIED:
        return _record('FALLBACK', flag, versions, original, engine, 'Unqualified dependency versions')
    import numba
    import llvmlite
    if (numba.__version__, llvmlite.__version__) != versions[2:]:
        raise IntegrityFailure('Loaded dependency versions disagree with installed metadata')
    if numba.config.DISABLE_JIT:
        return _record('FALLBACK', flag, versions, original, engine, 'Numba JIT is disabled')
    import p2_kernels_cfw07e as candidate
    if Path(candidate.__file__).resolve() != path or sha256(path.read_bytes()).hexdigest() != CANDIDATE_SHA:
        raise IntegrityFailure('Loaded candidate differs from the verified source')
    old_oracles = (candidate._ORACLE_PIPE, candidate._ORACLE_SLOT)
    old_setter = candidate.set_oracle
    for function, name in ((candidate._hb_q_pipe_p2, '_hb_q_pipe_p2'),
                           (candidate._hb_q_slot_p2, '_hb_q_slot_p2'),
                           (old_setter, 'set_oracle')):
        if (function.__globals__ is not candidate.__dict__ or function.__code__.co_name != name
                or Path(function.__code__.co_filename).resolve() != path):
            raise IntegrityFailure('Candidate callable role/origin mismatch: ' + name)
    if old_oracles != (None, None) and any(a is not b for a,b in zip(old_oracles, original)):
        raise IntegrityFailure('Candidate already has foreign oracle roles')
    try:
        candidate.set_oracle(*original)
        for fast, pristine, args in (
                (candidate._hb_q_pipe_p2, original[0], (1., 1., 1., 1., .1, 120)),
                (candidate._hb_q_slot_p2, original[1], (1., 1., 1., 1., 1., .1, 120))):
            if struct.pack('d', fast(*args)) != struct.pack('d', pristine(*args)):
                raise IntegrityFailure('Warmup is not bitwise pristine')
        dispatchers = tuple(getattr(candidate, name) for name in KERNELS)
        if not all(isinstance(fn, numba.core.registry.CPUDispatcher) and fn.nopython_signatures
                   for fn in dispatchers):
            raise IntegrityFailure('All four genuine nopython dispatchers required')
        def sealed(*args, **kwargs):
            raise IntegrityFailure('Oracle setter sealed after startup')
        candidate.set_oracle = sealed
        engine._hb_q_pipe, engine._hb_q_slot = candidate._hb_q_pipe_p2, candidate._hb_q_slot_p2
        result = _record('ON', flag, versions, original, engine, candidate=candidate,
                         dispatchers=dispatchers, setter=sealed)
        _validate(result)
        return result  # Module-level assignment commits only after this returns.
    except BaseException:
        engine._hb_q_pipe, engine._hb_q_slot = original
        candidate._ORACLE_PIPE, candidate._ORACLE_SLOT = old_oracles
        candidate.set_oracle = old_setter
        raise


def _validate(record):
    if os.environ.get(FLAG, '1') != record.flag:
        raise IntegrityFailure('Nonidentical runtime reinitialization refused')
    if any(a is not b for a,b in zip((record.engine._hb_q_pipe, record.engine._hb_q_slot), record.bound)):
        raise IntegrityFailure('Runtime binding drift')
    c = record.candidate
    if c is not None:
        if (c._ORACLE_PIPE is not record.originals[0] or c._ORACLE_SLOT is not record.originals[1]
                or c.set_oracle is not record.setter
                or any(getattr(c,n) is not d for n,d in zip(KERNELS,record.dispatchers))):
            raise IntegrityFailure('Candidate oracle/dispatcher/seal drift')
    return record


_RECORD = _initialize()


def current_runtime():
    """All producer/signature/consumer requests validate the committed runtime."""
    return _validate(_RECORD)
