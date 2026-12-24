"""Langfuse callback, compatible with v2 and v3. Returns None when Langfuse is not configured."""
import logging
import os

log = logging.getLogger(__name__)


def langfuse_handler():
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return None
    try:
        from langfuse.langchain import CallbackHandler  # v3
    except ImportError:
        try:
            from langfuse.callback import CallbackHandler  # v2
        except ImportError:
            log.warning("langfuse not importable; tracing disabled")
            return None
    return CallbackHandler()


def trace_config(run_id: str, name: str) -> dict:
    h = langfuse_handler()
    md = {"run_id": run_id, "langfuse_session_id": run_id, "langfuse_tags": [name]}
    return {"callbacks": [h] if h else [], "metadata": md, "run_name": name}
