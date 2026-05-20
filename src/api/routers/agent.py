from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse
from src.api.models import QueryRequest
from src.api.services.agent_service import AgentService

router = APIRouter(prefix="/agent", tags=["agent"])

@router.post("/agent/invoke")
async def agent_invoke(
    request: QueryRequest,
):
    """
    流式执行简单智能体任务
    :param request:
    :return:
    """
    return EventSourceResponse(AgentService.invoke_formatter(request))

@router.post("/agent/stream")
async def agent_stream(
    request: QueryRequest,
):
    """
    流式执行简单智能体任务
    :param request:
    :return:
    """
    return EventSourceResponse(AgentService.stream_formatter(request))