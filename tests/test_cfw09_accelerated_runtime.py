"""CFW09 startup, exact typed parity and real reviewed native App controls."""
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from test_round15_nested_geometry import bug01_reviewed_report_base, stage3_reviewed_app


def encoded(value, path='', identities=None):
    if identities is not None and path in {
            'app_signature', 'source_identity', 'projection_identity', 'seal',
            'native_observation.source_identity'}:
        assert type(value) is str and len(value) == 64
        identities[path] = value
        return ['runtime-derived-identity', path]
    if dataclasses.is_dataclass(value):
        return ['dataclass', type(value).__module__ + '.' + type(value).__qualname__,
                [[f.name, encoded(getattr(value, f.name), (path+'.' if path else '')+f.name, identities)]
                 for f in dataclasses.fields(value)]]
    if type(value) is np.ndarray:
        assert not value.dtype.hasobject
        return ['array', value.dtype.str, list(value.shape), value.tobytes().hex()]
    if isinstance(value, np.generic):
        return ['scalar', value.dtype.str, value.tobytes().hex()]
    if type(value) is float:
        return ['f64', struct.pack('>d', value).hex()]
    if type(value) in (str, int, bool, bytes, type(None)):
        return [type(value).__name__, value.hex() if type(value) is bytes else value]
    if type(value) in (list, tuple):
        return [type(value).__name__, [encoded(v, path+'.'+str(i), identities) for i,v in enumerate(value)]]
    if type(value) is dict:
        return ['dict', [[encoded(k), encoded(v, path+'.'+str(k), identities)] for k,v in value.items()]]
    raise TypeError('Unsupported exact comparator type: '+str(type(value)))


def test_exact_comparator_rejects_loss_and_unknown_types():
    a=np.array([0.,-0.,1.],dtype=np.float64);b=a.copy();b.view(np.uint64)[2] ^= np.uint64(1)
    assert encoded(a)!=encoded(b)
    assert encoded(a)!=encoded(a[:-1]) and encoded([1])!=encoded((1,))
    assert encoded(True)!=encoded(1) and encoded(1.)!=encoded(1)
    with pytest.raises(TypeError):encoded(object())
    assert encoded({'a':1})!=encoded({'b':1})
    for expected,actual in [(encoded(a),encoded(b)),(encoded([1]),encoded((1,))),
                            (encoded(a),['unknown-tag',None]),
                            (encoded({'a':1}),encoded({})),
                            (encoded(a),['array',a.dtype.str,[3],a.tobytes()[:-1].hex()])]:
        with pytest.raises(AssertionError):
            assert expected==actual


def child(code, env=None):
    settings=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLCONFIGDIR=os.environ.get('MPLCONFIGDIR','/tmp/cfw09-mpl'))
    settings.update(env or {})
    settings = {key: value for key, value in settings.items() if value is not None}
    return subprocess.run([sys.executable,'-B','-c',code],env=settings,capture_output=True,text=True,timeout=120)


@pytest.mark.parametrize('flag', ['0','1',None])
def test_process_policy_and_pristine_bit_oracle(flag):
    r=child('''import sys,struct,json,concurrent.futures
with concurrent.futures.ThreadPoolExecutor(4) as pool:
 records=list(pool.map(lambda _: __import__('cfw128_accelerator_bootstrap').current_runtime(),range(4)))
b=__import__('cfw128_accelerator_bootstrap');r=b.current_runtime();assert all(x is r for x in records)
assert r.mode == EXPECTED_MODE
if r.mode=='OFF':assert 'numba' not in sys.modules and 'p2_kernels_cfw07e' not in sys.modules
else:
 assert r.mode=='ON' and len(r.dispatchers)==4
 from numba.core.caching import NullCache
 assert all(isinstance(d._cache,NullCache) for d in r.dispatchers)
 for fast,old,args in ((r.bound[0],r.originals[0],(1.,1.,1.,1.,.1,120)),(r.bound[1],r.originals[1],(1.,1.,1.,1.,1.,.1,120))):
  assert struct.pack('d',fast(*args))==struct.pack('d',old(*args))
  assert struct.pack('d',fast(*args[:-1],1))==struct.pack('d',old(*args[:-1],1))
 for name,old in zip(b.KERNELS,r.dispatchers):
  setattr(r.candidate,name,lambda:None)
  try:b.current_runtime()
  except b.IntegrityFailure:pass
  else:raise AssertionError('dispatcher drift accepted')
  setattr(r.candidate,name,old)
 for name,old in (('_ORACLE_PIPE',r.originals[0]),('_ORACLE_SLOT',r.originals[1]),('set_oracle',r.setter)):
  setattr(r.candidate,name,None)
  try:b.current_runtime()
  except b.IntegrityFailure:pass
  else:raise AssertionError('candidate drift accepted')
  setattr(r.candidate,name,old)
old=r.engine._hb_q_pipe;r.engine._hb_q_pipe=lambda:None
try:b.current_runtime()
except b.IntegrityFailure:pass
else:raise AssertionError('engine drift accepted')
r.engine._hb_q_pipe=old;assert b.current_runtime() is r
print(r.fingerprint)'''.replace('EXPECTED_MODE',repr('OFF' if flag=='0' else 'ON')),{'CFW128_ACCELERATED_RUNTIME':flag})
    assert r.returncode==0,r.stderr
    again=child('from cfw128_accelerator_bootstrap import current_runtime;print(current_runtime().fingerprint)',{'CFW128_ACCELERATED_RUNTIME':flag})
    assert again.returncode==0 and again.stdout==r.stdout


