"""Comprehensive automated test suite for FuelWise AI Backend & ML Pipeline."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Ensure isolated test SQLite database before importing app
TEST_DB = Path(__file__).resolve().parent / "test_fuelwise.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["GOOGLE_MAPS_API_KEY"] = ""

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()


def _register_and_login(client: TestClient, email: str, name: str = "Test Rider") -> dict:
    res = client.post(
        "/auth/register",
        json={"full_name": name, "email": email, "password": "Password123!"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return {"headers": {"Authorization": f"Bearer {data['access_token']}"}, "user": data["user"]}


def test_health_and_seeded_catalog(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["google_maps_mode"] == "development_mode"

    cats = client.get("/vehicles/categories").json()
    assert {c["code"] for c in cats} == {
        "two_wheeler",
        "three_wheeler",
        "four_wheeler",
        "heavy_vehicle",
    }

    models = client.get("/vehicles/models", params={"q": "Activa"}).json()
    assert len(models) >= 1
    assert any("Activa" in m["model_name"] for m in models)

    companies = client.get("/fuel/companies").json()
    codes = {c["code"] for c in companies}
    assert {"bpcl", "nayara", "iocl", "hpcl", "reliance", "other"}.issubset(codes)


def test_auth_and_per_user_isolation(client: TestClient):
    u1 = _register_and_login(client, "user1@fuelwise.ai", "User One")
    u2 = _register_and_login(client, "user2@fuelwise.ai", "User Two")

    # Search Hyundai i20
    i20 = client.get("/vehicles/models", params={"q": "i20"}).json()[0]
    v_res = client.post(
        "/vehicles",
        headers=u1["headers"],
        json={
            "model_id": i20["id"],
            "nickname": "Daily i20",
            "manufacturing_year": 2022,
            "current_odometer_km": 18000,
            "available_fuel_qty": 5.0,
        },
    )
    assert v_res.status_code == 201, v_res.text
    vehicle_id = v_res.json()["id"]

    # User 2 must NOT be able to view or edit User 1's vehicle
    assert client.get(f"/vehicles/{vehicle_id}/health", headers=u2["headers"]).status_code == 404
    assert (
        client.put(f"/vehicles/{vehicle_id}", headers=u2["headers"], json={"nickname": "Hacked"}).status_code
        == 404
    )

    # Custom vehicle creation for User 2
    custom_res = client.post(
        "/vehicles",
        headers=u2["headers"],
        json={
            "custom_model": {
                "category_code": "heavy_vehicle",
                "subcategory": "Truck",
                "manufacturer": "CustomMotors",
                "model_name": "Hauler 4000",
                "engine_variant": "5.0L Diesel",
                "fuel_type": "diesel",
                "engine_capacity_cc": 5000,
                "claimed_mileage": 5.5,
                "tank_capacity": 250.0,
                "optimal_speed_kmh": 52.0,
                "max_safe_speed_kmh": 80.0,
            },
            "manufacturing_year": 2021,
            "current_odometer_km": 95000,
        },
    )
    assert custom_res.status_code == 201
    assert custom_res.json()["model"]["is_custom"] is True


def test_full_tank_mileage_and_repair_health_workflow(client: TestClient):
    u = _register_and_login(client, "scooter@fuelwise.ai", "Scooter Owner")
    activa = client.get("/vehicles/models", params={"q": "Activa"}).json()[0]
    bpcl = next(c for c in client.get("/fuel/companies").json() if c["code"] == "bpcl")

    v = client.post(
        "/vehicles",
        headers=u["headers"],
        json={
            "model_id": activa["id"],
            "manufacturing_year": 2021,
            "current_odometer_km": 10000,
            "preferred_fuel_company_id": bpcl["id"],
        },
    ).json()
    vid = v["id"]

    # Initially available_fuel_qty must be None (not invented!)
    assert v["available_fuel_qty"] is None

    # 1st full-tank refuel at 10,000 km
    r1 = client.post(
        "/fuel/refuel",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "company_id": bpcl["id"],
            "fuel_type": "petrol",
            "quantity": 4.5,
            "price_per_unit": 102.0,
            "odometer_km": 10000,
            "is_full_tank": True,
        },
    )
    assert r1.status_code == 201
    assert r1.json()["full_tank_mileage_calculated"] is None

    # 2nd consecutive full-tank refuel at 10,450 km with 10.0 L -> 450 / 10 = 45.0 km/l
    r2 = client.post(
        "/fuel/refuel",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "company_id": bpcl["id"],
            "fuel_type": "petrol",
            "quantity": 10.0,
            "price_per_unit": 102.0,
            "odometer_km": 10450,
            "is_full_tank": True,
        },
    )
    assert r2.status_code == 201
    ft = r2.json()["full_tank_mileage_calculated"]
    assert ft is not None
    assert ft["calculated_mileage"] == 45.0

    # Maintenance log
    m_res = client.post(
        f"/vehicles/{vid}/maintenance",
        headers=u["headers"],
        json={
            "service_type": "oil_change",
            "service_date": "2026-11-01",
            "odometer_km": 10460,
            "cost": 650.0,
        },
    )
    assert m_res.status_code == 201

    # Accident repair before/after mileage comparison (45 -> 38 km/l)
    rep_res = client.post(
        f"/vehicles/{vid}/repair",
        headers=u["headers"],
        json={
            "repair_category": "accident_repair",
            "incident_date": "2026-11-15",
            "repair_date": "2026-11-20",
            "odometer_km": 10500,
            "is_accident_related": True,
            "damage_severity": "moderate",
            "mileage_before_repair": 45.0,
            "mileage_after_repair": 38.0,
            "description": "Front fork and body panel repair after minor collision",
        },
    )
    assert rep_res.status_code == 201
    assert rep_res.json()["comparison"]["change"] == -7.0

    health_res = client.get(f"/vehicles/{vid}/health", headers=u["headers"])
    assert health_res.status_code == 200
    h_data = health_res.json()
    assert h_data["has_accident_history"] is True
    assert len(h_data["repair_comparisons"]) == 1


def test_fuel_density_scientific_checks(client: TestClient):
    u = _register_and_login(client, "density@fuelwise.ai")
    specs = client.get("/fuel/specifications", params={"fuel_type": "petrol"}).json()
    assert "density" in specs["scientific_note"].lower()
    assert len(specs["specifications"]) >= 5
    first_spec = specs["specifications"][0]
    assert first_spec["measured_density_kg_m3"] is None
    assert first_spec["density_status"] == "published_range_only_missing_measured"

    # Submit user measured density
    d_res = client.post(
        "/fuel/density",
        headers=u["headers"],
        json={
            "company_id": first_spec["company_id"],
            "grade_id": first_spec["grade_id"],
            "measured_density_kg_m3": 748.5,
            "reference_temp_c": 15.0,
        },
    )
    assert d_res.status_code == 201
    assert d_res.json()["within_published_spec"] is True


def test_speed_prediction_journey_feasibility_and_routes(client: TestClient):
    u = _register_and_login(client, "journey@fuelwise.ai")
    i20 = client.get("/vehicles/models", params={"q": "i20"}).json()[0]
    v = client.post(
        "/vehicles",
        headers=u["headers"],
        json={
            "model_id": i20["id"],
            "manufacturing_year": 2023,
            "current_odometer_km": 12000,
            "user_known_mileage": 15.0,
            "available_fuel_qty": 5.0,
        },
    ).json()
    vid = v["id"]

    # Speed efficiency comparison: 50 vs 80 km/h
    sp_res = client.post(
        "/predict/speed-efficiency",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "expected_speed_kmh": 50.0,
            "comparison_speed_kmh": 80.0,
            "available_fuel_qty": 5.0,
            "journey_distance_km": 180.0,
            "fuel_price_per_unit": 103.0,
        },
    )
    assert sp_res.status_code == 200
    sp_data = sp_res.json()
    assert len(sp_data["speed_curve"]) >= 5
    assert sp_data["comparison"] is not None

    # Journey feasibility: Insufficient fuel (180 km with 5 L)
    j_insuff = client.post(
        "/journey/feasibility",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "origin_name": "Bengaluru",
            "destination_name": "Mysuru",
            "distance_km": 180.0,
            "available_fuel_qty": 5.0,
            "safety_reserve_pct": 15.0,
            "fuel_price_per_unit": 103.0,
        },
    )
    assert j_insuff.status_code == 200
    jd = j_insuff.json()
    assert jd["feasibility_status"] == "INSUFFICIENT_FUEL"
    assert jd["additional_fuel_required"] > 0
    assert len(jd["intermediate_stations"]) >= 1

    # Journey feasibility: Sufficient fuel (180 km with 30 L)
    j_suff = client.post(
        "/journey/feasibility",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "origin_name": "Bengaluru",
            "destination_name": "Mysuru",
            "distance_km": 180.0,
            "available_fuel_qty": 30.0,
            "safety_reserve_pct": 15.0,
        },
    )
    assert j_suff.status_code == 200
    assert j_suff.json()["feasibility_status"] == "SUFFICIENT_FUEL"

    # Round-trip planner
    rt = client.post(
        "/journey/round-trip",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "origin_name": "Bengaluru",
            "destination_name": "Mysuru",
            "distance_km": 150.0,
            "available_fuel_qty": 25.0,
        },
    )
    assert rt.status_code == 200
    assert rt.json()["total_distance_km"] == 300.0

    # 3 Route Optimization (Fastest, Fuel Saver, Balanced)
    ro = client.post(
        "/routes/optimize",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "origin_name": "Bengaluru",
            "destination_name": "Mysuru",
            "available_fuel_qty": 25.0,
            "fuel_price_per_unit": 103.0,
        },
    )
    assert ro.status_code == 200
    ro_data = ro.json()
    assert ro_data["is_live_traffic"] is False
    assert len(ro_data["routes"]) == 3
    labels = {r["route_key"] for r in ro_data["routes"]}
    assert labels == {"fastest", "fuel_saver", "balanced"}


def test_trips_feedback_and_analytics(client: TestClient):
    u = _register_and_login(client, "analytics@fuelwise.ai")
    swift = client.get("/vehicles/models", params={"q": "Swift"}).json()[0]
    v = client.post(
        "/vehicles",
        headers=u["headers"],
        json={
            "model_id": swift["id"],
            "manufacturing_year": 2024,
            "current_odometer_km": 5000,
            "available_fuel_qty": 20.0,
        },
    ).json()
    vid = v["id"]

    t_res = client.post(
        "/trips",
        headers=u["headers"],
        json={
            "user_vehicle_id": vid,
            "origin_name": "Pune",
            "destination_name": "Mumbai",
            "distance_km": 150.0,
            "expected_speed_kmh": 65.0,
            "traffic_level": "moderate",
            "predicted_mileage": 20.0,
            "predicted_fuel_required": 7.5,
            "predicted_cost": 780.0,
            "feasibility_status": "SUFFICIENT_FUEL",
            "selected_route_type": "fuel_saver",
            "is_saved_route": True,
        },
    )
    assert t_res.status_code == 201
    trip_id = t_res.json()["id"]

    fb_res = client.post(
        "/trips/feedback",
        headers=u["headers"],
        json={
            "trip_id": trip_id,
            "actual_fuel_consumed": 7.8,
            "actual_distance_km": 150.0,
            "actual_remaining_fuel": 12.2,
            "average_speed_kmh": 62.0,
            "traffic_condition": "moderate",
            "accuracy_rating": 5,
        },
    )
    assert fb_res.status_code == 201
    assert fb_res.json()["validated_for_personal_calibration"] is True

    dash = client.get("/analytics/dashboard", headers=u["headers"])
    assert dash.status_code == 200
    assert dash.json()["has_vehicle"] is True

    fc = client.get("/analytics/fuel-consumption", headers=u["headers"])
    assert fc.status_code == 200
    assert len(fc.json()["predicted_vs_actual"]) == 1

    mh = client.get("/analytics/mileage-history", headers=u["headers"], params={"vehicle_id": vid})
    assert mh.status_code == 200
    assert len(mh.json()["speed_vs_mileage_curve"]) >= 5


def test_indian_vehicle_catalogue_and_multi_vehicle_workflow(client: TestClient):
    u = _register_and_login(client, "catalogue@fuelwise.ai", "Catalogue Tester")

    # 1. Categories with model counts
    cats = client.get("/catalogue/categories").json()
    assert {c["code"] for c in cats} == {"two_wheeler", "three_wheeler", "four_wheeler", "heavy_vehicle"}
    assert all(c["model_count"] >= 5 for c in cats)

    # 2. Progressive search & autocomplete suggestions (e.g. Nexon, Pulsar, Ather, Volvo)
    s_nexon = client.get("/catalogue/search", params={"q": "Nexon", "page": 1, "limit": 5}).json()
    assert s_nexon["total"] >= 2  # Nexon + Nexon EV
    assert any("Nexon EV" in item["model_name"] for item in s_nexon["items"])
    assert len(s_nexon["suggestions"]) >= 1

    # 3. Fuel-type filter (EV)
    s_ev = client.get("/catalogue/search", params={"fuel_type": "ev"}).json()
    assert s_ev["total"] >= 5

    # 4. 6-step guided hierarchy: Category -> Manufacturer -> Model -> Year -> Variant -> Register
    mfgs = client.get("/catalogue/manufacturers", params={"category_code": "two_wheeler"}).json()
    re_mfg = next(m for m in mfgs if m["name"] == "Royal Enfield")

    models = client.get(
        "/catalogue/models",
        params={"category_code": "two_wheeler", "manufacturer_id": re_mfg["id"]},
    ).json()
    classic = next(m for m in models if m["model_name"] == "Classic 350")

    years = client.get(f"/catalogue/models/{classic['catalogue_model_id']}/years").json()["years"]
    assert 2024 in years

    vars_res = client.get(
        f"/catalogue/models/{classic['catalogue_model_id']}/variants",
        params={"year": 2024},
    ).json()
    variant = vars_res["variants"][0]
    assert variant["fuel_type"] == "petrol"
    assert variant["verification_status"] == "verified"

    reg1 = client.post(
        "/vehicles/from-catalogue",
        headers=u["headers"],
        json={
            "catalogue_variant_id": variant["id"],
            "nickname": "Highway Bullet",
            "current_odometer_km": 4200,
            "set_as_default": True,
        },
    )
    assert reg1.status_code == 201, reg1.text
    v1_id = reg1.json()["id"]
    assert reg1.json()["is_default"] is True

    # 5. Register second vehicle (EV) and verify predictions + default switching
    nexon_ev_item = next(i for i in s_nexon["items"] if i["model_name"] == "Nexon EV")
    ev_var = client.get(
        f"/catalogue/models/{nexon_ev_item['catalogue_model_id']}/variants",
        params={"year": 2024},
    ).json()["variants"][0]
    reg2 = client.post(
        "/vehicles/from-catalogue",
        headers=u["headers"],
        json={
            "catalogue_variant_id": ev_var["id"],
            "current_odometer_km": 1200,
            "available_fuel_qty": 30.0,
        },
    )
    assert reg2.status_code == 201
    v2_id = reg2.json()["id"]

    # Predict range on EV
    ev_range = client.post(
        "/predict/range",
        headers=u["headers"],
        json={"user_vehicle_id": v2_id, "available_fuel_qty": 30.0},
    )
    assert ev_range.status_code == 200
    assert ev_range.json()["fuel_unit"] == "kWh"

    # Switch default vehicle to v2
    sw = client.post(f"/vehicles/{v2_id}/set-default", headers=u["headers"])
    assert sw.status_code == 200
    assert sw.json()["is_default"] is True

    dash = client.get("/analytics/dashboard", headers=u["headers"]).json()
    assert dash["selected_vehicle"]["id"] == v2_id

    # 6. Admin expandable catalogue endpoint
    adm = client.post(
        "/catalogue/admin/models",
        headers=u["headers"],
        json={
            "category_code": "four_wheeler",
            "manufacturer": "BYD",
            "model_name": "Atto 3",
            "subcategory": "Electric Car",
            "model_years": [2024, 2025],
            "variant_name": "Dynamic 49.92 kWh",
            "fuel_type": "ev",
            "engine_or_motor_capacity": "150 kW PMSM",
            "engine_capacity_cc": 1500,
            "motor_power_kw": 150.0,
            "transmission": "Single-Speed Automatic",
            "tank_or_battery_capacity": 49.92,
            "capacity_unit": "kWh",
            "claimed_mileage": 9.3,
        },
    )
    assert adm.status_code == 201
    byd_search = client.get("/catalogue/search", params={"q": "Atto 3"}).json()
    assert byd_search["total"] == 1


def test_autocomplete_distance_and_fuel_prices(client: TestClient):
    u = _register_and_login(client, "prices@fuelwise.ai", "Price Tester")

    # Location autocomplete
    ac = client.get("/locations/autocomplete", params={"q": "Beng"}).json()
    assert ac["is_live"] is False
    assert any("Bengaluru" in p["description"] for p in ac["predictions"])

    # Road distance calculation
    dist = client.get("/routes/distance", params={"origin": "Bengaluru", "destination": "Mysuru"}).json()
    assert dist["distance_km"] > 100
    assert dist["is_live_distance"] is False

    # Seeded sample reference fuel prices
    prices = client.get("/fuel/prices", params={"fuel_type": "petrol"}).json()
    assert len(prices["prices"]) >= 4
    assert any(p["is_sample_reference"] is True for p in prices["prices"])

    # User-entered retail price update
    bpcl = next(c for c in client.get("/fuel/companies").json() if c["code"] == "bpcl")
    up = client.post(
        "/fuel/prices",
        headers=u["headers"],
        json={
            "company_id": bpcl["id"],
            "fuel_type": "petrol",
            "grade_name": "Regular Petrol (MS)",
            "city": "Mysuru",
            "price_per_unit": 103.40,
        },
    )
    assert up.status_code == 201
    mys = client.get("/fuel/prices", params={"fuel_type": "petrol", "city": "Mysuru"}).json()
    assert mys["prices"][0]["price_per_unit"] == 103.40
    assert mys["prices"][0]["is_sample_reference"] is False


