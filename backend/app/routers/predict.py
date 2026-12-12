"""AI/ML Fuel Mileage, Range, Speed-Efficiency, Traffic Consumption & Condition Endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import FuelSpecification, User, UserVehicle, VehicleModel
from ..schemas import (
    ConsumptionPredictRequest,
    MileagePredictRequest,
    RangePredictRequest,
    SpeedEfficiencyRequest,
    VehicleConditionPredictRequest,
)
from ..security import get_current_user
from ..services.vehicle_intelligence import (
    compute_vehicle_health_metrics,
    get_fuel_unit,
    get_predictor,
    refresh_vehicle_mileage_profile,
)

router = APIRouter(prefix="/predict", tags=["AI/ML Predictions"])


def _get_vehicle(db: Session, vehicle_id: int, user_id: int) -> UserVehicle:
    v = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category))
        .filter(UserVehicle.id == vehicle_id, UserVehicle.user_id == user_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    return v


@router.get("/model-metrics")
def get_model_metrics():
    predictor = get_predictor()
    return predictor.get_evaluation_report()


@router.post("/mileage")
def predict_mileage(
    payload: MileagePredictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)

    density = payload.measured_density_kg_m3
    if density is None and payload.fuel_company_id and payload.fuel_grade_id:
        spec = (
            db.query(FuelSpecification)
            .filter_by(company_id=payload.fuel_company_id, grade_id=payload.fuel_grade_id)
            .order_by(FuelSpecification.is_measured_by_user.desc(), FuelSpecification.id.desc())
            .first()
        )
        if spec:
            density = spec.measured_density_kg_m3

    result = refresh_vehicle_mileage_profile(db, vehicle, measured_density_kg_m3=density)
    db.commit()
    return {
        "user_vehicle_id": vehicle.id,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "fuel_type": vehicle.model.fuel_type,
        "mileage_unit": vehicle.model.mileage_unit,
        "claimed_mileage": result["claimed_mileage"],
        "ml_raw_mileage": result["ml_raw_mileage"],
        "predicted_mileage": result["predicted_mileage"],
        "uncertainty_pct": result["uncertainty_pct"],
        "range_low_mileage": result["range_low_mileage"],
        "range_high_mileage": result["range_high_mileage"],
        "prediction_source": result["prediction_source"],
        "missing_features": result["missing_features"],
        "health_score": result["health"]["health_score"],
        "condition_status": result["health"]["condition_status"],
    }


@router.post("/range")
def predict_range(
    payload: RangePredictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle, measured_density_kg_m3=payload.measured_density_kg_m3)
    predictor = get_predictor()

    speed = payload.expected_speed_kmh or vehicle.model.optimal_speed_kmh
    traffic_res = predictor.predict_traffic_consumption(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
        vehicle_age_years=profile["health"]["age_years"],
        health_score=profile["health"]["health_score"],
        speed_kmh=speed,
        traffic_level=payload.traffic_level,
        road_type=payload.road_type,
        personalized_base_mileage=profile["predicted_mileage"],
    )

    eff_mileage = traffic_res["effective_mileage"]
    est_range = round(payload.available_fuel_qty * eff_mileage, 1)
    u = profile["uncertainty_pct"] / 100.0
    fuel_unit = get_fuel_unit(vehicle.model.fuel_type)

    db.commit()
    return {
        "user_vehicle_id": vehicle.id,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "fuel_type": vehicle.model.fuel_type,
        "fuel_unit": fuel_unit,
        "mileage_unit": vehicle.model.mileage_unit,
        "available_fuel": payload.available_fuel_qty,
        "estimated_mileage": eff_mileage,
        "estimated_range_km": est_range,
        "range_min_km": round(est_range * (1.0 - u), 1),
        "range_max_km": round(est_range * (1.0 + u), 1),
        "uncertainty_pct": profile["uncertainty_pct"],
        "prediction_source": profile["prediction_source"],
        "missing_features": profile["missing_features"],
        "expected_speed_kmh": speed,
        "traffic_level": payload.traffic_level,
        "road_type": payload.road_type,
    }


@router.post("/speed-efficiency")
def predict_speed_efficiency(
    payload: SpeedEfficiencyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    predictor = get_predictor()

    primary = predictor.predict_speed_efficiency(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
        max_safe_speed_kmh=vehicle.model.max_safe_speed_kmh,
        kerb_weight_kg=vehicle.model.kerb_weight_kg,
        health_score=profile["health"]["health_score"],
        speed_kmh=payload.expected_speed_kmh,
        load_factor=payload.load_factor,
        personalized_base_mileage=profile["predicted_mileage"],
        road_speed_limit_kmh=payload.road_speed_limit_kmh,
    )

    avail = payload.available_fuel_qty if payload.available_fuel_qty is not None else vehicle.available_fuel_qty
    fuel_unit = get_fuel_unit(vehicle.model.fuel_type)

    def _build_metrics(speed_kmh: float, mileage: float) -> dict:
        out: dict = {
            "speed_kmh": speed_kmh,
            "estimated_mileage": mileage,
            "mileage_unit": vehicle.model.mileage_unit,
        }
        if avail is not None:
            out["total_driving_range_km"] = round(avail * mileage, 1)
        if payload.journey_distance_km is not None:
            fuel_needed = round(payload.journey_distance_km / mileage, 2)
            out["fuel_consumption_qty"] = fuel_needed
            out["fuel_unit"] = fuel_unit
            out["estimated_journey_time_min"] = round((payload.journey_distance_km / speed_kmh) * 60.0, 1)
            if avail is not None:
                out["remaining_fuel_qty"] = round(max(0.0, avail - fuel_needed), 2)
            if payload.fuel_price_per_unit is not None:
                out["estimated_fuel_cost"] = round(fuel_needed * payload.fuel_price_per_unit, 2)
        return out

    primary_metrics = _build_metrics(payload.expected_speed_kmh, primary["predicted_mileage"])
    comparison = None
    if payload.comparison_speed_kmh is not None:
        comp_res = predictor.predict_speed_efficiency(
            category_code=vehicle.model.category.code,
            fuel_type=vehicle.model.fuel_type,
            engine_capacity_cc=vehicle.model.engine_capacity_cc,
            claimed_mileage=vehicle.model.claimed_mileage,
            optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
            max_safe_speed_kmh=vehicle.model.max_safe_speed_kmh,
            kerb_weight_kg=vehicle.model.kerb_weight_kg,
            health_score=profile["health"]["health_score"],
            speed_kmh=payload.comparison_speed_kmh,
            load_factor=payload.load_factor,
            personalized_base_mileage=profile["predicted_mileage"],
            road_speed_limit_kmh=payload.road_speed_limit_kmh,
        )
        comp_metrics = _build_metrics(payload.comparison_speed_kmh, comp_res["predicted_mileage"])
        mileage_diff = round(comp_res["predicted_mileage"] - primary["predicted_mileage"], 2)
        range_diff = (
            round(comp_metrics["total_driving_range_km"] - primary_metrics["total_driving_range_km"], 1)
            if "total_driving_range_km" in comp_metrics and "total_driving_range_km" in primary_metrics
            else None
        )
        comparison = {
            "comparison_metrics": comp_metrics,
            "mileage_difference": mileage_diff,
            "range_difference_km": range_diff,
        }

    db.commit()
    return {
        "user_vehicle_id": vehicle.id,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "fuel_type": vehicle.model.fuel_type,
        "prediction_source": profile["prediction_source"],
        "primary": primary_metrics,
        "comparison": comparison,
        "vehicle_optimal_speed_kmh": primary["vehicle_optimal_speed_kmh"],
        "max_safe_speed_kmh": primary["max_safe_speed_kmh"],
        "speed_curve": primary["speed_curve"],
        "warnings": primary["warnings"],
        "explanation": (
            "Higher speeds increase aerodynamic drag quadratically, reducing fuel economy beyond "
            "each vehicle's efficient operating range. Always prioritize legal road speed limits."
        ),
    }


@router.post("/consumption")
def predict_consumption(
    payload: ConsumptionPredictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    predictor = get_predictor()

    res = predictor.predict_traffic_consumption(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
        vehicle_age_years=profile["health"]["age_years"],
        health_score=profile["health"]["health_score"],
        speed_kmh=payload.expected_speed_kmh,
        traffic_level=payload.traffic_level,
        road_type=payload.road_type,
        road_gradient=payload.road_gradient,
        load_factor=payload.load_factor,
        personalized_base_mileage=profile["predicted_mileage"],
    )
    eff_mileage = res["effective_mileage"]
    fuel_required = round(payload.distance_km / eff_mileage, 2)
    est_cost = (
        round(fuel_required * payload.fuel_price_per_unit, 2)
        if payload.fuel_price_per_unit is not None
        else None
    )
    db.commit()

    return {
        "user_vehicle_id": vehicle.id,
        "distance_km": payload.distance_km,
        "effective_mileage": eff_mileage,
        "mileage_unit": vehicle.model.mileage_unit,
        "predicted_fuel_required": fuel_required,
        "fuel_unit": get_fuel_unit(vehicle.model.fuel_type),
        "estimated_cost": est_cost,
        "traffic_level": payload.traffic_level,
        "road_type": payload.road_type,
        "road_gradient": payload.road_gradient,
        "prediction_source": profile["prediction_source"],
    }


@router.post("/vehicle-condition")
def predict_vehicle_condition(
    payload: VehicleConditionPredictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    health = compute_vehicle_health_metrics(db, vehicle)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    return {
        "user_vehicle_id": vehicle.id,
        "claimed_mileage": vehicle.model.claimed_mileage,
        "condition_adjusted_mileage": profile["predicted_mileage"],
        "mileage_unit": vehicle.model.mileage_unit,
        "health_score": health["health_score"],
        "condition_status": health["condition_status"],
        "wear_factor": health["wear_factor"],
        "reminders": health["reminders"],
        "repair_comparisons": health["repair_comparisons"],
    }