@pytest.mark.parametrize('flag,disable,expected', [('bad','0','BLOCK'),('1','1','FALLBACK')])
def test_invalid_policy_and_disabled_jit(flag,disable,expected):
    r=child('from cfw128_accelerator_bootstrap import current_runtime;print(current_runtime().mode)',{'CFW128_ACCELERATED_RUNTIME':flag,'NUMBA_DISABLE_JIT':disable})
    assert (r.returncode!=0) if expected=='BLOCK' else (r.returncode==0 and r.stdout.strip()==expected)


@pytest.mark.parametrize('job', ['CSG 9 5/8"','LNR 5"'])
def test_native_capture(bug01_reviewed_report_base,job,tmp_path,monkeypatch):
    import cfw128_er03_numeric_adapter as a
    import cfw128_accelerator_bootstrap as boot
    import phase_10_procedure as word
    from pumping_simulation import _prediction_request
    from app_build_identity import current_app_build_identity
    monkeypatch.delenv('CFW128_DESIGN_PREDICTION',raising=False)
    case,app=stage3_reviewed_app(bug01_reviewed_report_base,job,directional=job=='LNR 5"',reference=True)
    assert app.session_state['job_type']==job
    assert app.session_state['well_geometry']['type']==('Directional'if job=='LNR 5"'else'Vertical')
    raw=[];receipts=[];png=[];jit=[];requests=[]
    engine=a.event_directional if job=='LNR 5"'else a.event_vertical
    simulate=engine.simulate
    def observe(job):
        result=simulate(job);assert len(dataclasses.fields(result))==18;raw.append(encoded(result));return result
    monkeypatch.setattr(engine,'simulate',observe)
    old_run, old_validate = a.run_app_prediction, a.validate_app_prediction
    def run(source, **scope):
        with a.reference_prediction_scope():
            return old_run(source, **scope)
    def validate(source, receipt, **scope):
        with a.reference_prediction_scope():
            return old_validate(source, receipt, **scope)
    def receipt(source,**scope):
        r=run(source,**scope);validate(source,r,**scope)
        from cfw128_hb_intake import _positional_source
        payload=[a.APP_PREDICTION,scope['expected_app_source_sha'],scope['session_scope'],_positional_source(source)]
        runtime=boot.current_runtime()
        if runtime.mode!='OFF':payload.append(runtime.fingerprint)
        assert r.app_signature==a.fingerprint(payload)
        assert r.native_observation.source_identity==r.source_identity
        # Genuine same-key HMAC does not rescue a foreign runtime signature.
        bad=dataclasses.replace(r,app_signature='a'*64)
        bad=dataclasses.replace(bad,seal=a._prediction_seal(bad))
        with pytest.raises(ValueError,match='stale App source/session'):validate(source,bad,**scope)
        requests.append((source,scope));receipts.append(r);return r
    monkeypatch.setattr(a,'run_app_prediction',receipt)
    render=a.render_three_charts
    def chart(spec):
        fig=render(spec);out=BytesIO();fig.savefig(out,format='png',dpi=200);png.append(out.getvalue().hex());return fig
    monkeypatch.setattr(a,'render_three_charts',chart)
    # Python3.12 public local-code monitoring: no global per-call hook overhead.
    runtime=boot.current_runtime();tool=sys.monitoring.PROFILER_ID
    expected_mode = ('OFF' if os.environ.get(boot.FLAG, '1') == '0' else
                     'FALLBACK' if os.environ.get('NUMBA_DISABLE_JIT', '0') == '1' else 'ON')
    assert runtime.mode == expected_mode
    def returned(code,offset,value):
        if 'terms' in sys._getframe(1).f_locals:
            jit.append(code.co_name)
    if runtime.mode=='ON':
        sys.monitoring.use_tool_id(tool,'CFW09 compiled dispatch proof')
        sys.monitoring.register_callback(tool,sys.monitoring.events.PY_RETURN,returned)
        for fn in runtime.bound:sys.monitoring.set_local_events(tool,fn.__code__,sys.monitoring.events.PY_RETURN)
    try:
        case.phase(app,'phase10');build=next(b for b in app.button if b.label=='Build Word Document');assert not build.disabled
        build.click().run(timeout=240);case.healthy(app);assert not app.error,[e.value for e in app.error]
    finally:
        if runtime.mode=='ON':
            for fn in runtime.bound:sys.monitoring.set_local_events(tool,fn.__code__,0)
            sys.monitoring.register_callback(tool,sys.monitoring.events.PY_RETURN,None)
            sys.monitoring.free_tool_id(tool)
    assert len(raw)==len(receipts)==len(png)==1
    # Never publish a reference wrapper that a later from-import can retain.
    from cfw128_c2e7_native_placement import validate_app_prediction as placement_validate
    assert a.validate_app_prediction is placement_validate is old_validate
    if boot.current_runtime().mode=='ON':
        # A real alternate-runtime simulation and seal under the SAME key/scope.
        saved=boot.current_runtime();oldflag=os.environ.get(boot.FLAG)
        try:
            saved.engine._hb_q_pipe,saved.engine._hb_q_slot=saved.originals
            os.environ[boot.FLAG]='0';boot._RECORD=None;boot._RECORD=boot._initialize()
            source,scope=requests[0]  # Genuine source/scope captured inside the primary live producer.
            foreign=run(source,**scope);validate(source,foreign,**scope)
            assert foreign.seal==a._prediction_seal(foreign)
        finally:
            saved.engine._hb_q_pipe,saved.engine._hb_q_slot=saved.bound
            if oldflag is None:
                os.environ.pop(boot.FLAG, None)
            else:
                os.environ[boot.FLAG]=oldflag
            boot._RECORD=saved
        assert os.environ.get(boot.FLAG) == oldflag and boot.current_runtime() is saved
        with pytest.raises(ValueError,match='stale App source/session'):
            validate(source,foreign,**scope)
    r=receipts[0];runtime=boot.current_runtime()
    source,scope=requests[0]
    targets=[(runtime.engine,'_hb_q_pipe'),(runtime.engine,'_hb_q_slot')]
    if runtime.mode=='ON':targets += [(runtime.candidate,n)for n in (*boot.KERNELS,'_ORACLE_PIPE','_ORACLE_SLOT','set_oracle')]
    for module,name in targets:
        previous=getattr(module,name);setattr(module,name,None)
        try:
            with pytest.raises(boot.IntegrityFailure):run(source,**scope)
            with pytest.raises(boot.IntegrityFailure):validate(source,r,**scope)
        finally:setattr(module,name,previous)
        validate(source,r,**scope)
    if runtime.mode=='ON':assert set(jit)=={'_hb_q_pipe_p2','_hb_q_slot_p2'}, 'Both native hydraulic roles must execute compiled terms'
    elif runtime.mode=='OFF':assert 'numba'not in sys.modules and 'p2_kernels_cfw07e'not in sys.modules
    identities={};typed=encoded(r,identities=identities);assert len(identities)==5
    compiled=app.session_state['_compiled_doc_bytes']
    with ZipFile(BytesIO(compiled))as z:
        assert len(z.namelist())==len(set(z.namelist()));members={n:z.read(n).hex()for n in z.namelist()}
    result={'job':job,'mode':runtime.mode,'runtime':runtime.fingerprint,'build':current_app_build_identity(),
            'raw18':raw[0],'receipt':typed,'identity_values':identities,'png':png[0],'docx':members,
            'jit_returns_with_terms':len(jit),'jit_returns_by_role':{role:jit.count(role)for role in sorted(set(jit))}}
    (tmp_path/'capture.json').write_text(json.dumps(result))


