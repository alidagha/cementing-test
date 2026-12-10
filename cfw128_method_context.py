"""Job-scoped method owner; no engine, UI or scientific dependency."""
from contextvars import ContextVar
from contextlib import contextmanager

_CONTEXT = ContextVar('cfw128_method_context', default=None)
_REFERENCE_METHOD = ContextVar('cfw128_reference_method', default=False)

def current_method_context():
    return _CONTEXT.get()

@contextmanager
def method_context(context):
    if _CONTEXT.get() is not None:
        raise RuntimeError('Nested hydraulic method job refused')
    token = _CONTEXT.set(context)
    try:
        yield context
    finally:
        _CONTEXT.reset(token)

class RuntimeUnavailable(Exception):
    """Positively identified simulation-exclusive capability failure."""

class MethodIntegrityError(ValueError):
    pass

class MethodInability(ValueError):
    pass
