import asyncio
import json
import time
from dataclasses import dataclass

import httpx
from fastapi import HTTPException

from .config import Settings, price
from .models import Feedback
from .store import Store

MAX_OUTPUT = 800
DOMAINS = ("Exploration", "Empathy", "Structure")
FEEDBACK_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "improvements": {"type": "array", "items": {"type": "string"}},
        "domains": {
            "type": "object",
            "properties": {key: {"type": "integer"} for key in DOMAINS},
            "required": list(DOMAINS),
            "additionalProperties": False,
        },
    },
    "required": ["summary", "strengths", "improvements", "domains"],
    "additionalProperties": False,
}
REPLY_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}},
    "required": ["reply"],
    "additionalProperties": False,
}


@dataclass
class Completion:
    content: dict
    input_tokens: int | None
    output_tokens: int | None


class DemoProvider:
    async def complete(
        self, purpose: str, instructions: str, messages: list[dict], fault: str = "none"
    ) -> Completion:
        await asyncio.sleep(0.08)
        if fault == "timeout":
            raise TimeoutError("synthetic timeout")
        user = " ".join(m["content"] for m in messages if m["role"] == "user").lower()
        latest = messages[-1]["content"].lower() if messages else ""
        if purpose == "feedback":
            explored = any(
                word in user for word in ("sleep", "work", "when", "how long", "day")
            )
            empathic = any(
                word in user
                for word in ("understand", "difficult", "sorry", "feel", "thank")
            )
            structure = any(
                word in user for word in ("next", "support", "plan", "summary")
            )
            content = {
                "summary": "You completed a fictional interview and case presentation. These illustrative scores come from transparent keyword rules, not a clinically validated assessment.",
                "strengths": [
                    (
                        "You explored the person's daily experience."
                        if explored
                        else "You opened a conversation and gave the person space to respond."
                    ),
                    (
                        "You acknowledged the person's feelings."
                        if empathic
                        else "You followed through to the case presentation."
                    ),
                ],
                "improvements": [
                    "Clarify timing, daily impact and available support.",
                    "Summarize what you heard and agree on a manageable next step.",
                ],
                "domains": dict(
                    zip(
                        DOMAINS,
                        [
                            4 if explored else 2,
                            4 if empathic else 2,
                            4 if structure else 2,
                        ],
                    )
                ),
            }
        elif purpose == "presentation":
            content = {
                "reply": "Thank you for the summary. What further information would help you understand the person's concerns, and how would you explain your next steps to them?"
            }
        elif any(word in latest for word in ("long", "start", "when")):
            content = {
                "reply": "It started a few weeks ago, after things changed at work. At first I thought it would settle down, but it is still affecting me."
            }
        elif any(word in latest for word in ("support", "friend", "family")):
            content = {
                "reply": "I have someone close to me I can talk to. It helps when we go for a walk, but I have not really explained how difficult the days have felt."
            }
        elif any(word in latest for word in ("sleep", "night")):
            content = {
                "reply": "I keep thinking about the next day when I try to sleep. I feel tired in the morning, and then I have more coffee to get through work."
            }
        else:
            content = {
                "reply": "I think the hardest part is feeling that I should be coping better. I would like to understand what is going on and find a manageable place to start."
            }
        if fault == "invalid_output":
            content = {"unexpected": True}
        raw = json.dumps(content)
        return Completion(
            content, max(1, len(instructions + user) // 4), max(1, len(raw) // 4)
        )


class OpenAIProvider:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings, self.client = settings, client

    async def complete(
        self, purpose: str, instructions: str, messages: list[dict], fault: str = "none"
    ) -> Completion:
        schema = FEEDBACK_SCHEMA if purpose == "feedback" else REPLY_SCHEMA
        response = await self.client.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + self.settings.api_key},
            json={
                "model": self.settings.model,
                "instructions": instructions,
                "input": messages,
                "max_output_tokens": MAX_OUTPUT,
                "store": False,
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": "training_response",
                        "strict": True,
                        "schema": schema,
                    }
                },
            },
        )
        response.raise_for_status()
        payload = response.json()
        usage = payload.get("usage") or {}
        inp, out = usage.get("input_tokens"), usage.get("output_tokens")
        inp = inp if type(inp) is int and inp >= 0 else None
        out = out if type(out) is int and out >= 0 else None
        text = "".join(
            part.get("text", "")
            for item in payload.get("output", [])
            if item.get("type") == "message"
            for part in item.get("content", [])
            if part.get("type") == "output_text"
        )
        try:
            content = json.loads(text) if payload.get("status") == "completed" else {}
        except (ValueError, TypeError):
            content = {}
        return Completion(content, inp, out)


class ModelService:
    def __init__(self, settings: Settings, store: Store, provider):
        self.settings, self.store, self.provider = settings, store, provider

    async def call(
        self,
        sid: str,
        run: str,
        purpose: str,
        instructions: str,
        messages: list[dict],
        fault: str,
    ) -> dict:
        size = len((instructions + json.dumps(messages)).encode())
        reserve = price(self.settings, size + 2048, MAX_OUTPUT)
        event = await asyncio.to_thread(
            self.store.reserve,
            sid,
            purpose,
            self.settings.provider,
            self.settings.model,
            self.settings.rate_date,
            reserve,
        )
        started = time.monotonic()
        settled = False
        try:
            result = await self.provider.complete(
                purpose, instructions, messages, fault
            )
            known = result.input_tokens is not None and result.output_tokens is not None
            cost = (
                price(self.settings, result.input_tokens, result.output_tokens)
                if known
                else None
            )
            status = "recorded" if known else "unknown"
            await asyncio.to_thread(
                self.store.settle,
                event,
                status,
                result.input_tokens,
                result.output_tokens,
                cost,
                int((time.monotonic() - started) * 1000),
            )
            settled = True
            content = result.content
            if purpose == "feedback":
                feedback = Feedback.model_validate(content)
                if set(feedback.domains) != set(DOMAINS) or any(
                    type(v) is not int or not 1 <= v <= 5
                    for v in feedback.domains.values()
                ):
                    raise ValueError("invalid domains")
                content = feedback.model_dump()
            elif (
                not isinstance(content.get("reply"), str)
                or not 1 <= len(content["reply"].strip()) <= 4000
            ):
                raise ValueError("invalid reply")
            await asyncio.to_thread(
                self.store.trace,
                sid,
                run,
                purpose,
                "done",
                (
                    "Response validated; usage event " + event + " recorded."
                    if known
                    else "Response validated; provider usage unavailable and reservation retained."
                ),
            )
            return content
        except BaseException as exc:
            if not settled:
                status = "failed" if self.settings.provider == "demo" else "unknown"
                await asyncio.shield(
                    asyncio.to_thread(
                        self.store.settle,
                        event,
                        status,
                        None,
                        None,
                        None,
                        int((time.monotonic() - started) * 1000),
                    )
                )
            reason = "response_invalid" if settled else "provider_unavailable"
            await asyncio.shield(
                asyncio.to_thread(self.store.trace, sid, run, purpose, "failed", reason)
            )
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise HTTPException(
                503,
                "The AI response could not be completed. Your session is saved; review it before trying again.",
            ) from None
