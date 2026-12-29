"""Exact approved HPNA03C inverse; historical fixed reference hashes remain intact."""
from hashlib import sha256

CHANGES = {'cfw128_er03_event_aligned_vertical.py': ('0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993', [(b'"""\n\nimport math\nimport os\nimport sys\nfrom collections import OrderedDict\n', b'"""\n\nimport math\nfrom cfw128_method_context import current_method_context\nimport os\nimport sys\nfrom collections import OrderedDict\n'), (b'            c += w\n\n    def spans(self, v0: float, v1: float, from_bottom: bool = True):\n        """Intersect the cumulative volume interval [v0, v1] with the\n        section windows -> ((sec, vol_in_sec), ...) in measurement order."""\n        if v1 <= v0:\n', b'            c += w\n\n    def spans(self, v0: float, v1: float, from_bottom: bool = True):\n        context = current_method_context()\n        if context is None or context.route == \'frozen\':\n            return Channel._spans_frozen(self, v0, v1, from_bottom)\n        return context.spans(self, v0, v1, from_bottom)\n\n    def _spans_frozen(self, v0: float, v1: float, from_bottom: bool = True):\n        """Intersect the cumulative volume interval [v0, v1] with the\n        section windows -> ((sec, vol_in_sec), ...) in measurement order."""\n        if v1 <= v0:\n'), (b'\n\ndef _seg_fdm(remr, n_eff):\n    """TF-02: Dodge-Metzner (1959) Fanning friction factor from the implicit\n    correlation  1/sqrt(f) = (4/n^0.75) log10(Re_MR f^(1-n/2)) - 0.4/n^1.2,\n    solved with the engine\'s own frozen damped fixed-point schedule (the\n', b'\n\ndef _seg_fdm(remr, n_eff):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_fdm_frozen(remr, n_eff)\n    return context.seg_fdm(remr, n_eff)\n\ndef _seg_fdm_frozen(remr, n_eff):\n    """TF-02: Dodge-Metzner (1959) Fanning friction factor from the implicit\n    correlation  1/sqrt(f) = (4/n^0.75) log10(Re_MR f^(1-n/2)) - 0.4/n^1.2,\n    solved with the engine\'s own frozen damped fixed-point schedule (the\n'), (b'\n\ndef _seg_cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    """The laminar(x LAM_ALPHA)/Dodge-Metzner turbulent crossing inside the\n    window (the DLL\'s implicit psi-root reduced to the module\'s own\n    curves; TF-02: re-anchored to the same DM map as the upper edge)."""\n', b'\n\ndef _seg_cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_cross_re_frozen(fl, kind, dims, n, K, ty, lo, hi, q_hint)\n    return context.cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint)\n\ndef _seg_cross_re_frozen(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    """The laminar(x LAM_ALPHA)/Dodge-Metzner turbulent crossing inside the\n    window (the DLL\'s implicit psi-root reduced to the module\'s own\n    curves; TF-02: re-anchored to the same DM map as the upper edge)."""\n'), (b'\n\ndef _hb_solve_G(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    """Invert q(G) by bisection (TEST-1 schedule, N=120)."""\n    glo = (2.0 * ty / (dims[0] if kind == \'slot\' else 2.0 * dims[0])) \\\n        if ty > 0 else 1e-9\n', b'\n\ndef _hb_solve_G(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _hb_solve_G_frozen(kind, q, dims, n, K, ty, N=N, fluid=fluid)\n    return context.solve(kind, q, dims, n, K, ty, N=N, fluid=fluid)\n\ndef _hb_solve_G_frozen(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    """Invert q(G) by bisection (TEST-1 schedule, N=120)."""\n    glo = (2.0 * ty / (dims[0] if kind == \'slot\' else 2.0 * dims[0])) \\\n        if ty > 0 else 1e-9\n'), (b'    capped memory; eviction is result-neutral because _hb_solve_G is\n    a pure function of the key.  The cache lives and dies with the\n    fluid -> no cross-job state can leak (v1.2.5 HB3 retained)."""\n    key = (kind, q, dims[0], dims[1] if len(dims) > 1 else 0.0,\n           n, K, ty, fl._rho)\n    try:\n', b'    capped memory; eviction is result-neutral because _hb_solve_G is\n    a pure function of the key.  The cache lives and dies with the\n    fluid -> no cross-job state can leak (v1.2.5 HB3 retained)."""\n    context = current_method_context()\n    if context is not None and context.route != \'frozen\':\n        return context.hb_G_cached(fl, kind, dims, q, n, K, ty)\n    key = (kind, q, dims[0], dims[1] if len(dims) > 1 else 0.0,\n           n, K, ty, fl._rho)\n    try:\n'), (b'\n\ndef _seg_cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint):\n    """v1.4.2 slot window fallback: the scheduled-laminar / Dodge-Metzner\n    crossing root inside the window (inverted-edges case; TF-02: the\n    turbulent side carries the same re-anchored DM map).  The laminar\n', b'\n\ndef _seg_cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_cross_re_scheduled_frozen(fl, dims, n, K, ty, lo, hi, q_hint)\n    return context.cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint)\n\ndef _seg_cross_re_scheduled_frozen(fl, dims, n, K, ty, lo, hi, q_hint):\n    """v1.4.2 slot window fallback: the scheduled-laminar / Dodge-Metzner\n    crossing root inside the window (inverted-edges case; TF-02: the\n    turbulent side carries the same re-anchored DM map).  The laminar\n'), (b'\n\ndef fric_col_pa(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    """Column friction (Pa) \xe2\x80\x94 capacity scalar (legacy, geom dims) or a\n    D11 Channel (per-section dims).  lam_alpha: v1.2.7 laminar\n', b'\n\ndef fric_col_pa(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _fric_col_pa_frozen(col, v_or_chan, q_m3s, fluids, geom, is_pipe, lam_alpha)\n    return context.fric_col(col, v_or_chan, q_m3s, fluids, geom, is_pipe, lam_alpha)\n\ndef _fric_col_pa_frozen(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    """Column friction (Pa) \xe2\x80\x94 capacity scalar (legacy, geom dims) or a\n    D11 Channel (per-section dims).  lam_alpha: v1.2.7 laminar\n')]), 'cfw128_er03_numeric_adapter.py': ('82d0c873a7d77f7cab6e126817fad440e806259ca731222d309aac5d17f650b9', [(b"from well_profile import tvd_at_md\nfrom fluids_charts_module_v1_4_2 import JobChartsSpec, autoscale_x, autoscale_y, render_three_charts\n\nfrom cfw128_accelerator_bootstrap import current_runtime\n\nVERTICAL_SHA256='79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f'\nDIRECTIONAL_SHA256='2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61'\nEVENT_SHA256=('0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993', 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f')\nHB_SHA256='e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f'\n\n\n", b"from well_profile import tvd_at_md\nfrom fluids_charts_module_v1_4_2 import JobChartsSpec, autoscale_x, autoscale_y, render_three_charts\n\nfrom contextlib import contextmanager\nfrom cfw128_method_context import _REFERENCE_METHOD\n\ndef current_runtime():\n    if _REFERENCE_METHOD.get():\n        from cfw128_accelerator_bootstrap import current_runtime as reference_runtime\n        return reference_runtime()\n    from cfw128_r4a_integration import runtime\n    return runtime()\n\n\nVERTICAL_SHA256='79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f'\nDIRECTIONAL_SHA256='2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61'\nEVENT_SHA256=('3acde1af8106d1d8fb4f74a684e161c844e5a2af7f47328afb71c8dc05b225ad', 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f')\nHB_SHA256='e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f'\n\n\n"), (b"\nAPP_PREDICTION = 'CFW128_APP_DESIGN_PREDICTION_V1'\n_PREDICTION_KEY = secrets.token_bytes(32)\n\n\n@dataclass(frozen=True, slots=True)\n", b"\nAPP_PREDICTION = 'CFW128_APP_DESIGN_PREDICTION_V1'\n_PREDICTION_KEY = secrets.token_bytes(32)\n_METHOD_KEY = secrets.token_bytes(32)\n\n\n@dataclass(frozen=True, slots=True)\n"), (b'    """Transient numerical result bound to one canonical source and App session."""\n    app_signature: str = field(kw_only=True)\n    seal: str = field(kw_only=True, repr=False, default=\'\')\n    evidence_class: str = field(default=APP_PREDICTION, init=False)\n\n    @property\n', b'    """Transient numerical result bound to one canonical source and App session."""\n    app_signature: str = field(kw_only=True)\n    seal: str = field(kw_only=True, repr=False, default=\'\')\n    method: tuple | None = field(kw_only=True, default=None)\n    evidence_class: str = field(default=APP_PREDICTION, init=False)\n\n    @property\n'), (b"def _prediction_seal(receipt):\n    # Process-local integrity for solver output. No key, report, or receipt is\n    # loaded from a saved project. This is not field or external authentication.\n    token = fingerprint(tuple(_primitive(getattr(receipt, f.name)) for f in fields(receipt) if f.name != 'seal'))\n    return hmac.digest(_PREDICTION_KEY, token.encode(), 'sha256').hex()\n\n\n", b"def _prediction_seal(receipt):\n    # Process-local integrity for solver output. No key, report, or receipt is\n    # loaded from a saved project. This is not field or external authentication.\n    token = fingerprint(tuple(_primitive(getattr(receipt, f.name)) for f in fields(receipt) if f.name != 'seal' and not (f.name == 'method' and receipt.method is None)))\n    return hmac.digest(_PREDICTION_KEY, token.encode(), 'sha256').hex()\n\n\n"), (b"    if tuple(sha256(Path(path).read_bytes()).hexdigest() for path in sources) != (\n            VERTICAL_SHA256, DIRECTIONAL_SHA256, HB_SHA256, *EVENT_SHA256):\n        raise ValueError('CFW128 frozen source identity differs from its pinned bytes.')\n    result = _run_numeric(state, expected_app_source_sha, boundary, engine,\n                          'event_aligned', None, app_signature=signature)\n    result = replace(result, seal=_prediction_seal(result))\n    validate_app_prediction(state, result, expected_app_source_sha=expected_app_source_sha,\n                            session_scope=session_scope)\n", b"    if tuple(sha256(Path(path).read_bytes()).hexdigest() for path in sources) != (\n            VERTICAL_SHA256, DIRECTIONAL_SHA256, HB_SHA256, *EVENT_SHA256):\n        raise ValueError('CFW128 frozen source identity differs from its pinned bytes.')\n    if _REFERENCE_METHOD.get():\n        result = _run_numeric(state, expected_app_source_sha, boundary, engine,\n                              'event_aligned', None, app_signature=signature)\n    else:\n        from cfw128_method_context import method_context\n        from cfw128_r4a_integration import RunContext, qualify_runtime, POLICY\n        runtime = qualify_runtime()\n        snapshot = deepcopy(state)\n        with method_context(RunContext('r4a')):\n            result = _run_numeric(snapshot, expected_app_source_sha, boundary, engine,\n                                  'event_aligned', None, app_signature=signature)\n        if signature != app_prediction_signature(state, expected_app_source_sha=expected_app_source_sha,\n                                                 session_scope=session_scope):\n            raise ValueError('CFW128 source changed during R4A execution')\n        result = replace(result, method=(POLICY, 'R4A_COMPILED', runtime.fingerprint,\n                         signature, expected_app_source_sha, session_scope,\n                         fingerprint(_primitive(result))))\n        proof = hmac.digest(_METHOD_KEY, fingerprint(result.method).encode(), 'sha256').hex()\n        result = replace(result, method=(*result.method, proof))\n    result = replace(result, seal=_prediction_seal(result))\n    validate_app_prediction(state, result, expected_app_source_sha=expected_app_source_sha,\n                            session_scope=session_scope)\n"), (b"                                         session_scope=session_scope)\n    if receipt.app_source_sha != expected_app_source_sha or receipt.app_signature != signature:\n        raise ValueError('CFW128 prediction belongs to a different or stale App source/session.')\n    if type(receipt.seal) is not str or not hmac.compare_digest(receipt.seal, _prediction_seal(receipt)):\n        raise ValueError('CFW128 prediction solver output identity differs.')\n    _validate_numeric_series(receipt)\n", b"                                         session_scope=session_scope)\n    if receipt.app_source_sha != expected_app_source_sha or receipt.app_signature != signature:\n        raise ValueError('CFW128 prediction belongs to a different or stale App source/session.')\n    if not _REFERENCE_METHOD.get():\n        from cfw128_r4a_integration import POLICY\n        expected_method = (POLICY, 'R4A_COMPILED', current_runtime().fingerprint,\n                           signature, expected_app_source_sha, session_scope,\n                           fingerprint(_primitive(replace(receipt, method=None, seal=''))))\n        proof = hmac.digest(_METHOD_KEY, fingerprint(expected_method).encode(), 'sha256').hex()\n        expected_method = (*expected_method, proof)\n        if receipt.method != expected_method:\n            raise ValueError('R4A completed-method evidence differs')\n    if type(receipt.seal) is not str or not hmac.compare_digest(receipt.seal, _prediction_seal(receipt)):\n        raise ValueError('CFW128 prediction solver output identity differs.')\n    _validate_numeric_series(receipt)\n"), (b'        axis_x=axes[0],axis_y1=axes[1],axis_y2=axes[2],axis_y3=axes[3])\n    from chart_fonts import apply_arial\n    return apply_arial(render_three_charts(spec), dpi=200)\n', b'        axis_x=axes[0],axis_y1=axes[1],axis_y2=axes[2],axis_y3=axes[3])\n    from chart_fonts import apply_arial\n    return apply_arial(render_three_charts(spec), dpi=200)\n\n\ndef run_reference_app_prediction(state, *, expected_app_source_sha, session_scope):\n    token = _REFERENCE_METHOD.set(True)\n    try:\n        return run_app_prediction(state, expected_app_source_sha=expected_app_source_sha,\n                                  session_scope=session_scope)\n    finally:\n        _REFERENCE_METHOD.reset(token)\n\n\n@contextmanager\ndef reference_prediction_scope():\n    """Explicit detached historical qualification; never an operational selector."""\n    token = _REFERENCE_METHOD.set(True)\n    try:\n        yield\n    finally:\n        _REFERENCE_METHOD.reset(token)\n')]), 'cfw128_accelerator_bootstrap.py': ('397b49ca9d14a20e58e6f0224e9170acc6672e30580518eaee1fb9908b5a6747', [(b"PINS = {\n 'DOC58_SI_CANDIDATE_03_TF2R_ER03.py': '79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f',\n 'DOC58_G2D1_DIR_SCRATCH_01_ER03.py': '2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61',\n 'cfw128_er03_event_aligned_vertical.py': '0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993',\n 'cfw128_er03_event_aligned_directional.py': 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f',\n 'cfw128_hb03t_frozen.py': 'e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f',\n}\n", b"PINS = {\n 'DOC58_SI_CANDIDATE_03_TF2R_ER03.py': '79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f',\n 'DOC58_G2D1_DIR_SCRATCH_01_ER03.py': '2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61',\n 'cfw128_er03_event_aligned_vertical.py': '3acde1af8106d1d8fb4f74a684e161c844e5a2af7f47328afb71c8dc05b225ad',\n 'cfw128_er03_event_aligned_directional.py': 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f',\n 'cfw128_hb03t_frozen.py': 'e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f',\n}\n")]), 'pumping_simulation.py': ('0ad0dd115ae5dc04054f7d23d8bc50ee7243d370d2048a1e35f06253f607a790', [(b"\n\ndef _prediction_enabled(state):\n    # Live App default with an explicit internal rollback.\n    flag = os.environ.get('CFW128_DESIGN_PREDICTION', '1')\n    if flag not in ('0', '1'):\n        raise ValueError('CFW128_DESIGN_PREDICTION must be 0 or 1.')\n    if flag != '1':\n        return False\n    # Detached calculation and research snapshots retain their existing lane.\n    import streamlit as st\n    from streamlit.runtime.scriptrunner import get_script_run_ctx\n", b"\n\ndef _prediction_enabled(state):\n    # Only an explicit detached reference scope honors the historical rollback.\n    from cfw128_method_context import _REFERENCE_METHOD\n    if _REFERENCE_METHOD.get():\n        flag = os.environ.get('CFW128_DESIGN_PREDICTION', '1')\n        if flag not in ('0', '1'):\n            raise ValueError('Historical prediction flag must be 0 or 1')\n        if flag == '0':\n            return False\n    # Detached calculation and research snapshots retain their existing lane.\n    import streamlit as st\n    from streamlit.runtime.scriptrunner import get_script_run_ctx\n")]), 'phase_10_procedure.py': ('fff4d8396af9754cf05abf40e9301518b3729bddc07c5b368a5144c65b42ff48', [(b"    if not pumping_simulation._prediction_enabled(state):\n        return 'Running simulation (legacy)'\n    # Admission already established this process's runtime. Never bootstrap for UI.\n    runtime_module = sys.modules.get('cfw128_accelerator_bootstrap')\n    if runtime_module is None:\n        return 'Running CFW128 simulation'\n    runtime = runtime_module.current_runtime()\n    label = {'ON': 'Accelerated', 'OFF': 'Original', 'FALLBACK': 'Fallback'}[runtime.mode]\n    return 'Running CFW128 simulation \xe2\x80\x94 Runtime: ' + label\n\n\ndef _export_build_summary(signature):\n", b"    if not pumping_simulation._prediction_enabled(state):\n        return 'Running simulation (legacy)'\n    # Admission already established this process's runtime. Never bootstrap for UI.\n    from cfw128_method_context import _REFERENCE_METHOD\n    if _REFERENCE_METHOD.get():\n        from cfw128_accelerator_bootstrap import current_runtime\n        return 'Running reference simulation \xe2\x80\x94 Runtime: ' + {'ON':'Accelerated','OFF':'Original','FALLBACK':'Fallback'}[current_runtime().mode]\n    from cfw128_r4a_integration import runtime\n    return 'Running CFW128 simulation \xe2\x80\x94 Runtime: ' + runtime().mode\n\n\ndef _export_build_summary(signature):\n"), (b'\n\ndef render():\n    st.header("Phase X: Procedure & Export")\n    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get(\'job_type\')) is not None\n            and centralizer_applicable(st.session_state.get(\'job_type\'))):\n        st.session_state[\'_include_simulation_widget\'] = pumping_simulation.include_simulation(st.session_state)\n        selected = st.toggle(\'Include CFW128 simulation\', key=\'_include_simulation_widget\',\n                             on_change=_commit_simulation_selection)\n', b'\n\ndef render():\n    from cfw128_method_context import RuntimeUnavailable\n    st.header("Phase X: Procedure & Export")\n    unavailable = st.session_state.pop(\'_cfw128_runtime_unavailable\', None)\n    if (type(unavailable) is tuple and len(unavailable) == 2\n            and unavailable[0] == st.session_state.get(\'last_loaded_hash\')\n            and not pumping_simulation.include_simulation(st.session_state)):\n        st.warning(\'CFW128 simulation unavailable: \'+unavailable[1]+\n                   \'. Simulation disabled; build Word without simulation charts.\')\n    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get(\'job_type\')) is not None\n            and centralizer_applicable(st.session_state.get(\'job_type\'))):\n        from cfw128_method_context import _REFERENCE_METHOD\n        if pumping_simulation.include_simulation(st.session_state) and not _REFERENCE_METHOD.get():\n            from cfw128_r4a_integration import qualify_runtime\n            from cfw128_method_context import RuntimeUnavailable\n            try:\n                qualify_runtime()\n            except RuntimeUnavailable as exc:\n                st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False\n                invalidate_document(st.session_state)\n                st.session_state.pop(\'_export_ui_summary\', None)\n                st.warning(\'CFW128 simulation unavailable: \'+str(exc)+\n                           \'. Simulation has been disabled. Build Word without simulation charts.\')\n        st.session_state[\'_include_simulation_widget\'] = pumping_simulation.include_simulation(st.session_state)\n        selected = st.toggle(\'Include CFW128 simulation\', key=\'_include_simulation_widget\',\n                             on_change=_commit_simulation_selection)\n'), (b'                            "\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                            else "\xe2\x9c\x93 Document generated."}\n                        stage_view.empty()\n                except Exception as e:\n                    stage_view.empty()\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e} (Stage: {stage})")\n', b'                            "\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                            else "\xe2\x9c\x93 Document generated."}\n                        stage_view.empty()\n                except RuntimeUnavailable as e:\n                    stage_view.empty()\n                    st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False\n                    invalidate_document(st.session_state)\n                    st.session_state.pop(\'_export_ui_summary\', None)\n                    st.session_state[\'_cfw128_runtime_unavailable\'] = (st.session_state.get(\'last_loaded_hash\'), str(e))\n                    st.rerun()\n                except Exception as e:\n                    stage_view.empty()\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e} (Stage: {stage})")\n')])}

def original_source(source, filename):
    source = before_uat23_b3(source, filename)
    source = before_uat23_b2(source, filename)
    source = before_uat23_b1(source, filename)
    pin,pairs=CHANGES[filename]
    if sha256(source).hexdigest()==pin:
        return source
    for before,after in reversed(pairs):
        assert source.count(after)==1, filename
        source=source.replace(after,before,1)
    assert sha256(source).hexdigest()==pin, filename
    return source


def before_hpna03c(source, filename):
    source = before_uat23_b3(source, filename)
    source = before_uat23_b2(source, filename)
    source = before_uat23_b1(source, filename)
    pin,pairs=CHANGES[filename]
    if sha256(source).hexdigest()==pin or any(after in source for before,after in pairs):
        return original_source(source,filename)
    return source


