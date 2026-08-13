"""Reports API (PRD §49, §50): energy efficiency reports + export."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import (Anomaly, Facility, Forecast, Recommendation,
                                     Report, User)
from backend.ml import efficiency as eff
from backend.schemas.api import ReportOut, ReportRequest
from backend.services import data_access as da
from backend.services import tariff as tariff_svc
from backend.config import settings

router = APIRouter(prefix="/api/reports", tags=["reports"])


def build_report_content(db: Session, facility_id: int, period_days: int = 30) -> dict:
    facility = da.get_facility(db, facility_id)
    end = datetime.now()
    start = end - timedelta(days=period_days)
    series = da.load_facility_series(db, facility_id, days=period_days)
    tariff = da.get_tariff_dict(db, facility_id)
    ctx = da.load_context_series(db, facility_id, days=period_days)
    anomalies = db.execute(
        select(Anomaly).where(Anomaly.facility_id == facility_id, Anomaly.start_time >= start)
    ).scalars().all()
    recs = db.execute(
        select(Recommendation).where(Recommendation.facility_id == facility_id)
    ).scalars().all()
    forecasts = db.execute(
        select(Forecast).where(Forecast.facility_id == facility_id, Forecast.horizon == "daily")
        .order_by(Forecast.target_time).limit(7)
    ).scalars().all()

    if len(series) == 0:
        return {"facility": facility.name, "note": "No data for the period"}

    daily = eff.daily_stats(series)
    peak = eff.peak_info(series, demand_charge_per_kw=tariff.get("demand_charge_per_kw", 0.0))
    base = eff.base_load(series, facility.operating_start, facility.operating_end, facility.working_days)
    intensity = eff.energy_intensity(series, production_units=ctx.get("production_units"),
                                     area_sqm=facility.area_sqm, employees=facility.employees)
    total_kwh = float(series.sum())
    cost = tariff_svc.cost_of_series(series, tariff)
    prev_series = da.load_facility_series(db, facility_id, days=period_days * 2)
    prev_kwh = float(prev_series[:len(prev_series) - len(series)].sum()) if len(prev_series) > len(series) else 0.0
    change_pct = round((total_kwh - prev_kwh) / prev_kwh * 100, 1) if prev_kwh else None

    top_recs = sorted(recs, key=lambda r: -r.est_cost_savings_per_month)[:5]
    total_monthly_savings = sum(r.est_cost_savings_per_month for r in recs)
    co2_factor = settings.EMISSIONS_FACTOR_KG_PER_KWH
    co2_monthly = total_monthly_savings / max(1, tariff_svc.rate_at(tariff, datetime.now())) * 30 * co2_factor

    severity_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for a in anomalies:
        if a.severity in severity_counts:
            severity_counts[a.severity] += 1

    return {
        "facility": facility.name,
        "facility_type": facility.facility_type,
        "currency": facility.currency,
        "period": f"{start.date().isoformat()} → {end.date().isoformat()}",
        "period_days": period_days,
        "generated_at": datetime.now().isoformat(),
        "executive_summary": {
            "total_energy_kwh": round(total_kwh, 0),
            "total_cost": round(cost, 0),
            "vs_previous_period_pct": change_pct,
            "peak_kw": peak["peak_kw"],
            "peak_window": peak.get("peak_window", ""),
            "avg_daily_kwh": round(float(daily["energy_kwh"].mean()), 0),
            "load_factor_pct": round(float(daily["load_factor_pct"].mean()), 1),
            "anomaly_counts": severity_counts,
            "top_savings_per_month": round(total_monthly_savings, 0),
            "co2_reduction_kg_month": round(co2_monthly, 0),
            "emissions_factor_kg_per_kwh": co2_factor,
        },
        "consumption": [
            {"date": idx.date().isoformat(), "energy_kwh": round(float(row["energy_kwh"]), 1),
             "peak_kw": round(float(row["peak_kw"]), 1),
             "load_factor_pct": round(float(row["load_factor_pct"]), 1)}
            for idx, row in daily.iterrows()
        ],
        "peak_demand": {**peak, "peak_time": peak.get("peak_time").isoformat() if peak.get("peak_time") else None},
        "base_load": base,
        "anomalies": [
            {"type": a.anomaly_type, "severity": a.severity, "start": a.start_time.isoformat() if a.start_time else None,
             "deviation_pct": round(a.deviation_pct, 1), "description": a.description}
            for a in anomalies[:10]
        ],
        "intensity": intensity,
        "recommendations": [
            {"title": r.title, "category": r.category, "priority": r.priority,
             "energy_savings_kwh_day": round(r.est_energy_savings_kwh_day, 1),
             "cost_savings_per_month": round(r.est_cost_savings_per_month, 0),
             "confidence": r.confidence}
            for r in top_recs
        ],
        "forecast": [
            {"date": f.target_time.date().isoformat(), "predicted_kwh": round(f.predicted_kwh, 0),
             "lower_kwh": round(f.lower_kwh, 0), "upper_kwh": round(f.upper_kwh, 0)}
            for f in forecasts
        ],
        "co2": {
            "emissions_factor_kg_per_kwh": co2_factor,
            "reduction_kg_per_month": round(co2_monthly, 0),
            "note": "CO₂ is an estimate: energy saved × emissions factor.",
        },
    }


def render_html(content: dict) -> str:
    cur = content.get("currency", "₹")
    ex = content.get("executive_summary", {})
    anom = content.get("anomalies", [])
    recs = content.get("recommendations", [])
    cons = content.get("consumption", [])
    rows = "".join(
        f"<tr><td>{c['date']}</td><td>{c['energy_kwh']:,} kWh</td><td>{c['peak_kw']} kW</td>"
        f"<td>{c['load_factor_pct']}%</td></tr>" for c in cons[-14:]
    )
    anom_rows = "".join(
        f"<tr><td>{a['severity'].upper()}</td><td>{a['type'].replace('_', ' ')}</td>"
        f"<td>{a['start'] or '—'}</td><td>{a['deviation_pct']:+.0f}%</td><td>{a['description']}</td></tr>"
        for a in anom
    )
    rec_rows = "".join(
        f"<tr><td>{r['title']}</td><td>{r['category']}</td><td>{r['priority']}</td>"
        f"<td>{r['energy_savings_kwh_day']} kWh/day</td><td>{cur}{r['cost_savings_per_month']:,.0f}/mo</td>"
        f"<td>{r['confidence']:.0%}</td></tr>" for r in recs
    )
    fc_rows = "".join(
        f"<tr><td>{f['date']}</td><td>{f['predicted_kwh']:,} kWh</td>"
        f"<td>{f['lower_kwh']:,}–{f['upper_kwh']:,} kWh</td></tr>" for f in content.get("forecast", [])
    )
    trend = f"{ex.get('vs_previous_period_pct', 0):+.1f}% vs the previous period" if ex.get("vs_previous_period_pct") is not None else "n/a"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Energy Efficiency Report — {content['facility']}</title>
<style>
body{{font-family: -apple-system, 'Segoe UI', Roboto, sans-serif; color:#111827; margin:32px; background:#fff}}
h1{{font-size:24px; border-bottom:3px solid #059669; padding-bottom:8px}}
h2{{font-size:16px; margin-top:28px; color:#065f46; text-transform:uppercase; letter-spacing:.05em}}
table{{border-collapse:collapse; width:100%; margin-top:8px; font-size:13px}}
th,td{{border:1px solid #e5e7eb; padding:6px 10px; text-align:left}}
th{{background:#f3f4f6}}
.kpis{{display:flex; gap:16px; flex-wrap:wrap; margin-top:12px}}
.kpi{{border:1px solid #e5e7eb; border-radius:8px; padding:12px 18px; min-width:130px}}
.kpi .v{{font-size:20px; font-weight:700}}
.kpi .l{{font-size:11px; color:#6b7280; text-transform:uppercase}}
.note{{font-size:11px; color:#6b7280; margin-top:24px}}
.badge{{display:inline-block; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600}}
.b-critical{{background:#fee2e2;color:#b91c1c}} .b-high{{background:#ffedd5;color:#c2410c}}
.b-medium{{background:#fef9c3;color:#a16207}} .b-low{{background:#dcfce7;color:#15803d}}
</style></head><body>
<h1>Energy Efficiency Report — {content['facility']}</h1>
<p>{content['period']} · Generated {content['generated_at']}</p>
<div class="kpis">
<div class="kpi"><div class="v">{ex.get('total_energy_kwh', 0):,} kWh</div><div class="l">Total energy</div></div>
<div class="kpi"><div class="v">{cur}{ex.get('total_cost', 0):,}</div><div class="l">Estimated cost</div></div>
<div class="kpi"><div class="v">{ex.get('peak_kw', 0)} kW</div><div class="l">Peak demand</div></div>
<div class="kpi"><div class="v">{ex.get('load_factor_pct', 0)}%</div><div class="l">Load factor</div></div>
<div class="kpi"><div class="v">{ex.get('top_savings_per_month', 0):,}</div><div class="l">Est. {cur}/month savings</div></div>
<div class="kpi"><div class="v">{ex.get('co2_reduction_kg_month', 0):,} kg</div><div class="l">Est. CO₂ reduction/mo</div></div>
</div>
<h2>Executive Summary</h2>
<p>Total consumption was <b>{ex.get('total_energy_kwh', 0):,} kWh</b> at an estimated cost of <b>{cur}{ex.get('total_cost', 0):,}</b> ({trend}).
Peak demand reached <b>{ex.get('peak_kw', 0)} kW</b> ({ex.get('peak_window', '—')}) with an average load factor of <b>{ex.get('load_factor_pct', 0)}%</b>.
{ex.get('anomaly_counts', {}).get('critical', 0)} critical, {ex.get('anomaly_counts', {}).get('high', 0)} high, {ex.get('anomaly_counts', {}).get('medium', 0)} medium anomalies were detected.
Acting on the recommendations below could save an estimated <b>{cur}{ex.get('top_savings_per_month', 0):,}/month</b> (estimate).</p>
<h2>Consumption Overview (last 14 days)</h2><table><tr><th>Date</th><th>Energy</th><th>Peak</th><th>Load factor</th></tr>{rows}</table>
<h2>Peak Demand</h2>
<p>Peak: <b>{content['peak_demand'].get('peak_kw')} kW</b> · window {content['peak_demand'].get('peak_window', '—')} ·
normal peak {content['peak_demand'].get('normal_peak_kw')} kW · excess {content['peak_demand'].get('excess_pct', 0):+.0f}%</p>
<h2>Anomalies</h2>
<table><tr><th>Severity</th><th>Type</th><th>Start</th><th>Deviation</th><th>Description</th></tr>{anom_rows or '<tr><td colspan=5>None in period</td></tr>'}</table>
<h2>Recommendations</h2>
<table><tr><th>Title</th><th>Category</th><th>Priority</th><th>Energy</th><th>Cost</th><th>Confidence</th></tr>{rec_rows or '<tr><td colspan=6>None</td></tr>'}</table>
<h2>Forecast (next 7 days)</h2>
<table><tr><th>Date</th><th>Predicted</th><th>Range</th></tr>{fc_rows or '<tr><td colspan=3>No forecast</td></tr>'}</table>
<h2>CO₂ Impact</h2>
<p>Using an emissions factor of <b>{content['co2']['emissions_factor_kg_per_kwh']} kg CO₂/kWh</b>, the estimated reduction is
<b>{content['co2']['reduction_kg_per_month']:,} kg CO₂/month</b> if the top recommendations are implemented. <span class="note">All savings and CO₂ figures are estimates based on the assumptions listed per recommendation.</span></p>
<p class="note">Generated by WattWise AI · All figures come from measured data; estimates are labeled as estimates.</p>
</body></html>"""