def test_fresh_process_native_pairs(tmp_path):
    snapshots={}
    for mode,flag,disabled in [('OFF','0','0'),('ON',None,'0'),('FALLBACK','1','1')]:
        target=tmp_path/mode
        command=[sys.executable,'-B','-m','pytest','-q','-W','error','-p','no:cacheprovider',__file__,'-k','test_native_capture','--basetemp',str(target)]
        settings=dict(os.environ,NUMBA_DISABLE_JIT=disabled,PYTHONDONTWRITEBYTECODE='1')
        if flag is None:
            settings.pop('CFW128_ACCELERATED_RUNTIME', None)
        else:
            settings['CFW128_ACCELERATED_RUNTIME']=flag
        result=subprocess.run(command,env=settings,capture_output=True,text=True,timeout=360)
        (tmp_path/(mode+'-command.json')).write_text(json.dumps({'command':command,'cwd':str(Path.cwd()),'mode':mode,'flag':flag,'disable_jit':disabled,'exit_status':result.returncode}))
        (tmp_path/(mode+'-pytest.log')).write_text(result.stdout+result.stderr)
        assert result.returncode==0,result.stdout+result.stderr
        snapshots[mode]={json.loads(p.read_text())['job']:json.loads(p.read_text())for p in target.rglob('capture.json')}
    assert all(set(cases)=={'CSG 9 5/8"','LNR 5"'} for cases in snapshots.values())
    for job,off in snapshots['OFF'].items():
        for mode in ('ON','FALLBACK'):
            other=snapshots[mode][job]
            assert other['mode']==mode and off['build']==other['build'] and off['runtime']!=other['runtime']
            for field in ('raw18','receipt','png','docx'):assert off[field]==other[field],(job,mode,field)
            assert off['identity_values']!=other['identity_values']


