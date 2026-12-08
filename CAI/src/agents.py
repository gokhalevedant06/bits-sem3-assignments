"""Pick the engine for a session: Methods 1-4 = Manager (our own ReAct loop), Method 5 = GraphManager (LangGraph).

Used by the terminal app, the test runner and the web chat, so all of them get Method 5 with --agent langgraph."""
from .manager import Manager

TESTED_MODELS = {"gpt-oss:20b", "gemma4:26b"}   # F7: the models the 42-case plan was run with


def make_manager(settings, member_id, today, logger=None, session_id=None) -> Manager:
    if settings.agent_mode == "langgraph":
        from .graph_agent import GraphManager   # imported only when used: Methods 1-4 don't need LangGraph
        return GraphManager(settings, member_id, today, logger, session_id)
    return Manager(settings, member_id, today, logger, session_id)


def model_warning(model: str) -> str | None:
    if model in TESTED_MODELS:
        return None
    return (f"Note: model '{model}' was not tested with ServiceMate (tested: {', '.join(sorted(TESTED_MODELS))}). "
            f"Small models often can't follow the JSON format, so many replies may fail.")
