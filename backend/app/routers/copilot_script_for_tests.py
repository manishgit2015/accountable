"""POST /api/test/copilot-script: test mode only (SEC-17, section 13.2).

The end-to-end tests set the stand-in model's script with this: the replies and tool calls it plays back for the
next questions. main.py registers it only in test mode, like the test sign-in, so otherwise it's unknown (404).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from app.copilot.model import StandInModel


class CopilotScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: list[dict[str, Any]]


router = APIRouter()


@router.post("/api/test/copilot-script", status_code=204)
def set_script(body: CopilotScript, request: Request) -> Response:
    model = request.app.state.copilot_model
    assert isinstance(model, StandInModel), "the script endpoint exists only in test mode"
    model.set_script(body.steps)
    return Response(status_code=204)
