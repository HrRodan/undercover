"""Offline deterministic stub for OpenRouter Decisions API used in E2E tests."""

from typing import Any

from fastapi import FastAPI

app = FastAPI(title="UnderCover Stub Judge Service")


@app.get("/health", operation_id="stub_judge_health")
def health() -> dict[str, str]:
    """Return health status for Playwright webServer readiness."""
    return {"status": "ok"}


@app.post("/api/alpha/decisions", operation_id="stub_alpha_decisions")
def create_decision(payload: dict[str, Any]) -> dict[str, Any]:
    """Return deterministic grade, same_grounds, and same_section answers."""
    state = payload.get("state", {})
    handler = state.get("handler", {}) if isinstance(state, dict) else {}
    agent = state.get("agent", {}) if isinstance(state, dict) else {}
    h_dec = str(handler.get("decision", ""))
    a_dec = str(agent.get("decision", ""))
    rationale = str(agent.get("rationale", "")).strip()
    section = str(agent.get("section", "")).strip()
    ref = str(handler.get("reference", "")).strip()

    if a_dec == h_dec and rationale:
        same_section = (
            0.91 if (section and ref and section[:6].lower() in ref.lower()) else 0.78
        )
        return {
            "id": "dec-stub-match",
            "model": str(payload.get("model", "liquid/d1.3-ultra")),
            "answers": {
                "grade": {
                    "type": "score",
                    "score": 2.62,
                    "probabilities": {"0": 0.02, "1": 0.08, "2": 0.28, "3": 0.62},
                },
                "same_grounds": {"type": "noul", "noul": 0.92},
                "same_section": {"type": "noul", "noul": same_section},
            },
            "usage": {"input_tokens": 180, "output_tokens": 12, "cost": 0.00025},
        }

    return {
        "id": "dec-stub-miss",
        "model": str(payload.get("model", "liquid/d1.3-ultra")),
        "answers": {
            "grade": {
                "type": "score",
                "score": 0.35,
                "probabilities": {"0": 0.78, "1": 0.14, "2": 0.05, "3": 0.03},
            },
            "same_grounds": {"type": "noul", "noul": 0.12},
            "same_section": {"type": "noul", "noul": 0.25},
        },
        "usage": {"input_tokens": 180, "output_tokens": 12, "cost": 0.00025},
    }
