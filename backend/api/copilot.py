"""WattWise Copilot API (PRD §18, §19, §46).

The copilot answers ONLY from tool results (real structured data). With a real
LLM provider it uses tool-calling; with the default mock provider a
deterministic intent→tools→template pipeline produces data-grounded answers.
Either way, no numbers are ever invented.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import ChatMessage, ChatSession, Facility, User
from backend.schemas.api import ChatOut, ChatRequest, ChatToolCall
from backend.services import copilot_tools as tools
from backend.utils.llm import get_llm

router = APIRouter(prefix="/api/copilot", tags=["copilot"])

# --------------------------------------------------------------------------- #
# Intent detection (rule-based, used by mock provider)
# --------------------------------------------------------------------------- #
INTENTS: list[tuple[str, list[str], list[str]]] = [
    ("why_high", ["why", "high", "increase", "above", "more than", "spike", "cause", "reason"], ["get_energy_summary", "get_anomalies", "get_weather_data", "get_operating_schedule", "get_historical_comparison"]),
    ("peak", ["peak", "demand", "max load", "maximum load"], ["get_peak_demand", "get_energy_summary"]),
    ("night", ["night", "waste", "non-operating", "after hours", "overnight", "idle", "standby"], ["get_energy_summary", "get_anomalies", "get_operating_schedule"]),
    ("savings", ["save", "saving", "reduce bill", "lower bill", "reduce cost", "money", "bill"], ["get_tariff", "get_energy_summary", "calculate_savings"]),
    ("equipment", ["equipment", "machine", "device", "which consumes", "biggest consumer", "hvac", "compressor", "pump", "lighting"], ["get_equipment_consumption", "get_energy_summary"]),
    ("forecast", ["forecast", "tomorrow", "next day", "predict", "future", "expected consumption", "next week", "next month"], ["get_forecast", "get_weather_data", "get_energy_summary"]),
    ("hvac", ["hvac", "cooling", "air conditioning", "setpoint", "thermostat"], ["get_equipment_consumption", "get_weather_data", "get_energy_summary", "calculate_savings"]),
    ("weather", ["weather", "temperature", "hot", "heat", "humidity"], ["get_weather_data", "get_energy_summary", "get_historical_comparison"]),
    ("occupancy", ["occupancy", "occupied", "people", "staff", "employees"], ["get_occupancy_data", "get_energy_summary"]),
    ("tariff", ["tariff", "rate", "price per", "cost per kwh", "time-of-use", "tou"], ["get_tariff", "get_energy_summary"]),
    ("schedule", ["schedule", "operating hours", "working hours", "shift", "when do we run"], ["get_operating_schedule"]),
    ("general", [], ["get_energy_summary"]),
]


def detect_intent(message: str) -> tuple[str, list[str]]:
    text = message.lower()
    for name, keywords, tool_names in INTENTS:
        if name == "general":
            continue
        if any(kw in text for kw in keywords):
            return name, tool_names
    return "general", INTENTS[-1][2]


# --------------------------------------------------------------------------- #
# Template renderers (mock provider) — numbers come from tool results only.
# --------------------------------------------------------------------------- #
def _fmt_currency(currency: str) -> str:
    return currency if currency in {"₹", "$", "€", "£"} else f"{currency} "


def render_answer(intent: str, results: dict[str, dict], question: str) -> tuple[str, list[str]]:
    sources: list[str] = []
    now = datetime.now().strftime("%A, %d %b %Y")

    def summary() -> dict:
        return results.get("get_energy_summary", {})

    if intent == "why_high":
        s = summary()
        an = results.get("get_anomalies", {})
        w = results.get("get_weather_data", {})
        hist = results.get("get_historical_comparison", {})
        cur = s.get("currency", "₹")
        parts = [f"Here is what the data shows for {s.get('facility', 'the facility')} ({now}):"]
        if s.get("vs_previous_7d_pct") is not None:
            parts.append(f"• Consumption over the last 7 days is {s['vs_previous_7d_pct']:+.1f}% vs the previous 7 days ({s.get('total_energy_kwh', 0):.0f} kWh in the period).")
        if s.get("yesterday_kwh") is not None:
            parts.append(f"• Yesterday's total was {s['yesterday_kwh']:.0f} kWh.")
        for a in (an.get("anomalies") or [])[:3]:
            parts.append(f"• Detected {a['severity']} {a['type'].replace('_', ' ')}: {a['description']}")
        if w.get("avg_temperature_c") is not None:
            parts.append(f"• Average temperature was {w['avg_temperature_c']:.0f}°C (max {w['max_temperature_c']:.0f}°C) — HVAC demand tracks temperature.")
        if hist.get("change_pct") is not None:
            parts.append(f"• The recent daily average ({hist.get('last_7d_avg_daily_kwh', 0):.0f} kWh/day) is {abs(hist['change_pct']):.1f}% {'above' if hist['change_pct'] > 0 else 'below'} the previous week.")
        parts.append("These are measured figures; the most probable drivers are the anomaly types and weather above — not a certainty.")
        sources = ["get_energy_summary", "get_anomalies", "get_weather_data", "get_historical_comparison"]
        return "\n".join(parts), sources

    if intent == "peak":
        p = results.get("get_peak_demand", {})
        if not p or not p.get("peak_kw"):
            return "No peak data available yet.", []
        cur = p.get("currency", "₹")
        parts = [f"Peak demand analysis for {p.get('facility', 'the facility')}:"]
        parts.append(f"• Peak: {p['peak_kw']:.1f} kW at {p.get('peak_window', '—')}")
        if p.get("normal_peak_kw"):
            parts.append(f"• Normal peak: {p['normal_peak_kw']:.1f} kW — excess of {p.get('excess_pct', 0):+.1f}%")
        if p.get("recent_peak_kw"):
            parts.append(f"• Recent peak (last 48h): {p['recent_peak_kw']:.1f} kW")
        if p.get("peak_cost"):
            parts.append(f"• Estimated demand-charge component: {cur}{p['peak_cost']:.0f}")
        parts.append("Shifting heavy loads off peak hours can lower both the peak and demand charges.")
        sources = ["get_peak_demand"]
        return "\n".join(parts), sources

    if intent == "night":
        s = summary()
        an = results.get("get_anomalies", {})
        parts = [f"Non-operating-hours analysis ({s.get('facility', 'facility')}):"]
        night_anoms = [a for a in (an.get("anomalies") or []) if a["type"] in ("nighttime_waste", "weekend_waste")]
        if night_anoms:
            for a in night_anoms[:3]:
                parts.append(f"• {a['severity'].title()} {a['type'].replace('_', ' ')}: {a['description']} "
                             f"({a['observed_kwh']:.0f} kWh vs {a['expected_kwh']:.0f} kWh expected, {a['deviation_pct']:+.0f}%)")
        parts.append("The full Anomaly Center lists each event with the expected consumption and probable cause.")
        if s.get("vs_previous_7d_pct") is not None:
            parts.append(f"• Context: overall consumption is {s['vs_previous_7d_pct']:+.1f}% vs the previous 7 days.")
        sources = ["get_anomalies", "get_energy_summary", "get_operating_schedule"]
        return "\n".join(parts), sources

    if intent == "savings":
        s = summary()
        t = results.get("get_tariff", {})
        sv = results.get("calculate_savings", {})
        cur = s.get("currency", "₹")
        parts = [f"Savings assessment for {s.get('facility', 'the facility')}:"]
        if t.get("kind") == "tou":
            parts.append(f"• Tariff: time-of-use — " + ", ".join(
                f"{p['label'] or p['start'] + '–' + p['end']} {cur}{p['rate']:.0f}/kWh" for p in (t.get("periods") or [])))
        else:
            parts.append(f"• Tariff: flat {cur}{t.get('flat_rate', 0):.0f}/kWh")
        if sv.get("energy_savings_kwh_day"):
            parts.append(f"• A 10% reduction ≈ {sv['energy_savings_kwh_day']:.0f} kWh/day "
                         f"≈ {cur}{sv['cost_savings_per_month']:,.0f}/month (estimate).")
        parts.append(f"• Current consumption: {s.get('total_energy_kwh', 0):.0f} kWh over the period; "
                     f"average daily {s.get('avg_daily_kwh', 0):.0f} kWh.")
        parts.append("Open the Savings page to run the interactive simulator with your own assumptions.")
        sources = ["get_tariff", "get_energy_summary", "calculate_savings"]
        return "\n".join(parts), sources

    if intent == "equipment":
        eq = results.get("get_equipment_consumption", {})
        cur = eq.get("facility", "the facility")
        parts = [f"Equipment consumption for {cur} (last {eq.get('period_days', 14)} days):"]
        for item in (eq.get("equipment") or [])[:6]:
            share = f" — {item['share_pct']:.0f}% of facility total" if item.get("share_pct") is not None else ""
            cur_pow = item.get("current_power_kw")
            current = f" (current ~{cur_pow} kW)" if cur_pow is not None else ""
            parts.append(f"• {item['name']}: {item['energy_kwh_last_14d']:.0f} kWh{share}{current}")
        parts.append("Equipment page has per-machine history, efficiency and anomalies.")
        sources = ["get_equipment_consumption"]
        return "\n".join(parts), sources

    if intent == "forecast":
        f = results.get("get_forecast", {})
        if not f or not f.get("points"):
            return "Not enough data to forecast yet — upload at least 48 hours of readings.", []
        cur = f.get("facility", "facility")
        peak_t = datetime.fromisoformat(f["peak_time"]).strftime("%H:%M") if f.get("peak_time") else "—"
        parts = [f"Forecast for {cur} (model: {f.get('model', 'seasonal-naive')}):"]
        parts.append(f"• Next {f.get('horizon_hours', 24)}h: {f['total_predicted_kwh']:.0f} kWh "
                     f"(± interval, confidence {f.get('confidence_pct', 90):.0f}%)")
        parts.append(f"• Predicted peak: {f['peak_kw']:.1f} kW around {peak_t}")
        if f.get("expected_cost") is not None:
            parts.append(f"• Expected cost: {f['expected_cost']:,.0f} currency units (estimate)")
        if f.get("meta", {}).get("temperature_sensitivity_kwh_per_c"):
            parts.append(f"• Sensitivity: ~{f['meta']['temperature_sensitivity_kwh_per_c']:.2f} kWh per °C — weather matters.")
        sources = ["get_forecast", "get_weather_data"]
        return "\n".join(parts), sources

    if intent == "hvac":
        eq = results.get("get_equipment_consumption", {})
        w = results.get("get_weather_data", {})
        sv = results.get("calculate_savings", {})
        cur = eq.get("facility", "the facility")
        parts = [f"HVAC analysis for {cur}:"]
        hvac_items = [i for i in (eq.get("equipment") or []) if i["name"].startswith("HVAC")]
        if hvac_items:
            for i in hvac_items:
                parts.append(f"• {i['name']}: {i['energy_kwh_last_14d']:.0f} kWh in 14 days "
                             f"({i['share_pct']:.0f}% of facility total)" if i.get("share_pct") is not None
                             else f"• {i['name']}: {i['energy_kwh_last_14d']:.0f} kWh in 14 days")
        if w.get("avg_temperature_c") is not None:
            parts.append(f"• Outdoor temperature averaged {w['avg_temperature_c']:.0f}°C (max {w['max_temperature_c']:.0f}°C) over the period.")
        if sv.get("cost_savings_per_month"):
            parts.append(f"• Estimate: cutting HVAC runtime 10% ≈ {sv['cost_savings_per_month']:,.0f}/month (see assumptions on the Savings page).")
        sources = ["get_equipment_consumption", "get_weather_data", "calculate_savings"]
        return "\n".join(parts), sources

    if intent == "weather":
        w = results.get("get_weather_data", {})
        s = summary()
        if not w.get("points"):
            return "No weather data available for this facility. Add a weather CSV or connect an API.", []
        parts = [f"Weather & energy for {s.get('facility', 'the facility')}:"]
        parts.append(f"• Avg temperature {w['avg_temperature_c']:.0f}°C, max {w['max_temperature_c']:.0f}°C over the period.")
        if s.get("vs_previous_7d_pct") is not None:
            parts.append(f"• Energy is {s['vs_previous_7d_pct']:+.1f}% vs the previous 7 days.")
        parts.append("Temperature is typically the strongest driver of HVAC demand — check the Analytics → Correlation view.")
        sources = ["get_weather_data", "get_energy_summary"]
        return "\n".join(parts), sources

    if intent == "occupancy":
        o = results.get("get_occupancy_data", {})
        s = summary()
        if not o.get("points"):
            return "No occupancy data available for this facility.", []
        parts = [f"Occupancy & energy ({s.get('facility', 'facility')}):"]
        parts.append(f"• Average occupancy {o['avg_occupancy_pct']:.0f}% over the period.")
        if s.get("total_energy_kwh"):
            parts.append(f"• Energy in the same period: {s['total_energy_kwh']:.0f} kWh.")
        parts.append("Compare low-occupancy days vs their energy in the Analytics view to spot 'low occupancy + high energy' waste.")
        sources = ["get_occupancy_data", "get_energy_summary"]
        return "\n".join(parts), sources

    if intent == "tariff":
        t = results.get("get_tariff", {})
        s = summary()
        cur = s.get("currency", "₹")
        parts = [f"Tariff for {t.get('facility', 'the facility')}: {t.get('kind', 'flat')}"]
        if t.get("kind") == "tou":
            for p in (t.get("periods") or []):
                parts.append(f"• {p.get('label') or p['start'] + '–' + p['end']}: {cur}{p['rate']:.0f}/kWh")
            parts.append("Running heavy loads in off-peak windows reduces cost without reducing energy.")
        else:
            parts.append(f"• Flat rate: {cur}{t.get('flat_rate', 0):.0f}/kWh")
        sources = ["get_tariff"]
        return "\n".join(parts), sources

    if intent == "schedule":
        sc = results.get("get_operating_schedule", {})
        parts = [f"Operating schedule for {sc.get('facility', 'the facility')}:"]
        parts.append(f"• Facility hours: {sc.get('operating_start')}–{sc.get('operating_end')}, working days: "
                     + ", ".join(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d] for d in (sc.get("working_days") or [])))
        for sched in (sc.get("schedules") or [])[:6]:
            days = ", ".join(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d] for d in (sched.get("days") or []))
            parts.append(f"• {sched['name']}: {sched.get('start')}–{sched.get('end')} ({days})")
        parts.append("Consumption outside these windows is flagged as waste by the anomaly engine.")
        sources = ["get_operating_schedule"]
        return "\n".join(parts), sources

    # general
    s = summary()
    cur = s.get("currency", "₹")
    parts = [f"Energy summary for {s.get('facility', 'the facility')}:"]
    if s.get("total_energy_kwh") is not None:
        parts.append(f"• {s['total_energy_kwh']:.0f} kWh over {s.get('period', 'the period')}, "
                     f"avg {s['avg_daily_kwh']:.0f} kWh/day, peak {s['peak_kw']:.1f} kW.")
        parts.append(f"• Estimated cost: {cur}{s['total_cost']:,.0f} (estimate at current tariff).")
    if s.get("vs_previous_7d_pct") is not None:
        parts.append(f"• Trend vs previous 7 days: {s['vs_previous_7d_pct']:+.1f}%.")
    parts.append("Ask me about peak demand, anomalies, forecasts, equipment, or savings.")
    sources = ["get_energy_summary"]
    return "\n".join(parts), sources


# --------------------------------------------------------------------------- #
# Chat endpoint
# --------------------------------------------------------------------------- #
@router.post("/chat", response_model=ChatOut)
def chat(body: ChatRequest, db: Session = Depends(get_db), user: User = Depends(require_role("viewer"))):
    facility_id = body.facility_id or user.facility_id
    if facility_id is None:
        raise HTTPException(status_code=400, detail="No facility selected")
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    session = None
    if body.session_id:
        session = db.get(ChatSession, body.session_id)
    if session is None:
        session = ChatSession(user_id=user.id, facility_id=facility_id,
                              title=body.message[:60])
        db.add(session)
        db.commit()
        db.refresh(session)
    history = db.execute(
        select(ChatMessage).where(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at).limit(12)
    ).scalars().all()

    db.add(ChatMessage(session_id=session.id, role="user", content=body.message))
    db.commit()

    llm = get_llm()
    tool_calls: list[ChatToolCall] = []
    if llm.is_mock:
        intent, tool_names = detect_intent(body.message)
        results: dict[str, dict] = {}
        for name in tool_names:
            t0 = time.monotonic()
            try:
                result = tools.call_tool(db, name, facility_id=facility_id,
                                         **({"reduction_pct": 10.0} if name == "calculate_savings" else {}))
            except Exception as exc:  # noqa: BLE001
                result = {"error": str(exc)}
            tool_calls.append(ChatToolCall(tool=name, args={}, result=result,
                                           duration_ms=int((time.monotonic() - t0) * 1000)))
            results[name] = result
        reply, sources = render_answer(intent, results, body.message)
        provider = "mock (rule-based, data-grounded)"
    else:
        # Real LLM: present tool specs, let the model pick, execute, then answer.
        specs = "\n".join(f"- {s['name']}: {s['description']}" for s in tools.TOOL_SPECS)
        prompt = (
            f"Facility: {facility.name}. User question: {body.message}\n\n"
            f"Available tools:\n{specs}\n\n"
            "Respond with a JSON object: {\"tools\": [\"tool_name\", ...]} choosing the "
            "tools needed to answer. Do not answer the question yet."
        )
        plan = llm.structured([
            {"role": "system", "content": "You are a tool planner. Output JSON only."},
            {"role": "user", "content": prompt},
        ])
        tool_names = (plan or {}).get("tools") or ["get_energy_summary"]
        results = {}
        for name in tool_names[:5]:
            if name not in tools.TOOL_REGISTRY:
                continue
            t0 = time.monotonic()
            try:
                result = tools.call_tool(db, name, facility_id=facility_id,
                                         **({"reduction_pct": 10.0} if name == "calculate_savings" else {}))
            except Exception as exc:  # noqa: BLE001
                result = {"error": str(exc)}
            tool_calls.append(ChatToolCall(tool=name, args={}, result=result,
                                           duration_ms=int((time.monotonic() - t0) * 1000)))
            results[name] = result
        serialized = "\n\n".join(f"### {name}\n{result}" for name, result in results.items())
        reply = llm.complete([
            {"role": "system", "content": (
                "You are WattWise Copilot. Answer the user's question using ONLY the tool "
                "results below. Never invent numbers. Label estimates. Be concise.")},
            {"role": "user", "content": f"Question: {body.message}\n\nTool results:\n{serialized}"},
        ])
        provider = f"{llm.name} ({llm.provider.__class__.__name__})"
        sources = tool_names

    db.add(ChatMessage(session_id=session.id, role="assistant", content=reply,
                       tool_calls=[c.model_dump() for c in tool_calls]))
    db.commit()

    return ChatOut(
        session_id=session.id,
        reply=reply,
        tool_calls=tool_calls,
        provider=provider,
        is_simulated=llm.is_mock,
        sources=sources,
    )


@router.get("/sessions")
def list_sessions(facility_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_role("viewer"))):
    rows = db.execute(
        select(ChatSession).where(ChatSession.facility_id == facility_id,
                                  ChatSession.user_id == user.id)
        .order_by(ChatSession.created_at.desc()).limit(20)
    ).scalars().all()
    return [
        {"id": s.id, "title": s.title, "created_at": s.created_at.isoformat() if s.created_at else None}
        for s in rows
    ]


@router.get("/sessions/{session_id}/messages")
def session_messages(session_id: int, db: Session = Depends(get_db),
                     user: User = Depends(require_role("viewer"))):
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    rows = db.execute(
        select(ChatMessage).where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at)
    ).scalars().all()
    return [
        {"role": m.role, "content": m.content, "tool_calls": m.tool_calls or [],
         "created_at": m.created_at.isoformat() if m.created_at else None}
        for m in rows
    ]
