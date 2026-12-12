"""Trips, Prediction Feedback & Vehicle/Fuel Analytics Dashboard Endpoints."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import (
    FuelCompany,
    FuelConsumptionRecord,
    MaintenanceRecord,
    MileageRecord,
    PredictionFeedback,
    RefuellingRecord,
    RepairRecord,
    Trip,
    User,
    UserVehicle,
    VehicleModel,
)
from ..schemas import TripCreate, TripFeedbackCreate
from ..security import get_current_user
from ..services.vehicle_intelligence import (
    compute_vehicle_health_metrics,
    get_fuel_unit,
    get_predictor,
    refresh_vehicle_mileage_profile,
)

router = APIRouter(tags=["Trips, Feedback & Analytics"])


@router.post("/trips", status_code=status.HTTP_201_CREATED)
def create_trip(
    payload: TripCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = (
        db.query(UserVehicle)
        .filter(UserVehicle.id == payload.user_vehicle_id, UserVehicle.user_id == current_user.id)
        .first()
    )
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")

    trip = Trip(
        user_id=current_user.id,
        user_vehicle_id=vehicle.id,
        origin_name=payload.origin_name,
        origin_lat=payload.origin_lat,
        origin_lng=payload.origin_lng,
        destination_name=payload.destination_name,
        destination_lat=payload.destination_lat,
        destination_lng=payload.destination_lng,
        is_round_trip=payload.is_round_trip,
        distance_km=payload.distance_km,
        expected_speed_kmh=payload.expected_speed_kmh,
        traffic_level=payload.traffic_level,
        predicted_mileage=payload.predicted_mileage,
        predicted_fuel_required=payload.predicted_fuel_required,
        predicted_cost=payload.predicted_cost,
        feasibility_status=payload.feasibility_status,
        selected_route_type=payload.selected_route_type,
        is_saved_route=payload.is_saved_route,
    )
    db.add(trip)
    db.commit()
    db.refresh(trip)
    return {
        "id": trip.id,
        "origin_name": trip.origin_name,
        "destination_name": trip.destination_name,
        "distance_km": trip.distance_km,
        "predicted_fuel_required": trip.predicted_fuel_required,
        "trip_date": trip.trip_date.isoformat(),
    }


@router.get("/trips/history")
def trip_history(
    vehicle_id: Optional[int] = Query(default=None),
    saved_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Trip).filter(Trip.user_id == current_user.id)
    if vehicle_id is not None:
        q = q.filter(Trip.user_vehicle_id == vehicle_id)
    if saved_only:
        q = q.filter(Trip.is_saved_route.is_(True))
    trips = q.order_by(Trip.trip_date.desc(), Trip.id.desc()).all()

    feedbacks = {
        fb.trip_id: fb
        for fb in db.query(PredictionFeedback).filter(PredictionFeedback.user_id == current_user.id).all()
    }
    return [
        {
            "id": t.id,
            "user_vehicle_id": t.user_vehicle_id,
            "origin_name": t.origin_name,
            "destination_name": t.destination_name,
            "is_round_trip": t.is_round_trip,
            "distance_km": t.distance_km,
            "expected_speed_kmh": t.expected_speed_kmh,
            "traffic_level": t.traffic_level,
            "predicted_mileage": t.predicted_mileage,
            "predicted_fuel_required": t.predicted_fuel_required,
            "predicted_cost": t.predicted_cost,
            "feasibility_status": t.feasibility_status,
            "selected_route_type": t.selected_route_type,
            "is_saved_route": t.is_saved_route,
            "trip_date": t.trip_date.isoformat(),
            "feedback": (
                {
                    "actual_fuel_consumed": feedbacks[t.id].actual_fuel_consumed,
                    "actual_distance_km": feedbacks[t.id].actual_distance_km,
                    "accuracy_rating": feedbacks[t.id].accuracy_rating,
                    "is_cleaned_for_training": feedbacks[t.id].is_cleaned_for_training,
                }
                if t.id in feedbacks
                else None
            ),
        }
        for t in trips
    ]


@router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trip(
    trip_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    trip = db.query(Trip).filter(Trip.id == trip_id, Trip.user_id == current_user.id).first()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found.")
    db.delete(trip)
    db.commit()
    return None


@router.post("/trips/feedback", status_code=status.HTTP_201_CREATED)
def submit_trip_feedback(
    payload: TripFeedbackCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    trip = db.query(Trip).filter(Trip.id == payload.trip_id, Trip.user_id == current_user.id).first()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found.")
    vehicle = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category))
        .filter(UserVehicle.id == trip.user_vehicle_id, UserVehicle.user_id == current_user.id)
        .first()
    )
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")

    observed_mileage = round(payload.actual_distance_km / payload.actual_fuel_consumed, 2)
    # Data validation & cleaning before letting feedback adjust vehicle profile
    claimed = vehicle.model.claimed_mileage
    is_valid_observation = (0.3 * claimed) <= observed_mileage <= (1.6 * claimed)

    fb = PredictionFeedback(
        user_id=current_user.id,
        trip_id=trip.id,
        user_vehicle_id=vehicle.id,
        predicted_fuel_consumed=trip.predicted_fuel_required,
        actual_fuel_consumed=payload.actual_fuel_consumed,
        actual_distance_km=payload.actual_distance_km,
        actual_remaining_fuel=payload.actual_remaining_fuel,
        average_speed_kmh=payload.average_speed_kmh,
        traffic_condition=payload.traffic_condition,
        accuracy_rating=payload.accuracy_rating,
        comments=payload.comments,
        is_cleaned_for_training=is_valid_observation,
    )
    db.add(fb)

    db.add(
        FuelConsumptionRecord(
            user_id=current_user.id,
            user_vehicle_id=vehicle.id,
            trip_id=trip.id,
            actual_distance_km=payload.actual_distance_km,
            actual_fuel_consumed=payload.actual_fuel_consumed,
            actual_mileage=observed_mileage,
            average_speed_kmh=payload.average_speed_kmh,
            traffic_condition=payload.traffic_condition,
            is_validated=is_valid_observation,
        )
    )

    if is_valid_observation:
        db.add(
            MileageRecord(
                user_vehicle_id=vehicle.id,
                recorded_date=trip.trip_date.date(),
                odometer_km=vehicle.current_odometer_km + payload.actual_distance_km,
                distance_delta_km=payload.actual_distance_km,
                fuel_consumed_qty=payload.actual_fuel_consumed,
                calculated_mileage=observed_mileage,
                calculation_method="trip_feedback",
                is_verified=True,
                notes=f"Validated post-trip observation ({trip.origin_name} -> {trip.destination_name})",
            )
        )
        vehicle.current_odometer_km += payload.actual_distance_km
        if payload.actual_remaining_fuel is not None:
            vehicle.available_fuel_qty = payload.actual_remaining_fuel
        db.flush()
        refresh_vehicle_mileage_profile(db, vehicle)

    db.commit()
    error_pct = round(
        ((payload.actual_fuel_consumed - trip.predicted_fuel_required) / max(0.01, trip.predicted_fuel_required)) * 100.0,
        1,
    )
    return {
        "feedback_id": fb.id,
        "predicted_fuel_consumed": trip.predicted_fuel_required,
        "actual_fuel_consumed": payload.actual_fuel_consumed,
        "observed_mileage": observed_mileage,
        "prediction_error_pct": error_pct,
        "validated_for_personal_calibration": is_valid_observation,
        "note": (
            "Validated observation applied to your personalized vehicle profile (shared production model remains isolated until batch review)."
            if is_valid_observation
            else "Observation saved for review, but flagged as an outlier relative to vehicle specifications so it was excluded from automatic calibration."
        ),
    }


@router.get("/analytics/dashboard")
def analytics_dashboard(
    vehicle_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicles = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category))
        .filter(UserVehicle.user_id == current_user.id)
        .order_by(UserVehicle.is_default.desc(), UserVehicle.is_active.desc(), UserVehicle.id.desc())
        .all()
    )

    selected: Optional[UserVehicle] = None
    if vehicles:
        if vehicle_id is not None:
            selected = next((v for v in vehicles if v.id == vehicle_id), None)
        if selected is None:
            selected = vehicles[0]

    if not selected:
        return {
            "has_vehicle": False,
            "selected_vehicle": None,
            "recent_trip": None,
            "last_refuel": None,
            "message": "No vehicle registered yet. Add your vehicle to start tracking personalized mileage and range.",
        }

    health = compute_vehicle_health_metrics(db, selected)
    recent_trip = (
        db.query(Trip)
        .filter(Trip.user_id == current_user.id, Trip.user_vehicle_id == selected.id)
        .order_by(Trip.trip_date.desc(), Trip.id.desc())
        .first()
    )
    last_refuel = (
        db.query(RefuellingRecord)
        .filter(RefuellingRecord.user_id == current_user.id, RefuellingRecord.user_vehicle_id == selected.id)
        .order_by(RefuellingRecord.refuel_date.desc(), RefuellingRecord.id.desc())
        .first()
    )

    est_mileage = selected.personalized_mileage
    est_range = (
        round(selected.available_fuel_qty * est_mileage, 1)
        if (selected.available_fuel_qty is not None and est_mileage is not None)
        else None
    )

    company_name = None
    if last_refuel:
        comp = db.get(FuelCompany, last_refuel.company_id)
        company_name = comp.short_name if comp else None

    measured_hist = health.get("measured_history", [])
    user_measured_avg = round(sum(measured_hist) / len(measured_hist), 2) if measured_hist else None

    return {
        "has_vehicle": True,
        "selected_vehicle": {
            "id": selected.id,
            "name": f"{selected.model.manufacturer} {selected.model.model_name}",
            "nickname": selected.nickname,
            "category_code": selected.model.category.code,
            "fuel_type": selected.model.fuel_type,
            "fuel_unit": get_fuel_unit(selected.model.fuel_type),
            "mileage_unit": selected.model.mileage_unit,
            "claimed_mileage": selected.model.claimed_mileage,
            "user_known_mileage": selected.user_known_mileage,
            "user_measured_mileage": user_measured_avg,
            "current_estimated_mileage": est_mileage,
            "mileage_source": selected.mileage_source,
            "available_fuel_qty": selected.available_fuel_qty,
            "estimated_driving_range_km": est_range,
            "health_score": health["health_score"],
            "condition_status": health["condition_status"],
            "odometer_km": selected.current_odometer_km,
            "is_default": selected.is_default,
            "transmission": selected.model.transmission,
            "verification_status": selected.model.verification_status,
        },
        "recent_trip": (
            {
                "id": recent_trip.id,
                "origin_name": recent_trip.origin_name,
                "destination_name": recent_trip.destination_name,
                "distance_km": recent_trip.distance_km,
                "predicted_fuel_required": recent_trip.predicted_fuel_required,
                "trip_date": recent_trip.trip_date.isoformat(),
            }
            if recent_trip
            else None
        ),
        "last_refuel": (
            {
                "id": last_refuel.id,
                "company_name": company_name,
                "quantity": last_refuel.quantity,
                "unit": last_refuel.unit,
                "total_cost": last_refuel.total_cost,
                "refuel_date": last_refuel.refuel_date.isoformat(),
            }
            if last_refuel
            else None
        ),
    }


@router.get("/analytics/fuel-consumption")
def analytics_fuel_consumption(
    vehicle_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    refuels_q = db.query(RefuellingRecord).filter(RefuellingRecord.user_id == current_user.id)
    trips_q = db.query(Trip).filter(Trip.user_id == current_user.id)
    fb_q = db.query(PredictionFeedback).filter(PredictionFeedback.user_id == current_user.id)
    if vehicle_id is not None:
        refuels_q = refuels_q.filter(RefuellingRecord.user_vehicle_id == vehicle_id)
        trips_q = trips_q.filter(Trip.user_vehicle_id == vehicle_id)
        fb_q = fb_q.filter(PredictionFeedback.user_vehicle_id == vehicle_id)

    refuels = refuels_q.order_by(RefuellingRecord.refuel_date.asc()).all()
    trips = trips_q.order_by(Trip.trip_date.asc()).all()
    feedbacks = fb_q.order_by(PredictionFeedback.created_at.asc()).all()
    companies = {c.id: c.short_name for c in db.query(FuelCompany).all()}

    monthly_distance: dict[str, float] = defaultdict(float)
    for t in trips:
        key = t.trip_date.strftime("%Y-%m")
        monthly_distance[key] += t.distance_km

    company_breakdown: dict[str, dict] = {}
    for r in refuels:
        cname = companies.get(r.company_id, "Other")
        if cname not in company_breakdown:
            company_breakdown[cname] = {"company": cname, "refuel_count": 0, "total_qty": 0.0, "total_spent": 0.0}
        company_breakdown[cname]["refuel_count"] += 1
        company_breakdown[cname]["total_qty"] = round(company_breakdown[cname]["total_qty"] + r.quantity, 2)
        company_breakdown[cname]["total_spent"] = round(company_breakdown[cname]["total_spent"] + (r.total_cost or 0.0), 2)

    return {
        "fuel_expense_history": [
            {
                "date": r.refuel_date.date().isoformat(),
                "quantity": r.quantity,
                "unit": r.unit,
                "total_cost": r.total_cost,
                "company": companies.get(r.company_id, "Other"),
            }
            for r in refuels
        ],
        "predicted_vs_actual": [
            {
                "trip_id": fb.trip_id,
                "predicted_fuel": fb.predicted_fuel_consumed,
                "actual_fuel": fb.actual_fuel_consumed,
                "actual_mileage": round(fb.actual_distance_km / fb.actual_fuel_consumed, 2),
                "date": fb.created_at.date().isoformat(),
            }
            for fb in feedbacks
        ],
        "monthly_travel_distance": [
            {"month": k, "distance_km": round(v, 1)} for k, v in sorted(monthly_distance.items())
        ],
        "fuel_company_records": list(company_breakdown.values()),
    }


@router.get("/analytics/mileage-history")
def analytics_mileage_history(
    vehicle_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category))
        .filter(UserVehicle.id == vehicle_id, UserVehicle.user_id == current_user.id)
        .first()
    )
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")

    mileage_rows = (
        db.query(MileageRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MileageRecord.recorded_date.asc(), MileageRecord.id.asc())
        .all()
    )
    repairs = (
        db.query(RepairRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(RepairRecord.incident_date.asc())
        .all()
    )
    maintenance = (
        db.query(MaintenanceRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MaintenanceRecord.service_date.asc())
        .all()
    )

    predictor = get_predictor()
    health = compute_vehicle_health_metrics(db, vehicle)
    speed_curve = predictor.predict_speed_efficiency(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
        max_safe_speed_kmh=vehicle.model.max_safe_speed_kmh,
        kerb_weight_kg=vehicle.model.kerb_weight_kg,
        health_score=health["health_score"],
        speed_kmh=vehicle.model.optimal_speed_kmh,
        personalized_base_mileage=vehicle.personalized_mileage or vehicle.model.claimed_mileage,
    )["speed_curve"]

    return {
        "vehicle_id": vehicle.id,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "claimed_mileage": vehicle.model.claimed_mileage,
        "current_personalized_mileage": vehicle.personalized_mileage,
        "mileage_unit": vehicle.model.mileage_unit,
        "mileage_history": [
            {
                "date": m.recorded_date.isoformat(),
                "odometer_km": m.odometer_km,
                "calculated_mileage": m.calculated_mileage,
                "method": m.calculation_method,
                "is_verified": m.is_verified,
            }
            for m in mileage_rows
        ],
        "speed_vs_mileage_curve": speed_curve,
        "before_after_repairs": [
            {
                "repair_category": r.repair_category,
                "incident_date": r.incident_date.isoformat(),
                "mileage_before": r.mileage_before_repair,
                "mileage_after": r.mileage_after_repair,
                "is_accident_related": r.is_accident_related,
            }
            for r in repairs
            if r.mileage_before_repair or r.mileage_after_repair
        ],
        "maintenance_timeline": [
            {
                "service_type": m.service_type,
                "service_date": m.service_date.isoformat(),
                "odometer_km": m.odometer_km,
                "cost": m.cost,
            }
            for m in maintenance
        ],
    }