# Owner-approved UAT23-B1 inverse; original HPNA03C pins above remain fixed.
UAT23_B1_PARENT = '3fc116d7b9cebe0511860efe639f2ed5f333a67d'
UAT23_B1_CHANGES = {'phase_10_procedure.py': ('21d42048a52121839f418980ebbcabab5c7aa74f70a1c2739ebb2fe54abd96ab',
                           [(b'            date.fromisoformat(text)\n        except ValueError:\n            '
                             b'return value\n        return text.replace("-", "/")\n    return value\n\n\n',
                             b'            date.fromisoformat(text)\n        except ValueError:\n            '
                             b'return value\n        return f"{text[:4]}/{text[8:10]}/{text[5:7]}"\n    retur'
                             b'n value\n\n\n'),
                            (b'    if "fluids_train" in context:\n        rendered["fluids_train"] = _word_f'
                             b'luid_rows(context["fluids_train"])\n        for row in rendered["fluids_train'
                             b'"]:\n            for key, decimals in (("pump_rate", 1), ("density", 1)):\n   '
                             b'             if key in row:\n                    row[key] = _word_fluid_numbe'
                             b'r(row[key], decimals, density=key == "density")\n',
                             b'    if "fluids_train" in context:\n        rendered["fluids_train"] = _word_f'
                             b'luid_rows(context["fluids_train"])\n        for row in rendered["fluids_train'
                             b'"]:\n            if row.get("name") == "Displacement Fluid":\n                '
                             b'volume = safe_float(row.get("volume"), None)\n                if type(row.get'
                             b'("volume")) is not bool and volume is not None and math.isfinite(volume) and'
                             b' volume >= 0:\n                    row["volume"] = str(row["volume"]) + "*"\n '
                             b'           for key, decimals in (("pump_rate", 1), ("density", 1)):\n        '
                             b'        if key in row:\n                    row[key] = _word_fluid_number(row'
                             b'[key], decimals, density=key == "density")\n'),
                            (b'    freshwater_note_style: str = "total hardness",\n    scavenger_payload: di'
                             b'ct = None,\n    is_vertical: bool = False,\n    spacer_payload: dict = Non'
                             b'e\n) -> dict:\n    """\n    Generates every NOTE in this report, in the sin'
                             b'gle validated order found\n',
                             b'    freshwater_note_style: str = "total hardness",\n    scavenger_payload: di'
                             b'ct = None,\n    is_vertical: bool = False,\n    spacer_payload: dict = Non'
                             b'e,\n    orientation: str = None\n) -> dict:\n    """\n    Generates every NO'
                             b'TE in this report, in the single validated order found\n'),
                            (b'    added inside each slurry\'s "lab" sub-dict. Also returns the fixed/global'
                             b'\n    notes and a flat "all_notes" list (document order) for convenience.\n   '
                             b' """\n    counter = NoteCounter()\n    notes = {}\n\n',
                             b'    added inside each slurry\'s "lab" sub-dict. Also returns the fixed/global'
                             b'\n    notes and a flat "all_notes" list (document order) for convenience.\n   '
                             b' """\n    # Existing direct callers retain their Vertical-only compatibility '
                             b'contract.\n    # Canonical exports supply the validated geometry explicitly f'
                             b'or both kinds.\n    if orientation is not None and (orientation not in ("Vert'
                             b'ical", "Directional")\n                                    or is_vertical != '
                             b'(orientation == "Vertical")):\n        raise ValueError("Report orientation m'
                             b'ust match the validated well geometry.")\n    orientation = orientation or ("'
                             b'Vertical" if is_vertical else None)\n    counter = NoteCounter()\n    notes = '
                             b'{}\n\n'),
                            (b'        hours_text = str(int(hours)) if hours.is_integer() else str(hours)\n '
                             b'       lab["note_thickening"] = counter.next(f"The Surface Sample Exhibited '
                             b'Hardening After {hours_text} Hours")\n\n    notes["note_vertical"] = counter.n'
                             b'ext("The Well is Considered Vertical") if is_vertical else ""\n    notes["not'
                             b'e_centralizer"] = counter.next(CENTRALIZER_NOTE_BODY) if centralizer_applica'
                             b'ble(job_type) else ""\n    notes["slurries"] = slurries_payload\n    notes["al'
                             b'l_notes"] = (\n',
                             b'        hours_text = str(int(hours)) if hours.is_integer() else str(hours)\n '
                             b'       lab["note_thickening"] = counter.next(f"The Surface Sample Exhibited '
                             b'Hardening After {hours_text} Hours")\n\n    # Keep the transient slot/call sha'
                             b'pe; it now carries either orientation NOTE.\n    notes["note_vertical"] = cou'
                             b'nter.next(f"The Well is Considered {orientation}") if orientation else ""\n  '
                             b'  notes["note_centralizer"] = counter.next(CENTRALIZER_NOTE_BODY) if central'
                             b'izer_applicable(job_type) else ""\n    notes["slurries"] = slurries_payload\n '
                             b'   notes["all_notes"] = (\n'),
                            (b'        + ([spacer_payload["note_mix"]] if spacer_payload is not None else ['
                             b'])\n        + ([scavenger_payload["note_mix"]] if scavenger_payload is not No'
                             b'ne else [])\n        + [x for s in slurries_payload for x in (s["lab"]["note_'
                             b'freshwater"], s["lab"]["note_rheology"], s["lab"]["note_thickening"])]\n     '
                             b'   + ([notes["note_vertical"]] if is_vertical else [])\n        + ([notes["no'
                             b'te_centralizer"]] if notes["note_centralizer"] else [])\n    )\n    return not'
                             b'es\n',
                             b'        + ([spacer_payload["note_mix"]] if spacer_payload is not None else ['
                             b'])\n        + ([scavenger_payload["note_mix"]] if scavenger_payload is not No'
                             b'ne else [])\n        + [x for s in slurries_payload for x in (s["lab"]["note_'
                             b'freshwater"], s["lab"]["note_rheology"], s["lab"]["note_thickening"])]\n     '
                             b'   + ([notes["note_vertical"]] if notes["note_vertical"] else [])\n        + '
                             b'([notes["note_centralizer"]] if notes["note_centralizer"] else [])\n    )\n   '
                             b' return notes\n'),
                            (b'    is_standalone_lnr = "LNR" in job_upper and "TIE BACK" not in job_upper\n\n'
                             b'    water_parts = []\n    for s in active_slurries:\n        p_s = cement_para'
                             b'ms.get(s, {})\n        mw = round_half_up(float(p_s.get("mix_water") or 0.0) '
                             b'+ float(p_s.get("dead_vol") or 0.0), 1)\n        water = f"{mw:.1f} bbl" if m'
                             b'w > 0 else ".... bbl [MIX WATER NOT SET IN PHASE V]"\n        if len(active_s'
                             b'lurries) > 1:\n            water_parts.append(f"{s}: {water}")\n        el'
                             b'se:\n            no_main_prefix = ("PLUG" in job_upper) or is_standalone_lnr\n'
                             b'            water_parts.append(water if no_main_prefix else f"{s}: {water}")'
                             b'\n    water_vols_str = " & ".join(water_parts) if water_parts else ".... bbl '
                             b'[MIX WATER NOT SET IN PHASE V]"\n    \n    mixing_blocks = []\n    for s in'
                             b' active_slurries:\n',
                             b'    is_standalone_lnr = "LNR" in job_upper and "TIE BACK" not in job_upper\n\n'
                             b'    water_parts = []\n    tank_water = {}\n    for s in active_slurries:\n '
                             b'       p_s = cement_params.get(s, {})\n        mw = round_half_up(float(p_s.g'
                             b'et("mix_water") or 0.0) + float(p_s.get("dead_vol") or 0.0), 1)\n        wate'
                             b'r = f"{mw:.1f} bbl" if mw > 0 else ".... bbl [MIX WATER NOT SET IN PHASE V]"'
                             b'\n        selected_tank = p_s.get("tank_name")\n        if selected_tank not i'
                             b'n materials_db.get_available_tanks(job_type):\n            selected_tank = "['
                             b'MIXING TANK NOT SET IN PHASE V]"\n        tank_water.setdefault(selected_tank'
                             b', []).append((s, water))\n        if len(active_slurries) > 1:\n            wa'
                             b'ter_parts.append(f"{s}: {water}")\n        else:\n            no_main_prefix ='
                             b' ("PLUG" in job_upper) or is_standalone_lnr\n            water_parts.append(w'
                             b'ater if no_main_prefix else f"{s}: {water}")\n    water_vols_str = " & ".join'
                             b'(water_parts) if water_parts else ".... bbl [MIX WATER NOT SET IN PHASE V]"\n'
                             b'    if tank_water:\n        tank_name = " & ".join(tank_water)\n    cleanup_li'
                             b'ne = f"Clean up {tank_name} and preparing chemicals for mixing fluid."\n    f'
                             b'ill_line = (f"Fill up {tank_name} with {water_vols_str} fresh water for mixi'
                             b'ng fluid."\n                 if "PLUG" in job_upper else\n                 f"F'
                             b'ill up {tank_name} with Fresh water ({water_vols_str}) for mixing fluids.")\n'
                             b'    if len(tank_water) > 1:\n        cleanup_line = f"Clean up {tank_name} an'
                             b'd prepare chemicals for mixing fluids."\n        fill_line = "Fill up " + " a'
                             b'nd ".join(\n            tank + " with " + " & ".join(f"{water} Fresh Water ({'
                             b'slurry})" for slurry, water in portions)\n            for tank, portions in t'
                             b'ank_water.items()) + "."\n    \n    mixing_blocks = []\n    for s in active'
                             b'_slurries:\n'),
                            (b'            min_rate_str = ".... bbl/ min. [PUMP RATE NOT SET IN PHASE IV]"\n'
                             b'        lines = [\n            "IX. Cementing Procedure",\n            sc.next'
                             b'(f"Clean up {tank_name} and preparing chemicals for mixing fluid."),\n       '
                             b'     sc.next(f"Fill up {tank_name} with {water_vols_str} fresh water for mix'
                             b'ing fluid."),\n            sc.next(\'Before running 5" & 31/2" drill pipe fini'
                             b'shed; with Company man approval, start mixing cement additives and prepare m'
                             b"ixing fluid according below cement mixing procedure:'),\n            mixing_p"
                             b'roc_text,\n            sc.next(f"After running drill pipe to {target_label}, '
                             b'install circulating cement head (swage), start circulation at least one dril'
                             b'l pipe cap volume."),\n',
                             b'            min_rate_str = ".... bbl/ min. [PUMP RATE NOT SET IN PHASE IV]"\n'
                             b'        lines = [\n            "IX. Cementing Procedure",\n            sc.next'
                             b"(cleanup_line),\n            sc.next(fill_line),\n            sc.next('Before "
                             b'running 5" & 31/2" drill pipe finished; with Company man approval, start mix'
                             b'ing cement additives and prepare mixing fluid according below cement mixing '
                             b'procedure:\'),\n            mixing_proc_text,\n            sc.next(f"After '
                             b'running drill pipe to {target_label}, install circulating cement head (swage'
                             b'), start circulation at least one drill pipe cap volume."),\n'),
                            (b"        clean_mix = re.sub(r'(?im)^\\s*[^\\n:]+ Cement Solution mixing procedu"
                             b're:\\s*\', \'\', clean_mix).strip()\n        lines = [\n            "VIII. Cem'
                             b'enting Procedure",\n            sc.next(f"Clean up {tank_name} and preparing '
                             b'chemicals for mixing fluid."),\n            sc.next(f"Fill up {tank_name} wit'
                             b'h Fresh water ({water_vols_str}) for mixing fluids."),\n            sc.next(\''
                             b'Before finished 5 & 3 1/2 in Drill Pipe with Co. man approval, start mixing '
                             b"cement additives and preparing mixing fluids according to below.'),\n        "
                             b'    "Squeeze Cement mixing procedure:",\n            clean_mix,\n',
                             b"        clean_mix = re.sub(r'(?im)^\\s*[^\\n:]+ Cement Solution mixing procedu"
                             b're:\\s*\', \'\', clean_mix).strip()\n        lines = [\n            "VIII. Cem'
                             b'enting Procedure",\n            sc.next(cleanup_line),\n            sc.next(fi'
                             b"ll_line),\n            sc.next('Before finished 5 & 3 1/2 in Drill Pipe with "
                             b'Co. man approval, start mixing cement additives and preparing mixing fluids '
                             b'according to below.\'),\n            "Squeeze Cement mixing procedure:",\n '
                             b'           clean_mix,\n'),
                            (b'        tb_sz = \'7"\' if "7" in job_upper else \'5"\'\n        lines = [\n   '
                             b'         "X. Cementing Procedure",\n            sc.next(f"Clean up {tank_name'
                             b'} and preparing chemicals for mixing fluid."),\n            sc.next(f"Fill up'
                             b' {tank_name} with Fresh water ({water_vols_str}) for mixing fluids."),\n     '
                             b"       sc.next(f'Before finished running {tb_sz} Tie Back with Co.man approv"
                             b'al, start mixing cement additives and preparing mixing fluids according to b'
                             b'elow.\'),\n            mixing_proc_text,\n            sc.next("Before runni'
                             b'ng Liner, check Plug Dropping Head assembly Specially Pump down Plug release'
                             b' Handle."),\n',
                             b'        tb_sz = \'7"\' if "7" in job_upper else \'5"\'\n        lines = [\n   '
                             b'         "X. Cementing Procedure",\n            sc.next(cleanup_line),\n      '
                             b"      sc.next(fill_line),\n            sc.next(f'Before finished running {tb_"
                             b'sz} Tie Back with Co.man approval, start mixing cement additives and prepari'
                             b"ng mixing fluids according to below.'),\n            mixing_proc_text,\n      "
                             b'      sc.next("Before running Liner, check Plug Dropping Head assembly Speci'
                             b'ally Pump down Plug release Handle."),\n'),
                            (b'        bumping_note = f"Note{_n}: If observed bumping, increase pressure to'
                             b' 3000 psi and hold for 15 min due to liner integrity test.(Optional)"\n      '
                             b'  lines = [\n            "X. Cementing Procedure",\n            sc.next(f"Clea'
                             b'n up {tank_name} and preparing chemicals for mixing fluid."),\n            sc'
                             b'.next(f"Fill up {tank_name} with Fresh water ({water_vols_str}) for mixing f'
                             b'luids."),\n            sc.next(f"Before finished running {lnr_sz} Liner with '
                             b'Co. man approval, start mixing cement additives and preparing mixing fluids '
                             b'according to below."),\n            mixing_proc_text,\n            sc.next("Be'
                             b'fore running Liner, check Plug Dropping Head Assembly Specially Pump down Pl'
                             b'ug Release Handle."),\n',
                             b'        bumping_note = f"Note{_n}: If observed bumping, increase pressure to'
                             b' 3000 psi and hold for 15 min due to liner integrity test.(Optional)"\n      '
                             b'  lines = [\n            "X. Cementing Procedure",\n            sc.next(cleanu'
                             b'p_line),\n            sc.next(fill_line),\n            sc.next(f"Before finish'
                             b'ed running {lnr_sz} Liner with Co. man approval, start mixing cement additiv'
                             b'es and preparing mixing fluids according to below."),\n            mixing_pro'
                             b'c_text,\n            sc.next("Before running Liner, check Plug Dropping Head '
                             b'Assembly Specially Pump down Plug Release Handle."),\n'),
                            (b'        csg_size = job_type.replace("CSG ", "").strip()\n        lines = [\n  '
                             b'          "X. Cementing Procedure",\n            sc.next(f"Clean up {tank_nam'
                             b'e} and preparing chemicals for mixing fluid."),\n            sc.next(f"Fill u'
                             b'p {tank_name} with Fresh water ({water_vols_str}) for mixing fluids."),\n    '
                             b'        sc.next("Before finished running casings with Co. man approval, star'
                             b't mixing cement additives and preparing mixing fluids according to below."),'
                             b"\n            mixing_proc_text,\n            sc.next(f'Before running {csg_siz"
                             b'e} casing, check the stinger and stab-in shoe & Install stab-in shoe to end '
                             b"of second casing.'),\n",
                             b'        csg_size = job_type.replace("CSG ", "").strip()\n        lines = [\n  '
                             b'          "X. Cementing Procedure",\n            sc.next(cleanup_line),\n     '
                             b'       sc.next(fill_line),\n            sc.next("Before finished running casi'
                             b'ngs with Co. man approval, start mixing cement additives and preparing mixin'
                             b'g fluids according to below."),\n            mixing_proc_text,\n            sc'
                             b".next(f'Before running {csg_size} casing, check the stinger and stab-in shoe"
                             b" & Install stab-in shoe to end of second casing.'),\n"),
                            (b'    else:\n        bump_psi = 1500 if "13" in job_upper else 3000\n        tes'
                             b't_psi = 3000\n        woc_str = "Wait on cement." if bump_psi == 1500 else "W'
                             b'ait on cement.(12 hours)"\n        lines = [\n            "X. Cementing Proced'
                             b'ure",\n            sc.next(f"Clean up {tank_name} and preparing chemicals for'
                             b' mixing fluid."),\n            sc.next(f"Fill up {tank_name} with Fresh water'
                             b' ({water_vols_str}) for mixing fluids."),\n            sc.next("Before finish'
                             b'ed running casings with Co. man approval, start mixing cement additives and '
                             b'preparing mixing fluids according to below."),\n            mixing_proc_text,'
                             b'\n            sc.next("Before running casing, check cement head specially plu'
                             b'nger of released cement plug and put the Top & Bottom plug."),\n',
                             b'    else:\n        bump_psi = 1500 if "13" in job_upper else 3000\n        tes'
                             b't_psi = 3000\n        woc_str = "Wait on cement."\n        lines = [\n     '
                             b'       "X. Cementing Procedure",\n            sc.next(cleanup_line),\n        '
                             b'    sc.next(fill_line),\n            sc.next("Before finished running casings'
                             b' with Co. man approval, start mixing cement additives and preparing mixing f'
                             b'luids according to below."),\n            mixing_proc_text,\n            sc.ne'
                             b'xt("Before running casing, check cement head specially plunger of released c'
                             b'ement plug and put the Top & Bottom plug."),\n'),
                            (b'                      hardware, depth, placement, summary_config]\n    proced'
                             b'ure_source = [job, active, fluids, params, additives, preflush, depth, pump_'
                             b'time, placement,\n                        {name: state.get(f"cement_calc_{nam'
                             b'e}") for name in active}]\n    if any(name in active for name in ("Spacer Ahe'
                             b'ad", "Spacer Behind")):\n        procedure_source.append({"operational_spacer'
                             b's_contract": 1 if job == materials_db.CT_JOB else 2})\n    if job == "CMT PLU'
                             b'G":\n',
                             b'                      hardware, depth, placement, summary_config]\n    proced'
                             b'ure_source = [job, active, fluids, params, additives, preflush, depth, pump_'
                             b'time, placement,\n                        {name: state.get(f"cement_calc_{nam'
                             b'e}") for name in active}]\n    if job != materials_db.CT_JOB:\n        procedu'
                             b're_source.append({"uat23_b1_word_procedure_revision": 1})\n    if any(name in'
                             b' active for name in ("Spacer Ahead", "Spacer Behind")):\n        procedure_so'
                             b'urce.append({"operational_spacers_contract": 1 if job == materials_db.CT_JOB'
                             b' else 2})\n    if job == "CMT PLUG":\n'),
                            (b'    template_hash = hashlib.sha256(_load_template_bytes(str(template_path), '
                             b'mtime)).hexdigest()\n    return fingerprint({"context": {k: v for k, v in con'
                             b'text.items()\n                                   if k not in ("generated_time'
                             b'stamp", "well_profile_report")},\n                        "template": templat'
                             b'e_hash, "word_output_revision": "R16-ABD"})\n\n\n# BUG-32: the single sourc'
                             b'e of truth for "which bracketed tokens mark an\n',
                             b'    template_hash = hashlib.sha256(_load_template_bytes(str(template_path), '
                             b'mtime)).hexdigest()\n    return fingerprint({"context": {k: v for k, v in con'
                             b'text.items()\n                                   if k not in ("generated_time'
                             b'stamp", "well_profile_report")},\n                        "template": templat'
                             b'e_hash, "word_output_revision": "UAT23-B1"})\n\n\n# BUG-32: the single sour'
                             b'ce of truth for "which bracketed tokens mark an\n'),
                            (b'        has_open_hole_notes=has_open_hole_notes,\n        scavenger_payload=s'
                             b'cavenger_payload,\n        is_vertical=st.session_state.get("well_geometry", '
                             b'{}).get("type") == "Vertical",\n        spacer_payload=standalone_spacer\n    '
                             b')\n\n    proc_text = st.session_state.get("procedure_text", "")\n',
                             b'        has_open_hole_notes=has_open_hole_notes,\n        scavenger_payload=s'
                             b'cavenger_payload,\n        is_vertical=st.session_state.get("well_geometry", '
                             b'{}).get("type") == "Vertical",\n        spacer_payload=standalone_spacer,\n   '
                             b'     orientation=st.session_state.get("well_geometry", {}).get("type")\n    )'
                             b'\n\n    proc_text = st.session_state.get("procedure_text", "")\n'),
                            (b'                                                              master_context'
                             b'["centralizer_report"], pumping_report=pumping,\n                            '
                             b'                                  schematic_report=schematic,\n              '
                             b'                                                section_vi_programs={key: ma'
                             b'ster_context[key]\n                                                          '
                             b'        for key in ("has_preflush", "has_spacer")})\n                        '
                             b"stage = 'Final validation'\n                        stage_view.info('Current "
                             b"stage: ' + stage + '\\n\\nKeep this tab open until the download appears.')"
                             b'\n                        pumping_simulation.validate_pumping_report(st.sessi'
                             b'on_state, pumping)\n',
                             b'                                                              master_context'
                             b'["centralizer_report"], pumping_report=pumping,\n                            '
                             b'                                  schematic_report=schematic,\n              '
                             b'                                                section_vi_programs={key: ma'
                             b'ster_context[key]\n                                                          '
                             b'        for key in ("has_preflush", "has_spacer", "has_scavenger")})\n       '
                             b"                 stage = 'Final validation'\n                        stage_vi"
                             b"ew.info('Current stage: ' + stage + '\\n\\nKeep this tab open until the downlo"
                             b"ad appears.')\n                        pumping_simulation.validate_pumping_re"
                             b'port(st.session_state, pumping)\n')]),
 'well_report.py': ('75e0a30e6519d847eb2be9c87c93eb64c7b7d96629697f3953d7b2d4ab902489',
                    [(b"                edge.set(qn('w:val'), 'nil')\n\n\ndef postprocess_well_report(rende"
                      b'red_bytes, payload, vertical_note, cement_report=None, centralizer_report=None, *, p'
                      b'umping_report=None, schematic_report=None, section_vi_programs=None):\n    """Modify '
                      b'only exact anchors in a rendered, trusted template copy."""\n    from docx import Doc'
                      b'ument\n',
                      b"                edge.set(qn('w:val'), 'nil')\n\n\ndef _section_vi_presentation(doc,"
                      b' programs):\n    """Current three-flag authority only; retain older context-free call'
                      b'ers."""\n    from docx.oxml.ns import qn\n    from docx.table import Table\n    old'
                      b' = "VI. Pre-flush Program"\n    paragraphs = list(doc.element.body.iter(qn(\'w:p\')'
                      b"))\n    text = lambda e: ''.join(t.text or '' for t in e.iter(qn('w:t')))\n    hea"
                      b'dings = [p for p in doc.paragraphs if p.text == old]\n    contents = [p for p in para'
                      b"graphs if text(p) == old + '-']\n    ends = [p for p in doc.paragraphs if p.text == '"
                      b"VII. Laboratory Report']\n    if len(headings) != 1 or len(contents) != 1 or len(ends"
                      b") != 1:\n        raise ValueError('Section VI heading/contents ownership is ambiguous"
                      b".')\n    body = list(doc.element.body)\n    region = body[body.index(headings[0]._"
                      b"p)+1:body.index(ends[0]._p)]\n    tables = [e for e in region if e.tag == qn('w:tbl')"
                      b']\n    expected = (["Pre Flush Data"] if programs[\'has_preflush\'] else [])\n    ex'
                      b'pected += (["Spacer Additives Data"] if programs[\'has_spacer\'] else [])\n    expe'
                      b'cted += (["Scavenger Cement Slurry Data", "Scavenger Cement Slurry Blend Data",\n    '
                      b'              "Scavenger Cement Slurry Additives Data"] if programs[\'has_scaveng'
                      b"er'] else [])\n    if [Table(e, doc._body).cell(0, 0).text for e in tables] != expect"
                      b"ed:\n        raise ValueError('Section VI tables differ from current program membersh"
                      b"ip.')\n    names = [name for key, name in (('has_preflush','Pre-flush'), ('has_scaven"
                      b"ger','Scavenger'),\n                                   ('has_spacer','Spacer')) if pr"
                      b"ograms[key]]\n    label = (' & '.join(names) if len(names) < 3 else ', '.join(names[:"
                      b"-1]) + ' & ' + names[-1])\n    title = 'VI. ' + (label or 'Pre-flush') + ' Progra"
                      b"m'\n    # Replace only the title characters in w:t; retain all runs, fields, tabs"
                      b',\n    # bookmarks and the separate contents page-reference separator.\n    for el'
                      b'ement in (headings[0]._p, contents[0]):\n        remaining = len(old)\n        for'
                      b" node in element.iter(qn('w:t')):\n            value = node.text or ''\n          "
                      b'  if not remaining:\n                break\n            take = min(len(value), rem'
                      b'aining)\n            if take:\n                node.text = (title if remaining == '
                      b"len(old) else '') + value[take:]\n                remaining -= take\n        if re"
                      b"maining:\n            raise ValueError('Section VI title text is incomplete.')\n  "
                      b'  adjacent = [e for e in tables if e.getnext() in tables]\n    if adjacent:\n     '
                      b"   separators = [e for e in region if e.tag == qn('w:p') and not text(e)\n           "
                      b"           and not e.xpath('.//w:br | .//w:drawing | .//w:fldChar | .//w:instrText')"
                      b"]\n        if not separators:\n            raise ValueError('Section VI has no tru"
                      b"sted separator formatting.')\n        for element in adjacent:\n            elemen"
                      b't.addnext(deepcopy(separators[0]))\n\n\ndef _center_lab_basic_data(doc):\n    from d'
                      b'ocx.oxml.ns import qn\n    from docx.table import Table\n    from docx.enum.text i'
                      b'mport WD_ALIGN_PARAGRAPH\n    body = list(doc.element.body)\n    starts = [p for p'
                      b" in doc.paragraphs if p.text == 'VII. Laboratory Report']\n    ends = [p for p in doc"
                      b".paragraphs if p.text == 'VIII. Directional Well Survey Data']\n    if len(starts) !="
                      b" 1 or len(ends) != 1:\n        raise ValueError('Laboratory Report boundaries are amb"
                      b"iguous.')\n    seen, targets, slurry = set(), [], None\n    for e in body[body.ind"
                      b"ex(starts[0]._p)+1:body.index(ends[0]._p)]:\n        text = ''.join(t.text or '' for "
                      b"t in e.iter(qn('w:t')))\n        if e.tag == qn('w:p') and text.endswith(' Cement Slu"
                      b"rry Results'):\n            if text in seen:\n                raise ValueError('Du"
                      b"plicate slurry Laboratory Report.')\n            seen.add(text); slurry = text\n  "
                      b"      if e.tag != qn('w:tbl'):\n            continue\n        table = Table(e, doc"
                      b"._body)\n        if not any(c.text == 'Test Basic Data' for row in table.rows for c i"
                      b'n row.cells):\n            continue\n        if (slurry is None or any(s == slurry'
                      b' for s, _ in targets)\n                or len(table.rows) != 6 or len(table.columns) '
                      b"!= 4\n                or [c.text for c in table.rows[0].cells] != ['Test Basic Data']"
                      b' * 4\n                or [table.cell(i, 0).text for i in range(1, 6)] !=\n        '
                      b"           ['BHST', 'BHCT', 'Yield', 'Mix Fluid', 'Solution Density']):\n            "
                      b"raise ValueError('Test Basic Data table ownership/shape differs.')\n        targets.a"
                      b'ppend((slurry, table))\n    if {s for s, _ in targets} != seen:\n        raise Val'
                      b"ueError('A slurry Test Basic Data table is missing.')\n    for _, table in target"
                      b's:\n        for cell in {cell._tc: cell for row in table.rows for cell in row.cells}.'
                      b'values():\n            for paragraph in cell.paragraphs:\n                if parag'
                      b'raph.alignment != WD_ALIGN_PARAGRAPH.CENTER:\n                    paragraph.alignment'
                      b' = WD_ALIGN_PARAGRAPH.CENTER\n\n\ndef postprocess_well_report(rendered_bytes, paylo'
                      b'ad, vertical_note, cement_report=None, centralizer_report=None, *, pumping_report=No'
                      b'ne, schematic_report=None, section_vi_programs=None):\n    """Modify only exact ancho'
                      b'rs in a rendered, trusted template copy."""\n    from docx import Document\n'),
                     (b'    from docx.oxml.ns import qn\n    doc = Document(BytesIO(rendered_bytes))\n    '
                      b'# Context-free legacy/template-only callers cannot authorize deletions.\n    inactive'
                      b'_programs = (_inactive_section_vi_paragraphs(doc, section_vi_programs)\n             '
                      b'            if section_vi_programs is not None else [])\n    paragraphs = [Paragraph('
                      b'element, doc._body) for element in doc._element.body.xpath(".//w:p")]\n    schematic_'
                      b'anchor = None\n',
                      b'    from docx.oxml.ns import qn\n    doc = Document(BytesIO(rendered_bytes))\n    '
                      b'# Context-free legacy/template-only callers cannot authorize deletions.\n    current_'
                      b'programs = (isinstance(section_vi_programs, dict) and\n                        set(se'
                      b"ction_vi_programs) == {'has_preflush', 'has_spacer', 'has_scavenger'})\n    if curren"
                      b't_programs and any(type(v) is not bool for v in section_vi_programs.values()):\n     '
                      b"   raise ValueError('Section VI requires typed current program flags.')\n    legacy_f"
                      b"lags = ({key: section_vi_programs[key] for key in ('has_preflush', 'has_spacer')}\n  "
                      b'                  if current_programs else section_vi_programs)\n    inactive_program'
                      b's = (_inactive_section_vi_paragraphs(doc, legacy_flags)\n                         if '
                      b'section_vi_programs is not None else [])\n    paragraphs = [Paragraph(element, doc._b'
                      b'ody) for element in doc._element.body.xpath(".//w:p")]\n    schematic_anchor = No'
                      b'ne\n'),
                     (b'        raise ValueError("Directional Survey Data table structure differs from the a'
                      b'pproved template.")\n    if payload is None:\n        raise ValueError("Complete R'
                      b'ound 7A inputs before building the chart and Survey report.")\n    if payload["type"]'
                      b' == "Vertical" and not vertical_note:\n        raise ValueError("Vertical report requ'
                      b'ires its sequential NoteCounter note.")\n    chart = anchors[CHART_ANCHOR]\n    el'
                      b'ements = list(doc._element.body)\n    headings = {}\n',
                      b'        raise ValueError("Directional Survey Data table structure differs from the a'
                      b'pproved template.")\n    if payload is None:\n        raise ValueError("Complete R'
                      b'ound 7A inputs before building the chart and Survey report.")\n    import re\n    '
                      b"if (payload['type'] not in ('Vertical', 'Directional') or not isinstance(vertical_no"
                      b"te, str)\n            or not re.fullmatch(r'NOTE [1-9][0-9]*: The Well is Considered "
                      b"' + payload['type'], vertical_note)):\n        raise ValueError('Report requires its "
                      b"sequential, matching orientation NOTE.')\n    if any('The Well is Considered ' in p.t"
                      b"ext for p in paragraphs):\n        raise ValueError('Duplicate orientation NOTE in re"
                      b"ndered content.')\n    chart = anchors[CHART_ANCHOR]\n    elements = list(doc._ele"
                      b'ment.body)\n    headings = {}\n'),
                     (b'            spacers.append(element)\n    if len(spacers) != 6:\n        raise Valu'
                      b'eError("Section VIII requires exactly six empty Heading1 spacer paragraphs.")\n    if'
                      b' payload["type"] == "Vertical":\n        import re\n        references = [p for p '
                      b'in doc.paragraphs if re.fullmatch(\n            r"NOTE \\d+: The Volume of Displac'
                      b'ement Should Be Calculated at Rig Site\\.", p.text)]\n',
                      b'            spacers.append(element)\n    if len(spacers) != 6:\n        raise Valu'
                      b'eError("Section VIII requires exactly six empty Heading1 spacer paragraphs.")\n    if'
                      b' payload["type"] in ("Vertical", "Directional"):\n        import re\n        refer'
                      b'ences = [p for p in doc.paragraphs if re.fullmatch(\n            r"NOTE \\d+: The '
                      b'Volume of Displacement Should Be Calculated at Rig Site\\.", p.text)]\n'),
                     (b'    png = render_chart_png(payload)\n    chart.clear().add_run().add_picture(BytesIO('
                      b'png), width=_content_width(doc, chart))\n    row_template = deepcopy(table.rows[3]._t'
                      b'r)\n    for row in list(table.rows)[3:]:\n        table._tbl.remove(row._tr)\n    f'
                      b'or values in select_survey_rows(payload["rows"]):\n',
                      b'    png = render_chart_png(payload)\n    chart.clear().add_run().add_picture(BytesIO('
                      b'png), width=_content_width(doc, chart))\n    row_template = deepcopy(table.rows[3]._t'
                      b'r)\n    unit = table.cell(2, 4).paragraphs[0]\n    (unit.runs[0] if unit.runs else'
                      b" unit.add_run()).text = '(deg/100 ft)'\n    for row in list(table.rows)[3:]:\n    "
                      b'    table._tbl.remove(row._tr)\n    for values in select_survey_rows(payload["rows"])'
                      b':\n'),
                     (b'        row = table.rows[-1]\n        texts = [f"{values[0]:.2f}" if payload["type"] '
                      b'== "Directional" else f"{values[0]:.1f}",\n                 f"{values[1]:.2f}" if pay'
                      b'load["type"] == "Directional" else f"{values[1]:.1f}",\n                 f"{values[2]'
                      b':.2f}", f"{values[3]:.2f}", f"{values[4]/100:.3f}"]\n        for cell, text in zip(ro'
                      b'w.cells, texts):\n            paragraph = cell.paragraphs[0]\n            runs = p'
                      b'aragraph.runs\n',
                      b'        row = table.rows[-1]\n        texts = [f"{values[0]:.2f}" if payload["type"] '
                      b'== "Directional" else f"{values[0]:.1f}",\n                 f"{values[1]:.2f}" if pay'
                      b'load["type"] == "Directional" else f"{values[1]:.1f}",\n                 f"{values[2]'
                      b':.2f}", f"{values[3]:.2f}", f"{values[4]*0.3048:.3f}"]\n        for cell, text in zip'
                      b'(row.cells, texts):\n            paragraph = cell.paragraphs[0]\n            runs '
                      b'= paragraph.runs\n'),
                     (b'            for run in runs[1:]:\n                paragraph._p.remove(run._r)\n   '
                      b' survey_anchor = anchors[SURVEY_ANCHOR]\n    if payload["type"] == "Vertical":\n  '
                      b'      run = survey_anchor.clear().add_run(vertical_note)\n        survey_anchor._p.re'
                      b'move(survey_anchor._p.pPr)\n        survey_anchor._p.insert(0, deepcopy(reference._p.'
                      b'pPr))\n',
                      b'            for run in runs[1:]:\n                paragraph._p.remove(run._r)\n   '
                      b' survey_anchor = anchors[SURVEY_ANCHOR]\n    if payload["type"] in ("Vertical", "Dire'
                      b'ctional"):\n        run = survey_anchor.clear().add_run(vertical_note)\n        su'
                      b'rvey_anchor._p.remove(survey_anchor._p.pPr)\n        survey_anchor._p.insert(0, deepc'
                      b'opy(reference._p.pPr))\n'),
                     (b'        doc._element.body.remove(spacer)\n    for paragraph in inactive_programs:'
                      b'\n        doc._element.body.remove(paragraph)\n    if cement_anchor is not None:\n '
                      b'       from cement_chart_report import render_chart_png as render_cement_png, NOT_AP'
                      b'PLICABLE\n        if cement_report["kind"] is None:\n',
                      b'        doc._element.body.remove(spacer)\n    for paragraph in inactive_programs:'
                      b'\n        doc._element.body.remove(paragraph)\n    if current_programs:\n        _s'
                      b'ection_vi_presentation(doc, section_vi_programs)\n    if cement_anchor is not Non'
                      b'e:\n        from cement_chart_report import render_chart_png as render_cement_png, NO'
                      b'T_APPLICABLE\n        if cement_report["kind"] is None:\n'),
                     (b'                                      width=_content_width(doc, schematic_anchor))\n '
                      b'           picture._inline.docPr.set("descr", "Well Schematic")\n    _attach_lab_tota'
                      b'l_cells(doc)\n    result = BytesIO()\n    doc.save(result)\n    return result.getva'
                      b'lue()\n',
                      b'                                      width=_content_width(doc, schematic_anchor))\n '
                      b'           picture._inline.docPr.set("descr", "Well Schematic")\n    _attach_lab_tota'
                      b'l_cells(doc)\n    _center_lab_basic_data(doc)\n    result = BytesIO()\n    doc.save'
                      b'(result)\n    return result.getvalue()\n')]),
 'test_regression_guardrails.py': ('7eb9600298277a7665b751f807ddb5fb9b13974e91380bb73478cc442d112384',
                                   [(b'def _seed_session():\n    """Seed st.session_state with the WZ-217 pr'
                                     b'ofile so build_master_context\n    passes every export gate headlessl'
                                     b'y (verified in the Rev 2 audit)."""\n    import streamlit as st\n    s'
                                     b'eed = {\n        "job_type": \'CSG 9 5/8"\',\n        "geo_md": 3000'
                                     b'.0, "geo_tvd": 3000.0,\n        "hardware_table": _benchmark_hardware'
                                     b'(),\n        "fluids_config": {"active": ["Pre Flush", "Spacer Behind'
                                     b'", "Lead", "Tail",\n                                     "Displacemen'
                                     b't Fluid"]},\n        "fluid_data": {\n            "Pre Flush": {"volum'
                                     b'e": 80.0, "density": 75.0, "min_rate": 5.0},\n            "Spacer Beh'
                                     b'ind": {"volume": 150.0, "density": 95.0, "min_rate": 4.0},\n         '
                                     b'   "Lead": {"volume": 500.0, "density": 104.0, "min_rate": 4.0},\n   '
                                     b'         "Tail": {"volume": 300.0, "density": 118.0, "min_rate": 3.0'
                                     b'},\n            "Displacement Fluid": {"volume": 1200.0, "density": 6'
                                     b'5.0, "min_rate": 6.0},\n        },\n        "cement_params": {\n   '
                                     b'         "Lead": {"yield": 1.818, "mix_water": 40.0, "dead_vol": 2.0'
                                     b',\n                     "tank_name": "Tank 1", "base_cement": "Cement'
                                     b' G Delijan",\n                     "solution": "Fresh Water", "top_mo'
                                     b'de": "Depth (m MD)",\n                     "top_depth": 1250.0},\n    '
                                     b'        "Tail": {"yield": 1.360, "mix_water": 25.0, "dead_vol": 1.0,'
                                     b'\n                     "tank_name": "Tank 2", "base_cement": "Cement '
                                     b'G Delijan",\n                     "solution": "Fresh Water", "top_mod'
                                     b'e": "Depth (m MD)",\n                     "top_depth": 2000.0},\n     '
                                     b'   },\n        "cement_calc_Lead": pd.DataFrame(\n            [{"Addit'
                                     b'ive": "Fluid Loss", "Concentration": "0.5 %"}]),\n        "cement_cal'
                                     b'c_Tail": pd.DataFrame(\n            [{"Additive": "Retarder", "Concen'
                                     b'tration": "0.2 %"}]),\n        "spacer_dfs": {"Spacer Behind": pd.Dat'
                                     b'aFrame([\n            {"Chemical": "Hematite", "User Input (% or gal)'
                                     b'": 5.0,\n             "Weighting Agent Type": "Hematite"}])},\n       '
                                     b' "preflush_config": {"type": "Combined (Water + NaCl + Wash)",\n     '
                                     b'                       "nacl_multiplier": 126.0, "wash_multiplier": '
                                     b'3.0},\n        "preflush_calc": {"density_pcf": 75.0},\n        "lab_p'
                                     b'ayload_Lead": {"surface_hardened_hours": 8.0, "free_water_45": 0.0},'
                                     b'\n        "lab_payload_Tail": {"surface_hardened_hours": 8.0, "free_w'
                                     b'ater_45": 0.0},\n        "total_pump_time_min": 210.0,\n        "place'
                                     b'ment_config": {"job_type": \'CSG 9 5/8"\', "target_row": TARGET_RO'
                                     b'W,\n                             "excess_csg_oh_pct": 30.0, "excess_c'
                                     b'sg_csg_pct": 10.5},\n    }\n    # Round 8A export prerequisites, local'
                                     b' to this prepared-context fixture.\n    # Preserve the original inter'
                                     b'val row and the shared BUG-12 benchmark/token.\n    original = seed["'
                                     b'hardware_table"].iloc[0].to_dict()\n    seed["hardware_table"] = pd.D'
                                     b'ataFrame([\n        {**original, "MD (m)": "1200.0"}, original,\n     '
                                     b'   {**original, "Description": "Previous Casing", "MD (m)": "1200.0"'
                                     b',\n         "Size (in)": "13.375", "ID (in)": 12.25},\n        {**orig'
                                     b'inal, "Description": "Open Hole Size", "MD (m)": "2816.0",\n         '
                                     b'"Size (in)": "12.25", "ID (in)": 12.25}])\n    seed["placement_config'
                                     b'"]["chart_excess_mode"] = "ignore"\n    seed["well_geometry"] = {"ver'
                                     b'sion": 1, "type": "Vertical", "td_m": 3000.0}\n    seed["geothermal_c'
                                     b'onfig"] = {"version": 1, "source": "BHST", "surface_temp": 80.0, "va'
                                     b'lue": 200.0}\n    seed["mud_density"] = "80"\n    seed["hardware_table'
                                     b'"]["Joint (m)"] = 12.2\n    for key, value in seed.items():\n        s'
                                     b't.session_state[key] = value\n    from project_state import refresh_w'
                                     b'ell_derived\n    refresh_well_derived(st.session_state)\n    from test'
                                     b's.centralizer_fixtures import execute_centralizer\n    execute_centra'
                                     b'lizer(st.session_state)\n    return st.session_state\n\n\n',
                                     b'def _seed_session():\n    """Seed st.session_state with the WZ-217 pr'
                                     b'ofile so build_master_context\n    passes every export gate headlessl'
                                     b'y (verified in the Rev 2 audit)."""\n    import streamlit as st\n    s'
                                     b'eed = {\n        "job_type": \'CSG 9 5/8"\',\n        "geo_md": 3000'
                                     b'.0, "geo_tvd": 3000.0,\n        "hardware_table": _benchmark_hardware'
                                     b'(),\n        "fluids_config": {"active": ["Pre Flush", "Spacer Behind'
                                     b'", "Lead", "Tail",\n                                     "Displacemen'
                                     b't Fluid"]},\n        "fluid_data": {\n            "Pre Flush": {"volum'
                                     b'e": 80.0, "density": 75.0, "min_rate": 5.0},\n            "Spacer Beh'
                                     b'ind": {"volume": 150.0, "density": 95.0, "min_rate": 4.0},\n         '
                                     b'   "Lead": {"volume": 500.0, "density": 104.0, "min_rate": 4.0},\n   '
                                     b'         "Tail": {"volume": 300.0, "density": 118.0, "min_rate": 3.0'
                                     b'},\n            "Displacement Fluid": {"volume": 1200.0, "density": 6'
                                     b'5.0, "min_rate": 6.0},\n        },\n        "cement_params": {\n   '
                                     b'         "Lead": {"yield": 1.818, "mix_water": 40.0, "dead_vol": 2.0'
                                     b',\n                     "tank_name": "Mud Reserve Tanks", "base_cemen'
                                     b't": "Cement G Delijan",\n                     "solution": "Fresh Wate'
                                     b'r", "top_mode": "Depth (m MD)",\n                     "top_depth": 12'
                                     b'50.0},\n            "Tail": {"yield": 1.360, "mix_water": 25.0, "dead'
                                     b'_vol": 1.0,\n                     "tank_name": "Batch Mixer Tanks", "'
                                     b'base_cement": "Cement G Delijan",\n                     "solution": "'
                                     b'Fresh Water", "top_mode": "Depth (m MD)",\n                     "top_'
                                     b'depth": 2000.0},\n        },\n        "cement_calc_Lead": pd.DataFrame'
                                     b'(\n            [{"Additive": "Fluid Loss", "Concentration": "0.5 %"}]'
                                     b'),\n        "cement_calc_Tail": pd.DataFrame(\n            [{"Additive'
                                     b'": "Retarder", "Concentration": "0.2 %"}]),\n        "spacer_dfs": {"'
                                     b'Spacer Behind": pd.DataFrame([\n            {"Chemical": "Hematite", '
                                     b'"User Input (% or gal)": 5.0,\n             "Weighting Agent Type": "'
                                     b'Hematite"}])},\n        "preflush_config": {"type": "Combined (Water '
                                     b'+ NaCl + Wash)",\n                            "nacl_multiplier": 126.'
                                     b'0, "wash_multiplier": 3.0},\n        "preflush_calc": {"density_pcf":'
                                     b' 75.0},\n        "lab_payload_Lead": {"surface_hardened_hours": 8.0, '
                                     b'"free_water_45": 0.0},\n        "lab_payload_Tail": {"surface_hardene'
                                     b'd_hours": 8.0, "free_water_45": 0.0},\n        "total_pump_time_min":'
                                     b' 210.0,\n        "placement_config": {"job_type": \'CSG 9 5/8"\', "'
                                     b'target_row": TARGET_ROW,\n                             "excess_csg_oh'
                                     b'_pct": 30.0, "excess_csg_csg_pct": 10.5},\n    }\n    # Round 8A expor'
                                     b't prerequisites, local to this prepared-context fixture.\n    # Prese'
                                     b'rve the original interval row and the shared BUG-12 benchmark/token.'
                                     b'\n    original = seed["hardware_table"].iloc[0].to_dict()\n    seed["h'
                                     b'ardware_table"] = pd.DataFrame([\n        {**original, "MD (m)": "120'
                                     b'0.0"}, original,\n        {**original, "Description": "Previous Casin'
                                     b'g", "MD (m)": "1200.0",\n         "Size (in)": "13.375", "ID (in)": 1'
                                     b'2.25},\n        {**original, "Description": "Open Hole Size", "MD (m)'
                                     b'": "2816.0",\n         "Size (in)": "12.25", "ID (in)": 12.25}])\n    '
                                     b'seed["placement_config"]["chart_excess_mode"] = "ignore"\n    seed["w'
                                     b'ell_geometry"] = {"version": 1, "type": "Vertical", "td_m": 3000.0}\n'
                                     b'    seed["geothermal_config"] = {"version": 1, "source": "BHST", "su'
                                     b'rface_temp": 80.0, "value": 200.0}\n    seed["mud_density"] = "80"\n  '
                                     b'  seed["hardware_table"]["Joint (m)"] = 12.2\n    for key, value in s'
                                     b'eed.items():\n        st.session_state[key] = value\n    from project_'
                                     b'state import refresh_well_derived\n    refresh_well_derived(st.sessio'
                                     b'n_state)\n    from tests.centralizer_fixtures import execute_centrali'
                                     b'zer\n    execute_centralizer(st.session_state)\n    return st.session_'
                                     b'state\n\n\n')])}

