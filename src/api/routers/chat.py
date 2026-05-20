"""
对话 API 路由

提供对话会话管理和流式对话功能
"""

from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.api.models import success_response
from src.api.models.response import BusinessError
from src.api.models.chat import (
    ChatSessionCreate,
    ChatSessionUpdate,
    ChatSessionResponse,
    ChatSessionListResponse,
    ChatMessageSend,
    ChatMessageResponse,
    ChatMessageListResponse,
)
from src.api.models.db.user import User
from src.api.models.db.chat_session import ChatSession
from src.api.models.db.chat_message import ChatMessage
from src.core.auth.deps import get_current_user
from src.core.db.database import db_session
from src.api.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])


def session_to_response(session: ChatSession) -> ChatSessionResponse:
    """将会话模型转换为响应模型"""
    return ChatSessionResponse(
        id=session.id,
        user_id=session.user_id,
        review_task_id=session.review_task_id,
        name=session.name,
        thread_id=session.thread_id,
        llm_config_id=session.llm_config_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def message_to_response(message: ChatMessage) -> ChatMessageResponse:
    """将消息模型转换为响应模型"""
    return ChatMessageResponse(
        id=message.id,
        session_id=message.session_id,
        role=message.role,
        content=message.content,
        created_at=message.created_at,
    )


@router.post("/sessions")
async def create_session(
    request: ChatSessionCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """创建对话会话"""
    chat_session = await ChatService.create_session(
        user_id=current_user.id,
        request=request,
        session=session,
    )
    return success_response(
        message="会话创建成功",
        data=session_to_response(chat_session),
    )


@router.get("/sessions")
async def get_sessions(
    review_task_id: int | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取会话列表"""
    sessions = await ChatService.get_sessions(
        user_id=current_user.id,
        review_task_id=review_task_id,
        session=session,
    )
    items = [session_to_response(s) for s in sessions]
    return success_response(data={"items": items, "total": len(items)})


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取会话详情"""
    result = await session.execute(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
    )
    chat_session = result.scalar_one_or_none()

    if not chat_session:
        raise BusinessError("会话不存在", 404)

    return success_response(data=session_to_response(chat_session))


@router.put("/sessions/{session_id}")
async def update_session(
    session_id: int,
    request: ChatSessionUpdate,
    current_user: User = Depends(get_current_user),
    db_session: AsyncSession = Depends(db_session),
):
    """更新会话"""
    result = await db_session.execute(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
    )
    chat_session = result.scalar_one_or_none()

    if not chat_session:
        raise BusinessError("会话不存在", 404)

    if request.name is not None:
        chat_session.name = request.name

    await db_session.commit()
    await db_session.refresh(chat_session)

    return success_response(
        message="会话更新成功",
        data=session_to_response(chat_session),
    )


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """删除会话"""
    await ChatService.delete_session(
        session_id=session_id,
        user_id=current_user.id,
        db_session=session,
    )
    return success_response(message="会话删除成功")


@router.get("/sessions/{session_id}/messages")
async def get_messages(
    session_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取会话消息列表"""
    messages = await ChatService.get_messages(
        session_id=session_id,
        user_id=current_user.id,
        db_session=session,
    )
    items = [message_to_response(m) for m in messages]
    return success_response(data={"items": items, "total": len(items)})


@router.post("/sessions/{session_id}/stream")
async def stream_chat(
    session_id: int,
    request: ChatMessageSend,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """流式对话"""
    return EventSourceResponse(
        ChatService.stream_chat(
            session_id=session_id,
            user_id=current_user.id,
            request=request,
            db_session=session,
        )
    )
