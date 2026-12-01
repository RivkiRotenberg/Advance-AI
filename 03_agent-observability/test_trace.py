from agent.tracing import get_langfuse
from langfuse import propagate_attributes
lf = get_langfuse()
print('tracing_enabled:', lf._tracing_enabled)
with propagate_attributes(user_id='u1', session_id='s1'):
    with lf.start_as_current_observation(name='test', as_type='agent') as span:
        print('span type:', type(span).__name__)
        tid = getattr(span, 'trace_id', 'NO_ATTR')
        print('trace_id inside:', tid)
print('done')