@pytest.mark.parametrize('fault', ['warmup','parity','record','crossed','version','numpy_version','internal'])
def test_rollback_and_dependency_classification(fault):
    script='''import os,struct
import cfw128_accelerator_bootstrap as b
r=b.current_runtime();old=r.originals
assert b._initialize() is r
os.environ[b.FLAG]='1'
try:b._initialize()
except b.IntegrityFailure:pass
else:raise AssertionError('policy change accepted')
b._RECORD=None
FAULT=REPLACE
if FAULT in ('version','numpy_version'):
 if FAULT=='version':
  actual_version=b.distribution_version
  b.distribution_version=lambda name:'0' if name=='numba' else actual_version(name)
 else:
  import numpy;numpy.__version__='2.3.0'
 result=b._initialize();assert result.mode=='FALLBACK'
 import sys;assert 'numba' not in sys.modules and 'p2_kernels_cfw07e' not in sys.modules
 print('ok');raise SystemExit
import p2_kernels_cfw07e as c
original_setter=c.set_oracle
if FAULT=='crossed':
 try:c.set_oracle(old[1],old[0])
 except ValueError:pass
 else:raise AssertionError('crossed roles accepted')
 print('ok');raise SystemExit
if FAULT=='internal':
 import builtins
 real_import=builtins.__import__
 def broken(name,*args,**kwargs):
  if name=='numba':raise ModuleNotFoundError('broken internal dependency',name='llvmlite')
  return real_import(name,*args,**kwargs)
 builtins.__import__=broken
else:
 def fail(*args,**kw):raise RuntimeError('injected '+FAULT)
 if FAULT=='record':b._record=fail
 elif FAULT=='warmup':c._pipe_terms=fail
 elif FAULT=='parity':
  import numpy as np
  c._pipe_terms=lambda *a:np.array([123.])
try:b._initialize()
except (RuntimeError,ImportError):pass
else:raise AssertionError('startup failure was accepted')
assert b._RECORD is None
assert r.engine._hb_q_pipe is old[0] and r.engine._hb_q_slot is old[1]
assert c._ORACLE_PIPE is None and c._ORACLE_SLOT is None and c.set_oracle is original_setter
print('ok')'''.replace('REPLACE',repr(fault))
    result=child(script,{'CFW128_ACCELERATED_RUNTIME':'0'})
    assert result.returncode==0,result.stdout+result.stderr