def before_uat23_b1(source, filename, *, require_current=False):
    if filename not in UAT23_B1_CHANGES:
        return source
    pin, pairs = UAT23_B1_CHANGES[filename]
    if not require_current and (sha256(source).hexdigest() == pin or not any(after in source for before, after in pairs)):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1, filename
        source = source.replace(after, before, 1)
    assert sha256(source).hexdigest() == pin, filename
    return source


# UAT23 B2: exact approved display delta to fixed accepted B1 bytes.
UAT23_B2_CHANGES = {'main.py': ('80ccd59a6b7a2327dd61a5918590bab75b5a8481497d0287403ee6cfa8e8b8a6',
             [(b"# in the same browser tab, where it's otherwise easy to lose track of\n# whether "
               b"you're still looking at the well you think you are.\n_summary_well = str(st.sessi"
               b'on_state.get("well_name", "")).strip() or "Untitled Well"\n_summary_job = str(st.'
               b'session_state.get("job_type", "")).strip() or "Job Type not set"\n_app_header_slo'
               b't.caption(f"\xf0\x9f\x93\x8d **{_summary_well}** \xe2\x80\x94 {_summary_job}"'
               b')\n\n_app_header_slot.markdown("---")\n',
               b"# in the same browser tab, where it's otherwise easy to lose track of\n# whether "
               b"you're still looking at the well you think you are.\ndef _header_caption_text(val"
               b'ue, fallback):\n    text = str(value).strip() if value is not None else ""\n    te'
               b'xt = text or fallback\n    for character in "\\\\`*_{}[]<>()!|#":\n        text '
               b'= text.replace(character, "\\\\" + character)\n    return text.replace("\\n", " '
               b'").replace("\\r", " ")\n\n\n_summary_rig = _header_caption_text(st.session_state'
               b'.get("rig_name"), "Rig not set")\n_summary_well = _header_caption_text(st.session'
               b'_state.get("well_name"), "Untitled Well")\n_summary_job = _header_caption_text(st'
               b'.session_state.get("job_type"), "Job Type not set")\n_app_header_slot.caption'
               b'(f"\xf0\x9f\x93\x8d {_summary_rig} \xe2\x80\x94 **{_summary_well}** \xe2\x80\x94 {'
               b'_summary_job}")\n\n_app_header_slot.markdown("---")\n')]),
 'phase_5_cement.py': ('76af9f5d715b6a7f60afbcd98178aa3f22751d43226937716b8d5c6d56533047',
                       [(b'\ndef _commit_custom_identity(slurry: str, row_index: int, field: str'
                         b', widget_key: str,\n                            revision_key: str) ->'
                         b' None:\n    table = st.session_state["cement_additives_dfs"][slurry]\n'
                         b'    # A retired Custom input can still fire when a dropdown edit takes o'
                         b'ver its row.\n    if row_index not in table.index or materials_db.res'
                         b'olve_known_material(table.at[row_index, "Name"]):\n        return\n   '
                         b' table = table.copy(deep=True)\n    table.at[row_index, field] = st.s'
                         b'ession_state[widget_key].strip()\n    st.session_state["cement_additi'
                         b'ves_dfs"][slurry] = _normalize_additive_rows(table)\n    # Reuse the '
                         b'editor revision so its old source/deltas cannot undo this edit.\n    '
                         b'st.session_state[revision_key] = st.session_state.get(revision_key, 0) +'
                         b' 1\n\n\n',
                         b'\ndef _commit_custom_identity(slurry: str, row_index: int, field: str'
                         b', widget_key: str,\n                            revision_key: str, ow'
                         b'ner=None) -> None:\n    table = st.session_state["cement_additives_df'
                         b's"][slurry]\n    # A retired Custom input can still fire when a dropd'
                         b'own edit takes over its row.\n    if row_index not in table.index or '
                         b'materials_db.resolve_known_material(table.at[row_index, "Name"]):\n  '
                         b'      return\n    current_owner = (st.session_state.get("job_type", \''
                         b'CSG 20"\'),\n                     str(st.session_state.get("last_loade'
                         b'd_hash", "default_project")),\n                     st.session_state.'
                         b'get(revision_key, 0), fingerprint(table.loc[row_index].to_dict()))\n '
                         b'   if (owner != current_owner or slurry not in st.session_state.get("flu'
                         b'ids_config", {}).get("active", [])\n            or field not in ("Nam'
                         b'e", "Material Type") or widget_key not in st.session_state):\n       '
                         b' return\n    value = st.session_state[widget_key].strip()\n    if valu'
                         b'e == str(table.at[row_index, field]).strip():\n        return\n    tab'
                         b'le = table.copy(deep=True)\n    table.at[row_index, field] = value\n  '
                         b'  st.session_state["cement_additives_dfs"][slurry] = _normalize_additive'
                         b'_rows(table)\n    # Reuse the editor revision so its old source/delta'
                         b's cannot undo this edit.\n    st.session_state[revision_key] = st.ses'
                         b'sion_state.get(revision_key, 0) + 1\n\n\ndef _equivalent_slurry_volume('
                         b'volume, fresh_water, dead_water):\n    """Display-only capacity equiv'
                         b'alent; never changes the formulation."""\n    import math\n    try:\n  '
                         b'      if any(isinstance(value, bool) for value in (volume, fresh_water, '
                         b'dead_water)):\n            return "N/A"\n        volume, fresh_water, '
                         b'dead_water = map(float, (volume, fresh_water, dead_water))\n        i'
                         b'f not all(map(math.isfinite, (volume, fresh_water, dead_water))) or volu'
                         b'me <= 0 or fresh_water <= 0 or dead_water < 0:\n            return "N'
                         b'/A"\n        equivalent = volume * (fresh_water + dead_water) / fresh'
                         b'_water\n        return f"{equivalent:.1f} bbl" if math.isfinite(equiv'
                         b'alent) else "N/A"\n    except (TypeError, ValueError, OverflowError):'
                         b'\n        return "N/A"\n\n\n_EQUIVALENT_SLURRY_HELP = ("Equivalent cemen'
                         b't slurry volume that can be prepared using the total mixing solution'
                         b', "\n                           "including dead volume, at the same s'
                         b'lurry formulation, assuming the required cement and dry blend are availa'
                         b'ble.")\n\n\n'),
                        (b'                st.markdown("**NaCl / Salt:** Enter % BWOW (weight of wa'
                         b'ter). Salt is always included in mix water; its totals include the selec'
                         b'ted water volume and, in the last column, dead volume.")\n           '
                         b'     st.markdown("**Material selection:** Listed commercial brands autom'
                         b'atically set Material Type and Physical State from the catalog. Manual e'
                         b'dits to these fields reset to catalog values on the next edit.")\n   '
                         b'             st.markdown("For an unlisted material, select **\'Other '
                         b'(Custom)\'** in Name and enter both fields.")\n            \n          '
                         b'  # Initialize only when the key is absent: old projects can contain\n',
                         b'                st.markdown("**NaCl / Salt:** Enter % BWOW (weight of wa'
                         b'ter). Salt is always included in mix water; its totals include the selec'
                         b'ted water volume and, in the last column, dead volume.")\n           '
                         b'     st.markdown("**Material selection:** Listed commercial brands autom'
                         b'atically set Material Type and Physical State from the catalog. Manual e'
                         b'dits to these fields reset to catalog values on the next edit.")\n   '
                         b'             st.markdown("For an unlisted material, select **\'Other '
                         b"(Custom)'** in Name, then enter the custom name and material type below "
                         b'the table.")\n            \n            # Initialize only when the key'
                         b' is absent: old projects can contain\n'),
                        (b'                        st.text_input(f"Custom {field} \xe2\x80\x94 r'
                         b'ow {idx + 1}", key=key,\n                                      on_cha'
                         b'nge=_commit_custom_identity,\n                                      a'
                         b'rgs=(slurry, idx, field, key, revision_key))\n\n            # FIX (req'
                         b'uested, Level 2 #6): normalize_additive_mix() (used\n',
                         b'                        st.text_input(f"Custom {field} \xe2\x80\x94 r'
                         b'ow {idx + 1}", key=key,\n                                      on_cha'
                         b'nge=_commit_custom_identity,\n                                      a'
                         b'rgs=(slurry, idx, field, key, revision_key,\n                        '
                         b'                    (job_type, load_sig, st.session_state.get(revision_k'
                         b'ey, 0),\n                                             fingerprint(row'
                         b'.to_dict()))))\n\n            # FIX (requested, Level 2 #6): normalize'
                         b'_additive_mix() (used\n'),
                        (b'                \n                # Display Live Metrics Cards\n      '
                         b'          c_met1, c_met2, c_met3, c_met4 = st.columns(4)\n           '
                         b'     c_met1.metric("Calculated yield", f"{p[\'yield\']:.3f} cuft/sk", '
                         b'help="From CMT Calculator equation (Cell O3)")\n                c_met'
                         b'2.metric("Total sacks", f"{p[\'total_sacks\']:.1f} sks", f"~{p[\'total_'
                         b'sacks\']*0.05:.1f} MT", delta_color="off")\n                c_met3.met'
                         b'ric("Fresh water", f"{p[\'mix_water\']:.2f} bbl", help="Pure Fresh Wat'
                         b'er required for the field slurry, bbl; excludes Dead Volume")\n      '
                         b'          c_met4.metric("Total solution", f"{calc_res[\'field_solutio'
                         b'n_bbl\']:.1f} bbl", help="Total fluid volume including dissolved chem'
                         b'icals (Cell O6)")\n                c_base, c_water, c_fluid = st.colu'
                         b'mns(3)\n                c_base.metric("Base fluid", f"{p[\'base_fluid_'
                         b'gal_sk\']:.3f} gal/sk", help="Pure Fresh Water per sack")\n',
                         b'                \n                # Display Live Metrics Cards\n      '
                         b'          c_met1, c_met2, c_met3, c_met4, c_met5 = st.columns(5)\n   '
                         b'             c_met1.metric("Calculated yield", f"{p[\'yield\']:.3f} cu'
                         b'ft/sk", help="Calculated cement slurry yield in cubic feet per sack.'
                         b'")\n                c_met2.metric("Total sacks", f"{p[\'total_sacks\']:'
                         b'.1f} sks", f"~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n  '
                         b'              c_met3.metric("Fresh water", f"{p[\'mix_water\']:.2f} bb'
                         b'l", help="Pure Fresh Water required for the field slurry, bbl; excludes '
                         b'Dead Volume")\n                c_met4.metric("Total solution", f"{cal'
                         b'c_res[\'field_solution_bbl\']:.1f} bbl", help="Total fluid volume incl'
                         b'uding dissolved chemicals.")\n                c_met5.metric("Equivale'
                         b'nt slurry volume", _equivalent_slurry_volume(vol, p["mix_water"], p["dea'
                         b'd_vol"]), help=_EQUIVALENT_SLURRY_HELP)\n                c_base, c_wa'
                         b'ter, c_fluid = st.columns(3)\n                c_base.metric("Base flu'
                         b'id", f"{p[\'base_fluid_gal_sk\']:.3f} gal/sk", help="Pure Fresh Water '
                         b'per sack")\n'),
                        (b'            else:\n                # Manual entry fields if user over'
                         b'rides\n                col_ov1, col_ov2, col_ov3 = st.columns(3)\n    '
                         b'            with col_ov1:\n                    yd_ov_key = f"_{get_sl'
                         b'urry_key(slurry, \'yd_ov\')}_{load_sig}"\n',
                         b'            else:\n                # Manual entry fields if user over'
                         b'rides\n                col_ov1, col_ov2, col_ov3, col_ov4 = st.column'
                         b's(4)\n                with col_ov1:\n                    yd_ov_key = f'
                         b'"_{get_slurry_key(slurry, \'yd_ov\')}_{load_sig}"\n'),
                        (b'                    p["total_sacks"] = total_sacks_manual\n          '
                         b'          st.metric("Total sacks", f"{p[\'total_sacks\']:.1f} sks", f"'
                         b'~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n               '
                         b' p["manual_yield"] = p["yield"]\n                p["manual_mix_water"'
                         b'] = p["mix_water"]\n',
                         b'                    p["total_sacks"] = total_sacks_manual\n          '
                         b'          st.metric("Total sacks", f"{p[\'total_sacks\']:.1f} sks", f"'
                         b'~{p[\'total_sacks\']*0.05:.1f} MT", delta_color="off")\n               '
                         b' col_ov4.metric("Equivalent slurry volume", _equivalent_slurry_volume(vo'
                         b'l, p["mix_water"], p["dead_vol"]), help=_EQUIVALENT_SLURRY_HELP)\n   '
                         b'             p["manual_yield"] = p["yield"]\n                p["manua'
                         b'l_mix_water"] = p["mix_water"]\n')])}

def before_uat23_b2(source, filename, *, require_current=False):
    if filename not in UAT23_B2_CHANGES:
        return source
    pin, pairs = UAT23_B2_CHANGES[filename]
    if not require_current and not any(after in source for before, after in pairs):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1, filename
        source = source.replace(after, before, 1)
    assert sha256(source).hexdigest() == pin, filename
    return source


