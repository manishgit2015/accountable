"""The copilot's endpoints (section 5.7, R137, R145, R146). HTTP only: the work is in app/copilot/.

Both need sign-in, like every route but health (main.py). A question reads data through the app's own API with the
person's own token (SEC-20), so this router touches no database itself (ENG-1, REL-16).
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.auth import Unauthorized, bearer_token
from app.copilot.api import ApiReader, SignedOut
from app.copilot.conversation import answer
from app.copilot.model import CopilotFailed
from app.errors import AppError
from app.schemas import CopilotConversation, CopilotReply, CopilotStatus

router = APIRouter(prefix="/api/copilot")


@router.get("/status")
def status(request: Request) -> CopilotStatus:
    """Only whether the copilot is set up: never the model or anything about the key (SEC-19)."""
    return CopilotStatus(ready=request.app.state.copilot_model is not None)


@router.post("/messages")
async def messages(request: Request, body: CopilotConversation) -> CopilotReply:
    model = request.app.state.copilot_model
    if model is None:
        raise AppError(503, "copilot_not_set_up")
    # The app's own Host, already checked by the security middleware (SEC-2), so the inner calls pass it too.
    reader = ApiReader(request.app, bearer_token(request), request.headers["host"])
    conversation = [m.model_dump() for m in body.messages]
    try:
        result = await answer(conversation, model, reader, request.app.state.clock.now())
    except CopilotFailed as exc:
        raise AppError(502, "copilot_failed") from exc
    except SignedOut as exc:
        raise Unauthorized from exc
    return CopilotReply.model_validate(result)
