import hmac
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from agent.activities import load_profile
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.discord import send_approval_dm
from agent.models import Approval, ApprovalReason, ApprovalStatus
from agent.recall import recall

server = MCPServer(
    "ascii-agent",
    instructions=(
        "Eric's preferences, his past work, and a way to ask him. Follow his preferences, and "
        "ask him before a decision he would want to make himself."
    ),
)


@server.tool()
async def get_preferences() -> list[str]:
    """Eric's learned preferences for how work is done and written. Follow them."""
    return await load_profile()


@server.tool()
async def recall_past_run(request: str) -> str:
    """Find a past run of a similar request that passed review, with its plan and tool calls."""
    recalled = await recall(request, None, None)
    return recalled.note if recalled else "No past run of a similar request passed review."


@server.tool()
async def ask_eric(question: str) -> str:
    """Ask Eric a yes or no question on Discord and get a question id back. He may take minutes
    or hours, so keep working where you can and call get_answer with the id later."""
    approval = Approval(reason=ApprovalReason.QUESTION, summary=question)
    async with get_sessionmaker().begin() as session:
        session.add(approval)
        await session.flush()
        # The question commits only after the DM is sent, so a failed DM leaves nothing pending.
        await send_approval_dm(approval.id, None, question)
    return f"Asked Eric. Call get_answer with question id {approval.id}."


@server.tool()
async def get_answer(question_id: UUID) -> str:
    """Eric's answer to a question from ask_eric, with his note if he left one."""
    async with get_sessionmaker()() as session:
        approval = await session.get(Approval, question_id)
    if approval is None or approval.reason != ApprovalReason.QUESTION:
        raise ToolError(f"No question has id {question_id}.")
    if approval.status == ApprovalStatus.PENDING:
        return "Eric has not answered yet."
    if approval.note:
        return f"Eric {approval.status} and said: {approval.note}"
    return f"Eric {approval.status}."


def require_secret(app: ASGIApp) -> ASGIApp:
    async def guarded(scope: Scope, receive: Receive, send: Send) -> None:
        expected = f"Bearer {get_settings().mcp_secret.get_secret_value()}"
        given = Headers(scope=scope).get("authorization", "")
        if not hmac.compare_digest(given.encode(), expected.encode()):
            response = JSONResponse({"detail": "Invalid MCP secret"}, status_code=401)
            await response(scope, receive, send)
            return
        await app(scope, receive, send)

    return guarded


def mcp_app() -> ASGIApp:
    # Every request needs the MCP secret, so DNS rebinding protection adds nothing.
    return require_secret(
        server.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
    )