# UAT23-B3 exact preparation/Gel/source-owner inverse.
UAT23_B3_PARENT = "db81b80ffd55c0de73ca722a7b2fd19d6a3be6a7"
UAT23_B3_CHANGES = {'engineering_tools.py': ('d0aa28f47855307f84f59a0f87407c22525f60706c14f22f4465376edafe82d6',
                          [(b'    else:\n        problems = []\n        if has_preflush and not '
                            b'ss.get("preflush_calc"):\n            problems.append("Pre Flush not '
                            b'configured")\n        if "Spacer" in spacer_types:\n            fr'
                            b'om standalone_spacer import formulation_from_state\n',
                            b'    else:\n        problems = []\n        if has_preflush:\n       '
                            b'     if "preflush_config" not in ss:\n                if not ss.get("'
                            b'preflush_calc"):\n                    problems.append("Pre Flush not '
                            b'configured")\n            else:\n                from project_stat'
                            b'e import preflush_payload\n                try:\n                 '
                            b'   preflush_payload(ss["preflush_config"], ss.get("fluid_data", {}).'
                            b'get("Pre Flush"))\n                except (ValueError, TypeError, Ari'
                            b'thmeticError) as exc:\n                    problems.append(str(ex'
                            b'c))\n        if "Spacer" in spacer_types:\n            from standa'
                            b'lone_spacer import formulation_from_state\n'),
                           (b'                    try:\n                        _dynamic_fann(prefl'
                            b'ush_readings(ss), slurry)\n                    except ValueError:'
                            b'\n                        missing.append(slurry)\n',
                            b'                    try:\n                        _dynamic_fann(prefl'
                            b'ush_readings(ss), slurry)\n                        record = qc.get(sl'
                            b'urry, {})\n                        if any(row.get("selected") is True'
                            b' for row in record.get("rheology", {}).values()):\n                  '
                            b'          validate_lab_rheology(record, slurry)\n                    '
                            b'except ValueError:\n                        missing.append(slurry'
                            b')\n')]),
 'phase_10_procedure.py': ('66a0fc027dae2d8b17b3d68fb01c955bd3fb47ad7a050aac7e739b835da0df0e',
                           [(b'    """Project current canonical sources; only older projects use th'
                             b'e cache."""\n    config = st.session_state.get("preflush_config")'
                             b'\n    if config is None:\n        if not isinstance(cached, dict):'
                             b'\n            return {}\n',
                             b'    """Project current canonical sources; only older projects use th'
                             b'e cache."""\n    config = st.session_state.get("preflush_config")'
                             b'\n    if "preflush_config" not in st.session_state:\n        if no'
                             b't isinstance(cached, dict):\n            return {}\n'),
                            (b'        return {}\n    quantities = [info.get("volume")]\n    if k'
                             b'ind in {"Brine (Water + NaCl)", "Combined (Water + NaCl + Wash)"'
                             b'}:\n        quantities.append(config.get("nacl_multiplier", 126.0'
                             b'))\n',
                             b'        return {}\n    quantities = [info.get("volume")]\n    if "'
                             b'dead_vol" in config:\n        quantities.append(config["dead_vol"'
                             b'])\n    if kind in {"Brine (Water + NaCl)", "Combined (Water + Na'
                             b'Cl + Wash)"}:\n        quantities.append(config.get("nacl_multipl'
                             b'ier", 126.0))\n'),
                            (b'        preflush_calc = _preflush_report_payload(fluid_data, preflus'
                             b'h_calc)\n        pf_vol = safe_float(preflush_calc.get("volume_bb'
                             b'l"), None) if isinstance(preflush_calc, dict) else None\n        '
                             b'wash_amt = safe_float(preflush_calc.get("wash_gal", 0.0), None) if i'
                             b'sinstance(preflush_calc, dict) else None\n        if pf_vol is No'
                             b'ne or pf_vol <= 0 or wash_amt is None:\n            # Keep Phase '
                             b'X repairable; the existing marked-input gate blocks\n',
                             b'        preflush_calc = _preflush_report_payload(fluid_data, preflus'
                             b'h_calc)\n        pf_vol = safe_float(preflush_calc.get("volume_bb'
                             b'l"), None) if isinstance(preflush_calc, dict) else None\n        '
                             b'wash_amt = safe_float(preflush_calc.get("base_wash_gal", preflush_ca'
                             b'lc.get("wash_gal", 0.0)), None) if isinstance(preflush_calc, dict) e'
                             b'lse None\n        if pf_vol is None or pf_vol <= 0 or wash_amt is'
                             b' None:\n            # Keep Phase X repairable; the existing marke'
                             b'd-input gate blocks\n'),
                            (b'                        {name: state.get(f"cement_calc_{name}") for '
                             b'name in active}]\n    if job != materials_db.CT_JOB:\n        proc'
                             b'edure_source.append({"uat23_b1_word_procedure_revision": 1})\n   '
                             b' if any(name in active for name in ("Spacer Ahead", "Spacer Behind")'
                             b'):\n        procedure_source.append({"operational_spacers_contrac'
                             b't": 1 if job == materials_db.CT_JOB else 2})\n',
                             b'                        {name: state.get(f"cement_calc_{name}") for '
                             b'name in active}]\n    if job != materials_db.CT_JOB:\n        proc'
                             b'edure_source.append({"uat23_b1_word_procedure_revision": 2})\n   '
                             b' if any(name in active for name in ("Spacer Ahead", "Spacer Behind")'
                             b'):\n        procedure_source.append({"operational_spacers_contrac'
                             b't": 1 if job == materials_db.CT_JOB else 2})\n'),
                            (b'    return fingerprint({"context": {k: v for k, v in context.items()'
                             b'\n                                   if k not in ("generated_time'
                             b'stamp", "well_profile_report")},\n                        "templa'
                             b'te": template_hash, "word_output_revision": "UAT23-B1"})\n\n\n',
                             b'    return fingerprint({"context": {k: v for k, v in context.items()'
                             b'\n                                   if k not in ("generated_time'
                             b'stamp", "well_profile_report")},\n                        "templa'
                             b'te": template_hash, "word_output_revision": "UAT23-B3"})\n\n\n'),
                            (b'                raise\n    _word_fluid_rows([dict(fluid_data[name'
                             b'], name=name) for name in active_fluids if name in fluid_data])\n'
                             b'    if calculations_prepared:\n        from project_state import '
                             b'refresh_lab_payloads\n',
                             b'                raise\n    _word_fluid_rows([dict(fluid_data[name'
                             b'], name=name) for name in active_fluids if name in fluid_data])\n'
                             b'    if "Pre Flush" in active_fluids and "preflush_config" in st.sess'
                             b'ion_state:\n        from project_state import preflush_payload\n  '
                             b'      try:\n            preflush_payload(st.session_state["preflu'
                             b'sh_config"], fluid_data.get("Pre Flush"))\n        except (ValueE'
                             b'rror, TypeError, ArithmeticError):\n            invalidate_docume'
                             b'nt(st.session_state)\n            raise\n    if calculations_prepa'
                             b'red:\n        from project_state import refresh_lab_payloads\n'),
                            (b'                "density": f"{recipe[\'density_pcf\']:g}",\n       '
                             b'         "rows": rows,\n                "note_body": recipe["note'
                             b'"],\n                "lab_rows": [dict(row, **{\n                 '
                             b'   "Material Type": "Water" if row["Material"] == "Fresh Water" else'
                             b' material_types[row["Material"]],\n',
                             b'                "density": f"{recipe[\'density_pcf\']:g}",\n       '
                             b'         "rows": rows,\n                "note_body": recipe["note'
                             b'"] + f" Preparation includes {round_half_up(st.session_state[\'st'
                             b'andalone_spacer_config\'][\'dead_vol\'], 1):.1f} bbl Dead Volume.",'
                             b'\n                "lab_rows": [dict(row, **{\n                    '
                             b'"Material Type": "Water" if row["Material"] == "Fresh Water" else ma'
                             b'terial_types[row["Material"]],\n'),
                            (b'            "Name": "Fresh Water",\n            "Material Type": '
                             b'"Water",\n            "amount": f"{w_bbl:.1f} bbl",\n            "'
                             b'ratio": "-"\n        })\n',
                             b'            "Name": "Fresh Water",\n            "Material Type": '
                             b'"Water",\n            "amount": (f"{w_bbl:.1f} bbl (incl. {round_'
                             b'half_up(preflush_data[\'dead_vol_bbl\'], 1):.1f} bbl Dead Volume)"'
                             b'\n                       if isinstance(st.session_state.get("pref'
                             b'lush_config"), dict) and "dead_vol" in st.session_state["preflush_co'
                             b'nfig"]\n                       else f"{w_bbl:.1f} bbl"),\n        '
                             b'    "ratio": "-"\n        })\n')]),
 'phase_5_cement.py': ('711bff41fde7bb55ffc9055e65295cd61fa44234c468cb53a1774ed7fecb9ffe',
                       [(b'def _commit_custom_identity(slurry: str, row_index: int, field: str, wid'
                         b'get_key: str,\n                            revision_key: str, owner=N'
                         b'one) -> None:\n    table = st.session_state["cement_additives_dfs"][s'
                         b'lurry]\n    # A retired Custom input can still fire when a dropdown e'
                         b'dit takes over its row.\n    if row_index not in table.index or mater'
                         b'ials_db.resolve_known_material(table.at[row_index, "Name"]):\n',
                         b'def _commit_custom_identity(slurry: str, row_index: int, field: str, wid'
                         b'get_key: str,\n                            revision_key: str, owner=N'
                         b'one) -> None:\n    tables = st.session_state.get("cement_additives_df'
                         b's", {})\n    table = tables.get(slurry) if isinstance(tables, dict) e'
                         b'lse None\n    if not isinstance(table, pd.DataFrame) or slurry not in'
                         b' st.session_state.get("fluids_config", {}).get("active", []):\n      '
                         b'  return\n    # A retired Custom input can still fire when a dropdown'
                         b' edit takes over its row.\n    if row_index not in table.index or mat'
                         b'erials_db.resolve_known_material(table.at[row_index, "Name"]):\n')]),
 'phase_6_spacer.py': ('3a07d596a54f663dc26346a75e4875bdebda203e2290024b18efb8f94227984d',
                       [(b'    last widget edit into preflush_config before a phase-switch rerun ca'
                         b'n\n    garbage-collect this widget."""\n    st.session_state.setdefaul'
                         b't("preflush_config", {})[field] = st.session_state[widget_key]\n\n\n',
                         b'    last widget edit into preflush_config before a phase-switch rerun ca'
                         b'n\n    garbage-collect this widget."""\n    state = st.session_state\n '
                         b'   suffix = {"type": "type_select", "nacl_multiplier": "nacl_m", "wash_m'
                         b'ultiplier": "wash_m", "dead_vol": "dead_vol"}.get(field)\n    expecte'
                         b'd = f"_pf_{suffix}_{str(state.get(\'last_loaded_hash\', \'default_proje'
                         b'ct\'))}"\n    if ("Pre Flush" not in state.get("fluids_config", {}).ge'
                         b't("active", [])\n            or suffix is None or widget_key != expec'
                         b'ted or widget_key not in state):\n        return\n    config = state.s'
                         b'etdefault("preflush_config", {})\n    if config.get(field) != state[w'
                         b'idget_key] or field not in config:\n        config[field] = state[wid'
                         b'get_key]\n        invalidate_document(state)\n\n\n'),
                        (b'\ndef compute_preflush_payload(preflush_config: dict, pf_info: dict) '
                         b'-> dict:\n    """F1 (P0-01, owner-approved 2026-09-29): PURE recomput'
                         b'ation of the Phase X\n    preflush report payload from the source of '
                         b'truth (preflush_config + the\n    Phase IV fluid row), with exactly t'
                         b'he semantics render() below applies\n    when it builds its transient'
                         b' preflush_calc byproduct.\n\n    Why this exists: preflush_calc is a P'
                         b'hase-VI render byproduct and goes\n    STALE when Phase IV volume/den'
                         b'sity edits are followed by direct sidebar\n    navigation to Phase X '
                         b'\xe2\x80\x94 live-proven: the Word report printed 80 bbl while\n    th'
                         b'e fluid truth was 25 bbl, with the readiness checklist still saying\n'
                         b"    'ok' (engineering_tools.compute_phase_status only checks that\n  "
                         b'  preflush_calc is non-empty, never that it agrees with fluid_data).'
                         b'\n    Phase X now calls this at Word-build time, so the report can ne'
                         b'ver publish\n    an outdated snapshot. render() keeps writing preflus'
                         b"h_calc as before \xe2\x80\x94 it\n    remains the 'Phase VI was config"
                         b"ured' readiness marker.\n\n    Numeric reads use safe_float: garbage m"
                         b"ust surface through Phase X's\n    unreadable-volume gate, not as a r"
                         b"aw ValueError here (mirrors render()'s\n    float() reads for every w"
                         b'ell-formed session).\n    """\n    config = preflush_config or {}\n    '
                         b'info = pf_info or {}\n    kind = str(config.get("type", "Combined (Wa'
                         b'ter + NaCl + Wash)"))\n    # Same type canonicalization render() appl'
                         b'ies before its branches.\n    if kind in ("Chemical Wash", "Water + C'
                         b'hemical Wash"):\n        kind = "Water + Chemical Wash"\n    elif kind'
                         b' in ("Combined / Custom", "Combined (Water + NaCl + Wash)"):\n       '
                         b' kind = "Combined (Water + NaCl + Wash)"\n\n    pf_vol = safe_float(in'
                         b'fo.get("volume", 0.0))\n    pf_density_str = str(info.get("density", '
                         b'"80.0"))\n    pf_eff_density = safe_float(info.get("effective_density'
                         b'", 80.0), 80.0)\n\n    water_amt = round_half_up(pf_vol, 1)\n    nacl_a'
                         b'mt = 0.0\n    wash_amt = 0.0\n    nacl_mult = 0.0\n    wash_mult = 0.0\n'
                         b'    if kind == "Water + Chemical Wash":\n        wash_mult = safe_flo'
                         b'at(config.get("wash_multiplier", 3.0))\n        wash_amt = round_half'
                         b'_up(pf_vol * wash_mult, 1)\n    elif kind == "Brine (Water + NaCl)":\n'
                         b'        nacl_mult = safe_float(config.get("nacl_multiplier", 126.0))'
                         b'\n        nacl_amt = round_half_up(pf_vol * nacl_mult, 1)\n    elif ki'
                         b'nd == "Fresh Water Only":\n        pass\n    else:  # Combined (Water '
                         b"+ NaCl + Wash) \xe2\x80\x94 render()'s else branch\n        nacl_mult "
                         b'= safe_float(config.get("nacl_multiplier", 126.0))\n        wash_mult'
                         b' = safe_float(config.get("wash_multiplier", 3.0))\n        nacl_amt ='
                         b' round_half_up(pf_vol * nacl_mult, 1)\n        wash_amt = round_half_'
                         b'up(pf_vol * wash_mult, 1)\n\n    return {\n        "type": kind,\n      '
                         b'  "volume_bbl": pf_vol,\n        "density_pcf": pf_density_str,\n     '
                         b'   "effective_density": pf_eff_density,\n        "nacl_lbs": nacl_amt'
                         b',\n        "wash_gal": wash_amt,\n        "water_bbl": water_amt,\n    '
                         b'    "nacl_multiplier": nacl_mult,\n        "wash_multiplier": wash_mu'
                         b'lt,\n    }\n\ndef render():\n',
                         b'\ndef compute_preflush_payload(preflush_config: dict, pf_info: dict) '
                         b'-> dict:\n    """Compatibility entry to the single current preparatio'
                         b'n authority."""\n    from project_state import preflush_payload\n    r'
                         b'eturn preflush_payload(preflush_config, pf_info)\n\n\ndef render():\n'),
                        (b'            "type": "Combined (Water + NaCl + Wash)",\n            "n'
                         b'acl_multiplier": 126.0,\n            "wash_multiplier": 3.0\n        }'
                         b'\n    if "spacer_dfs" not in st.session_state:\n',
                         b'            "type": "Combined (Water + NaCl + Wash)",\n            "n'
                         b'acl_multiplier": 126.0,\n            "wash_multiplier": 3.0, "dead_vo'
                         b'l": None\n        }\n    if "spacer_dfs" not in st.session_state:\n'),
                        (b'        if kind in ("Water + Chemical Wash", "Chemical Wash", "Combined '
                         b'(Water + NaCl + Wash)", "Combined / Custom") and "wash_multiplier" in co'
                         b'nfig:\n            bounded.append((config, "wash_multiplier", "Preflu'
                         b'sh wash ratio", 0.0, None, False))\n        if repair_invalid_inputs('
                         b'bounded, f"phase6_{load_sig}"):\n            return\n',
                         b'        if kind in ("Water + Chemical Wash", "Chemical Wash", "Combined '
                         b'(Water + NaCl + Wash)", "Combined / Custom") and "wash_multiplier" in co'
                         b'nfig:\n            bounded.append((config, "wash_multiplier", "Preflu'
                         b'sh wash ratio", 0.0, None, False))\n        if config.get("dead_vol")'
                         b' is not None:\n            bounded.append((config, "dead_vol", "Pre F'
                         b'lush Dead Volume", 0.0, None, False))\n        if repair_invalid_inpu'
                         b'ts(bounded, f"phase6_{load_sig}"):\n            return\n'),
                        (b'            )\n\n        nacl_mult = 0.0\n        wash_mult = 0.0\n     '
                         b'   nacl_amt = 0.0\n        wash_amt = 0.0\n        water_amt = round_h'
                         b'alf_up(pf_vol, 1)\n\n        if selected_type == "Fresh Water Only":\n '
                         b'           st.info(f"**Water volume required:** {water_amt:.1f} bbl (Pur'
                         b'e Fresh Water - No Additives)")\n            st.info(f"**Generated No'
                         b'te:** Pump **{water_amt:.1f} bbl** Fresh Water ahead as mechanical wash.'
                         b'")\n\n        elif selected_type == "Water + Chemical Wash":\n         '
                         b'   col1, col2, col3 = st.columns(3)\n            with col1:\n         '
                         b'       st.info(f"**Base water:**\\n\\n**{water_amt:.1f}** bbl")\n      '
                         b'      with col2:\n                wash_mult = st.number_input(\n',
                         b'            )\n\n        dead_key = f"_pf_dead_vol_{load_sig}"\n       '
                         b' if dead_key not in st.session_state:\n            st.session_state[d'
                         b'ead_key] = pf_cfg.get("dead_vol", 0.0)\n        st.number_input("Dead'
                         b' volume (bbl)", min_value=0.0, value=None, step=1.0, key=dead_key,\n '
                         b'                       on_change=_commit_preflush_param, args=("dead_vol'
                         b'", dead_key),\n                        help="Additional Fresh Water f'
                         b'or preparation; the programmed pumped volume is unchanged.")\n       '
                         b' try:\n            payload = compute_preflush_payload(pf_cfg, pf_info'
                         b')\n        except (ValueError, TypeError, ArithmeticError) as exc:\n  '
                         b'          st.session_state["preflush_calc"] = None\n            inval'
                         b'idate_document(st.session_state)\n            st.warning(str(exc))\n  '
                         b'          return\n        nacl_mult = payload["nacl_multiplier"]\n    '
                         b'    wash_mult = payload["wash_multiplier"]\n        nacl_amt = payloa'
                         b'd["nacl_lbs"]\n        wash_amt = payload["wash_gal"]\n        water_a'
                         b'mt = payload["water_bbl"]\n\n        if selected_type == "Fresh Water '
                         b'Only":\n            st.info(f"**Water volume required:** {water_amt:.'
                         b'1f} bbl (Pure Fresh Water - No Additives)")\n            st.info(f"**'
                         b'Generated Note:** Pump **{pf_vol:.1f} bbl** Fresh Water ahead as mechani'
                         b'cal wash.")\n\n        elif selected_type == "Water + Chemical Wash":\n'
                         b'            col1, col2, col3 = st.columns(3)\n            with col1:\n'
                         b'                st.info(f"**Preparation water:**\\n\\n**{water_amt:.1f'
                         b'}** bbl")\n            with col2:\n                wash_mult = st.numb'
                         b'er_input(\n'),
                        (b'                pf_cfg["wash_multiplier"] = wash_mult\n            wi'
                         b'th col3:\n                wash_amt = round_half_up(pf_vol * wash_mult'
                         b', 1)\n                st.info(f"**Chemical wash amount:**\\n\\n**{wash_'
                         b'amt:.1f}** gal")\n            st.info(f"**Generated Note:** Mix **{wa'
                         b'sh_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water."'
                         b')\n',
                         b'                pf_cfg["wash_multiplier"] = wash_mult\n            wi'
                         b'th col3:\n                wash_amt = payload["wash_gal"]\n            '
                         b'    st.info(f"**Chemical wash amount:**\\n\\n**{wash_amt:.1f}** gal")\n'
                         b'            st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Che'
                         b'mical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n'),
                        (b'            col1, col2, col3 = st.columns(3)\n            with col1:\n'
                         b'                st.info(f"**Base water:**\\n\\n**{water_amt:.1f}** bbl'
                         b'")\n            with col2:\n                nacl_mult = st.number_inpu'
                         b't(\n',
                         b'            col1, col2, col3 = st.columns(3)\n            with col1:\n'
                         b'                st.info(f"**Preparation water:**\\n\\n**{water_amt:.1f'
                         b'}** bbl")\n            with col2:\n                nacl_mult = st.numb'
                         b'er_input(\n'),
                        (b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            wi'
                         b'th col3:\n                nacl_amt = round_half_up(pf_vol * nacl_mult'
                         b', 1)\n                st.info(f"**NaCl amount:**\\n\\n**{nacl_amt:.1f}*'
                         b'* lb")\n            st.info(f"**Generated Note:** Dissolve **{nacl_am'
                         b't:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n',
                         b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            wi'
                         b'th col3:\n                nacl_amt = payload["nacl_lbs"]\n            '
                         b'    st.info(f"**NaCl amount:**\\n\\n**{nacl_amt:.1f}** lb")\n          '
                         b'  st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in '
                         b'**{water_amt:.1f} bbl** Fresh Water.")\n'),
                        (b'            col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, 1.2]'
                         b')\n            with col1:\n                st.info(f"**Base water:**\\n'
                         b'\\n**{water_amt:.1f}** bbl")\n            with col2:\n                n'
                         b'acl_mult = st.number_input(\n',
                         b'            col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, 1.2]'
                         b')\n            with col1:\n                st.info(f"**Preparation wat'
                         b'er:**\\n\\n**{water_amt:.1f}** bbl")\n            with col2:\n          '
                         b'      nacl_mult = st.number_input(\n'),
                        (b'                )\n                pf_cfg["nacl_multiplier"] = nacl_m'
                         b'ult\n                nacl_amt = round_half_up(pf_vol * nacl_mult, 1)\n'
                         b'                st.info(f"**NaCl:** {nacl_amt:.1f} lb")\n            '
                         b'with col3:\n',
                         b'                )\n                pf_cfg["nacl_multiplier"] = nacl_m'
                         b'ult\n                nacl_amt = payload["nacl_lbs"]\n                s'
                         b't.info(f"**NaCl:** {nacl_amt:.1f} lb")\n            with col3:\n'),
                        (b'                )\n                pf_cfg["wash_multiplier"] = wash_m'
                         b'ult\n                wash_amt = round_half_up(pf_vol * wash_mult, 1)\n'
                         b'                st.info(f"**Wash:** {wash_amt:.1f} gal")\n           '
                         b' with col4:\n                st.metric("Total fluid", f"{water_amt:.1'
                         b'f} bbl")\n            st.info(f"**Generated Note:** Dissolve **{nacl_'
                         b'amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{w'
                         b'ater_amt:.1f} bbl** Fresh Water.")\n\n        # Expose payload for Pha'
                         b'se X report automation\n        st.session_state["preflush_calc"] = {'
                         b'\n            "type": selected_type,\n            "volume_bbl": pf_vol'
                         b',\n            "density_pcf": pf_density_str,\n            "effective_'
                         b'density": pf_eff_density,\n            "nacl_lbs": nacl_amt,\n        '
                         b'    "wash_gal": wash_amt,\n            "water_bbl": water_amt,\n      '
                         b'      "nacl_multiplier": nacl_mult,\n            "wash_multiplier": w'
                         b'ash_mult\n        }\n\n        st.markdown("---")\n',
                         b'                )\n                pf_cfg["wash_multiplier"] = wash_m'
                         b'ult\n                wash_amt = payload["wash_gal"]\n                s'
                         b't.info(f"**Wash:** {wash_amt:.1f} gal")\n            with col4:\n     '
                         b'           st.metric("Preparation water", f"{water_amt:.1f} bbl")\n  '
                         b'          st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** '
                         b'NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} b'
                         b'bl** Fresh Water.")\n\n        # Transient view of the current canonic'
                         b'al preparation.\n        st.session_state["preflush_calc"] = payload\n'
                         b'\n        st.markdown("---")\n')]),
 'phase_7_lab.py': ('bb8e6005fa5bc193eea50123ac6a18de9a984c37378ae6070a436277de598f38',
                    [(b'import re\nimport materials_db\nfrom rheology import RPM_ORDER, RHEOLOGY_D'
                      b'ATASETS, new_rheology_dataset\nfrom project_state import invalidate_docum'
                      b'ent\nfrom project_state import mud_lab_source\n',
                      b'import re\nimport materials_db\nfrom rheology import RPM_ORDER, RHEOLOGY_D'
                      b'ATASETS, new_rheology_dataset, calculate_cemcade_bingham\nfrom project_st'
                      b'ate import invalidate_document\nfrom project_state import mud_lab_source\n'),
                     (b'        state["lab_qc_params"][slurry]["reviewed"] = False\n        inval'
                      b'idate_document(state)\n        row.setdefault("gel_10_sec", "-")\n        '
                      b'row.setdefault("gel_10_min", "-")\n        row["readings"][str(rpm)] = va'
                      b'lue\n        return\n',
                      b'        state["lab_qc_params"][slurry]["reviewed"] = False\n        inval'
                      b'idate_document(state)\n        row.setdefault("gel_10_sec", "")\n        r'
                      b'ow.setdefault("gel_10_min", "")\n        row["readings"][str(rpm)] = valu'
                      b'e\n        return\n'),
                     (b'    data = qc.setdefault("rheology", {})\n    initial = new_rheology_data'
                      b'set()\n    if slurry in ("Pre Flush", "Diesel"):\n        initial.update(g'
                      b'el_10_sec="-", gel_10_min="-")\n    row = data.setdefault(dataset, initia'
                      b'l)\n    if rpm is None:\n',
                      b'    data = qc.setdefault("rheology", {})\n    initial = new_rheology_data'
                      b'set()\n    row = data.setdefault(dataset, initial)\n    if rpm is None:\n'),
                     (b'        row["readings"][str(rpm)] = st.session_state[widget_key]\n    if '
                      b'slurry == materials_db.MUD_LAB_FLUID:\n        row.setdefault("gel_10_sec'
                      b'", "-")\n        row.setdefault("gel_10_min", "-")\n        qc["reviewed"]'
                      b' = False\n    if slurry == "Spacer":\n',
                      b'        row["readings"][str(rpm)] = st.session_state[widget_key]\n    if '
                      b'slurry == materials_db.MUD_LAB_FLUID:\n        row.setdefault("gel_10_sec'
                      b'", "")\n        row.setdefault("gel_10_min", "")\n        qc["reviewed"] ='
                      b' False\n    if slurry == "Spacer":\n'),
                     (b'    for dataset, label in RHEOLOGY_DATASETS:\n        initial = new_rheol'
                      b'ogy_dataset()\n        if slurry in ("Pre Flush", "Diesel"):\n            '
                      b'initial.update(gel_10_sec="-", gel_10_min="-")\n        row = data.setdef'
                      b'ault(dataset, initial)\n        if slurry == "Diesel":\n            for fi'
                      b'eld in ("gel_10_sec", "gel_10_min"):\n                row.setdefault(fiel'
                      b'd, "-")\n        prefix = f"_rheo_{token}_{dataset}_"\n        key = prefi'
                      b'x + "selected_" + load_sig\n',
                      b'    for dataset, label in RHEOLOGY_DATASETS:\n        initial = new_rheol'
                      b'ogy_dataset()\n        row = data.setdefault(dataset, initial)\n        if'
                      b' slurry == "Diesel":\n            for field in ("gel_10_sec", "gel_10_min'
                      b'"):\n                row.setdefault(field, "")\n        prefix = f"_rheo_{'
                      b'token}_{dataset}_"\n        key = prefix + "selected_" + load_sig\n'),
                     (b'            if key not in st.session_state:\n                value = row.'
                      b'get(field, "")\n                st.session_state[key] = "" if value is No'
                      b'ne else str(value)\n            column.text_input(gel_label, key=key,\n   '
                      b'                           on_change=_commit_rheology,\n                 '
                      b'             args=(slurry, dataset, field, key),\n                       '
                      b'       help="Enter a finite measured number or \'-\'. Blank is unfinished.'
                      b'")\n    try:\n        result, issues = build_lab_rheology(qc, slurry)\n',
                      b'            if key not in st.session_state:\n                value = row.'
                      b'get(field, "")\n                st.session_state[key] = "" if value is No'
                      b'ne or value == "-" else str(value)\n            column.text_input(gel_lab'
                      b'el, key=key,\n                              on_change=_commit_rheology,\n '
                      b'                             args=(slurry, dataset, field, key),\n       '
                      b'                       help="Enter a finite measured number. Both Gel fi'
                      b'elds are required for a selected dataset.")\n    try:\n        result, iss'
                      b'ues = build_lab_rheology(qc, slurry)\n'),
                     (b'    """Measured source and ordinary Bingham display only; never HB or Wo'
                      b'rd admission."""\n    name = materials_db.MUD_LAB_FLUID\n    qc = st.sessi'
                      b'on_state["lab_qc_params"].setdefault(name, {})\n    data = qc.setdefault('
                      b'"rheology", {})\n    initial = new_rheology_dataset()\n    initial.update('
                      b'gel_10_sec="-", gel_10_min="-")\n    row = data.setdefault("bhct_down", i'
                      b'nitial)\n    if not isinstance(row, dict) or not isinstance(row.get("read'
                      b'ings"), dict):\n        st.warning("Mud requires a canonical BHCT Ramp-Do'
                      b'wn measurement record; reload/correct the invalid draft.")\n',
                      b'    """Measured source and ordinary Bingham display only; never HB or Wo'
                      b'rd admission."""\n    name = materials_db.MUD_LAB_FLUID\n    # An unselect'
                      b'ed empty form is not an operator-created measured record.\n    qc = st.se'
                      b'ssion_state["lab_qc_params"].get(name, {})\n    data = qc.get("rheology",'
                      b' {})\n    row = data.get("bhct_down", new_rheology_dataset())\n    if not '
                      b'isinstance(row, dict) or not isinstance(row.get("readings"), dict):\n    '
                      b'    st.warning("Mud requires a canonical BHCT Ramp-Down measurement reco'
                      b'rd; reload/correct the invalid draft.")\n'),
                     (b'            if key not in st.session_state:\n                value = row.'
                      b'get(field, "")\n                st.session_state[key] = "" if value is No'
                      b'ne else str(value)\n            column.text_input(label, key=key,\n       '
                      b'                       on_change=_commit_rheology, args=(name, "bhct_dow'
                      b'n", field, key),\n                              help="Measured lbf/100 ft'
                      b'\xc2\xb2. Missing Gel holds CFW128; ordinary Bingham display is unchanged.'
                      b'")\n    try:\n        mud_lab_readings(st.session_state)\n        current ='
                      b' mud_lab_source_signature(st.session_state)\n        display = {"selected'
                      b'": True, "readings": row["readings"], "gel_10_sec": "-", "gel_10_min": "'
                      b'-"}\n        result, issues = build_lab_rheology({"rheology": {"bhct_down'
                      b'": display}}, name)\n        if issues:\n            raise ValueError("; "'
                      b'.join(issues))\n        values = result["bhct_down"]\n    except (ValueErr'
                      b'or, TypeError, OverflowError) as exc:\n        st.warning(str(exc))\n',
                      b'            if key not in st.session_state:\n                value = row.'
                      b'get(field, "")\n                st.session_state[key] = "" if value is No'
                      b'ne or value == "-" else str(value)\n            column.text_input(label, '
                      b'key=key,\n                              on_change=_commit_rheology, args='
                      b'(name, "bhct_down", field, key),\n                              help="Mea'
                      b'sured lbf/100 ft\xc2\xb2. Both numeric Gel values are required for confirm'
                      b'ation; ordinary Bingham display is unchanged.")\n    try:\n        mud_lab'
                      b'_readings(st.session_state)\n        current = mud_lab_source_signature(s'
                      b't.session_state)\n        values = calculate_cemcade_bingham((rpm, row["r'
                      b'eadings"].get(str(rpm))) for rpm in RPM_ORDER)\n        if not values["is'
                      b'_valid_bingham"]:\n            raise ValueError(values["validation_messag'
                      b'e"])\n    except (ValueError, TypeError, OverflowError) as exc:\n        s'
                      b't.warning(str(exc))\n'),
                     (b'    columns[0].metric("PV (cP)", f"{values[\'pv_cp\']:.3f}")\n    columns[1'
                      b'].metric("Ty (lbf/100ft\xc2\xb2)", f"{values[\'ty_lbf_100ft2\']:.2f}")\n '
                      b'   signatures = st.session_state.setdefault("lab_source_signatures", {})'
                      b'\n    if (qc.get("reviewed") is True and signatures.get(name) == current\n'
                      b'            and qc.get("review_signature") == lab_review_signature(qc, N'
                      b'one)):\n        st.success("Measured Mud BHCT Ramp-Down readings reviewed'
                      b' for the current Mud context.")\n    elif st.button("Confirm measured Mud'
                      b' lab results", key="_confirm_mud_lab_" + load_sig,\n                   he'
                      b'lp="Confirm these seven actual measured dials; physical instrument prove'
                      b'nance remains unverified."):\n        signatures[name] = current\n        '
                      b'qc["reviewed"] = True\n',
                      b'    columns[0].metric("PV (cP)", f"{values[\'pv_cp\']:.3f}")\n    columns[1'
                      b'].metric("Ty (lbf/100ft\xc2\xb2)", f"{values[\'ty_lbf_100ft2\']:.2f}")\n '
                      b'   _, gel_issues = build_lab_rheology(qc, name)\n    if gel_issues:\n     '
                      b'   st.warning("Enter both numeric measured Gel values before confirming '
                      b'Mud lab results.")\n    signatures = st.session_state.setdefault("lab_sou'
                      b'rce_signatures", {})\n    if (not gel_issues and qc.get("reviewed") is Tr'
                      b'ue and signatures.get(name) == current\n            and qc.get("review_si'
                      b'gnature") == lab_review_signature(qc, None)):\n        st.success("Measur'
                      b'ed Mud BHCT Ramp-Down readings reviewed for the current Mud context.")\n '
                      b'   elif st.button("Confirm measured Mud lab results", key="_confirm_mud_'
                      b'lab_" + load_sig,\n                   help="Confirm these seven actual me'
                      b'asured dials and both numeric Gel values; physical instrument provenance'
                      b' remains unverified.",\n                   disabled=bool(gel_issues)):\n  '
                      b'      signatures[name] = current\n        qc["reviewed"] = True\n'),
                     (b'                    st.session_state["lab_qc_params"][slurry] = {"rheolo'
                      b'gy": {"bhct_down": {\n                        "selected": True, "readings'
                      b'": deepcopy(readings),\n                        "gel_10_sec": "-", "gel_1'
                      b'0_min": "-"}}}\n            # An untouched empty editor is not a current '
                      b'measured record. The\n            # callback owns its first canonical wri'
                      b'te; valid legacy data can\n',
                      b'                    st.session_state["lab_qc_params"][slurry] = {"rheolo'
                      b'gy": {"bhct_down": {\n                        "selected": True, "readings'
                      b'": deepcopy(readings),\n                        "gel_10_sec": "", "gel_10'
                      b'_min": ""}}}\n            # An untouched empty editor is not a current me'
                      b'asured record. The\n            # callback owns its first canonical write'
                      b'; valid legacy data can\n')]),
 'project_io.py': ('20ec22a012d42de360cd84d54ffcbec923896b5a228e48b540d1e8f91a2518d2',
                   [(b'        elif value is not None and not isinstance(value, (date, datetime'
                     b')):\n            raise ValueError("report_date must be a date or an unfin'
                     b'ished blank.")\n    if "standalone_spacer_config" in data:\n        from s'
                     b'tandalone_spacer import validate_config\n',
                     b'        elif value is not None and not isinstance(value, (date, datetime'
                     b')):\n            raise ValueError("report_date must be a date or an unfin'
                     b'ished blank.")\n    if "preflush_config" in data:\n        _check_numeric_'
                     b'fields(data["preflush_config"], ("dead_vol",), "preflush_config",\n      '
                     b'                        nullable=("dead_vol",), nonnegative=("dead_vol",'
                     b'))\n    if "standalone_spacer_config" in data:\n        from standalone_sp'
                     b'acer import validate_config\n')]),
 'project_state.py': ('4153111f07b95de3584b7d6f278b30ef88179e0b15083af9f7dab377cc309709',
                      [(b'\n\ndef refresh_preflush(state):\n    if "Pre Flush" not in state.get("'
                        b'fluids_config", {}).get("active", []):\n',
                        b'\n\ndef preflush_payload(config, info):\n    """Current nominal pumping'
                        b' and gross preparation; never consume a cache."""\n    from engineering_t'
                        b'ools import require_nonnegative_number\n    if not isinstance(config, dic'
                        b't) or not isinstance(info, dict):\n        raise ValueError("Pre Flush: r'
                        b'eview the Phase VI formulation and Phase IV fluid.")\n    kind = {"Chemic'
                        b'al Wash": "Water + Chemical Wash",\n            "Combined / Custom": "Com'
                        b'bined (Water + NaCl + Wash)"}.get(config.get("type"), config.get("type")'
                        b')\n    if kind not in {"Fresh Water Only", "Water + Chemical Wash", "Brin'
                        b'e (Water + NaCl)", "Combined (Water + NaCl + Wash)"}:\n        raise Valu'
                        b'eError("Pre Flush: review the fluid type in Phase VI.")\n    def number(v'
                        b'alue, label):\n        if isinstance(value, bool):\n            raise '
                        b'ValueError(f"{label}: enter a finite numeric value, not a boolean.")\n   '
                        b'     return require_nonnegative_number(value, label)\n    volume = number'
                        b'(info.get("volume"), "Pre Flush volume")\n    density = require_fluid_den'
                        b'sity("Pre Flush", info.get("density"))\n    effective = require_positive_'
                        b'density(info["effective_density"]) if "effective_density" in info else d'
                        b'ensity\n    # Absence is an old base-recipe record; a present blank remai'
                        b'ns unfinished.\n    dead = number(config["dead_vol"], "Pre Flush Dead Vol'
                        b'ume") if "dead_vol" in config else 0.0\n    salt = (number(config.get("na'
                        b'cl_multiplier", 126.0), "Pre Flush NaCl ratio")\n            if kind in {'
                        b'"Brine (Water + NaCl)", "Combined (Water + NaCl + Wash)"} else 0.0)\n    '
                        b'wash = (number(config.get("wash_multiplier", 3.0), "Pre Flush Wash ratio'
                        b'")\n            if kind in {"Water + Chemical Wash", "Combined (Water + N'
                        b'aCl + Wash)"} else 0.0)\n    prepared = volume + dead\n    amounts = ('
                        b'prepared, prepared * salt, prepared * wash, volume * salt, volume * wash'
                        b')\n    if not all(math.isfinite(value) for value in amounts):\n       '
                        b' raise ValueError("Pre Flush: preparation quantities must remain finite.'
                        b'")\n    try:\n        rounded = tuple(round_half_up(value, 1) for valu'
                        b'e in amounts)\n    except (ValueError, TypeError, ArithmeticError):\n '
                        b'       raise ValueError("Pre Flush: preparation quantities exceed the su'
                        b'pported display precision.") from None\n    return {"type": kind, "volume'
                        b'_bbl": volume, "density_pcf": str(info["density"]),\n            "effecti'
                        b've_density": effective, "water_bbl": rounded[0],\n            "water_base'
                        b'_bbl": volume, "water_total_bbl": prepared, "dead_vol_bbl": dead,\n      '
                        b'      "nacl_multiplier": salt, "wash_multiplier": wash,\n            "nac'
                        b'l_lbs": rounded[1], "wash_gal": rounded[2],\n            "base_nacl_lbs":'
                        b' rounded[3], "base_wash_gal": rounded[4]}\n\n\ndef refresh_preflush(sta'
                        b'te):\n    if "Pre Flush" not in state.get("fluids_config", {}).get("activ'
                        b'e", []):\n'),
                       (b'    if not isinstance(cfg, dict):\n        return ["Pre Flush: open Phase'
                        b' VI to review the formulation before export."]\n    kind = cfg.get("type"'
                        b')\n    kind = {"Chemical Wash": "Water + Chemical Wash", "Combined / Cust'
                        b'om": "Combined (Water + NaCl + Wash)"}.get(kind, kind)\n    if kind not i'
                        b'n {"Fresh Water Only", "Water + Chemical Wash", "Brine (Water + NaCl)", '
                        b'"Combined (Water + NaCl + Wash)"}:\n        return ["Pre Flush: review th'
                        b'e fluid type in Phase VI before export."]\n    info = state["fluid_data"]'
                        b'["Pre Flush"]\n    volume = float(info["volume"])\n    salt = float(cf'
                        b'g.get("nacl_multiplier", 126.0)) if kind in {"Brine (Water + NaCl)", "Co'
                        b'mbined (Water + NaCl + Wash)"} else 0.0\n    wash = float(cfg.get("wash_m'
                        b'ultiplier", 3.0)) if kind in {"Water + Chemical Wash", "Combined (Water '
                        b'+ NaCl + Wash)"} else 0.0\n    state["preflush_calc"] = {\n        "ty'
                        b'pe": kind, "volume_bbl": volume, "density_pcf": info["density"],\n       '
                        b' "effective_density": info["effective_density"], "water_bbl": round_half'
                        b'_up(volume, 1),\n        "nacl_multiplier": salt, "wash_multiplier": wash'
                        b',\n        "nacl_lbs": round_half_up(volume * salt, 1), "wash_gal": round'
                        b'_half_up(volume * wash, 1),\n    }\n    return []\n\n',
                        b'    if not isinstance(cfg, dict):\n        return ["Pre Flush: open Phase'
                        b' VI to review the formulation before export."]\n    try:\n        stat'
                        b'e["preflush_calc"] = preflush_payload(cfg, state.get("fluid_data", {}).g'
                        b'et("Pre Flush"))\n    except (ValueError, TypeError, ArithmeticError) as '
                        b'exc:\n        state["preflush_calc"] = None\n        invalidate_docume'
                        b'nt(state)\n        return [str(exc)]\n    return []\n\n'),
                       (b'    for slurry in state.get("fluids_config", {}).get("active", []):\n    '
                        b'    if cement_only and slurry not in materials_db.PLACEMENT_SLURRIES:\n  '
                        b'          continue\n        if slurry == "Spacer":\n',
                        b'    for slurry in state.get("fluids_config", {}).get("active", []):\n    '
                        b'    if cement_only and slurry not in materials_db.PLACEMENT_SLURRIES:\n  '
                        b'          continue\n        if slurry in (*materials_db.RHEOLOGY_ONLY_FLU'
                        b'IDS, materials_db.MUD_LAB_FLUID):\n            qc = state.get("lab_qc_par'
                        b'ams", {}).get(slurry, {})\n            if isinstance(qc, dict) and any(ro'
                        b'w.get("selected") is True for row in qc.get("rheology", {}).values()):\n '
                        b'               try:\n                    validate_lab_rheology(qc, slurry'
                        b')\n                except ValueError as exc:\n                    issu'
                        b'es.append(f"{slurry}: Phase VII {exc}.")\n            continue\n      '
                        b'  if slurry == "Spacer":\n')]),
 'rheology.py': ('171f5ed4c15871a715ab652b7955355eaf2d9040287bc69094785532a64d877e',
                 [(b"def _gel(value):\n    if value == '-':\n        return value\n    return _n"
                   b'umeric(value)\n\n',
                   b"def _gel(value):\n    if value == '-':\n        return None  # Historical unfi"
                   b'nished draft, never a measured Gel.\n    return _numeric(value)\n\n'),
                  (b"                    if row[field] is None:\n                        row['is_v"
                   b"alid_bingham'] = False\n                        row['validation_message']"
                   b' = "Enter both Gel fields (finite number or \'-\')"\n            except (Va'
                   b"lueError, ZeroDivisionError, OverflowError) as exc:\n                row['val"
                   b"idation_message'] = str(exc)\n",
                   b"                    if row[field] is None:\n                        row['is_v"
                   b"alid_bingham'] = False\n                        row['validation_message']"
                   b' = "Enter both measured Gel fields (finite numbers)"\n            except (Val'
                   b"ueError, ZeroDivisionError, OverflowError) as exc:\n                row['vali"
                   b"dation_message'] = str(exc)\n")])}

