"""API integration tests (auth, energy, anomalies, forecast, copilot, savings, reports, upload)."""
import io

from conftest import auth


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_login_required(client):
    assert client.get("/api/energy/summary?facility_id=1").status_code == 401
    assert client.get("/api/facilities").status_code == 401


def test_login_wrong_password(client):
    res = client.post("/api/auth/login", json={"email": "admin@wattwise.ai", "password": "wrong"})
    assert res.status_code == 401


def test_login_and_me(client, token):
    res = client.get("/api/auth/me", headers=auth(token))
    assert res.status_code == 200
    assert res.json()["email"] == "admin@wattwise.ai"


def test_facilities_list(client, token, facility):
    res = client.get("/api/facilities", headers=auth(token))
    assert res.status_code == 200
    assert any(f["id"] == facility.id for f in res.json())


def test_energy_summary(client, token, facility):
    res = client.get(f"/api/energy/summary?facility_id={facility.id}", headers=auth(token))
    assert res.status_code == 200
    body = res.json()
    assert body["is_demo_data"] is True
    labels = [k["label"] for k in body["kpis"]]
    assert "Today's Consumption" in labels and "Current Demand" in labels
    assert body["data_points"] > 0


def test_energy_hourly_daily_heatmap(client, token, facility):
    fid = facility.id
    for path in [f"/api/energy/hourly?facility_id={fid}&days=7",
                 f"/api/energy/daily?facility_id={fid}&days=30",
                 f"/api/energy/heatmap?facility_id={fid}&days=35&metric=kwh",
                 f"/api/energy/load-profile?facility_id={fid}&days=14",
                 f"/api/energy/peak?facility_id={fid}&days=30",
                 f"/api/energy/base-load?facility_id={fid}&days=7",
                 f"/api/energy/correlation?facility_id={fid}&days=45",
                 f"/api/energy/intensity?facility_id={fid}&days=45"]:
        res = client.get(path, headers=auth(token))
        assert res.status_code == 200, path
        assert res.json() is not None


def test_energy_summary_has_expected_baseline(client, token, facility):
    res = client.get(f"/api/energy/summary?facility_id={facility.id}", headers=auth(token))
    body = res.json()
    today_kpi = [k for k in body["kpis"] if k["label"] == "Today's Consumption"][0]
    assert today_kpi["change_pct"] is not None  # vs expected computed


def test_anomalies_flow(client, token, facility):
    fid = facility.id
    res = client.get(f"/api/anomalies/counts?facility_id={fid}&days=45", headers=auth(token))
    counts = res.json()
    assert res.status_code == 200
    assert counts["total"] > 0
    assert "critical" in counts

    res = client.get(f"/api/anomalies?facility_id={fid}&days=45", headers=auth(token))
    anomalies = res.json()
    assert len(anomalies) == counts["total"]

    # severity filter
    res = client.get(f"/api/anomalies?facility_id={fid}&days=45&severity=critical", headers=auth(token))
    assert all(a["severity"] == "critical" for a in res.json())

    # status transition
    first = anomalies[0]
    res = client.post(f"/api/anomalies/{first['id']}/status?status=resolved", headers=auth(token))
    assert res.json()["status"] == "resolved"


def test_forecast_endpoints(client, token, facility):
    fid = facility.id
    for horizon in ("24h", "7d", "30d"):
        res = client.get(f"/api/forecast?facility_id={fid}&horizon={horizon}", headers=auth(token))
        assert res.status_code == 200
        body = res.json()
        assert len(body["points"]) > 0
        for p in body["points"]:
            assert p["lower_kwh"] <= p["predicted_kwh"] <= p["upper_kwh"]


def test_equipment_endpoints(client, token, facility):
    fid = facility.id
    res = client.get(f"/api/equipment?facility_id={fid}", headers=auth(token))
    equipment = res.json()
    assert len(equipment) >= 8
    res = client.get(f"/api/equipment/consumption?facility_id={fid}&days=14", headers=auth(token))
    assert res.status_code == 200
    assert len(res.json()["equipment"]) == len(equipment)
    res = client.get(f"/api/equipment/{equipment[0]['id']}/analysis?days=30", headers=auth(token))
    assert res.status_code == 200
    assert "hourly" in res.json()


