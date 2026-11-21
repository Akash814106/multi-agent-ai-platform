from typing import TypedDict, List, Dict, Any, NotRequired


class AgentState(TypedDict):

    current_user: str
    user_query: str
    conversation_history: NotRequired[List[Dict[str, str]]]

    enhanced_user_query: NotRequired[str]
    enhanced_query: NotRequired[str]

    router_decision: NotRequired[str]
    memory_decision: NotRequired[str]

    memory_context: NotRequired[str]
    memory_retrieved: NotRequired[bool]
    memory_used: NotRequired[bool]

    goal: NotRequired[str]
    plan: NotRequired[str]

    tasks: NotRequired[List[str]]

    results: NotRequired[List[Dict[str, Any]]]

    final_summary: NotRequired[str]
    completion_status: NotRequired[str]

    metrics: NotRequired[Dict[str, Any]]