def before_uat23_b3(source, filename, *, require_current=False):
    source = before_r4a_b3_capability(source, filename)
    source = before_pr59_recovery(source, filename)
    source = before_uat23_mud_gel_recovery(source, filename)
    if filename not in UAT23_B3_CHANGES:
        return source
    pin, pairs = UAT23_B3_CHANGES[filename]
    if not require_current and (sha256(source).hexdigest() == pin or not any(after in source for before, after in pairs)):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1, filename
        source = source.replace(after, before, 1)
    assert sha256(source).hexdigest() == pin, filename
    return source


# Final integration: exact UI validation boundary, fixed accepted B3 reference.
UAT23_MUD_GEL_B3_SHA256 = '639b99b7fc204f3a98e856b0bd7d7f681d63793caa3e80a3354d122dfb7c2ff5'
UAT23_MUD_GEL_CHANGE = (b'    _, gel_issues = build_lab_rheology(qc, name)\n', b'    try:\n        _, gel_issues = build_lab_rheology(qc, name)\n    except ValueError as exc:\n        gel_issues = [str(exc)]\n')

def before_uat23_mud_gel_recovery(source, filename, *, require_current=False):
    if filename != 'phase_7_lab.py':
        return source
    before, after = UAT23_MUD_GEL_CHANGE
    if not require_current and after not in source:
        return source
    assert source.count(after) == 1, filename
    original = source.replace(after, before, 1)
    assert sha256(original).hexdigest() == UAT23_MUD_GEL_B3_SHA256, filename
    return original


# PR59: exact inverse to fixed published failed candidate; no numerical authority changed.
PR59_PARENT = 'ccb2512d60f9731075c9353402fe6656ebd83864'
PR59_CHANGES = {'main.py': ('43f90f902d2698bd441221d51740617fcb4c447e14349467bb60045a1d084262',
             [(b'    from well_profile import geometry_defaults, geothermal_defaults\n    from project_sta'
               b'te import DOC_CONTROL_DEFAULTS, lab_source_signature, request_description_for_job\n    fr'
               b'om phase_9_centralizer import new_config\n    from phase_5_cement import REQUIRED_ADDITIV'
               b'E_COLUMNS\n',
               b'    from well_profile import geometry_defaults, geothermal_defaults\n    from project_sta'
               b'te import DOC_CONTROL_DEFAULTS, lab_source_signature, request_description_for_job\n    fr'
               b'om copy import deepcopy\n    from phase_9_centralizer import new_config\n    from phase_5_'
               b'cement import REQUIRED_ADDITIVE_COLUMNS\n'),
              (b'                key: new_rheology_dataset() for key, _ in RHEOLOGY_DATASETS}}\n        el'
               b'if name == materials_db.MUD_LAB_FLUID:\n            empty_mud = {"rheology": {"bhct_down"'
               b': {\n                **new_rheology_dataset(), "gel_10_sec": "-", "gel_10_min": "-"}}}\n  '
               b'          mud_records = project.get("lab_qc_params", {})\n            current_mud = mud_r'
               b'ecords.get(name) if isinstance(mud_records, dict) else None\n            # Recognize only'
               b' the complete, untouched lazy mount. JSON keeps\n            # False distinct from zero; '
               b'partial/unknown/reviewed records stay.\n            if (json.dumps(current_mud, sort_keys'
               b'=True, allow_nan=False)\n                    == json.dumps(empty_mud, sort_keys=True, all'
               b'ow_nan=False)):\n                defaults["lab_qc_params"][name] = empty_mud\n        elif'
               b' name == "Pre Flush" and name in project.get("lab_qc_params", {}):\n            from cent'
               b'ralizer_adapter import _dynamic_fann\n',
               b'                key: new_rheology_dataset() for key, _ in RHEOLOGY_DATASETS}}\n        el'
               b'if name == materials_db.MUD_LAB_FLUID:\n            empty_mud = {"rheology": {"bhct_down"'
               b': new_rheology_dataset()}}\n            mud_records = project.get("lab_qc_params", {})\n  '
               b'          current_mud = mud_records.get(name) if isinstance(mud_records, dict) else None'
               b'\n            # Recognize only the complete, untouched lazy mount. JSON keeps\n           '
               b' # False distinct from zero; partial/unknown/reviewed records stay.\n            for gel '
               b'in ("", "-"):\n                candidate = deepcopy(empty_mud)\n                candidate['
               b'"rheology"]["bhct_down"].update(gel_10_sec=gel, gel_10_min=gel)\n                if (json'
               b'.dumps(current_mud, sort_keys=True, allow_nan=False)\n                        == json.dum'
               b'ps(candidate, sort_keys=True, allow_nan=False)):\n                    defaults["lab_qc_pa'
               b'rams"][name] = candidate\n        elif name == "Pre Flush" and name in project.get("lab_q'
               b'c_params", {}):\n            from centralizer_adapter import _dynamic_fann\n'),
              (b'            except ValueError:\n                continue\n            data = {key: {**new_'
               b'rheology_dataset(), "gel_10_sec": "-", "gel_10_min": "-"}\n                    for key, _'
               b' in RHEOLOGY_DATASETS}\n            data["bhct_down"].update(selected=True, readings=lega'
               b'cy)\n            defaults["lab_qc_params"][name] = {"rheology": data}\n    defaults["stand'
               b'alone_spacer_config"] = {\n        "mode": None, "dead_vol": None, "tank_name": materials'
               b'_db.get_tank_name(job)}\n',
               b'            except ValueError:\n                continue\n            for gel in ("", "-")'
               b':\n                data = {key: {**new_rheology_dataset(), "gel_10_sec": gel, "gel_10_min'
               b'": gel}\n                        for key, _ in RHEOLOGY_DATASETS}\n                data["b'
               b'hct_down"].update(selected=True, readings=legacy)\n                candidate = {"rheology'
               b'": data}\n                if (json.dumps(project["lab_qc_params"][name], sort_keys=True, '
               b'allow_nan=False)\n                        == json.dumps(candidate, sort_keys=True, allow_'
               b'nan=False)):\n                    defaults["lab_qc_params"][name] = candidate\n    default'
               b's["standalone_spacer_config"] = {\n        "mode": None, "dead_vol": None, "tank_name": m'
               b'aterials_db.get_tank_name(job)}\n'),
              (b'        "type": "Combined (Water + NaCl + Wash)", "nacl_multiplier": 126.0, "wash_multiplier'
               b'": 3.0,\n    }\n\n    reports = project.get("report_text_state", {})\n',
               b'        "type": "Combined (Water + NaCl + Wash)", "nacl_multiplier": 126.0, "wash_multiplier'
               b'": 3.0,\n    }\n    untouched_preflush = dict(defaults["preflush_config"], dead_vol=None)\n'
               b'    if (json.dumps(project.get("preflush_config"), sort_keys=True, allow_nan=False)\n    '
               b'        == json.dumps(untouched_preflush, sort_keys=True, allow_nan=False)):\n        def'
               b'aults["preflush_config"] = untouched_preflush\n\n    reports = project.get("report_text_st'
               b'ate", {})\n')]),
 'phase_6_spacer.py': ('8fd259898f8a1ad8c2b43626ae5f9051e656198b2f437e69dc6ef477ec803f81',
                       [(b'                        on_change=_commit_preflush_param, args=("dead_vol", dead'
                         b'_key),\n                        help="Additional Fresh Water for preparation; the'
                         b' programmed pumped volume is unchanged.")\n        try:\n            payload = com'
                         b'pute_preflush_payload(pf_cfg, pf_info)\n',
                         b'                        on_change=_commit_preflush_param, args=("dead_vol", dead'
                         b'_key),\n                        help="Additional Fresh Water for preparation; the'
                         b' programmed pumped volume is unchanged.")\n        payload = None\n        try'
                         b':\n            payload = compute_preflush_payload(pf_cfg, pf_info)\n'),
                        (b'            invalidate_document(st.session_state)\n            st.warning(str(exc'
                         b'))\n            return\n        nacl_mult = payload["nacl_multiplier"]\n       '
                         b' wash_mult = payload["wash_multiplier"]\n        nacl_amt = payload["nacl_lbs"]\n '
                         b'       wash_amt = payload["wash_gal"]\n        water_amt = payload["water_bbl'
                         b'"]\n\n        if selected_type == "Fresh Water Only":\n            st.info(f"**'
                         b'Water volume required:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")'
                         b'\n            st.info(f"**Generated Note:** Pump **{pf_vol:.1f} bbl** Fresh Water'
                         b' ahead as mechanical wash.")\n\n        elif selected_type == "Water + Chemical Wa'
                         b'sh":\n            col1, col2, col3 = st.columns(3)\n            with col1:\n   '
                         b'             st.info(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n '
                         b'           with col2:\n                wash_mult = st.number_input(\n',
                         b'            invalidate_document(st.session_state)\n            st.warning(str(exc'
                         b'))\n        if payload is not None:\n            nacl_mult = payload["nacl_multipl'
                         b'ier"]\n            wash_mult = payload["wash_multiplier"]\n            nacl_amt = '
                         b'payload["nacl_lbs"]\n            wash_amt = payload["wash_gal"]\n            water'
                         b'_amt = payload["water_bbl"]\n\n        if selected_type == "Fresh Water Only":'
                         b'\n            if payload is not None:\n                st.info(f"**Water volume re'
                         b'quired:** {water_amt:.1f} bbl (Pure Fresh Water - No Additives)")\n            if'
                         b' payload is not None:\n                st.info(f"**Generated Note:** Pump **{pf_v'
                         b'ol:.1f} bbl** Fresh Water ahead as mechanical wash.")\n\n        elif selected_typ'
                         b'e == "Water + Chemical Wash":\n            col1, col2, col3 = st.columns(3)\n     '
                         b'       with col1:\n                if payload is not None:\n                    st'
                         b'.info(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n            with'
                         b' col2:\n                wash_mult = st.number_input(\n'),
                        (b'                pf_cfg["wash_multiplier"] = wash_mult\n            with col3:\n   '
                         b'             wash_amt = payload["wash_gal"]\n                st.info(f"**Chemical'
                         b' wash amount:**\\n\\n**{wash_amt:.1f}** gal")\n            st.info(f"**Generate'
                         b'd Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fr'
                         b'esh Water.")\n\n        elif selected_type == "Brine (Water + NaCl)":\n        '
                         b'    col1, col2, col3 = st.columns(3)\n            with col1:\n                st.i'
                         b'nfo(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n            with c'
                         b'ol2:\n                nacl_mult = st.number_input(\n',
                         b'                pf_cfg["wash_multiplier"] = wash_mult\n            with col3:\n   '
                         b'             if payload is not None:\n                    wash_amt = payload["was'
                         b'h_gal"]\n                if payload is not None:\n                    st.info(f"**'
                         b'Chemical wash amount:**\\n\\n**{wash_amt:.1f}** gal")\n            if payload i'
                         b's not None:\n                st.info(f"**Generated Note:** Mix **{wash_amt:.1f} g'
                         b'al** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        elif selec'
                         b'ted_type == "Brine (Water + NaCl)":\n            col1, col2, col3 = st.columns(3)'
                         b'\n            with col1:\n                if payload is not None:\n            '
                         b'        st.info(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n      '
                         b'      with col2:\n                nacl_mult = st.number_input(\n'),
                        (b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            with col3:\n   '
                         b'             nacl_amt = payload["nacl_lbs"]\n                st.info(f"**NaCl amo'
                         b'unt:**\\n\\n**{nacl_amt:.1f}** lb")\n            st.info(f"**Generated Note:** '
                         b'Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n\n'
                         b'        else:  # Combined (Water + NaCl + Wash)\n            col1, col2, col3, co'
                         b'l4 = st.columns([1.2, 1.2, 1.2, 1.2])\n            with col1:\n                st.'
                         b'info(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n            with '
                         b'col2:\n                nacl_mult = st.number_input(\n',
                         b'                pf_cfg["nacl_multiplier"] = nacl_mult\n            with col3:\n   '
                         b'             if payload is not None:\n                    nacl_amt = payload["nac'
                         b'l_lbs"]\n                if payload is not None:\n                    st.info(f"**'
                         b'NaCl amount:**\\n\\n**{nacl_amt:.1f}** lb")\n            if payload is not None'
                         b':\n                st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** '
                         b'NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n\n        else:  # Combined (Water'
                         b' + NaCl + Wash)\n            col1, col2, col3, col4 = st.columns([1.2, 1.2, 1.2, '
                         b'1.2])\n            with col1:\n                if payload is not None:\n       '
                         b'             st.info(f"**Preparation water:**\\n\\n**{water_amt:.1f}** bbl")\n '
                         b'           with col2:\n                nacl_mult = st.number_input(\n'),
                        (b'                )\n                pf_cfg["nacl_multiplier"] = nacl_mult\n        '
                         b'        nacl_amt = payload["nacl_lbs"]\n                st.info(f"**NaCl:** {nacl'
                         b'_amt:.1f} lb")\n            with col3:\n                wash_mult = st.number_inpu'
                         b't(\n',
                         b'                )\n                pf_cfg["nacl_multiplier"] = nacl_mult\n        '
                         b'        if payload is not None:\n                    nacl_amt = payload["nacl_lbs'
                         b'"]\n                if payload is not None:\n                    st.info(f"**NaCl:'
                         b'** {nacl_amt:.1f} lb")\n            with col3:\n                wash_mult = st.num'
                         b'ber_input(\n'),
                        (b'                )\n                pf_cfg["wash_multiplier"] = wash_mult\n        '
                         b'        wash_amt = payload["wash_gal"]\n                st.info(f"**Wash:** {wash'
                         b'_amt:.1f} gal")\n            with col4:\n                st.metric("Preparation wa'
                         b'ter", f"{water_amt:.1f} bbl")\n            st.info(f"**Generated Note:** Dissolve'
                         b' **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{'
                         b'water_amt:.1f} bbl** Fresh Water.")\n\n        # Transient view of the current can'
                         b'onical preparation.\n',
                         b'                )\n                pf_cfg["wash_multiplier"] = wash_mult\n        '
                         b'        if payload is not None:\n                    wash_amt = payload["wash_gal'
                         b'"]\n                if payload is not None:\n                    st.info(f"**Wash:'
                         b'** {wash_amt:.1f} gal")\n            with col4:\n                if payload is not'
                         b' None:\n                    st.metric("Preparation water", f"{water_amt:.1f} bbl"'
                         b')\n            if payload is not None:\n                st.info(f"**Generated Note'
                         b':** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical'
                         b' Wash in **{water_amt:.1f} bbl** Fresh Water.")\n\n        # Transient view of the'
                         b' current canonical preparation.\n')]),
 'project_state.py': ('ec647723c8575d13335b97bc1b084030e8f7385ed2f7f393a5618b15500f48db',
                      [(b'    volume = number(info.get("volume"), "Pre Flush volume")\n    density = requir'
                        b'e_fluid_density("Pre Flush", info.get("density"))\n    effective = require_positi'
                        b've_density(info["effective_density"]) if "effective_density" in info else densit'
                        b'y\n    # Absence is an old base-recipe record; a present blank remains unfinished'
                        b'.\n    dead = number(config["dead_vol"], "Pre Flush Dead Volume") if "dead_vol" i'
                        b'n config else 0.0\n',
                        b'    volume = number(info.get("volume"), "Pre Flush volume")\n    density = requir'
                        b'e_fluid_density("Pre Flush", info.get("density"))\n    effective = density  # Der'
                        b'ived cache cannot override the current Phase IV source.\n    # Absence is an old '
                        b'base-recipe record; a present blank remains unfinished.\n    dead = number(config'
                        b'["dead_vol"], "Pre Flush Dead Volume") if "dead_vol" in config else 0.0\n')])}

def before_pr59_recovery(source, filename, *, require_current=False):
    source = before_pr59_final_recovery(source, filename)
    if filename not in PR59_CHANGES:
        return source
    pin, pairs = PR59_CHANGES[filename]
    if not require_current and (sha256(source).hexdigest() == pin or not any(after in source for before, after in pairs)):
        return source
    for before, after in reversed(pairs):
        assert source.count(after) == 1, filename
        source = source.replace(after, before, 1)
    assert sha256(source).hexdigest() == pin, filename
    return source


def uat23_word_presentation_reference(view, context, *, dates_formatted=False):
    """Forward only B1 dates and the Displacement marker in old terminal views."""
    from copy import deepcopy
    from datetime import date, datetime
    from decimal import Decimal
    result = deepcopy(view)
    for key in ('date', 'request_date', 'prepared_date', 'checked_date', 'approved_date', 'revision_date'):
        if key not in context:
            continue
        raw = context[key]
        text = raw.date().isoformat() if isinstance(raw, datetime) else raw.isoformat() if isinstance(raw, date) else raw
        old_date = raw
        if isinstance(text, str) and len(text) == 10 and text[4] == text[7] == '-':
            try:
                parsed = date.fromisoformat(text)
            except ValueError:
                continue
            if dates_formatted:
                old_date = parsed.strftime('%Y/%m/%d')
            result[key] = parsed.strftime('%Y/%d/%m')
        assert view[key] == old_date  # Exact historical authority, never arbitrary live text.
    for row, raw in zip(result.get('fluids_train', []), context.get('fluids_train', []), strict=True):
        assert row['name'] == raw['name']
        if raw['name'] == 'Displacement Fluid':
            number = Decimal(str(raw['volume']))
            assert number.is_finite() and number >= 0
            assert Decimal(str(row['volume'])) == number
            row['volume'] = str(row['volume']) + '*'
    return result