@pytest.mark.parametrize('pin', [b'numba==0.61.2\n', b'llvmlite==0.44.0\n'])
@pytest.mark.parametrize('fault', ['missing','duplicate','changed','reordered','extra','scipy'])
def test_strict_dependency_inverse_negatives(fault,pin):
    from test_round13b_b4_ct_report import b2a_original_requirements
    import subprocess
    raw=Path('requirements.txt').read_bytes();suffix=b'numba==0.61.2\nllvmlite==0.44.0\n'
    expected=subprocess.check_output(['git','show','4c92e4c9b4eab32d2525a356c4e74272fb9171aa:requirements.txt'])
    assert b2a_original_requirements(raw)==expected
    bad={'missing':raw.replace(pin,b''),'duplicate':raw+pin,
         'changed':raw.replace(pin,pin.replace(b'==',b'==9',1)),
         'reordered':raw.replace(suffix,b'llvmlite==0.44.0\nnumba==0.61.2\n'),
         'extra':raw+b'extra==1\n','scipy':raw.replace(b'scipy==1.14.1',b'scipy==1.14.2')}[fault]
    with pytest.raises(AssertionError):b2a_original_requirements(bad)


@pytest.mark.parametrize('fault', ['missing','changed','duplicated','alias','relocated','middle','extra'])
def test_strict_adapter_hook_inverse_negatives(fault,tmp_path):
    from test_round15_nested_geometry import gate3_assert_numeric_imports
    from tests.hpna03c_compatibility import original_source, uat26_a_accepted_source
    filename = 'cfw128_er03_numeric_adapter.py'
    raw = original_source(uat26_a_accepted_source(filename), filename)
    p = tmp_path / 'adapter.py'
    p.write_bytes(raw)
    gate3_assert_numeric_imports(p)
    hook=b'from cfw128_accelerator_bootstrap import current_runtime\n'
    assert raw.count(hook) == 1
    bad={'missing':raw.replace(hook,b''),'changed':raw.replace(b'runtime = current_runtime()',b'runtime = None',1),
         'duplicated':raw.replace(hook,hook+hook,1),'alias':raw.replace(hook,b'from cfw128_accelerator_bootstrap import current_runtime as other\n'),
         'relocated':hook+raw.replace(hook,b'',1),
         'middle':raw.replace(hook,b'',1).replace(b'import math\n',b'import math\n'+hook,1),
         'extra':raw+b'\nimport subprocess\n'}[fault]
    assert bad != raw
    p.write_bytes(bad)
    with pytest.raises(AssertionError) as rejected:
        gate3_assert_numeric_imports(p)
    frames = []
    traceback = rejected.value.__traceback__
    while traceback is not None:
        frames.append(traceback.tb_frame.f_code.co_name)
        traceback = traceback.tb_next
    assert "cfw09_original_adapter_source" in frames


def test_fallback_notice_is_live_session_local_and_nonpersistent():
    result=child('''from streamlit.testing.v1 import AppTest
from project_state import is_project_key
source="""from cfw128_er03_numeric_adapter import _notify_runtime, reference_prediction_scope
from streamlit.runtime.scriptrunner import get_script_run_ctx
with reference_prediction_scope():
    _notify_runtime(get_script_run_ctx().session_id)
"""
a=AppTest.from_string(source,default_timeout=30).run();b=AppTest.from_string(source,default_timeout=30).run()
assert not a.exception and not b.exception
assert len(a.warning)==len(b.warning)==1
a.run();assert len(a.warning)==0
b.run();assert len(b.warning)==0
assert '_cfw09_runtime_notice' in a.session_state and '_cfw09_runtime_notice' in b.session_state
assert not is_project_key('_cfw09_runtime_notice')
print('PASS')''',{'CFW128_ACCELERATED_RUNTIME':'1','NUMBA_DISABLE_JIT':'1'})
    assert result.returncode==0,result.stdout+result.stderr


def test_candidate_derivation_and_frozen_source_locks():
    import ast
    import cfw128_accelerator_bootstrap as b
    for name,digest in b.PINS.items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest
    raw=Path('p2_kernels_cfw07e.py').read_bytes()
    assert b.CANDIDATE_SHA=='51f2d101867f7f3276a20abbc56a67a94d9686c3a83b26f4cc67bea53424cc1b'
    assert hashlib.sha256(raw).hexdigest()==b.CANDIDATE_SHA
    tree=ast.parse(raw);calls=[n for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='njit']
    assert len(calls)==4
    assert all([(k.arg,k.value.value)for k in n.keywords]==[('cache',False)]for n in calls)
    assert '_COVERAGE'not in raw.decode()
