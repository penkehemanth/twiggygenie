from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..agent import genie_agent, runtime_llm
from ..auth import get_current_user, require_ops_claims
from ..database import get_db
from ..models import ChatMessage, User
from ..schemas import ChatMessageOut, ChatRequest
from ..security import rate_limit_dependency, sanitize_plain_text

router = APIRouter(prefix="/api", tags=["agent"])


class LLMSettingsUpdate(BaseModel):
    provider: str = "auto"  # auto | ollama | gemini | groq | openrouter | openai | deterministic
    model: str = ""
    api_key: str = ""
    base_url: str = ""


@router.get("/settings/llm")
def get_llm_settings():
    return runtime_llm.status_dict()


@router.post("/settings/llm")
def update_llm_settings(
    body: LLMSettingsUpdate,
    _ops: dict = Depends(require_ops_claims),
):
    runtime_llm.provider = body.provider.strip().lower()
    runtime_llm.model = sanitize_plain_text(body.model, max_len=80)
    if body.api_key.strip():
        runtime_llm.api_key = body.api_key.strip()
    if body.base_url.strip():
        runtime_llm.base_url = body.base_url.strip()
    return runtime_llm.status_dict()


@router.post(
    "/chat",
    dependencies=[Depends(rate_limit_dependency("chat", max_requests=60, window_seconds=60))],
)
async def chat(
    req: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean_msg = sanitize_plain_text(req.message, max_len=2000)
    clean_sid = sanitize_plain_text(req.session_id, max_len=64) or "default"
    return await genie_agent.run_turn(db, user, clean_sid, clean_msg)


@router.post(
    "/chat/stream",
    dependencies=[Depends(rate_limit_dependency("chat", max_requests=60, window_seconds=60))],
)
async def chat_stream(
    req: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean_msg = sanitize_plain_text(req.message, max_len=2000)
    clean_sid = sanitize_plain_text(req.session_id, max_len=64) or "default"
    return StreamingResponse(
        genie_agent.stream_turn(db, user, clean_sid, clean_msg),
        media_type="text/event-stream",
    )


@router.get("/chat/history", response_model=list[ChatMessageOut])
def chat_history(
    session_id: str = "default",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user.id, ChatMessage.session_id == session_id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return [
        ChatMessageOut(
            id=r.id,
            session_id=r.session_id,
            role=r.role,
            content=r.content,
            tool_trace=r.tool_trace or [],
            created_at=r.created_at,
        )
        for r in rows
    ]