# PR59 third/final run: only malformed-type validation, fixed fa80638 authority.
PR59_FINAL_PARENT = 'fa8063822efa27ce87d536a84589e46a14a8e1be'
PR59_FINAL_PROJECT_STATE_SHA256 = '7f58133fb212ff14c5b8d236cc089406c2080eddd089e4b96b838d14a0db40ba'
PR59_FINAL_TYPE_CHANGE = (b'    kind = {"Chemical Wash": "Water + Chemical Wash",\n            "Combined / Custom": "Combined (Water + NaCl + Wash)"}.get(config.get("type"), config.get("type"))', b'    if not isinstance(config.get("type"), str):\n        raise ValueError("Pre Flush: review the fluid type in Phase VI.")\n    kind = {"Chemical Wash": "Water + Chemical Wash",\n            "Combined / Custom": "Combined (Water + NaCl + Wash)"}.get(config.get("type"), config.get("type"))')

def before_pr59_final_recovery(source, filename, *, require_current=False):
    source = before_r4a_b2_lab_policy(source, filename)
    if filename != 'project_state.py':
        return source
    before, after = PR59_FINAL_TYPE_CHANGE
    if not require_current and (sha256(source).hexdigest() == PR59_FINAL_PROJECT_STATE_SHA256 or after not in source):
        return source
    assert source.count(after) == 1, filename
    original = source.replace(after, before, 1)
    assert sha256(original).hexdigest() == PR59_FINAL_PROJECT_STATE_SHA256, filename
    return original


R4A_B2_LAB_PARENT = '442f7ae0c73f9fe715f244346b3237c4fbc2aa0e'
R4A_B2_LAB_PARENT_SHA256 = 'd49b6d493d5149a28dcd525a11c12826b27397637ea2f9300c1d4e0d697e37c1'
R4A_B2_LAB_DELTA = (b'    from centralizer_adapter import centralizer_applicable\n\n    return job in materials_db.JOB_TYPES and not centralizer_applicable(job)', b'    from cement_chart_model import chart_job_kind\n\n    return job in materials_db.JOB_TYPES and chart_job_kind(job) is None')

def before_r4a_b2_lab_policy(source, filename, *, require_current=False):
    source = before_err_b1(source, filename)
    if filename != 'project_state.py':return source
    before, after = R4A_B2_LAB_DELTA
    if not require_current and after not in source:return source
    assert source.count(after) == 1
    original = source.replace(after, before, 1)
    assert sha256(original).hexdigest() == R4A_B2_LAB_PARENT_SHA256
    return original


R4A_B3_PARENT = "e8bb0cbac32b0a44ea90d00818c98ee5b3f4379d"
R4A_B3_CHANGES = {'pumping_simulation.py': ('711598885c592b83dd1733375a24481178e91ca82179eed8ac1ca3aa2171a486', [(b'def _omitted_simulation(state):', b'def simulation_applicable(job):\n    """Pumping capability is independent of Centralizer applicability."""\n    return chart_model.chart_job_kind(job) is not None\n\n\ndef _omitted_simulation(state):'), (b"    applicable = (chart_model.chart_job_kind(state.get('job_type')) is not None\n                  and centralizer_applicable(state.get('job_type')))", b"    applicable = simulation_applicable(state.get('job_type'))"), (b'    if kind is None or not centralizer_applicable(state.get("job_type")):\n        message = (SHALLOW_CASING_NOT_APPLICABLE if state.get("job_type") in SHALLOW_CASING_JOBS\n                   else "Not applicable (Plug/Squeeze).")', b'    if not simulation_applicable(state.get("job_type")):\n        message = "Not applicable (Plug/Squeeze)."'), (b'    if chart_model.chart_job_kind(job) is None or not centralizer_applicable(job):', b'    if not simulation_applicable(job):')]), 'phase_10_procedure.py': ('dd9ac47dfac460020dcb92e22d986b0ec64345e944801749d16498a4fb851295', [(b"    if (pumping_simulation.chart_model.chart_job_kind(state.get('job_type')) is None\n            or not centralizer_applicable(state.get('job_type'))):", b"    if not pumping_simulation.simulation_applicable(state.get('job_type')):"), (b"    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get('job_type')) is not None\n            and centralizer_applicable(st.session_state.get('job_type'))):", b"    if pumping_simulation.simulation_applicable(st.session_state.get('job_type')):")])}

def before_r4a_b3_capability(source, filename, *, require_current=False):
    source = before_err_b1(source, filename)
    if filename not in R4A_B3_CHANGES:return source
    pin,pairs=R4A_B3_CHANGES[filename]
    if not require_current and not any(after in source for before,after in pairs):return source
    for before,after in reversed(pairs):
        assert source.count(after)==1,filename
        source=source.replace(after,before,1)
    assert sha256(source).hexdigest()==pin,filename
    return source


# ERR-B1 diagnostics are compared separately; older feature pins keep their original bytes.
ERR_B1_BASE = 'a6afac054bdca138b5420e1651ea6067cc1cad73'
ERR_B1_SOURCE_PINS = {
    'phase_10_procedure.py': ('e4e9277120a88a2e11ad694ca50c2a1372e901facc6cc5f6511138bc8fbbf16e', 'c54154afa2e38e71a267525d13abcd808c8aa173583111580783784e7ba49a6a'),
    'phase_2_3_well_data.py': ('ee18c15dda44d4ba30266c6b608b46a04293fe319113831d0e71d2e6e0869790', '9fa9f9ac71772d10f59a145c6e4eef7c98edf244c83c1a6a1525a0cd923d2f4f'),
    'project_state.py': ('16364ab95cd23a6db8cec5428a6a6be84dae8aa27d4bb4ecb612c8abf26b319d', 'fda43bf82837e2fe225e5b79fe8c327fb45cec17a4c1a27c77eb96f02ec26e5c'),
    'pumping_simulation.py': ('1864b59463d8a117227ab3b5540a4dc75263a3c0f33199093c7fc9b676602888', 'f76aeef459de65c44b053677c098860e04c46a0f6e16c594e7e58d1b62390464'),
}


def before_err_b1(source, filename, *, require_current=False):
    if filename not in ERR_B1_SOURCE_PINS:
        return source
    current_pin, reference_pin = ERR_B1_SOURCE_PINS[filename]
    if not require_current and sha256(source).hexdigest() != current_pin:
        return source
    assert sha256(source).hexdigest() == current_pin, filename
    from subprocess import check_output
    reference = check_output(['git', 'show', ERR_B1_BASE + ':' + filename])
    assert sha256(reference).hexdigest() == reference_pin, filename
    return reference


# UX-B1: fixed live Main references and the independently reconstructed R4
# insertion, with the Owner-approved transient key adaptation.
UX_B1_BASE = '1de6dfdc1fb802386d4b253cf5d5a6bc860d8ef9'
UX_B1_BASE_PINS = {'main.py': '346c257fae796d69deca98e29ea9d75f627b5276bcd4c0d8dd7a8730bf64dc24', 'phase_5_cement.py': 'c1d9dfd2bf85607076d230a812aef49a9b70b9de067c73eac12f58a3f520da6d', 'phase_6_spacer.py': '29073f1bb7d50db39dbf93c52eaef075d0962965a38ed87e9f33d9a1aee47ece', 'phase_7_lab.py': '16f83b47e1c76eee4a3e3d7d210189a808582163563889ce990040f17783e93a'}
UX_B1_TAB_PAIRS = {'phase_5_cement.py': (b'    tabs = st.tabs(active_slurries)\n', b'    tabs = st.tabs(active_slurries, key="_phase5_slurry_tabs")\n'), 'phase_6_spacer.py': (b'        tabs = st.tabs(active_spacers)\n', b'        tabs = st.tabs(active_spacers, key="_phase6_spacer_tabs")\n'), 'phase_7_lab.py': (b'    tabs = st.tabs(["Displacement Fluid (Mud)" if s == materials_db.MUD_LAB_FLUID else s for s in active_slurries])\n', b'    tabs = st.tabs(["Displacement Fluid (Mud)" if s == materials_db.MUD_LAB_FLUID else s for s in active_slurries],\n                   key="_phase7_fluid_tabs")\n')}
UX_B1_STYLE_ANCHOR = b'def serialize_item(obj, path="project"):\n'
UX_B1_STYLE_SIZE = 10994
UX_B1_STYLE_SHA256 = '4415fdc4e01c69c0c713d37b02b203d4e342a067078dec830222204610d2cc93'


def before_ux_b1(source, filename):
    if filename not in UX_B1_BASE_PINS:
        return source
    from subprocess import check_output

    reference = check_output(['git', 'show', UX_B1_BASE + ':' + filename])
    assert sha256(reference).hexdigest() == UX_B1_BASE_PINS[filename], filename
    if filename == 'main.py':
        offset = reference.index(UX_B1_STYLE_ANCHOR)
        end = offset + UX_B1_STYLE_SIZE
        assert sha256(source[offset:end]).hexdigest() == UX_B1_STYLE_SHA256
        restored = source[:offset] + source[end:]
    else:
        original, revised = UX_B1_TAB_PAIRS[filename]
        assert source.count(revised) == 1
        restored = source.replace(revised, original, 1)
    assert restored == reference, filename
    return restored


def ux_b1_historical_source(filename):
    return before_ux_b1(uat24_b1_previous_source(filename), filename)


# Exact accepted-parent and scoped candidate identities for live UAT24 inputs.
UAT24_B1_PARENT = "ffbfed16e7840dd968c8b02a1ac9683ebbedae1b"
UAT24_B1_SOURCE_PINS = {
    'main.py': (
        'b6a7318737eea252fb85243d45ef585839161c6ba24fb0b2bc71c6c3b954d2c5',
        '328a42d9b3f91be56ca37a182b6f239ddec27c5ca33e1c91099ed30a5f74bf2e',
    ),
    'phase_2_3_well_data.py': (
        'ee18c15dda44d4ba30266c6b608b46a04293fe319113831d0e71d2e6e0869790',
        'f21100c4e276ee3714c68c7f437410d286289cefa13c0d59d22dfbb6d3810715',
    ),
    'phase_5_cement.py': (
        '6e87d1cbd674b63e1958c19d1a24e2591c0afde4c06215bed2af6604ff4ad4a2',
        '2663f5f2c447d11d9839482d92e6ce4ba162e1d8ccef6c69f7e69f74a6e2867e',
    ),
    'phase_7_lab.py': (
        '12788e71daf01b82dd19b52f999e46007a285fca394e7249392cbcd2550b7fbc',
        '395492d379a2ffc4a4236726ecc99b37d3a1bdfbe04bc964e993f9f1bac48517',
    ),
}


# Invert only the approved reload owner changes before the original B1 pin checks.
UAT24_RELOAD_PAIRS = {'phase_1_doc_control.py': ((b"    # Old browser frames must not address the new job's dependent controls.\n    "
                             b'if field in ("hole_size", "cementing_method"):\n        key += "_" + st.session_s'
                             b'tate["job_type"]\n',
                             b"    # Old browser frames must not address the new job's dependent controls.\n    "
                             b'if field == "hole_size":\n        owner = st.session_state.get("_hole_size_widget'
                             b'_owner")\n        if owner is None:\n            return None\n        return f\''
                             b'{key}_{st.session_state["job_type"]}_{owner}\'\n    if field == "cementing_method"'
                             b':\n        key += "_" + st.session_state["job_type"]\n'),
                            (b'    """Commit metadata and its export snapshot before navigation unmounts it."""'
                             b'\n    widget_key = widget_key or _doc_widget_key(field)\n    if widget_key != _doc'
                             b"_widget_key(field):\n        return  # A late echo from a retired job's control i"
                             b's not a new edit.\n    value = st.session_state[widget_key]\n',
                             b'    """Commit metadata and its export snapshot before navigation unmounts it."""'
                             b'\n    expected_key = _doc_widget_key(field)\n    widget_key = widget_key or expect'
                             b'ed_key\n    if widget_key != expected_key:\n        return  # A late echo from a r'
                             b'etired control is not a new edit.\n    if field == "hole_size" and (widget_key is'
                             b' None or widget_key not in st.session_state):\n        return\n    value = st.sess'
                             b'ion_state[widget_key]\n'),
                            (b'        st.session_state["hole_size"] = new_hole\n    st.session_state[_doc_widge'
                             b't_key("hole_size")] = st.session_state["hole_size"]\n    _commit_doc_widget("hole'
                             b'_size")\n    _sync_document_descriptions()\n',
                             b'        st.session_state["hole_size"] = new_hole\n    hole_widget_key = _doc_widg'
                             b'et_key("hole_size")\n    if hole_widget_key is not None:\n        st.session_state'
                             b'[hole_widget_key] = st.session_state["hole_size"]\n        _commit_doc_widget("ho'
                             b'le_size", hole_widget_key)\n    _sync_document_descriptions()\n'),
                            (b'def _mark_hole_size_customized(widget_key):\n    if widget_key != _doc_widget_key'
                             b'("hole_size"):\n        return\n',
                             b'def _mark_hole_size_customized(widget_key):\n    if (widget_key is None or widget'
                             b'_key != _doc_widget_key("hole_size")\n            or widget_key not in st.session'
                             b'_state):\n        return\n'),
                            (b'        \n        # Hole Size (Fully unconstrained free-text with helper guidance'
                             b')\n',
                             b'        \n        # Project replacement clears this private owner even when loadi'
                             b'ng identical bytes.\n        if "_hole_size_widget_owner" not in st.session_state'
                             b':\n            st.session_state["_hole_size_widget_owner"] = uuid4().hex\n        '
                             b'# Hole Size (Fully unconstrained free-text with helper guidance)\n')),
 'phase_2_3_well_data.py': ((b'import math\nimport materials_db\n',
                             b'import math\nfrom uuid import uuid4\nimport materials_db\n'),
                            (b'\ndef _excess_widget_key(field):\n    load_sig = str(st.session_state.get("last_lo'
                             b'aded_hash", "default_project"))\n    revision = st.session_state.get("_placement_'
                             b'excess_revision", 0)\n    return f"_placement_{field}_{load_sig}_{revision}"\n\n',
                             b'\ndef _placement_widget_key(field):\n    state = st.session_state\n    owner = stat'
                             b'e.get("_placement_widget_owner")\n    if owner is None:\n        return None\n    l'
                             b'oad_sig = str(state.get("last_loaded_hash", "default_project"))\n    job = finger'
                             b'print(state.get("job_type", ""))[:10]\n    if field in {name for name, _, _ in EX'
                             b'CESS_FIELDS}:\n        revision = state.get("_placement_excess_revision", 0)\n    '
                             b'    return f"_placement_{field}_{job}_{load_sig}_{owner}_{revision}"\n    prefix '
                             b'= {"target_row": "target", "manual_depth_m": "manual_depth",\n              "host'
                             b'_row": "host", "chart_excess_mode": "chart_excess_mode"}.get(field)\n    return f'
                             b'"_placement_{prefix}_{job}_{load_sig}_{owner}" if prefix is not None else None\n\n'),
                            (b'def _commit_placement(field, widget_key):\n    if field in {name for name, _, _ i'
                             b'n EXCESS_FIELDS} and widget_key != _excess_widget_key(field):\n        return  # '
                             b'A retired job/load generation cannot commit a late value.\n',
                             b'def _commit_placement(field, widget_key):\n    if (widget_key is None or widget_k'
                             b'ey != _placement_widget_key(field)\n            or widget_key not in st.session_s'
                             b'tate):\n        return  # A retired job/load generation cannot commit a late valu'
                             b'e.\n'),
                            (b'                 key=basis_key, on_change=_commit_volume_basis, args=(basis_key,'
                             b' job_type, load_sig))\n    choice_key = f"_placement_target_{fingerprint(job_type'
                             b')[:10]}_{load_sig}"\n    if job_type == materials_db.CT_JOB:\n',
                             b'                 key=basis_key, on_change=_commit_volume_basis, args=(basis_key,'
                             b' job_type, load_sig))\n    if "_placement_widget_owner" not in st.session_state:\n'
                             b'        st.session_state["_placement_widget_owner"] = uuid4().hex\n    choice_key'
                             b' = _placement_widget_key("target_row")\n    if job_type == materials_db.CT_JOB:\n'),
                            (b'        if placement["target_row"] == "__manual__":\n            placement["manua'
                             b'l_depth_m"] = st.number_input(\n',
                             b'        if placement["target_row"] == "__manual__":\n            manual_key = _pl'
                             b'acement_widget_key("manual_depth_m")\n            placement["manual_depth_m"] = s'
                             b't.number_input(\n'),
                            (b'                value=float(placement.get("manual_depth_m") or 0.0),\n           '
                             b'     key=f"_placement_manual_depth_{load_sig}",\n                on_change=_commi'
                             b't_placement, args=("manual_depth_m", f"_placement_manual_depth_{load_sig}"),\n   '
                             b'             help="0 means not entered; only a measured job-specific depth is pr'
                             b'inted."\n',
                             b'                value=float(placement.get("manual_depth_m") or 0.0),\n           '
                             b'     key=manual_key, on_change=_commit_placement, args=("manual_depth_m", manual'
                             b'_key),\n                help="0 means not entered; only a measured job-specific d'
                             b'epth is printed."\n'),
                            (b'        host = host if host in host_options else ""\n        placement["host_row"'
                             b'] = st.selectbox(\n',
                             b'        host = host if host in host_options else ""\n        host_key = _placemen'
                             b't_widget_key("host_row")\n        placement["host_row"] = st.selectbox(\n'),
                            (b'            format_func=lambda token: hosts[token]["label"] if token else "Selec'
                             b't the actual host",\n            key=f"_placement_host_{fingerprint(job_type)[:10'
                             b']}_{load_sig}",\n            on_change=_commit_placement, args=("host_row", f"_pl'
                             b'acement_host_{fingerprint(job_type)[:10]}_{load_sig}")\n        )\n',
                             b'            format_func=lambda token: hosts[token]["label"] if token else "Selec'
                             b't the actual host",\n            key=host_key, on_change=_commit_placement, args='
                             b'("host_row", host_key)\n        )\n'),
                            (b'    for field, label, _ in EXCESS_FIELDS:\n        widget_key = _excess_widget_ke'
                             b'y(field)\n        st.session_state[widget_key] = placement.get(field)\n',
                             b'    for field, label, _ in EXCESS_FIELDS:\n        widget_key = _placement_widget'
                             b'_key(field)\n        st.session_state[widget_key] = placement.get(field)\n'),
                            (b'    if job_type in materials_db.JOB_TYPES and chart_job_kind(job_type) is not No'
                             b'ne:\n        widget_key = f"_placement_chart_excess_mode_{load_sig}"\n        st.s'
                             b'ession_state[widget_key] = placement.get("chart_excess_mode")\n',
                             b'    if job_type in materials_db.JOB_TYPES and chart_job_kind(job_type) is not No'
                             b'ne:\n        widget_key = _placement_widget_key("chart_excess_mode")\n        st.s'
                             b'ession_state[widget_key] = placement.get("chart_excess_mode")\n'))}
UAT24_RELOAD_PHASE1_PIN = "7e5340f230ed8e75be26780e3b433c8cdf933425c6585137a536cfd05b0d7802"


def before_uat24_b1(source, filename):
    for before, after in reversed(UAT24_RELOAD_PAIRS.get(filename, ())):
        assert source.count(after) == 1, filename
        source = source.replace(after, before, 1)
    if filename == "phase_1_doc_control.py":
        assert sha256(source).hexdigest() == UAT24_RELOAD_PHASE1_PIN, filename
        return source
    if filename not in UAT24_B1_SOURCE_PINS:
        return source
    from subprocess import check_output

    parent_pin, current_pin = UAT24_B1_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == current_pin, filename
    parent = check_output(['git', 'show', UAT24_B1_PARENT + ':' + filename])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


def uat24_b1_previous_source(filename):
    return before_uat24_b1(uat24_b2_previous_source(filename), filename)


# Approved B2 delta. Check exact final bytes before using any historical reference.
UAT24_B2_PARENT = "d93720d03a32c0016d6dbdf8e2a3f86f175e5230"
UAT24_B2_PINS = {
    'engineering_tools.py': (
        '6f77a40d7d6ff705f9a4b9db95982edcb57ab159650a18062eda2eb984e13bf9',
        '78cd430ee0a523c9264482556a6745f51ee52f9550c287711539626b8028eff7',
    ),
    'phase_10_procedure.py': (
        'e4e9277120a88a2e11ad694ca50c2a1372e901facc6cc5f6511138bc8fbbf16e',
        'd4f18ae614672869c8f6ad25fc1a49bdd17b145b09d815186cd7d4c558d206cd',
    ),
    'phase_7_lab.py': (
        '395492d379a2ffc4a4236726ecc99b37d3a1bdfbe04bc964e993f9f1bac48517',
        '4f51f348b81d346d61456efbb991bd1a00459d9409c80e6ba694e50cff2e80b4',
    ),
    'placement.py': (
        '03ca6d31c7c2ea23e5526e9f8ef00adcd5a9a94953a69c648c62761443c56a31',
        'c88d2f5a1a6f0f156902e663d435056e8d9e2c1fc18606d4aa6193d16ac9b2f8',
    ),
    'project_io.py': (
        '9d1e3c92065b925e0b1ff3da210fb6190789f92d63e19772072f2469be2ef6f1',
        'ca624181c814d5015ef94d83587e2c076614e99a1d14e6aefc3dbbca313ba94c',
    ),
    'project_state.py': (
        '16364ab95cd23a6db8cec5428a6a6be84dae8aa27d4bb4ecb612c8abf26b319d',
        '35de9e4e9ff861fa010a9f9a1ca4da6f1dd15cc89ae78438c296f3565c344240',
    ),
    'test_regression_guardrails.py': (
        '59a87003cb93fbb25cc5db41fa206097903ecd7c3689379fc46763acd01ab208',
        '8cf576b59d9b9db2c45ce30843931e33d951ff950337ffb1441ee1ffadde587d',
    ),
}


def before_uat24_b2(source, filename):
    if filename not in UAT24_B2_PINS:
        return source
    from subprocess import check_output

    parent_pin, candidate_pin = UAT24_B2_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT24_B2_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


# Exact recovery delta precedes the independently pinned B2 and older inverses.
UAT24_CI_PARENT = "686d62cafc9518d2998747029272116c216743fe"
UAT24_CI_SOURCE_PINS = {
    'engineering_tools.py': (
        '78cd430ee0a523c9264482556a6745f51ee52f9550c287711539626b8028eff7',
        'd65b21f7e0edec50c343430620ad3401f91ce8d8cbab9300d6470fa9d3e5cb50',
    ),
}


def before_uat24_ci_recovery(source, filename):
    if filename not in UAT24_CI_SOURCE_PINS:
        return source
    from subprocess import check_output

    parent_pin, candidate_pin = UAT24_CI_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT24_CI_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT25_A_PARENT = "12ce113b8e29f7ce288504a4e2845ae4c6a045f6"
UAT25_A_PARENT_PINS = {
    "standalone_spacer.py": "14c6fc836f737912cdb57f9956c357789d4ac7e60f5ece03362228debc928662",
    "project_state.py": "35de9e4e9ff861fa010a9f9a1ca4da6f1dd15cc89ae78438c296f3565c344240",
    "phase_6_spacer.py": "06a96d06a10c05f6e029b19916843dfa39fef33ef84ab4e5e0493069a49cde50",
}
UAT25_A_SPACER_CHANGES = {
    "standalone_spacer.py": (
        (
            b'A = R["water"] + 126 + 10 + 2 / 42 * R["Surfactant"] + .5 / 42 * R["Defoamer"]\n'
            b'BV = (R["water"] + 126) / R["brine"] + 10 / R["O-Spacer"] + 2 / 42 + .5 / 42\n',
            b'DEFOAMER_LB_PER_BBL = 0.5\n'
            b'A = R["water"] + 126 + 10 + 2 / 42 * R["Surfactant"] + DEFOAMER_LB_PER_BBL\n'
            b'BV = (R["water"] + 126) / R["brine"] + 10 / R["O-Spacer"] + 2 / 42 + DEFOAMER_LB_PER_BBL / R["Defoamer"]\n',
        ),
        (
            b'    components = [\n',
            b'    defoamer_mass = DEFOAMER_LB_PER_BBL * water\n'
            b'    components = [\n',
        ),
        (
            b'        {"name": "Defoamer", "mass_lb": .5 / 42 * water * R["Defoamer"], "volume_bbl": .5 / 42 * water},\n',
            b'        {"name": "Defoamer", "mass_lb": defoamer_mass, "volume_bbl": defoamer_mass / R["Defoamer"]},\n',
        ),
        (
            b'        ("Defoamer", "Anti Foam", .5 * water, "gal", .5, "freshwater"),\n',
            b'        ("Defoamer", "Anti Foam", defoamer_mass, "lb", DEFOAMER_LB_PER_BBL, "freshwater"),\n',
        ),
    ),
    "project_state.py": ((
        b'                   "defoamer": {"dose": defoamer["dose"], "basis": defoamer["basis"]}}\n',
        b'                   "defoamer": {"dose": defoamer["dose"], "basis": defoamer["basis"], "unit": defoamer["unit"]}}\n',
    ),),
    "phase_6_spacer.py": (
        (b'    st.markdown("Doses per bbl fresh water, including Defoamer; final column includes dead volume for every material.")\n', b""),
        (
            b'    st.info(recipe["note"])\n'
            b'    st.markdown(f"Mixed volume: {recipe[\'mixed_volume_bbl\']:.1f} bbl; "\n'
            b'               f"programmed pumped volume: {recipe[\'pumped_volume_bbl\']:.1f} bbl. "\n'
            b'               f"Closure residuals \xe2\x80\x94 mass: {recipe[\'closure\'][\'mass_lb\']:.3g} lb; "\n'
            b'               f"volume: {recipe[\'closure\'][\'volume_bbl\']:.3g} bbl; "\n'
            b'               f"density: {recipe[\'closure\'][\'density_pcf\']:.3g} pcf.")\n',
            b'    st.info(f"**Generated Note:** {recipe[\'note\']}")\n',
        ),
    ),
}