@router.post("/generate", response_model=ReportOut)
def generate(body: ReportRequest, db: Session = Depends(get_db),
             _: User = Depends(require_role("manager"))):
    facility = db.get(Facility, body.facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    content = build_report_content(db, body.facility_id, body.period_days)
    report = Report(facility_id=body.facility_id, title=body.title,
                    period_start=datetime.now() - timedelta(days=body.period_days),
                    period_end=datetime.now(), content=content, format="html")
    db.add(report)
    db.commit()
    db.refresh(report)
    return ReportOut(id=report.id, title=report.title,
                     period_start=report.period_start, period_end=report.period_end,
                     content=content, format="html", generated_at=report.created_at)


@router.get("")
def list_reports(facility_id: int, db: Session = Depends(get_db),
                 _: User = Depends(require_role("viewer"))):
    rows = db.execute(
        select(Report).where(Report.facility_id == facility_id)
        .order_by(Report.created_at.desc()).limit(30)
    ).scalars().all()
    return [
        {"id": r.id, "title": r.title, "format": r.format,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]


@router.get("/{report_id}/html", response_class=HTMLResponse)
def report_html(report_id: int, db: Session = Depends(get_db),
                _: User = Depends(require_role("viewer"))):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return render_html(report.content)


@router.get("/{report_id}/export.html", response_class=HTMLResponse)
def report_html_export(report_id: int, db: Session = Depends(get_db),
                       _: User = Depends(require_role("viewer"))):
    return report_html(report_id, db, _)


@router.get("/{report_id}/export.csv")
def report_csv(report_id: int, db: Session = Depends(get_db),
               _: User = Depends(require_role("viewer"))):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    content = report.content
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["WattWise AI Energy Report", content.get("facility", "")])
    writer.writerow(["Period", content.get("period", "")])
    writer.writerow([])
    writer.writerow(["Daily Consumption"])
    writer.writerow(["date", "energy_kwh", "peak_kw", "load_factor_pct"])
    for c in content.get("consumption", []):
        writer.writerow([c["date"], c["energy_kwh"], c["peak_kw"], c["load_factor_pct"]])
    writer.writerow([])
    writer.writerow(["Anomalies"])
    writer.writerow(["severity", "type", "start", "deviation_pct", "description"])
    for a in content.get("anomalies", []):
        writer.writerow([a["severity"], a["type"], a["start"], a["deviation_pct"], a["description"]])
    writer.writerow([])
    writer.writerow(["Recommendations"])
    writer.writerow(["title", "category", "priority", "kwh_day", "cost_month", "confidence"])
    for r in content.get("recommendations", []):
        writer.writerow([r["title"], r["category"], r["priority"], r["energy_savings_kwh_day"],
                         r["cost_savings_per_month"], r["confidence"]])
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=report_{report_id}.csv"},
    )


