"""Exact approved HPNA03C inverse; historical fixed reference hashes remain intact."""
from hashlib import sha256

CHANGES = {'cfw128_er03_event_aligned_vertical.py': ('0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993', [(b'"""\n\nimport math\nimport os\nimport sys\nfrom collections import OrderedDict\n', b'"""\n\nimport math\nfrom cfw128_method_context import current_method_context\nimport os\nimport sys\nfrom collections import OrderedDict\n'), (b'            c += w\n\n    def spans(self, v0: float, v1: float, from_bottom: bool = True):\n        """Intersect the cumulative volume interval [v0, v1] with the\n        section windows -> ((sec, vol_in_sec), ...) in measurement order."""\n        if v1 <= v0:\n', b'            c += w\n\n    def spans(self, v0: float, v1: float, from_bottom: bool = True):\n        context = current_method_context()\n        if context is None or context.route == \'frozen\':\n            return Channel._spans_frozen(self, v0, v1, from_bottom)\n        return context.spans(self, v0, v1, from_bottom)\n\n    def _spans_frozen(self, v0: float, v1: float, from_bottom: bool = True):\n        """Intersect the cumulative volume interval [v0, v1] with the\n        section windows -> ((sec, vol_in_sec), ...) in measurement order."""\n        if v1 <= v0:\n'), (b'\n\ndef _seg_fdm(remr, n_eff):\n    """TF-02: Dodge-Metzner (1959) Fanning friction factor from the implicit\n    correlation  1/sqrt(f) = (4/n^0.75) log10(Re_MR f^(1-n/2)) - 0.4/n^1.2,\n    solved with the engine\'s own frozen damped fixed-point schedule (the\n', b'\n\ndef _seg_fdm(remr, n_eff):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_fdm_frozen(remr, n_eff)\n    return context.seg_fdm(remr, n_eff)\n\ndef _seg_fdm_frozen(remr, n_eff):\n    """TF-02: Dodge-Metzner (1959) Fanning friction factor from the implicit\n    correlation  1/sqrt(f) = (4/n^0.75) log10(Re_MR f^(1-n/2)) - 0.4/n^1.2,\n    solved with the engine\'s own frozen damped fixed-point schedule (the\n'), (b'\n\ndef _seg_cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    """The laminar(x LAM_ALPHA)/Dodge-Metzner turbulent crossing inside the\n    window (the DLL\'s implicit psi-root reduced to the module\'s own\n    curves; TF-02: re-anchored to the same DM map as the upper edge)."""\n', b'\n\ndef _seg_cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_cross_re_frozen(fl, kind, dims, n, K, ty, lo, hi, q_hint)\n    return context.cross_re(fl, kind, dims, n, K, ty, lo, hi, q_hint)\n\ndef _seg_cross_re_frozen(fl, kind, dims, n, K, ty, lo, hi, q_hint):\n    """The laminar(x LAM_ALPHA)/Dodge-Metzner turbulent crossing inside the\n    window (the DLL\'s implicit psi-root reduced to the module\'s own\n    curves; TF-02: re-anchored to the same DM map as the upper edge)."""\n'), (b'\n\ndef _hb_solve_G(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    """Invert q(G) by bisection (TEST-1 schedule, N=120)."""\n    glo = (2.0 * ty / (dims[0] if kind == \'slot\' else 2.0 * dims[0])) \\\n        if ty > 0 else 1e-9\n', b'\n\ndef _hb_solve_G(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _hb_solve_G_frozen(kind, q, dims, n, K, ty, N=N, fluid=fluid)\n    return context.solve(kind, q, dims, n, K, ty, N=N, fluid=fluid)\n\ndef _hb_solve_G_frozen(kind, q, dims, n, K, ty, N=120, *, fluid=None):\n    """Invert q(G) by bisection (TEST-1 schedule, N=120)."""\n    glo = (2.0 * ty / (dims[0] if kind == \'slot\' else 2.0 * dims[0])) \\\n        if ty > 0 else 1e-9\n'), (b'    capped memory; eviction is result-neutral because _hb_solve_G is\n    a pure function of the key.  The cache lives and dies with the\n    fluid -> no cross-job state can leak (v1.2.5 HB3 retained)."""\n    key = (kind, q, dims[0], dims[1] if len(dims) > 1 else 0.0,\n           n, K, ty, fl._rho)\n    try:\n', b'    capped memory; eviction is result-neutral because _hb_solve_G is\n    a pure function of the key.  The cache lives and dies with the\n    fluid -> no cross-job state can leak (v1.2.5 HB3 retained)."""\n    context = current_method_context()\n    if context is not None and context.route != \'frozen\':\n        return context.hb_G_cached(fl, kind, dims, q, n, K, ty)\n    key = (kind, q, dims[0], dims[1] if len(dims) > 1 else 0.0,\n           n, K, ty, fl._rho)\n    try:\n'), (b'\n\ndef _seg_cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint):\n    """v1.4.2 slot window fallback: the scheduled-laminar / Dodge-Metzner\n    crossing root inside the window (inverted-edges case; TF-02: the\n    turbulent side carries the same re-anchored DM map).  The laminar\n', b'\n\ndef _seg_cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _seg_cross_re_scheduled_frozen(fl, dims, n, K, ty, lo, hi, q_hint)\n    return context.cross_re_scheduled(fl, dims, n, K, ty, lo, hi, q_hint)\n\ndef _seg_cross_re_scheduled_frozen(fl, dims, n, K, ty, lo, hi, q_hint):\n    """v1.4.2 slot window fallback: the scheduled-laminar / Dodge-Metzner\n    crossing root inside the window (inverted-edges case; TF-02: the\n    turbulent side carries the same re-anchored DM map).  The laminar\n'), (b'\n\ndef fric_col_pa(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    """Column friction (Pa) \xe2\x80\x94 capacity scalar (legacy, geom dims) or a\n    D11 Channel (per-section dims).  lam_alpha: v1.2.7 laminar\n', b'\n\ndef fric_col_pa(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    context = current_method_context()\n    if context is None or context.route == \'frozen\':\n        return _fric_col_pa_frozen(col, v_or_chan, q_m3s, fluids, geom, is_pipe, lam_alpha)\n    return context.fric_col(col, v_or_chan, q_m3s, fluids, geom, is_pipe, lam_alpha)\n\ndef _fric_col_pa_frozen(col, v_or_chan, q_m3s, fluids, geom, is_pipe,\n                lam_alpha=1.0):\n    """Column friction (Pa) \xe2\x80\x94 capacity scalar (legacy, geom dims) or a\n    D11 Channel (per-section dims).  lam_alpha: v1.2.7 laminar\n')]), 'cfw128_er03_numeric_adapter.py': ('82d0c873a7d77f7cab6e126817fad440e806259ca731222d309aac5d17f650b9', [(b"from well_profile import tvd_at_md\nfrom fluids_charts_module_v1_4_2 import JobChartsSpec, autoscale_x, autoscale_y, render_three_charts\n\nfrom cfw128_accelerator_bootstrap import current_runtime\n\nVERTICAL_SHA256='79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f'\nDIRECTIONAL_SHA256='2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61'\nEVENT_SHA256=('0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993', 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f')\nHB_SHA256='e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f'\n\n\n", b"from well_profile import tvd_at_md\nfrom fluids_charts_module_v1_4_2 import JobChartsSpec, autoscale_x, autoscale_y, render_three_charts\n\nfrom contextlib import contextmanager\nfrom cfw128_method_context import _REFERENCE_METHOD\n\ndef current_runtime():\n    if _REFERENCE_METHOD.get():\n        from cfw128_accelerator_bootstrap import current_runtime as reference_runtime\n        return reference_runtime()\n    from cfw128_r4a_integration import runtime\n    return runtime()\n\n\nVERTICAL_SHA256='79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f'\nDIRECTIONAL_SHA256='2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61'\nEVENT_SHA256=('3acde1af8106d1d8fb4f74a684e161c844e5a2af7f47328afb71c8dc05b225ad', 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f')\nHB_SHA256='e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f'\n\n\n"), (b"\nAPP_PREDICTION = 'CFW128_APP_DESIGN_PREDICTION_V1'\n_PREDICTION_KEY = secrets.token_bytes(32)\n\n\n@dataclass(frozen=True, slots=True)\n", b"\nAPP_PREDICTION = 'CFW128_APP_DESIGN_PREDICTION_V1'\n_PREDICTION_KEY = secrets.token_bytes(32)\n_METHOD_KEY = secrets.token_bytes(32)\n\n\n@dataclass(frozen=True, slots=True)\n"), (b'    """Transient numerical result bound to one canonical source and App session."""\n    app_signature: str = field(kw_only=True)\n    seal: str = field(kw_only=True, repr=False, default=\'\')\n    evidence_class: str = field(default=APP_PREDICTION, init=False)\n\n    @property\n', b'    """Transient numerical result bound to one canonical source and App session."""\n    app_signature: str = field(kw_only=True)\n    seal: str = field(kw_only=True, repr=False, default=\'\')\n    method: tuple | None = field(kw_only=True, default=None)\n    evidence_class: str = field(default=APP_PREDICTION, init=False)\n\n    @property\n'), (b"def _prediction_seal(receipt):\n    # Process-local integrity for solver output. No key, report, or receipt is\n    # loaded from a saved project. This is not field or external authentication.\n    token = fingerprint(tuple(_primitive(getattr(receipt, f.name)) for f in fields(receipt) if f.name != 'seal'))\n    return hmac.digest(_PREDICTION_KEY, token.encode(), 'sha256').hex()\n\n\n", b"def _prediction_seal(receipt):\n    # Process-local integrity for solver output. No key, report, or receipt is\n    # loaded from a saved project. This is not field or external authentication.\n    token = fingerprint(tuple(_primitive(getattr(receipt, f.name)) for f in fields(receipt) if f.name != 'seal' and not (f.name == 'method' and receipt.method is None)))\n    return hmac.digest(_PREDICTION_KEY, token.encode(), 'sha256').hex()\n\n\n"), (b"    if tuple(sha256(Path(path).read_bytes()).hexdigest() for path in sources) != (\n            VERTICAL_SHA256, DIRECTIONAL_SHA256, HB_SHA256, *EVENT_SHA256):\n        raise ValueError('CFW128 frozen source identity differs from its pinned bytes.')\n    result = _run_numeric(state, expected_app_source_sha, boundary, engine,\n                          'event_aligned', None, app_signature=signature)\n    result = replace(result, seal=_prediction_seal(result))\n    validate_app_prediction(state, result, expected_app_source_sha=expected_app_source_sha,\n                            session_scope=session_scope)\n", b"    if tuple(sha256(Path(path).read_bytes()).hexdigest() for path in sources) != (\n            VERTICAL_SHA256, DIRECTIONAL_SHA256, HB_SHA256, *EVENT_SHA256):\n        raise ValueError('CFW128 frozen source identity differs from its pinned bytes.')\n    if _REFERENCE_METHOD.get():\n        result = _run_numeric(state, expected_app_source_sha, boundary, engine,\n                              'event_aligned', None, app_signature=signature)\n    else:\n        from cfw128_method_context import method_context\n        from cfw128_r4a_integration import RunContext, qualify_runtime, POLICY\n        runtime = qualify_runtime()\n        snapshot = deepcopy(state)\n        with method_context(RunContext('r4a')):\n            result = _run_numeric(snapshot, expected_app_source_sha, boundary, engine,\n                                  'event_aligned', None, app_signature=signature)\n        if signature != app_prediction_signature(state, expected_app_source_sha=expected_app_source_sha,\n                                                 session_scope=session_scope):\n            raise ValueError('CFW128 source changed during R4A execution')\n        result = replace(result, method=(POLICY, 'R4A_COMPILED', runtime.fingerprint,\n                         signature, expected_app_source_sha, session_scope,\n                         fingerprint(_primitive(result))))\n        proof = hmac.digest(_METHOD_KEY, fingerprint(result.method).encode(), 'sha256').hex()\n        result = replace(result, method=(*result.method, proof))\n    result = replace(result, seal=_prediction_seal(result))\n    validate_app_prediction(state, result, expected_app_source_sha=expected_app_source_sha,\n                            session_scope=session_scope)\n"), (b"                                         session_scope=session_scope)\n    if receipt.app_source_sha != expected_app_source_sha or receipt.app_signature != signature:\n        raise ValueError('CFW128 prediction belongs to a different or stale App source/session.')\n    if type(receipt.seal) is not str or not hmac.compare_digest(receipt.seal, _prediction_seal(receipt)):\n        raise ValueError('CFW128 prediction solver output identity differs.')\n    _validate_numeric_series(receipt)\n", b"                                         session_scope=session_scope)\n    if receipt.app_source_sha != expected_app_source_sha or receipt.app_signature != signature:\n        raise ValueError('CFW128 prediction belongs to a different or stale App source/session.')\n    if not _REFERENCE_METHOD.get():\n        from cfw128_r4a_integration import POLICY\n        expected_method = (POLICY, 'R4A_COMPILED', current_runtime().fingerprint,\n                           signature, expected_app_source_sha, session_scope,\n                           fingerprint(_primitive(replace(receipt, method=None, seal=''))))\n        proof = hmac.digest(_METHOD_KEY, fingerprint(expected_method).encode(), 'sha256').hex()\n        expected_method = (*expected_method, proof)\n        if receipt.method != expected_method:\n            raise ValueError('R4A completed-method evidence differs')\n    if type(receipt.seal) is not str or not hmac.compare_digest(receipt.seal, _prediction_seal(receipt)):\n        raise ValueError('CFW128 prediction solver output identity differs.')\n    _validate_numeric_series(receipt)\n"), (b'        axis_x=axes[0],axis_y1=axes[1],axis_y2=axes[2],axis_y3=axes[3])\n    from chart_fonts import apply_arial\n    return apply_arial(render_three_charts(spec), dpi=200)\n', b'        axis_x=axes[0],axis_y1=axes[1],axis_y2=axes[2],axis_y3=axes[3])\n    from chart_fonts import apply_arial\n    return apply_arial(render_three_charts(spec), dpi=200)\n\n\ndef run_reference_app_prediction(state, *, expected_app_source_sha, session_scope):\n    token = _REFERENCE_METHOD.set(True)\n    try:\n        return run_app_prediction(state, expected_app_source_sha=expected_app_source_sha,\n                                  session_scope=session_scope)\n    finally:\n        _REFERENCE_METHOD.reset(token)\n\n\n@contextmanager\ndef reference_prediction_scope():\n    """Explicit detached historical qualification; never an operational selector."""\n    token = _REFERENCE_METHOD.set(True)\n    try:\n        yield\n    finally:\n        _REFERENCE_METHOD.reset(token)\n')]), 'cfw128_accelerator_bootstrap.py': ('397b49ca9d14a20e58e6f0224e9170acc6672e30580518eaee1fb9908b5a6747', [(b"PINS = {\n 'DOC58_SI_CANDIDATE_03_TF2R_ER03.py': '79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f',\n 'DOC58_G2D1_DIR_SCRATCH_01_ER03.py': '2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61',\n 'cfw128_er03_event_aligned_vertical.py': '0c183eafd0b863bc863dfe80143673bc3da81a30603bbfc6cbeb13db9249b993',\n 'cfw128_er03_event_aligned_directional.py': 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f',\n 'cfw128_hb03t_frozen.py': 'e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f',\n}\n", b"PINS = {\n 'DOC58_SI_CANDIDATE_03_TF2R_ER03.py': '79d1a76962c706c305cf9a44ee58778d8ee2ca4231fd02f1a6d52f5b5f231e5f',\n 'DOC58_G2D1_DIR_SCRATCH_01_ER03.py': '2cd8896069327ba96fef4f22038bf70538dcc06b37e966b8bb58ad36ac39bd61',\n 'cfw128_er03_event_aligned_vertical.py': '3acde1af8106d1d8fb4f74a684e161c844e5a2af7f47328afb71c8dc05b225ad',\n 'cfw128_er03_event_aligned_directional.py': 'd944f5c5daf1356564f40ac7d2efc3289c0ccdc5a80c8501af2147756df7d24f',\n 'cfw128_hb03t_frozen.py': 'e62678f87867a1b34261a31114e6c692384f0f753c7cbcc92510dd8a5171194f',\n}\n")]), 'pumping_simulation.py': ('0ad0dd115ae5dc04054f7d23d8bc50ee7243d370d2048a1e35f06253f607a790', [(b"\n\ndef _prediction_enabled(state):\n    # Live App default with an explicit internal rollback.\n    flag = os.environ.get('CFW128_DESIGN_PREDICTION', '1')\n    if flag not in ('0', '1'):\n        raise ValueError('CFW128_DESIGN_PREDICTION must be 0 or 1.')\n    if flag != '1':\n        return False\n    # Detached calculation and research snapshots retain their existing lane.\n    import streamlit as st\n    from streamlit.runtime.scriptrunner import get_script_run_ctx\n", b"\n\ndef _prediction_enabled(state):\n    # Only an explicit detached reference scope honors the historical rollback.\n    from cfw128_method_context import _REFERENCE_METHOD\n    if _REFERENCE_METHOD.get():\n        flag = os.environ.get('CFW128_DESIGN_PREDICTION', '1')\n        if flag not in ('0', '1'):\n            raise ValueError('Historical prediction flag must be 0 or 1')\n        if flag == '0':\n            return False\n    # Detached calculation and research snapshots retain their existing lane.\n    import streamlit as st\n    from streamlit.runtime.scriptrunner import get_script_run_ctx\n")]), 'phase_10_procedure.py': ('fff4d8396af9754cf05abf40e9301518b3729bddc07c5b368a5144c65b42ff48', [(b"    if not pumping_simulation._prediction_enabled(state):\n        return 'Running simulation (legacy)'\n    # Admission already established this process's runtime. Never bootstrap for UI.\n    runtime_module = sys.modules.get('cfw128_accelerator_bootstrap')\n    if runtime_module is None:\n        return 'Running CFW128 simulation'\n    runtime = runtime_module.current_runtime()\n    label = {'ON': 'Accelerated', 'OFF': 'Original', 'FALLBACK': 'Fallback'}[runtime.mode]\n    return 'Running CFW128 simulation \xe2\x80\x94 Runtime: ' + label\n\n\ndef _export_build_summary(signature):\n", b"    if not pumping_simulation._prediction_enabled(state):\n        return 'Running simulation (legacy)'\n    # Admission already established this process's runtime. Never bootstrap for UI.\n    from cfw128_method_context import _REFERENCE_METHOD\n    if _REFERENCE_METHOD.get():\n        from cfw128_accelerator_bootstrap import current_runtime\n        return 'Running reference simulation \xe2\x80\x94 Runtime: ' + {'ON':'Accelerated','OFF':'Original','FALLBACK':'Fallback'}[current_runtime().mode]\n    from cfw128_r4a_integration import runtime\n    return 'Running CFW128 simulation \xe2\x80\x94 Runtime: ' + runtime().mode\n\n\ndef _export_build_summary(signature):\n"), (b'\n\ndef render():\n    st.header("Phase X: Procedure & Export")\n    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get(\'job_type\')) is not None\n            and centralizer_applicable(st.session_state.get(\'job_type\'))):\n        st.session_state[\'_include_simulation_widget\'] = pumping_simulation.include_simulation(st.session_state)\n        selected = st.toggle(\'Include CFW128 simulation\', key=\'_include_simulation_widget\',\n                             on_change=_commit_simulation_selection)\n', b'\n\ndef render():\n    from cfw128_method_context import RuntimeUnavailable\n    st.header("Phase X: Procedure & Export")\n    unavailable = st.session_state.pop(\'_cfw128_runtime_unavailable\', None)\n    if (type(unavailable) is tuple and len(unavailable) == 2\n            and unavailable[0] == st.session_state.get(\'last_loaded_hash\')\n            and not pumping_simulation.include_simulation(st.session_state)):\n        st.warning(\'CFW128 simulation unavailable: \'+unavailable[1]+\n                   \'. Simulation disabled; build Word without simulation charts.\')\n    if (pumping_simulation.chart_model.chart_job_kind(st.session_state.get(\'job_type\')) is not None\n            and centralizer_applicable(st.session_state.get(\'job_type\'))):\n        from cfw128_method_context import _REFERENCE_METHOD\n        if pumping_simulation.include_simulation(st.session_state) and not _REFERENCE_METHOD.get():\n            from cfw128_r4a_integration import qualify_runtime\n            from cfw128_method_context import RuntimeUnavailable\n            try:\n                qualify_runtime()\n            except RuntimeUnavailable as exc:\n                st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False\n                invalidate_document(st.session_state)\n                st.session_state.pop(\'_export_ui_summary\', None)\n                st.warning(\'CFW128 simulation unavailable: \'+str(exc)+\n                           \'. Simulation has been disabled. Build Word without simulation charts.\')\n        st.session_state[\'_include_simulation_widget\'] = pumping_simulation.include_simulation(st.session_state)\n        selected = st.toggle(\'Include CFW128 simulation\', key=\'_include_simulation_widget\',\n                             on_change=_commit_simulation_selection)\n'), (b'                            "\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                            else "\xe2\x9c\x93 Document generated."}\n                        stage_view.empty()\n                except Exception as e:\n                    stage_view.empty()\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e} (Stage: {stage})")\n', b'                            "\xe2\x9c\x93 Document generated (CFW128 Design/Prediction)." if pumping.get("prediction")\n                            else "\xe2\x9c\x93 Document generated."}\n                        stage_view.empty()\n                except RuntimeUnavailable as e:\n                    stage_view.empty()\n                    st.session_state[pumping_simulation.SIMULATION_PREFERENCE] = False\n                    invalidate_document(st.session_state)\n                    st.session_state.pop(\'_export_ui_summary\', None)\n                    st.session_state[\'_cfw128_runtime_unavailable\'] = (st.session_state.get(\'last_loaded_hash\'), str(e))\n                    st.rerun()\n                except Exception as e:\n                    stage_view.empty()\n                    st.error(f"\xe2\x9c\x95 Template rendering error: {e} (Stage: {stage})")\n')])}

def original_source(source, filename):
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