def test_recommendations(client, token, facility):
    res = client.get(f"/api/recommendations?facility_id={facility.id}", headers=auth(token))
    recs = res.json()
    assert res.status_code == 200
    assert len(recs) >= 3
    for r in recs:
        assert r["est_energy_savings_kwh_day"] >= 0
        assert r["assumptions"], "every recommendation must state assumptions"
        assert 0 <= r["confidence"] <= 1


def test_savings_calculate(client, token, facility):
    res = client.post("/api/savings/calculate", headers=auth(token),
                      json={"facility_id": facility.id, "baseline_kwh_day": 500, "reduction_pct": 10})
    body = res.json()
    assert body["energy_savings_kwh_day"] == 50.0
    assert body["cost_savings_per_month"] == 50 * 8 * 30


def test_what_if(client, token, facility):
    res = client.post("/api/savings/what-if", headers=auth(token), json={
        "facility_id": facility.id,
        "hvac_runtime_reduction_pct": 20,
        "lighting_runtime_reduction_pct": 10,
    })
    body = res.json()
    assert res.status_code == 200
    assert body["savings"]["energy_kwh_day"] > 0
    assert body["optimized"]["peak_kw"] <= body["current"]["peak_kw"]
    assert body["optimized"]["energy_kwh_day"] < body["current"]["energy_kwh_day"]


def test_copilot_grounded_answer(client, token, facility):
    res = client.post("/api/copilot/chat", headers=auth(token), json={
        "message": "Which equipment consumes the most power?",
        "facility_id": facility.id,
    })
    body = res.json()
    assert res.status_code == 200
    assert body["session_id"] > 0
    tools = [t["tool"] for t in body["tool_calls"]]
    assert "get_equipment_consumption" in tools
    # Mock answers are grounded: they must contain a real equipment name
    assert "Machine" in body["reply"] or "HVAC" in body["reply"]


def test_copilot_savings_question(client, token, facility):
    res = client.post("/api/copilot/chat", headers=auth(token), json={
        "message": "How much can we save by reducing HVAC runtime?",
        "facility_id": facility.id,
    })
    body = res.json()
    tools = [t["tool"] for t in body["tool_calls"]]
    assert "calculate_savings" in tools


def test_reports_generate_and_export(client, token, facility):
    res = client.post("/api/reports/generate", headers=auth(token), json={
        "facility_id": facility.id, "period_days": 30, "title": "Test report",
    })
    assert res.status_code == 200
    report = res.json()
    assert report["content"]["executive_summary"]["total_energy_kwh"] > 0
    rid = report["id"]
    for fmt in ("csv", "xlsx", "html"):
        res = client.get(f"/api/reports/{rid}/export.{fmt}", headers=auth(token))
        assert res.status_code == 200, fmt
        assert len(res.content) > 0


def test_upload_csv(client, token, facility):
    csv_data = (
        "timestamp,energy_kwh,power_kw,temperature,occupancy,production\n"
        + "".join(
            f"2026-05-01 {h:02d}:00:00,{10 + h},{(10 + h)},30,50,120\n" for h in range(12))
    )
    res = client.post(
        f"/api/data/upload?facility_id={facility.id}",
        headers=auth(token),
        files={"file": ("upload_test.csv", io.BytesIO(csv_data.encode()), "text/csv")},
        data={"facility_id": str(facility.id), "run_analysis": "false"},
    )
    body = res.json()
    assert res.status_code == 200
    assert body["valid"] == 12
    assert body["inserted"] >= 12
    assert body["records_read"] == 12


def test_upload_rejects_bad_file(client, token, facility):
    res = client.post(
        f"/api/data/upload?facility_id={facility.id}",
        headers=auth(token),
        files={"file": ("evil.exe", io.BytesIO(b"MZ...."), "application/octet-stream")},
        data={"facility_id": str(facility.id)},
    )
    assert res.status_code == 400


def test_alerts(client, token, facility):
    res = client.get(f"/api/alerts?facility_id={facility.id}", headers=auth(token))
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_analysis_run_and_status(client, token, facility):
    res = client.post(f"/api/analysis/run?facility_id={facility.id}", headers=auth(token))
    assert res.status_code == 200
    res = client.get(f"/api/analysis/status?facility_id={facility.id}", headers=auth(token))
    assert res.status_code == 200


def test_role_enforcement(client, token):
    res = client.post("/api/facilities", headers=auth(token), json={
        "name": "x", "facility_type": "industrial"})
    # admin is allowed
    assert res.status_code == 200
