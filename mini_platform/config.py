import os
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import date
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    database: Path = Path(".local/learningbuddy.sqlite3")
    provider: str = "demo"
    api_key: str = field(default="", repr=False)
    model: str = "scripted-patient"
    input_rate: Decimal = Decimal("1")
    output_rate: Decimal = Decimal("4")
    rate_date: str = "illustrative-demo"
    budget: Decimal = Decimal("1")
    secure_cookie: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        provider = os.getenv("LB_PROVIDER", "demo")
        if provider not in {"demo", "openai"}:
            raise ValueError("LB_PROVIDER must be demo or openai.")
        required = [
            "OPENAI_API_KEY",
            "LB_MODEL",
            "LB_INPUT_USD_PER_MILLION",
            "LB_OUTPUT_USD_PER_MILLION",
            "LB_RATE_DATE",
        ]
        missing = [
            key
            for key in required
            if os.getenv(key, "").strip().lower() in {"", "null", "none", "undefined"}
        ]
        if provider == "openai" and missing:
            raise ValueError("Missing configuration: " + ", ".join(missing))
        settings = cls(
            database=Path(os.getenv("LB_DATABASE", ".local/learningbuddy.sqlite3")),
            provider=provider,
            api_key=os.getenv("OPENAI_API_KEY", "") if provider == "openai" else "",
            model=(
                os.getenv("LB_MODEL", "scripted-patient")
                if provider == "openai"
                else "scripted-patient"
            ),
            input_rate=(
                Decimal(os.getenv("LB_INPUT_USD_PER_MILLION", "1"))
                if provider == "openai"
                else Decimal("1")
            ),
            output_rate=(
                Decimal(os.getenv("LB_OUTPUT_USD_PER_MILLION", "4"))
                if provider == "openai"
                else Decimal("4")
            ),
            rate_date=(
                os.getenv("LB_RATE_DATE", "")
                if provider == "openai"
                else "illustrative-demo"
            ),
            budget=Decimal(os.getenv("LB_SESSION_BUDGET_USD", "1")),
            secure_cookie=os.getenv("LB_SECURE_COOKIE", "false").lower() == "true",
        )
        if any(
            not value.is_finite() or value <= 0
            for value in (settings.input_rate, settings.output_rate, settings.budget)
        ):
            raise ValueError(
                "Rates and session budget must be positive finite decimals."
            )
        if provider == "openai":
            date.fromisoformat(settings.rate_date)
        return settings


def price(settings: Settings, inputs: int, outputs: int) -> int:
    return int((inputs * settings.input_rate + outputs * settings.output_rate) * 1000)