@router.get("/{report_id}/export.xlsx")
def report_xlsx(report_id: int, db: Session = Depends(get_db),
                _: User = Depends(require_role("viewer"))):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    content = report.content
    try:
        from openpyxl import Workbook
    except ImportError:  # pragma: no cover
        raise HTTPException(status_code=500, detail="openpyxl not installed") from None
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ex = content.get("executive_summary", {})
    ws.append(["WattWise AI Energy Report", content.get("facility", "")])
    ws.append(["Period", content.get("period", "")])
    ws.append(["Total energy (kWh)", ex.get("total_energy_kwh")])
    ws.append(["Total cost", ex.get("total_cost")])
    ws.append(["Peak (kW)", ex.get("peak_kw")])
    ws.append(["Load factor (%)", ex.get("load_factor_pct")])
    ws2 = wb.create_sheet("Daily")
    ws2.append(["date", "energy_kwh", "peak_kw", "load_factor_pct"])
    for c in content.get("consumption", []):
        ws2.append([c["date"], c["energy_kwh"], c["peak_kw"], c["load_factor_pct"]])
    ws3 = wb.create_sheet("Recommendations")
    ws3.append(["title", "category", "priority", "kwh_day", "cost_month", "confidence"])
    for r in content.get("recommendations", []):
        ws3.append([r["title"], r["category"], r["priority"], r["energy_savings_kwh_day"],
                    r["cost_savings_per_month"], r["confidence"]])
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=report_{report_id}.xlsx"},
    )
