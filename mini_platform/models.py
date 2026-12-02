from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Stage = Literal["interview", "presentation", "feedback", "completed"]
Role = Literal["learner", "admin"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class Identity(BaseModel):
    id: int
    username: str
    role: Role


class Account(Identity):
    active: bool


class NewAccount(Input):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,40}$")
    password: str = Field(min_length=12, max_length=128)
    role: Role = "learner"


class AccountStatus(Input):
    active: bool


class NewSession(Input):
    case_id: Literal["sleep", "work"] = "sleep"


class Turn(Input):
    request_id: str = Field(pattern=r"^[a-zA-Z0-9-]{12,64}$")
    text: str = Field(default="", max_length=4000)
    action: Literal["message", "advance", "evaluate", "complete"] = "message"
    fault: Literal["none", "timeout", "invalid_output"] = "none"


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    stage: Stage


class Feedback(BaseModel):
    summary: str = Field(min_length=1, max_length=1500)
    strengths: list[str] = Field(max_length=6)
    improvements: list[str] = Field(max_length=6)
    domains: dict[str, Annotated[int, Field(strict=True, ge=1, le=5)]]


class SessionView(BaseModel):
    id: str
    owner_id: int
    title: str
    case_id: str
    stage: Stage
    provider: str
    created: float
    updated: float
    messages: list[Message]
    feedback: Feedback | None
    busy: bool
    cost_nano_usd: int
    reserved_nano_usd: int
    budget_nano_usd: int


class StreamFrame(BaseModel):
    type: Literal["stage", "text", "done", "error"]
    text: str | None = None
    session: SessionView | None = None
    message: str | None = None


class UsageEvent(BaseModel):
    id: str
    session_id: str
    purpose: str
    provider: str
    model: str
    rate_date: str
    status: str
    input_tokens: int | None
    output_tokens: int | None
    cost_nano_usd: int | None
    reserved_nano_usd: int
    latency_ms: int | None
    created: float


class TraceEvent(BaseModel):
    id: int
    session_id: str | None
    run_id: str | None
    component: str
    status: str
    detail: str
    created: float


class SystemInfo(BaseModel):
    provider: str
    model: str
    rate_date: str
    input_rate: str
    output_rate: str
    session_budget: str
    disclosure: str


class Overview(BaseModel):
    sessions: int
    completed: int
    calls: int
    failed_calls: int
    unknown_usage: int
    cost_nano_usd: int
    reserved_nano_usd: int


class CaseView(BaseModel):
    id: str
    title: str
    opening: str
    brief: str