def before_uat25_a(source, filename):
    if filename not in UAT25_A_SPACER_CHANGES:
        return source
    from subprocess import check_output

    parent = check_output(["git", "show", f"{UAT25_A_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == UAT25_A_PARENT_PINS[filename], filename
    expected = parent
    for old, new in UAT25_A_SPACER_CHANGES[filename]:
        assert expected.count(old) == 1, filename
        expected = expected.replace(old, new, 1)
    assert source == expected, filename
    return parent


UAT25_B_PARENT = "f5b0b3f92ef9111052f30a08524de8577e684661"
# The approved B delta is a complete-byte gate before the strict A inverse.
UAT25_B_SOURCE_PINS = {
    "standalone_spacer.py": (
        "5d542da9bfca7ef3d1191cbbe2507bec1a406c32c574172494d68dd04eedfb75",
        "237e1a62a6e9c64396f5449c1e8a3d59652246907b09c15035ceaa2b019d6cc4",
    ),
    "phase_6_spacer.py": (
        "fa92fd7e855d03fcaa1b578bd635241921e5edf9a029affec41c93323b9da3dc",
        "f5ef4a5124d0dc062cfabd4a74a4637cd70f62a6dbaf749c6ea650eba334d2b2",
    ),
    "project_state.py": (
        "e1c6a782a76d0b72fb939e4de45821505d3efc04f748d0bc992595badf4de509",
        "e7e1595b3235d067cb17ce2254889015861ad56fc0f5dc1ce4fd163530280edd",
    ),
}


def before_uat25_b(source, filename):
    if filename not in UAT25_B_SOURCE_PINS:
        return source
    from subprocess import check_output

    parent_pin, candidate_pin = UAT25_B_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT25_B_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT26_A_PARENT = "211f6b4f8b6966e0648b7285e883aa14f2557ab2"
# Gate the approved A delta before entering the original fixed UAT25 inverse chain.
UAT26_A_SOURCE_PINS = {
    "standalone_spacer.py": (
        "237e1a62a6e9c64396f5449c1e8a3d59652246907b09c15035ceaa2b019d6cc4",
        "9be5516fe5c21a2785cc1c4a3a72815b052c1df226e36ee972c49d6f7d7826fc",
    ),
    "phase_6_spacer.py": (
        "f5ef4a5124d0dc062cfabd4a74a4637cd70f62a6dbaf749c6ea650eba334d2b2",
        "6c08665ef8e98a0059c531d3bb7927297f772f133a9c7942a86ef951e1640706",
    ),
    "phase_4_fluids.py": (
        "68af7ade8798bd49a8e9877a200a412cb2d850c2471717944ee238fd57c61851",
        "eb9785677927ca5328bd81454fb84549f85be62c8816fa9fa6c146cba8faec42",
    ),
    "project_state.py": (
        "e7e1595b3235d067cb17ce2254889015861ad56fc0f5dc1ce4fd163530280edd",
        "55aa86377c277dfe35480275cecf3f3e775f275c1722abe8975aee2912824896",
    ),
    "project_io.py": (
        "ca624181c814d5015ef94d83587e2c076614e99a1d14e6aefc3dbbca313ba94c",
        "61d8c307d6d2f2e8f2768b84bcfa0ebdbeb119be50f98a215c69cc91b2e96f0b",
    ),
    "engineering_tools.py": (
        "d65b21f7e0edec50c343430620ad3401f91ce8d8cbab9300d6470fa9d3e5cb50",
        "1a363ebd1b398a9283698cb01b66a801eeeb56a3268c219704451d02f7239a4c",
    ),
    "cement_chart_model.py": (
        "d641d311eb80aa03a8c32b04c794d170f26752f9fa15aa7cca9aba71848ec48a",
        "0c860e8c8ea33a002fb148a8f7471482ef4220f898366cbaafa22e12cdbb052b",
    ),
}


def before_uat26_a(source, filename):
    if filename not in UAT26_A_SOURCE_PINS:
        return source
    from subprocess import check_output

    parent_pin, candidate_pin = UAT26_A_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT26_A_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT26_B_PARENT = "fa2d15c501bd7164edbc1faaa291c90b13c724cc"
UAT26_B_SOURCE_PINS = {
    "centralizer_adapter.py": (
        "afdc10cfe558ef557e5e2e52e73ad1c83bc44550e6a0099e62457bebe5ea846f",
        "244c7efe95fb45b9c3d818791c1ccc71b62e2a8238cfa5d24fb59e4ddeac0d36",
    ),
    "cfw128_c2e5_effective_schedule.py": (
        "1cac1549eeaeff3259f3843ebfc4ac98d31df25a11bb3b7e01f5011ccabc0441",
        "48e0481ba1d8464b8db54c542ccbb5a0e006c7e6f18a15d79398608fc564afa7",
    ),
    "cfw128_c2e_volume_tracking.py": (
        "0ee0d6b1ea151701e766a1b377a2e681fe92f104e64d5b9e0ae2bbc2febd73e3",
        "c4b9dfdd197672d9768420ab20472748ebe3ade7bf35c0162a17df101973c9d8",
    ),
    "cfw128_er03_numeric_adapter.py": (
        "494c3bcf493fe922167bfc0593ffc3d013cbf054199c65a9873061b68d05ba1f",
        "b7723634ed01fb9dad643d4b885daf22b45054e7b8ca24b1cf3d51f51228011a",
    ),
    "cfw128_integration_abi.py": (
        "86608839571a0e10265a334a38c2861b7bd3489f5d9bb7ce60bf63dacbbf6839",
        "90b28b716d317edcab98f934c92c6b655d38cb4f0f2a9febda0d228407b027a9",
    ),
    "engineering_tools.py": (
        "1a363ebd1b398a9283698cb01b66a801eeeb56a3268c219704451d02f7239a4c",
        "cd162f8f5043e77e69601318aa91bd3ab52ccf21466705ecbeb8538f8b793fa4",
    ),
    "phase_10_procedure.py": (
        "d4f18ae614672869c8f6ad25fc1a49bdd17b145b09d815186cd7d4c558d206cd",
        "1e157b584066fd121150f777de32f747de9265b85e39fd004acf23faf22588f2",
    ),
    "phase_6_spacer.py": (
        "6c08665ef8e98a0059c531d3bb7927297f772f133a9c7942a86ef951e1640706",
        "f7122eac25e2082862dc75548ee74199ee4dd7d25231c5e06408a9a7a9e69b74",
    ),
    "phase_7_lab.py": (
        "4f51f348b81d346d61456efbb991bd1a00459d9409c80e6ba694e50cff2e80b4",
        "5b2fe18ba6a19be3153e6729b88b6fac478fa32b1e236c190550f1ce062c9bd4",
    ),
    "project_io.py": (
        "61d8c307d6d2f2e8f2768b84bcfa0ebdbeb119be50f98a215c69cc91b2e96f0b",
        "87d5d117f7b8e30393b8473c28e08b0d5ee5c99d906efec25bc139d5318379be",
    ),
    "project_state.py": (
        "55aa86377c277dfe35480275cecf3f3e775f275c1722abe8975aee2912824896",
        "c14621054885837c88e170691a54fec1e9d5f15f60b18d6da9e813d9b425212d",
    ),
    "pumping_simulation.py": (
        "1864b59463d8a117227ab3b5540a4dc75263a3c0f33199093c7fc9b676602888",
        "843f2fb98d81a206aee09688bff47b4c4d0e7d02b2c4f4efc666875acb0b34cc",
    ),
    "standalone_spacer.py": (
        "9be5516fe5c21a2785cc1c4a3a72815b052c1df226e36ee972c49d6f7d7826fc",
        "a0a5e5b5570a09b553ec40e49e6e6aac095bfbd5d2d9bb9cfbe2323f313bf273",
    ),
    "well_report.py": (
        "d5925bf9d7d738605e972788d7169a3833a473ac72889e830b7db74251c8466e",
        "c8a3c92dd37a90e468029e0328954d7353c8dcf76de2899b4fb684b69e972a28",
    ),
}


def before_uat26_b(source, filename):
    if filename not in UAT26_B_SOURCE_PINS:
        return source
    from subprocess import check_output

    parent_pin, candidate_pin = UAT26_B_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT26_B_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT27_B_PARENT = "c29db5dd8d926998a3fc86c2126d03c8cb0fb99f"
UAT27_B_WELL_REPORT_PINS = (
    "c8a3c92dd37a90e468029e0328954d7353c8dcf76de2899b4fb684b69e972a28",
    "0acbe2d98f142921b8b313fe0780d26b25b2d88ce900666e179899c4ab1b9af3",
)


def before_uat27_b(source, filename):
    if filename != "well_report.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT27_B_WELL_REPORT_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT27_B_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT27_A_PARENT = "35c14f6c4d33258469af20bcf44033c5db1ec418"
UAT27_A_SOURCE_PINS = {
    "main.py": ("328a42d9b3f91be56ca37a182b6f239ddec27c5ca33e1c91099ed30a5f74bf2e",
        "8943e3ccf1322fc7b2ce855308e0a21aabb35fb757fbacad7a58b61d2fa95382"),
    "phase_6_spacer.py": ("f7122eac25e2082862dc75548ee74199ee4dd7d25231c5e06408a9a7a9e69b74",
        "05b644ebb3f86a8fa244600e8367bf85e7e1b1d7230218e43f421b6784c9f0db"),
    "phase_7_lab.py": ("5b2fe18ba6a19be3153e6729b88b6fac478fa32b1e236c190550f1ce062c9bd4",
        "b16638f5491f8f57aea0153710fa630e15f3dadc021c97c83353f3e59e952ec1"),
    "phase_9_centralizer.py": ("bcfcf0197ad30cb12181df79186dcdfe2f9de9a769a7534ae595c540dae57822",
        "806f2b6aa85bab2e8f609a2e1e23d28863a70dd054167987d6dc1945d61da52f"),
}


def before_uat27_a(source, filename):
    source = before_uat27_b(source, filename)
    if filename not in UAT27_A_SOURCE_PINS:
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT27_A_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT27_A_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent



# GUX-R4 presentation-layer inverse (research overlay; newest layer, chained
# before before_uat27_a at the live-byte entry). Strict fixed pins; the new
# shared helper's existence and identity are protected.
GUX_R4_BASE = "3f2f18c5797668d1a35c37827a24acb2807f7e23"
GUX_R4_SOURCE_PINS = {
    "main.py": ("8943e3ccf1322fc7b2ce855308e0a21aabb35fb757fbacad7a58b61d2fa95382",
        "5aef6ebe07e746cf4cadca0b857a01d61ec1080b19167253a09db48c904f092b"),
    "phase_1_doc_control.py": ("bca845ed02c540e25966b7b4cc8c9eb2294da8b21a4197aa36757792f9d525ae",
        "a328db3bbc89d9e7d49b2f42d6dc1b6b340095362ad7a232edf6d7d05b2d8a45"),
    "phase_2_3_well_data.py": ("306df1b0cd2a070d49a3dc094a10f567fe3908453d44fc48ddfdcf3c4a1bd053",
        "2753c13c587c5154fe6b3c0772d51ce23d9abd892399b00f6cdaafd0d4fe8fcc"),
    "phase_4_fluids.py": ("eb9785677927ca5328bd81454fb84549f85be62c8816fa9fa6c146cba8faec42",
        "28666b1337e5de17da60364a9bbd6aa1f7d89fd26a9c159d88c061eca1de7a01"),
    "phase_5_cement.py": ("2663f5f2c447d11d9839482d92e6ce4ba162e1d8ccef6c69f7e69f74a6e2867e",
        "c06f4fecbee4e36f30b0309ae18d0c57d30923ef6e994d0d9dcc778ef10ad10a"),
    "phase_6_spacer.py": ("05b644ebb3f86a8fa244600e8367bf85e7e1b1d7230218e43f421b6784c9f0db",
        "004282aa34d76d71ab880e5f9e9b6b482360e9aedc15c28f9cbe8a00e7af8288"),
    "phase_7_lab.py": ("b16638f5491f8f57aea0153710fa630e15f3dadc021c97c83353f3e59e952ec1",
        "45368a3039bf318370b04836179dffd7103e154c3e7fa1f6306559defa9fc84d"),
    "phase_9_centralizer.py": ("806f2b6aa85bab2e8f609a2e1e23d28863a70dd054167987d6dc1945d61da52f",
        "efbec8f2aab852479d03bc1c9469af22e251b9de37fbd8f9e4b6e879aa6706c2"),
    "phase_10_procedure.py": ("1e157b584066fd121150f777de32f747de9265b85e39fd004acf23faf22588f2",
        "3124126c8bad5ad387447643fc40cf800f3f54073d490a468f260e2748f6a142"),
}
GUX_R4_HELPER_PIN = "4c6b75d2273d8d89947e1d2e3a98ea6d6fdc9879150c5a1aa2d2749c684b8588"


def gux_r4_guar_helper():
    from pathlib import Path

    helper = Path("ui_sections.py")
    assert helper.exists(), "ui_sections.py"
    assert sha256(before_uat29_a(helper.read_bytes(), "ui_sections.py")).hexdigest() == GUX_R4_HELPER_PIN, "ui_sections.py"


def before_gux_r4(source, filename):
    from subprocess import check_output

    gux_r4_guar_helper()
    if filename not in GUX_R4_SOURCE_PINS:
        return source
    base_pin, candidate_pin = GUX_R4_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{GUX_R4_BASE}:{filename}"])
    assert sha256(parent).hexdigest() == base_pin, filename
    return parent


UAT28_A_PARENT = "f9991393c995bc6bf9a5bde660f8bb06a55a8266"
UAT28_A_SOURCE_PINS = {'phase_1_doc_control.py': ('a328db3bbc89d9e7d49b2f42d6dc1b6b340095362ad7a232edf6d7d05b2d8a45', 'ed486dfc4a11c049103694268d205a8d1c860c2fbcff1333c3651e50e7edd6dc'), 'phase_2_3_well_data.py': ('2753c13c587c5154fe6b3c0772d51ce23d9abd892399b00f6cdaafd0d4fe8fcc', '4b9a94d8b8fd74856fdcde9425b4316cf56342614eceaca05817861ef642efd3'), 'formation_pressure_ui.py': ('dd19bee4958f4bf1bf9398d11caf984d700140d29cd54a5bc6e9ea8998dfa802', '84d383786a9120440e481f0470747300074833483382035f649d517d9a680683')}


def before_uat28_a(source, filename):
    """Strict UI-only inverse; retain original GUX and older authorities."""
    if filename not in UAT28_A_SOURCE_PINS:
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_A_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_A_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_B_PARENT = "fd68687ab5eaf853d2883182417763989e33716a"
UAT28_B_PHASE4_PINS = ('28666b1337e5de17da60364a9bbd6aa1f7d89fd26a9c159d88c061eca1de7a01', '893e33ac5c72b21c97ed9280117be19c94402a4080f9103e0a89620d43b25934')


def before_uat28_b(source, filename):
    """Strict Phase-IV-only presentation inverse before original historical gates."""
    if filename != "phase_4_fluids.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_B_PHASE4_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_B_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_C_PARENT = "0bbbbf53cce76ab31e767754488bcdc22efa339b"
UAT28_C_SOURCE_PINS = {'phase_4_fluids.py': ('893e33ac5c72b21c97ed9280117be19c94402a4080f9103e0a89620d43b25934', '9b6642165a0ecadbf123243b8a77bded7cae5e3ca0f4e6c765538632c42e72fd'), 'phase_5_cement.py': ('c06f4fecbee4e36f30b0309ae18d0c57d30923ef6e994d0d9dcc778ef10ad10a', '3f1d8fa38b99f8d9748ec2a00af435b68f7d427308a85f03ed05af8da9e5e493')}


def before_uat28_c(source, filename):
    """Strict approved Phase-V/caption inverse; earlier pins remain immutable."""
    if filename not in UAT28_C_SOURCE_PINS:
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_C_SOURCE_PINS[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_C_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_D_PARENT = "fab7e51a7792e1636ef1cf5635cb866400f5afd8"
UAT28_D_PHASE6_PINS = ('004282aa34d76d71ab880e5f9e9b6b482360e9aedc15c28f9cbe8a00e7af8288', '0c79cc438b80fe695bb6063551b9987805e7af3621ad07bd14d30f9af461df67')


def before_uat28_d(source, filename):
    """Strict Phase-VI-only UI inverse; retain earlier fixed authorities."""
    if filename != "phase_6_spacer.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_D_PHASE6_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_D_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_E_PARENT = "b26460a8b2b5abc8e4967629fd4b3055fa9609bb"
UAT28_E_PHASE7_PINS = ('45368a3039bf318370b04836179dffd7103e154c3e7fa1f6306559defa9fc84d', '413b202316dd6fdcc3b464487a19c18948d50dad55c8a2b450438b1bd414cbdc')


def before_uat28_e(source, filename):
    """Strict Phase-VII presentation inverse before every older identity layer."""
    if filename != "phase_7_lab.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_E_PHASE7_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_E_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_F_PARENT = "e1ab3645d7291ee0632708f195bc5dacb9baa54d"
UAT28_F_PHASE9_PINS = ('efbec8f2aab852479d03bc1c9469af22e251b9de37fbd8f9e4b6e879aa6706c2', 'fa40b03b6e84b264786bedc24deb97dd5dbc292ed6ecd65fb0909c5df40d39b8')


def before_uat28_f(source, filename):
    """Strict Phase-IX-only display inverse; retain original older authorities."""
    if filename != "phase_9_centralizer.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_F_PHASE9_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_F_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


UAT28_G_PARENT = "5a0ad84c928f8694dbc6015618282a1368f38c7e"
UAT28_G_PHASE10_PINS = ('3124126c8bad5ad387447643fc40cf800f3f54073d490a468f260e2748f6a142', '5ca05e43bb8f282984c2c3fee8bfbfddc51ae7c7a5e2b902594e8a1693733e33')


def before_uat28_g(source, filename):
    """Strict Phase-X-only UI inverse, before all fixed historical authorities."""
    if filename != "phase_10_procedure.py":
        return source
    from subprocess import check_output
    parent_pin, candidate_pin = UAT28_G_PHASE10_PINS
    assert sha256(source).hexdigest() == candidate_pin, filename
    parent = check_output(["git", "show", f"{UAT28_G_PARENT}:{filename}"])
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent



# UAT28-H inverse edits indexed in the exact accepted candidate line sequence.
UAT28_H_REVERSE = {
    'formation_pressure_ui.py': ('84d383786a9120440e481f0470747300074833483382035f649d517d9a680683', '623ec04b6740e7f31345c5ee7f1a4807a6fd4d041a63271c95615fa9b7e295e2', (
        (143, b'        reason = "Not applicable for CT." if state.get("job_type") == "CMT PLUG WITH CT" else "Not applicable for Plug/Squeeze."\n        st.info(reason if compact else f"Static Well Security: {reason}")\n', b"        st.info('Not applicable for Plug/Squeeze.' if compact else 'Static Well Security: Not applicable for Plug/Squeeze.')\n"),
    )),
    'main.py': ('5aef6ebe07e746cf4cadca0b857a01d61ec1080b19167253a09db48c904f092b', '61c0f261d71f108dabf465eb1e3ccd7d07ae0ecfd55516bfd4867f6ea0f4505f', (
        (214, b'        return "\xe2\x9e\x96 Not Applicable"\n    if (key == "phase6" and _phase_status.get("phase4", {}).get("level") == "ok"\n            and not any(name in st.session_state.get("fluids_config", {}).get("active", [])\n                        for name in ("Pre Flush", "Spacer"))):\n        return "\xe2\x9e\x96 Not Applicable"\n', b'        return "\xe2\x9e\x96 Not applicable"\n'),
        (221, b'    description = {"ok": "Complete", "warning": "Needs Review", "empty": "Not Started"}\n    return f"{_PHASE_ICONS.get(level, \'\xe2\x9a\xaa\')} {description.get(level, \'Not Started\')}"\n', b'    description = {"ok": "Complete", "warning": "Needs review", "empty": "Not started"}\n    return f"{_PHASE_ICONS.get(level, \'\xe2\x9a\xaa\')} {description.get(level, \'Not started\')}"\n'),
        (598, b'@st.dialog("Download Current Project", on_dismiss="rerun")\n', b'@st.dialog("Download current project", on_dismiss="rerun")\n'),
        (615, b'    "Prepare Project Download",\n', b'    "Prepare project download",\n'),
        (671, b'        "Reload Uploaded Project and Discard Current Changes", key="_reload_uploaded_project",\n', b'        "Reload uploaded project and discard current changes", key="_reload_uploaded_project",\n'),
        (685, b'                    "Replace Current Project and Discard Unsaved Changes", key="_confirm_upload_replacement"\n', b'                    "Replace current project and discard unsaved changes", key="_confirm_upload_replacement"\n'),
        (687, b'                if not replace_confirmed and _project_manager_slot.button("Cancel Loading Project", key="_cancel_upload_replacement"):\n', b'                if not replace_confirmed and _project_manager_slot.button("Cancel loading project", key="_cancel_upload_replacement"):\n'),
        (742, b'        if st.button("Yes, Clear Everything", key="_confirm_clear_yes", type="primary"):\n', b'        if st.button("Yes, clear everything", key="_confirm_clear_yes", type="primary"):\n'),
    )),
    'phase_10_procedure.py': ('5ca05e43bb8f282984c2c3fee8bfbfddc51ae7c7a5e2b902594e8a1693733e33', 'bd43eecd03cda5dcb795886dc40263d5310df66a484064d43b41ee75278ca4ba', (
        (2232, b"                st.caption('Three pumping simulation charts will be included in the generated Word document.' if selected else\n", b"                st.caption('Three pumping simulation charts included in Word.' if selected else\n"),
        (2272, b'        with st.expander(f"{_icon} Phase Readiness Checklist", expanded=bool(_not_ok or issues)):\n', b'        with st.expander(f"{_icon} Export Readiness Checklist", expanded=bool(_not_ok or issues)):\n'),
        (2277, b'                label = ("Not Applicable" if not_applicable else\n', b'                label = ("Not Applicable" if not_applicable or optional else\n'),
        (2280, b'                         "Needs Review" if v["level"] == "warning" else "Not Started")\n', b'                         "Needs Review" if v["level"] == "warning" else "Incomplete")\n'),
        (2282, b'                if optional:\n                    if _status["phase4"]["level"] == "ok":\n                        label = "Not Applicable"\n                        reason = "No Pre-flush or Spacer is selected in Phase IV."\n                    else:\n                        label = "Not Started"\n                        reason = "Complete Fluid Selection in Phase IV to determine applicability."\n                elif not_applicable:\n                    if reason == "Not applicable (Plug/Squeeze).":\n                        job = st.session_state.get("job_type")\n                        if job == materials_db.CT_JOB:\n                            reason = "CT job."\n                        elif job in ("CMT PLUG", "CMT SQUEEZE"):\n                            reason = "Plug or Squeeze job."\n                    elif reason == "Not applicable (shallow casing).":\n                        reason = "Shallow casing job."\n                elif key == "phase9" and reason == "Needs Review: Centralizer is not executed, incomplete or stale. Execute current inputs in Phase IX.":\n                    config = st.session_state.get("centralizer_config")\n                    mode = config.get("placement_mode") if isinstance(config, dict) else None\n                    action = ("click Calculate Placement" if mode == "direct" else\n                              "click Optimize Placement" if mode == "optimize" else "run the current placement mode")\n                    reason = f"Centralizer placement is not calculated, incomplete or stale. Open Phase IX and {action}."\n                elif label == "Advisory / Needs Review":\n                    reason = reason.removeprefix("Needs Review: ")\n                else:\n                    reason = reason.removeprefix(f"{label}: ")\n', b'                if not_applicable and st.session_state.get("job_type") == materials_db.CT_JOB:\n                    reason = reason.replace("Plug/Squeeze", "CT")\n'),
        (2373, b'        readiness_slot.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II/III and the slurry tops in Phase V.")\n', b'        st.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II/III and the slurry tops in Phase V.")\n'),
        (2424, b'                "Programmed Volume (bbl)": f"{vol:.1f}" if vol is not None else "N/A",\n', b'                "Volume (bbl)": f"{vol:.1f}" if vol is not None else "N/A",\n'),
        (2426, b'                "Fresh Water (bbl)": f"{float(p.get(\'mix_water\', 0.0)):.2f}",\n', b'                "Mix Water (bbl)": f"{float(p.get(\'mix_water\', 0.0)):.1f}",\n'),
        (2428, b'                "Mixing Tank": p.get("tank_name", "-")\n', b'                "Tank": p.get("tank_name", "-")\n'),
        (2448, b'            st.warning("No cement slurries are active in the fluid train.")\n', b'            st.warning("\xe2\x9a\xa0 No cement slurries are active in the fluid train.")\n'),
    )),
    'phase_2_3_well_data.py': ('4b9a94d8b8fd74856fdcde9425b4316cf56342614eceaca05817861ef642efd3', 'b86de023a81dac996b01e595f75b398fa82759c46064b1e82f5cd3fe2e14793c', (
        (293, b'', b'            ui_sections.subsection_heading("Well Geometry")\n'),
        (336, b'        field, label = "geo_gradient", "Gradient (\xc2\xb0F/100 ft)"\n', b'        field, label = "geo_gradient", "Gradient (\xc2\xb0F/100ft)"\n'),
        (338, b'        _profile_number("Gradient (\xc2\xb0F/100 ft)", "geothermal_config", "value", "_w_geothermal_gradient",\n', b'        _profile_number("Gradient (\xc2\xb0F/100ft)", "geothermal_config", "value", "_w_geothermal_gradient",\n'),
        (792, b'                "Yield Point (lb/100 ft\xc2\xb2)",\n', b'                "Yield Point (lb/100ft\xc2\xb2)", \n'),
        (798, b'                st.markdown(f"\xe2\x86\xb3 Effective: **{_eff_yp:.1f} lb/100 ft\xc2\xb2**" + (" (range mean)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n', b'                st.markdown(f"\xe2\x86\xb3 Effective: **{_eff_yp:.1f} lb/100ft\xc2\xb2**" + (" (range mean)" if any(c in st.session_state["yield_point"] for c in "-/") else ""))\n'),
    )),
    'phase_4_fluids.py': ('9b6642165a0ecadbf123243b8a77bded7cae5e3ca0f4e6c765538632c42e72fd', 'f65f8484be4eabd876c34803b6a8d93812aca2c6f5eaef89c670246b3e11e7cd', (
        (349, b'                "Programmed Volume (bbl)",\n', b'                "Volume (bbl)",\n'),
        (362, b'                              value="Not set or invalid" if mud_spacer_density is None else f"{mud_spacer_density:.1f}",\n', b'                              value="Not set or invalid" if mud_spacer_density is None else str(mud_spacer_density),\n'),
        (371, b'                    help=(f"Dynamic reference to Phase II & III (Effective: {disp_effective_density:.1f} pcf)"\n', b'                    help=(f"Dynamic reference to Phase II & III (Effective: {disp_effective_density:.2f} pcf)"\n'),
    )),
    'phase_5_cement.py': ('3f1d8fa38b99f8d9748ec2a00af435b68f7d427308a85f03ed05af8da9e5e493', '106e36044c05c6c6cf516e6a2005ef1362a1597c4f2fcc460adad39c23253bb3', (
        (878, b'                    count = len(_override_rows)\n                    rows_label = "row" if count == 1 else "rows"\n                    with st.expander(f"{count} {rows_label} auto-corrected by the material database", expanded=False):\n', b'                    with st.expander(f"{len(_override_rows)} row(s) auto-corrected by the material database", expanded=True):\n'),
        (1021, b'                    st.table(blend_df.rename(columns={\n                        "Name": "Material", "sks or lbs": "Quantity", "lbs / sk": "Dosage (lb/sk)",\n                    }))\n', b'                    st.table(blend_df)\n'),
        (1028, b'                        st.table(adds_df.rename(columns={\n                            "Name": "Material", "lbs or gal": "Target Batch (lb or gal)",\n                            "(lbs or gal)/sk": "Dosage (lb/sk or gal/sk)",\n                            "(lbs or gal)/bbl": "Dosage (lb/bbl or gal/bbl)",\n                            "lbs or gal (with dead Vol.)": "Including Dead Volume (lb or gal)",\n                        }))\n', b'                        st.table(adds_df)\n'),
    )),
    'phase_6_spacer.py': ('0c79cc438b80fe695bb6063551b9987805e7af3621ad07bd14d30f9af461df67', '31fd76da25ddc30b3616816a93d154c48071dc6fce43537171b4acc7487540b2', (
        (193, b'    programmed = "Not set" if volume is None else f"{volume:.1f}"\n', b'    programmed = "Not set" if volume is None else f"{round_half_up(volume, 1):,.1f} bbl"\n'),
        (201, b'            st.markdown(f"Mud Weight (pcf): **{weight:.1f}**")\n', b'            st.markdown(f"Mud Weight (pcf): **{weight:g} pcf**")\n'),
        (225, b'            st.markdown(f"Required Mud (Including Dead Volume): **{round_half_up(recipe[\'required_mud_bbl\'], 1):,.1f} bbl**")\n', b'            st.markdown(f"Required Mud: **{round_half_up(recipe[\'required_mud_bbl\'], 1):,.1f} bbl**")\n'),
        (245, b'    programmed = "Not set or invalid" if volume is None or volume <= 0 else f"{volume:.1f}"\n', b'    programmed = "Not set or invalid" if volume is None or volume <= 0 else f"{volume:.1f} bbl"\n'),
        (247, b'        density = f"{require_fluid_density(\'Spacer\', source.get(\'density\')):.1f}"\n', b'        density = f"{require_fluid_density(\'Spacer\', source.get(\'density\')):g} pcf"\n'),
        (344, b'            st.error(f"Phase IV: {exc} Review the Pre-flush source before formulation.")\n', b'            st.error(f"Phase IV: {exc} Review the Pre Flush source before formulation.")\n'),
        (351, b'        st.markdown(f"Programmed Volume (bbl): **{pf_vol:.1f}**")\n        is_range = any(c in pf_density_str for c in "-/")\n        density_display = pf_density_str if is_range else f"{pf_eff_density:.1f}"\n        st.markdown(f"Target Density (pcf): **{density_display}**")\n', b'        st.markdown(f"Programmed Volume (bbl): **{pf_vol:.1f} bbl**")\n        st.markdown(f"Target Density (pcf): **{pf_density_str} pcf**")\n'),
        (356, b'        if is_range:\n', b'        if any(c in pf_density_str for c in "-/"):\n'),
        (428, b'            st.info(f"Preparation Water (Including Dead Volume): **{water_amt:.1f} bbl**")\n', b'            st.info(f"Preparation Water (bbl): **{water_amt:.1f}**")\n'),
        (433, b'            if selected_type == "Fresh Water Only":\n                st.info(f"**Generated Note:** Pump **{pf_vol:.1f} bbl** Fresh Water ahead as mechanical wash.")\n            elif selected_type == "Water + Chemical Wash":\n                st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n            elif selected_type == "Brine (Water + NaCl)":\n                st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n            else:\n                st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n', b'        if selected_type == "Fresh Water Only":\n            st.info(f"**Generated Note:** Pump **{pf_vol:.1f} bbl** Fresh Water ahead as mechanical wash.")\n        elif selected_type == "Water + Chemical Wash":\n            st.info(f"**Generated Note:** Mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n        elif selected_type == "Brine (Water + NaCl)":\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl in **{water_amt:.1f} bbl** Fresh Water.")\n        else:\n            st.info(f"**Generated Note:** Dissolve **{nacl_amt:.1f} lbs** NaCl and mix **{wash_amt:.1f} gal** Chemical Wash in **{water_amt:.1f} bbl** Fresh Water.")\n'),
        (462, b'        from engineering_tools import compute_phase_status\n        phase4_complete = compute_phase_status(st.session_state)["phase4"]["level"] == "ok"\n', b''),
        (465, b'            prefix = "Not Applicable: " if phase4_complete else ""\n            st.info(prefix + "Spacer Ahead/Behind are operational fluids configured in Phase IV; no chemical formulation is required.")\n', b'            st.info("Spacer Ahead/Behind are operational fluids configured in Phase IV; no chemical formulation is required.")\n'),
        (468, b'        if phase4_complete:\n            st.info("Not Applicable: No Pre-flush or Spacer is selected in Phase IV.")\n        else:\n            st.warning("Complete Fluid Selection in Phase IV to determine whether Pre-flush or Spacer formulation is required.")\n', b'        st.warning("Neither Pre-flush nor Spacer was selected in Phase IV.")\n'),
    )),
    'phase_7_lab.py': ('413b202316dd6fdcc3b464487a19c18948d50dad55c8a2b450438b1bd414cbdc', '701d2c1e845265c4da1d70512ed50a20f1be5d4b5bf6ee5d2ffd805bcaa6b70c', (
        (768, b'        def reference(value):\n            return "\xe2\x80\x94" if value is None or (isinstance(value, str) and not value.strip()) else value\n\n        st.markdown(f"BHCT (\xc2\xb0F): {reference(bhct)} | BHST (\xc2\xb0F): {reference(bhst)}")\n', b'        st.markdown(f"BHCT (\xc2\xb0F): {bhct} | BHST (\xc2\xb0F): {bhst}")\n'),
        (773, b'            pressure = _bhsp_display(st.session_state.get("well_data", {}).get("bhsp", ""))\n            st.markdown(f"BHSP (psi): {reference(pressure)}")\n', b'            st.markdown(f"BHSP (psi): {_bhsp_display(st.session_state.get(\'well_data\', {}).get(\'bhsp\', \'\'))}")\n'),
        (953, b'                        "Unit": dict(st.column_config.SelectboxColumn(\n                            "Unit / Basis", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"],\n                            default="% BWOC"), alignment="center"),\n', b'                        "Unit": st.column_config.SelectboxColumn("Unit / Basis", options=["BWOW", "% BWOW", "BWOB", "% BWOC", "gal/sk", "VBWOC"], default="% BWOC"),\n'),
    )),
    'phase_9_centralizer.py': ('fa40b03b6e84b264786bedc24deb97dd5dbc292ed6ecd65fb0909c5df40d39b8', '805658d2f86f511fd3b05fbcb676af8ced89fe61531ab0f42d09b61b5f588640', (
        (759, b'        st.info("Not Applicable: Centralizer calculation is not required for this CT job." if job == materials_db.CT_JOB else\n                "Not Applicable: Centralizer calculation is not required for Plug or Squeeze.")\n', b'        st.info("Not applicable: Centralizer calculation is not required for this CT job." if job == materials_db.CT_JOB else\n                "Not applicable: Centralizer calculation is not required for Plug or Squeeze.")\n'),
        (763, b'        st.info("Not Applicable: Centralizer calculation is not required for this shallow casing job.")\n', b'        st.info("Not applicable: Centralizer calculation is not required for this shallow casing job.")\n'),
        (835, b'            action = "Calculate Placement" if config["placement_mode"] == "direct" else "Optimize Placement"\n            st.error(f"Installation MD is unavailable because the result could not be verified. Click {action} again.")\n', b'            st.error("Installation MD is unavailable because the result could not be verified. Execute Centralizer again.")\n'),
        (897, b'        if config["placement_mode"] == "direct":\n            st.info("Needs Review: Click Calculate Placement. Loaded projects require a fresh calculation.")\n        else:\n            st.info("Needs Review: Click Optimize Placement. Loaded projects require a fresh optimization.")\n', b'        st.info("Needs review: Execute the current Centralizer design. Saved projects require a fresh execution after load.")\n'),
    )),
}


def before_uat28_h(source, filename):
    if filename not in UAT28_H_REVERSE:
        return source
    parent_pin, candidate_pin, changes = UAT28_H_REVERSE[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    lines = source.splitlines(keepends=True)
    for index, current, previous in reversed(changes):
        count = len(current.splitlines(keepends=True))
        assert b"".join(lines[index:index + count]) == current, filename
        lines[index:index + count] = previous.splitlines(keepends=True)
    parent = b"".join(lines)
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent



def uat26_a_accepted_source(filename):
    from pathlib import Path

    if filename == "master_template.docx":
        from test_round13b_post_b4_word_quality import before_uat26_b_template
        return before_uat26_b_template(Path(filename).read_bytes())
    return before_uat26_b(
        before_uat27_a(before_gux_r4(before_uat28_a(before_uat28_b(before_uat28_c(before_uat28_d(before_uat28_e(before_uat28_f(before_uat28_g(before_uat28_h(before_uat28_i(before_uat29_a(before_uat30_a(Path(filename).read_bytes(), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename), filename),
        filename)


def uat24_b2_previous_source(filename):
    source = before_uat26_a(uat26_a_accepted_source(filename), filename)
    source = before_uat25_b(source, filename)
    source = before_uat25_a(source, filename)
    return before_uat24_b2(before_uat24_ci_recovery(source, filename), filename)


# Exact outer UAT28-I inverse to independently verified published H bytes.
UAT28_I_REVERSE = {
    'main.py': ('61c0f261d71f108dabf465eb1e3ccd7d07ae0ecfd55516bfd4867f6ea0f4505f', 'ba3ccdb892b951e67c0f9ae3503bc701aed885c8e5030ee771f59c5ce53449c2', (
        (311, b'_app_header_slot.caption(f"**{_summary_rig} \xe2\x80\x94 {_summary_well} \xe2\x80\x94 {_summary_job}**")\n', b'_app_header_slot.caption(f"\xf0\x9f\x93\x8d **{_summary_rig} \xe2\x80\x94 {_summary_well} \xe2\x80\x94 {_summary_job}**")\n'),
        (315, b'_project_manager_slot.title("Project Manager")\n', b'_project_manager_slot.title("Project manager")\n'),
        (637, b'    _project_manager_slot.warning("You have unsaved changes. Prepare, then download to save.")\n', b'    _project_manager_slot.warning("\xe2\x9a\xa0\xef\xb8\x8f You have unsaved changes.")\n    _project_manager_slot.caption("Prepare, then download to save.")\n'),
        (639, b'    _project_manager_slot.caption("Project loaded. Download again after editing.")\n', b'    _project_manager_slot.caption("\xf0\x9f\x92\xbe Project loaded. Download again after editing.")\n'),
        (641, b'    _project_manager_slot.caption(f"All changes saved at {st.session_state[\'_saved_at\']}.")\n', b'    _project_manager_slot.caption(f"\xf0\x9f\x92\xbe All changes saved at {st.session_state[\'_saved_at\']}.")\n'),
        (643, b'    _project_manager_slot.caption("No autosave. Download your project before closing.")\n', b'    _project_manager_slot.caption("\xf0\x9f\x92\xbe No autosave. Download your project before closing.")\n'),
    )),
    'phase_2_3_well_data.py': ('b86de023a81dac996b01e595f75b398fa82759c46064b1e82f5cd3fe2e14793c', 'bfab62d864f43f16ea0d3e5331dd9b05c35636096275dcf59c4488d75e54d090', (
        (187, b'        st.warning(f"Well Schematic: {exc}")\n', b'        st.warning(f"Well schematic: {exc}")\n'),
        (660, b'                st.caption(f"CT Setting Depth / RIH / Circulation / Main Plug Bottom: {ct_setting_depth(st.session_state[\'hardware_table\']):g} m MD")\n', b'                st.caption(f"CT Setting Depth / RIH / circulation / Main Plug Bottom: {ct_setting_depth(st.session_state[\'hardware_table\']):g} m MD")\n'),
        (840, b'            st.warning("**Thermal Alert:** BHST appears unusually low for deep well operations.")\n', b'            st.warning("\xe2\x9a\xa0 **Thermal Alert:** BHST appears unusually low for deep well operations.")\n'),
    )),
    'phase_6_spacer.py': ('31fd76da25ddc30b3616816a93d154c48071dc6fce43537171b4acc7487540b2', 'ba11da34fe70ec1caad7dd6fea936520dcaf3ab302173e3610b688d29d2a89be', (
        (195, b'        volume_column, weight_column = st.columns(2)\n        with volume_column:\n            if programmed == "Not set":\n                st.markdown(f"Programmed Volume (bbl): **{programmed}**")\n            else:\n                st.metric("Programmed Volume (bbl)", programmed)\n        with weight_column:\n            try:\n                weight = mud_system_spacer_density(state)\n            except ValueError:\n                st.warning("Enter valid Mud Weight in Phase II & III.")\n            else:\n                st.metric("Mud Weight (pcf)", f"{weight:.1f}")\n', b'        st.markdown(f"Programmed Volume (bbl): **{programmed}**")\n        try:\n            weight = mud_system_spacer_density(state)\n        except ValueError:\n            st.warning("Enter valid Mud Weight in Phase II & III.")\n        else:\n            st.markdown(f"Mud Weight (pcf): **{weight:.1f}**")\n'),
        (231, b'            mud_column, thinner_column = st.columns(2)\n            mud_column.metric("Required Mud (Including Dead Volume)", f"{round_half_up(recipe[\'required_mud_bbl\'], 1):,.1f} bbl")\n            thinner_column.metric("Required Magneset Thinner", f"{round_half_up(recipe[\'required_thinner_lb\'], 1):,.1f} lb")\n', b'            st.markdown(f"Required Mud (Including Dead Volume): **{round_half_up(recipe[\'required_mud_bbl\'], 1):,.1f} bbl**")\n            st.markdown(f"Required Magneset Thinner: **{round_half_up(recipe[\'required_thinner_lb\'], 1):,.1f} lb**")\n'),
        (258, b'        volume_column, density_column = st.columns(2)\n        with volume_column:\n            if programmed == "Not set or invalid":\n                st.markdown(f"Programmed Volume (bbl): **{programmed}**")\n            else:\n                st.metric("Programmed Volume (bbl)", programmed)\n        with density_column:\n            if density == "Not set or invalid":\n                st.markdown(f"Target Density (pcf): **{density}**")\n            else:\n                st.metric("Target Density (pcf)", density)\n', b'        st.markdown(f"Programmed Volume (bbl): **{programmed}**")\n        st.markdown(f"Target Density (pcf): **{density}**")\n'),
        (318, b'        target_column, gross_column = st.columns(2)\n        target_column.metric("Fresh Water (Target Batch)", f"{recipe[\'water_base_bbl\']:.2f} bbl")\n        gross_column.metric("Fresh Water (Including Dead Volume)", f"{recipe[\'water_total_bbl\']:.2f} bbl")\n', b'        st.markdown(f"Fresh Water (Target Batch): **{recipe[\'water_base_bbl\']:.2f} bbl**")\n        st.markdown(f"Fresh Water (Including Dead Volume): **{recipe[\'water_total_bbl\']:.2f} bbl**")\n'),
        (368, b'        volume_column, density_column = st.columns(2)\n        volume_column.metric("Programmed Volume (bbl)", f"{pf_vol:.1f}")\n', b'        st.markdown(f"Programmed Volume (bbl): **{pf_vol:.1f}**")\n'),
        (372, b'        density_column.metric("Target Density (pcf)", density_display)\n', b'        st.markdown(f"Target Density (pcf): **{density_display}**")\n'),
        (446, b'            st.metric("Preparation Water (Including Dead Volume)", f"{water_amt:.1f} bbl")\n            if selected_type == "Combined (Water + NaCl + Wash)":\n                salt_column, wash_column = st.columns(2)\n                salt_column.metric("NaCl (lb)", f"{nacl_amt:.1f}")\n                wash_column.metric("Chemical Wash (gal)", f"{wash_amt:.1f}")\n            elif selected_type == "Brine (Water + NaCl)":\n                st.metric("NaCl (lb)", f"{nacl_amt:.1f}")\n            elif selected_type == "Water + Chemical Wash":\n                st.metric("Chemical Wash (gal)", f"{wash_amt:.1f}")\n', b'            st.info(f"Preparation Water (Including Dead Volume): **{water_amt:.1f} bbl**")\n            if selected_type in ("Brine (Water + NaCl)", "Combined (Water + NaCl + Wash)"):\n                st.info(f"NaCl (lb): **{nacl_amt:.1f}**")\n            if selected_type in ("Water + Chemical Wash", "Combined (Water + NaCl + Wash)"):\n                st.info(f"Chemical Wash (gal): **{wash_amt:.1f}**")\n'),
    )),
    'phase_7_lab.py': ('701d2c1e845265c4da1d70512ed50a20f1be5d4b5bf6ee5d2ffd805bcaa6b70c', '6aef2df7d26e18657aac25dcd360c01db8f2eacd63c0081877b833cb36b9ea33', (
        (771, b'        cement_references = any(s in materials_db.CEMENT_FORMULATION_FLUIDS for s in active_slurries)\n        reference_columns = st.columns(3 if cement_references else 2)\n        reference_columns[0].metric("BHCT (\xc2\xb0F)", str(reference(bhct)))\n        reference_columns[1].metric("BHST (\xc2\xb0F)", str(reference(bhst)))\n        if cement_references:\n', b'        st.markdown(f"BHCT (\xc2\xb0F): {reference(bhct)} | BHST (\xc2\xb0F): {reference(bhst)}")\n        if any(s in materials_db.CEMENT_FORMULATION_FLUIDS for s in active_slurries):\n'),
        (777, b'            reference_columns[2].metric("BHSP (psi)", str(reference(pressure)))\n', b'            st.markdown(f"BHSP (psi): {reference(pressure)}")\n'),
        (870, b'                st.error(f"{slurry}: invalid input from Phase IV or Phase V ({exc}). Correct it before syncing lab quantities.")\n', b'                st.error(f"{slurry}: invalid Phase IV/V input ({exc}). Correct it before syncing lab quantities.")\n'),
    )),
    'phase_9_centralizer.py': ('805658d2f86f511fd3b05fbcb676af8ced89fe61531ab0f42d09b61b5f588640', '57bda4f642f6fa3d6eea7889fac82233b25e6e777a57a9de12721f8c5fdac29e', (
        (799, b'        reference_slot.warning(f"Complete current geometry in Phase II & III: {exc}")\n', b'        reference_slot.warning(f"Complete current geometry in Phase II/III: {exc}")\n'),
    )),
    'phase_10_procedure.py': ('bd43eecd03cda5dcb795886dc40263d5310df66a484064d43b41ee75278ca4ba', '58b16a71a3f2c649c4e80db090599a74a6c275c8c7bbc207e310ba832b8e5ee2', (
        (2373, b'        readiness_slot.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II & III and the slurry tops in Phase V.")\n', b'        readiness_slot.warning("Some operational inputs are missing or inconsistent. Review the marked fields in the generated text, especially the target and tie-back host in Phase II/III and the slurry tops in Phase V.")\n'),
    )),
}


def before_uat28_i(source, filename):
    if filename not in UAT28_I_REVERSE:
        return source
    parent_pin, candidate_pin, changes = UAT28_I_REVERSE[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    lines = source.splitlines(keepends=True)
    for index, current, previous in reversed(changes):
        count = len(current.splitlines(keepends=True))
        assert b"".join(lines[index:index + count]) == current, filename
        lines[index:index + count] = previous.splitlines(keepends=True)
    parent = b"".join(lines)
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


# UAT29-A: one exact outer inverse; earlier fixed identities/negatives remain untouched.
UAT29_A_BASE = 'a7f356118ac3e633cf2c891c5423f32e42308ab4'
UAT29_A_REVERSE = {'main.py': ('ba3ccdb892b951e67c0f9ae3503bc701aed885c8e5030ee771f59c5ce53449c2',
             '130e0ac149c3e3333e0760320c9b422b563973dbfb54c4939e46f4633b489182',
             ((212,
               b'    if key == "phase9" and _navigation_sources_not_started(st.session_state):\n        re'
               b'turn "\xe2\x9a\xaa Not Started"\n',
               b''),)),
 'phase_4_fluids.py': ('f65f8484be4eabd876c34803b6a8d93812aca2c6f5eaef89c670246b3e11e7cd',
                       '463d2899a01725c625e48792896ea8106822a73d3c47a7b8aa9c9e410f6e980e',
                       ((459,
                         b'        with col4, st.container(key=f"phase4_time_duration_{fluid}", gap=None):\n'
                         b'            st.markdown("Duration (hr:mm)")\n',
                         b'        with col4:\n'),
                        (462,
                         b'                st.error("**INVALID RATE**")\n',
                         b'                st.error("Duration (hr:mm):\\n\\n**INVALID RATE**")\n'),
                        (464,
                         b'                st.info(f"**{duration_str}**")\n        with col5, st.container(k'
                         b'ey=f"phase4_time_cumulative_{fluid}", gap=None):\n            st.markdown("Cumula'
                         b'tive Time (hr:mm)")\n',
                         b'                st.info(f"Duration (hr:mm):\\n\\n**{duration_str}**")\n        '
                         b'with col5:\n'),
                        (469,
                         b'                    st.error("**INVALID RATE**")\n',
                         b'                    st.error("Cumulative Time (hr:mm):\\n\\n**INVALID RATE**")\n'),
                        (471,
                         b'                    st.error("**UNAVAILABLE**\\n\\nAn earlier stage has an invalid'
                         b' pump rate.")\n',
                         b'                    st.error("Cumulative Time (hr:mm):\\n\\n**UNAVAILABLE**\\n\\'
                         b'nAn earlier stage has an invalid pump rate.")\n'),
                        (473,
                         b'                st.info(f"**{cumul_str}**")\n',
                         b'                st.info(f"Cumulative Time (hr:mm):\\n\\n**{cumul_str}**")\n'))),
 'phase_9_centralizer.py': ('57bda4f642f6fa3d6eea7889fac82233b25e6e777a57a9de12721f8c5fdac29e',
                            'e1c1ae6bf483023cd0965c1de342580cfd850e7466e0a7eb6e9b4d8ec35cf263',
                            ((163,
                              b'\n\nCATALOG_SELECTION_HELP = (\n    "Manufacturer \xe2\x80\x93 Type '
                              b'\xe2\x80\x93 Restoring Force (lbf) \xe2\x80\x93 Pipe Size (in) \xe2\x80\x93'
                              b' Hole Size (in) \xe2\x80\x93 "\n    "Max OD (in) \xe2\x80\x93 Min OD (in). '
                              b'Dimensions have three decimal places. "\n    "Duplicate labels add Product Id'
                              b'entification, then Catalog No. only if still needed. "\n    "Custom products '
                              b'are marked Custom; identical Custom entries use their list ordinal."\n)\n\n'
                              b'\ndef catalog_option_labels(candidates):\n    """Catalog-only projection; '
                              b'result and installation labels keep their authority."""\n    from collections'
                              b' import Counter\n\n    labels = {}\n    entries = {}\n    custom_ordinals = '
                              b'{}\n    for candidate in candidates:\n        product = candidate["product'
                              b'"]\n        custom = candidate["custom_product_id"] is not None\n        t'
                              b'oken = (f"custom:{candidate[\'custom_product_id\']}" if custom\n           '
                              b'      else f"official:{candidate[\'product_nr\']}")\n        force = produc'
                              b't.get("restoring_force_lbf")\n        force_text = "\xe2\x80\x94" if force'
                              b' is None else f"{round_half_up(force, 0):.0f} lbf"\n        dimensions = '
                              b'["\xe2\x80\x94" if product.get(field) is None else f"{round_half_up(product[f'
                              b'ield], 3):.3f}"\n                      for field in ("pipe_size_in", "hole_si'
                              b'ze_in", "max_od_in", "min_od_in")]\n        labels[token] = " \xe2\x80\x93'
                              b' ".join([product["manufacturer"], product["kind"].capitalize(),\n            '
                              b'                        force_text, *dimensions]) + (" [Custom]" if custom e'
                              b'lse "")\n        entries[token] = candidate\n        if custom:\n          '
                              b'  custom_ordinals[token] = len(custom_ordinals) + 1\n    duplicates = Counter'
                              b'(labels.values())\n    labels = {token: label + " \xe2\x80\x93 " + entries'
                              b'[token]["product"]["identification"]\n              if duplicates[label] > 1 '
                              b'else label for token, label in labels.items()}\n    remaining = Counter(label'
                              b's.values())\n    return {token: label + (f" \xe2\x80\x93 Custom {custom_or'
                              b'dinals[token]}" if token in custom_ordinals\n                           else '
                              b'f" \xe2\x80\x93 Catalog No. {entries[token][\'product_nr\']}")\n            '
                              b'if remaining[label] > 1 else label for token, label in labels.items()}\n',
                              b''),
                             (587,
                              b'    options = catalog_option_labels(candidates)\n',
                              b'    options = product_option_labels(candidates)\n'),
                             (620,
                              b'            choices[selected] = "Unavailable product \xe2\x80\x94 Reselec'
                              b't"\n',
                              b'            choices[selected] = f"Unavailable in current candidates: {select'
                              b'ed}; reselect a product"\n'),
                             (626, b'            help=CATALOG_SELECTION_HELP,\n', b''),
                             (723,
                              b'    options = catalog_option_labels(candidates)\n',
                              b'    options = product_option_labels(candidates)\n'),
                             (734,
                              b'            choices[chosen] = "Unavailable product \xe2\x80\x94 Reselect"\n',
                              b'            choices[chosen] = f"Unavailable product [{chosen}]"\n'),
                             (742,
                              b'        columns[0].selectbox("Centralizer", list(choices), format_func=choic'
                              b'es.get, key=product_key, index=None,\n                            help=CATALO'
                              b'G_SELECTION_HELP)\n',
                              b'        columns[0].selectbox("Centralizer", list(choices), format_func=choic'
                              b'es.get, key=product_key, index=None)\n'),
                             (808,
                              b'    # The native portal follows its product owner; other dropdowns retain na'
                              b'tive sizing.\n    st.html("""<style>\n    body:has(:is([class*="st-key-_ce'
                              b'ntralizer_zone_"], [class*="st-key-_centralizer_opt_"])[class*="_product"] ['
                              b'role="combobox"][aria-expanded="true"])\n      [data-testid="stSelectboxVirtu'
                              b'alDropdown"] {\n      width:min(64rem, calc(100vw - 2rem)) !important;\n  '
                              b'    max-width:calc(100vw - 2rem) !important;\n    }\n    </style>""")\n',
                              b''))),
 'phase_10_procedure.py': ('58b16a71a3f2c649c4e80db090599a74a6c275c8c7bbc207e310ba832b8e5ee2',
                           'd9461916cbbb5ea664716364d2cd371353b17a34c496749ed8139873524fd64b',
                           ((1180,
                             b'        tb_sz = {\'TIE BACK LNR 7"\': \'7"\', \'TIE BACK LNR 5"\': \'5"\',\n '
                             b'                \'TIE BACK LNR 4 1/2"\': \'4 1/2"\'}.get(\n                  '
                             b'   job_type, \'7"\' if "7" in job_upper else \'5"\')\n',
                             b'        tb_sz = \'7"\' if "7" in job_upper else \'5"\'\n'),)),
 'ui_sections.py': ('4c6b75d2273d8d89947e1d2e3a98ea6d6fdc9879150c5a1aa2d2749c684b8588',
                    'c9b7b8f8c353dd5f29748fcc18dafc5ea1657d1c15d72edd13f32200de3315a9',
                    ((147,
                      b'\n/* UAT29-A: only read-only Phase IV timing surfaces, not editable controls or other'
                      b' alerts. */\n[class*="st-key-phase4_time_"] {{container-type:inline-size;}}\n[clas'
                      b's*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child [data-tes'
                      b'tid="stMarkdown"] {{height:1.75rem;}}\n[class*="st-key-phase4_time_"] > [data-testid='
                      b'"stElementContainer"]:first-child [data-testid="stMarkdown"] > div {{height:100%;}}\n'
                      b'[class*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child p {{'
                      b'\n  font-size:14px; line-height:1.3; margin:0; white-space:nowrap;\n}}\n@container '
                      b'(max-width:120px) {{\n  [class*="st-key-phase4_time_"] > [data-testid="stElementConta'
                      b'iner"]:first-child [data-testid="stMarkdown"] {{height:3.05rem;}}\n}}\n[class*="st'
                      b'-key-phase4_time_"] [data-testid="stAlertContainer"]:has([data-testid="stAlertConten'
                      b'tInfo"]) {{\n  box-sizing:border-box; height:2.5rem; min-height:2.5rem; padding:0.375'
                      b'rem 0.75rem;\n  display:flex; align-items:center;\n}}\n[class*="st-key-phase4_time_'
                      b'"] [data-testid="stAlertContentInfo"] p {{margin:0;}}\n',
                      b''),))}

def before_uat29_a(source, filename):
    if filename not in UAT29_A_REVERSE:
        return source
    parent_pin, candidate_pin, changes = UAT29_A_REVERSE[filename]
    assert sha256(source).hexdigest() == candidate_pin, filename
    lines = source.splitlines(keepends=True)
    for index, current, previous in reversed(changes):
        count = len(current.splitlines(keepends=True))
        assert b"".join(lines[index:index + count]) == current, filename
        lines[index:index + count] = previous.splitlines(keepends=True)
    parent = b"".join(lines)
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent


# UAT30-A: exact outer adapter-only inverse; prior fixed authorities unchanged.
UAT30_A_BASE = '52f94bebaf1e37571db075784e53ffc8845a8f93'
UAT30_A_ADAPTER_REVERSE = ('244c7efe95fb45b9c3d818791c1ccc71b62e2a8238cfa5d24fb59e4ddeac0d36',
 '5860b97baa15f466be38a7f9ce490ebf7d96644ba7b2a55c3147b08db1eadac2',
 ((203,
   b'def _active_casing(state, geometry, *, uniform_weight=False):\n',
   b'def _active_casing(state, geometry):\n'),
  (220,
   b'    if uniform_weight and any(values != properties[0] for values in properties[1:]):\n',
   b'    if any(values != properties[0] for values in properties[1:]):\n'),
  (223,
   b'    if any((v[0], v[1], v[3]) != (od, inner, joint) for v in properties[1:]):\n        raise Valu'
   b'eError("Tapered Centralizer string unsupported: OD, ID and Joint Length must be uniform.")\n    i'
   b'f any(v[2] != weight for v in properties[1:]):\n        # Owner-approved homogeneous equivalent: '
   b'preserve total dry mass over\n        # resolved active MD lengths, not sectional tension/standof'
   b'f. This is\n        # neither an exact segmented model nor a conservative-performance claim.\n    '
   b'    lengths = [_number(s["bottom_md"] - s["top_md"], "Active string MD length") for s in active]'
   b'\n        if any(length <= 0 for length in lengths):\n            raise ValueError("Active string '
   b'MD lengths must be greater than zero.")\n        try:\n            total = _number(math.fsum(lengt'
   b'hs), "Active string total MD length")\n            weight = _number(math.fsum((length / total) * '
   b'v[2]\n                             for length, v in zip(lengths, properties)), "Active string equ'
   b'ivalent Weight (ppf)")\n        except OverflowError:\n            raise ValueError("Active string'
   b' equivalent Weight/MD length must be finite.") from None\n',
   b''),
  (257,
   b'def to_engine_geometry(state, *, _uniform_weight=False):\n',
   b'def to_engine_geometry(state):\n'),
  (260,
   b'    The frozen engine consumes a homogeneous active body: OD/ID/joints stay\n    uniform; Static '
   b'weight-only sections use their MD length-weighted equivalent.\n    Legacy Dynamic retains strict '
   b'uniform weight. Scalar enclosing diameters and\n    the original measured trajectory remain autho'
   b'ritative.\n',
   b'    The frozen engine supports one uniform active string and one scalar\n    diameter on each sid'
   b'e of the previous shoe within the active span. Reject richer geometry;\n    never approximate it '
   b'or calculate a replacement trajectory.\n'),
  (285,
   b'    active, casing = _active_casing(state, geometry, uniform_weight=_uniform_weight)\n',
   b'    active, casing = _active_casing(state, geometry)\n'),
  (314,
   b"    Retain the original strictly uniform active body / scalar wall contract;\n    Static's equiva"
   b'lent weight does not extend legacy Dynamic admission.\n    Full-path fluid volumes and source ide'
   b'ntities retain measured workstring.\n',
   b'    Require the same uniform active body / scalar wall contract as Static;\n    full-path fluid v'
   b'olumes and source identities retain measured workstring.\n'),
  (318, b'    to_engine_geometry(state, _uniform_weight=True)\n', b'    to_engine_geometry(state)\n'),
  (679, b'    require_dynamic_geometry(state)\n', b''),
  (683, b'', b'    require_dynamic_geometry(state)\n')))

def before_uat30_a(source, filename):
    if filename != "centralizer_adapter.py":
        return source
    parent_pin, candidate_pin, changes = UAT30_A_ADAPTER_REVERSE
    assert sha256(source).hexdigest() == candidate_pin, filename
    lines = source.splitlines(keepends=True)
    for index, current, previous in reversed(changes):
        count = len(current.splitlines(keepends=True))
        assert b"".join(lines[index:index + count]) == current, filename
        lines[index:index + count] = previous.splitlines(keepends=True)
    parent = b"".join(lines)
    assert sha256(parent).hexdigest() == parent_pin, filename
    return parent
