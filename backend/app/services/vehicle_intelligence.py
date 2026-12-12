"""Vehicle Health, Mileage Calibration & ML Inference Service."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import ROOT_DIR, settings
from ..models import (
    FuelSpecification,
    MaintenanceRecord,
    MileageRecord,
    RefuellingRecord,
    RepairRecord,
    UserVehicle,
    VehicleHealth,
)

# Make ml/ importable regardless of working directory
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.predictor import FuelWiseMLPredictor  # noqa: E402

_predictor_instance: Optional[FuelWiseMLPredictor] = None


def get_predictor() -> FuelWiseMLPredictor:
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = FuelWiseMLPredictor(artifacts_dir=settings.ML_MODELS_DIR)
    return _predictor_instance


def reload_predictor() -> FuelWiseMLPredictor:
    global _predictor_instance
    _predictor_instance = FuelWiseMLPredictor(artifacts_dir=settings.ML_MODELS_DIR)
    return _predictor_instance


def get_fuel_unit(fuel_type: str) -> str:
    ft = fuel_type.lower()
    if ft == "cng":
        return "kg"
    if ft == "ev":
        return "kWh"
    return "litres"


def get_mileage_unit(fuel_type: str) -> str:
    ft = fuel_type.lower()
    if ft == "cng":
        return "km/kg"
    if ft == "ev":
        return "km/kWh"
    return "km/l"


def compute_vehicle_health_metrics(db: Session, vehicle: UserVehicle) -> dict[str, Any]:
    """Compute transparent health & maintenance metrics from actual DB records."""
    current_year = datetime.now(timezone.utc).year
    age_years = max(0.0, float(current_year - vehicle.manufacturing_year))

    maint_records = (
        db.query(MaintenanceRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MaintenanceRecord.service_date.desc())
        .all()
    )
    repair_records = (
        db.query(RepairRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(RepairRecord.incident_date.desc())
        .all()
    )
    mileage_records = (
        db.query(MileageRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MileageRecord.recorded_date.asc(), MileageRecord.id.asc())
        .all()
    )

    # Maintenance recency score
    if maint_records:
        latest_maint = maint_records[0]
        days_since = max(0, (date.today() - latest_maint.service_date).days)
        km_since = max(0.0, vehicle.current_odometer_km - latest_maint.odometer_km)
        maintenance_score = max(40.0, 100.0 - max(0, days_since - 120) * 0.08 - max(0.0, km_since - 3000.0) * 0.004)
    else:
        maintenance_score = max(55.0, 85.0 - age_years * 2.5)

    # Repair & accident adjustment (never assumes every accident cuts mileage)
    accident_records = [r for r in repair_records if r.is_accident_related]
    major_repairs = sum(1 for r in repair_records if r.damage_severity in {"moderate", "major"})
    wear_factor = max(0.68, 1.0 - 0.008 * age_years - 0.0000008 * vehicle.current_odometer_km)

    repair_penalty = 0.0
    repair_comparisons: list[dict[str, Any]] = []
    for rep in repair_records:
        if rep.mileage_before_repair and rep.mileage_after_repair:
            delta = round(rep.mileage_after_repair - rep.mileage_before_repair, 2)
            pct = round((delta / rep.mileage_before_repair) * 100.0, 1)
            repair_comparisons.append(
                {
                    "repair_id": rep.id,
                    "repair_category": rep.repair_category,
                    "incident_date": rep.incident_date.isoformat(),
                    "is_accident_related": rep.is_accident_related,
                    "mileage_before": rep.mileage_before_repair,
                    "mileage_after": rep.mileage_after_repair,
                    "delta": delta,
                    "delta_pct": pct,
                    "note": (
                        "Observed efficiency change after repair; maintenance or vehicle condition may be contributing factors."
                        if delta < 0
                        else "Mileage maintained or improved after repair."
                    ),
                }
            )
            if delta < 0:
                repair_penalty += min(12.0, abs(pct) * 0.4)
        elif rep.damage_severity == "major":
            repair_penalty += 4.0

    health_score = round(
        max(25.0, min(100.0, 0.55 * maintenance_score + 0.45 * (wear_factor * 100.0) - repair_penalty)),
        1,
    )
    if health_score >= 80:
        condition_status = "good"
    elif health_score >= 60:
        condition_status = "fair"
    else:
        condition_status = "attention_needed"

    # Persist/sync VehicleHealth record
    health_row = db.query(VehicleHealth).filter_by(user_vehicle_id=vehicle.id).first()
    if not health_row:
        health_row = VehicleHealth(user_vehicle_id=vehicle.id)
        db.add(health_row)
    health_row.health_score = health_score
    health_row.condition_status = condition_status
    health_row.wear_factor = round(wear_factor, 4)
    health_row.has_accident_history = len(accident_records) > 0
    if maint_records:
        health_row.last_service_date = maint_records[0].service_date
        health_row.last_service_odometer_km = maint_records[0].odometer_km
        interval = 3000.0 if vehicle.model.category.code == "two_wheeler" else 10000.0
        health_row.next_recommended_service_km = maint_records[0].odometer_km + interval
    db.flush()

    # Maintenance reminders based strictly on user-entered records
    reminders: list[str] = []
    if not maint_records:
        reminders.append("No maintenance logs recorded yet. Log your last service date to receive service interval reminders.")
    else:
        days_since = (date.today() - maint_records[0].service_date).days
        km_since = vehicle.current_odometer_km - maint_records[0].odometer_km
        if days_since > 180:
            reminders.append(f"Last logged service was {days_since} days ago. Consider scheduling routine inspection.")
        if health_row.next_recommended_service_km and vehicle.current_odometer_km >= health_row.next_recommended_service_km:
            reminders.append(
                f"Odometer ({vehicle.current_odometer_km:.0f} km) passed suggested service check at {health_row.next_recommended_service_km:.0f} km."
            )
        elif km_since > 4500 and vehicle.model.category.code == "two_wheeler":
            reminders.append("Over 4,500 km driven since last logged service; inspect air filter and engine oil.")

    measured_list = [
        m.calculated_mileage
        for m in mileage_records
        if m.is_verified and m.calculation_method in {"full_tank_consecutive", "after_repair", "trip_feedback"}
    ]

    return {
        "age_years": age_years,
        "health_score": health_score,
        "maintenance_score": round(maintenance_score, 1),
        "condition_status": condition_status,
        "wear_factor": round(wear_factor, 4),
        "major_repairs": major_repairs,
        "has_accident_history": len(accident_records) > 0,
        "last_service_date": health_row.last_service_date.isoformat() if health_row.last_service_date else None,
        "last_service_odometer_km": health_row.last_service_odometer_km,
        "next_recommended_service_km": health_row.next_recommended_service_km,
        "measured_history": measured_list,
        "repair_comparisons": repair_comparisons,
        "reminders": reminders,
        "maintenance_count": len(maint_records),
        "repair_count": len(repair_records),
    }


def refresh_vehicle_mileage_profile(
    db: Session,
    vehicle: UserVehicle,
    measured_density_kg_m3: Optional[float] = None,
) -> dict[str, Any]:
    """Run ML condition prediction + personalized calibration and update vehicle profile."""
    health = compute_vehicle_health_metrics(db, vehicle)
    predictor = get_predictor()

    # Check if user recorded a measured density for their preferred company/grade
    density = measured_density_kg_m3
    if density is None and vehicle.preferred_fuel_company_id and vehicle.preferred_fuel_grade_id:
        spec = (
            db.query(FuelSpecification)
            .filter_by(
                company_id=vehicle.preferred_fuel_company_id,
                grade_id=vehicle.preferred_fuel_grade_id,
            )
            .order_by(FuelSpecification.is_measured_by_user.desc(), FuelSpecification.id.desc())
            .first()
        )
        if spec and spec.measured_density_kg_m3 is not None:
            density = spec.measured_density_kg_m3

    pred = predictor.predict_condition_mileage(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        kerb_weight_kg=vehicle.model.kerb_weight_kg,
        vehicle_age_years=health["age_years"],
        odometer_km=vehicle.current_odometer_km,
        health_score=health["health_score"],
        maintenance_score=health["maintenance_score"],
        major_repairs=health["major_repairs"],
        measured_density_kg_m3=density,
        measured_history=health["measured_history"],
        user_known_mileage=vehicle.user_known_mileage,
    )

    vehicle.personalized_mileage = pred["predicted_mileage"]
    vehicle.mileage_source = pred["prediction_source"]
    db.flush()

    return {**pred, "health": health}


def record_refuel_and_compute_full_tank_mileage(
    db: Session,
    vehicle: UserVehicle,
    new_refuel: RefuellingRecord,
) -> Optional[MileageRecord]:
    """Compute actual mileage when consecutive full-tank refuellings exist."""
    if new_refuel.odometer_km > vehicle.current_odometer_km:
        vehicle.current_odometer_km = new_refuel.odometer_km

    # Update available fuel quantity conservatively
    current_fuel = vehicle.available_fuel_qty or 0.0
    if new_refuel.is_full_tank:
        vehicle.available_fuel_qty = vehicle.model.tank_capacity
    else:
        vehicle.available_fuel_qty = min(vehicle.model.tank_capacity, current_fuel + new_refuel.quantity)

    created_mileage: Optional[MileageRecord] = None
    if new_refuel.is_full_tank:
        prev_full = (
            db.query(RefuellingRecord)
            .filter(
                RefuellingRecord.user_vehicle_id == vehicle.id,
                RefuellingRecord.is_full_tank.is_(True),
                RefuellingRecord.id != new_refuel.id,
            )
            .order_by(RefuellingRecord.odometer_km.desc(), RefuellingRecord.id.desc())
            .first()
        )
        if prev_full and new_refuel.odometer_km > prev_full.odometer_km:
            # Sum any partial top-ups between previous full tank and current full tank
            intermediate_partials = (
                db.query(RefuellingRecord)
                .filter(
                    RefuellingRecord.user_vehicle_id == vehicle.id,
                    RefuellingRecord.is_full_tank.is_(False),
                    RefuellingRecord.odometer_km > prev_full.odometer_km,
                    RefuellingRecord.odometer_km <= new_refuel.odometer_km,
                )
                .all()
            )
            total_fuel = new_refuel.quantity + sum(r.quantity for r in intermediate_partials)
            dist = new_refuel.odometer_km - prev_full.odometer_km
            if total_fuel > 0 and dist > 0:
                actual_mileage = round(dist / total_fuel, 2)
                # Sanity check against extreme typos (0.5 to 150)
                if 0.5 <= actual_mileage <= 150.0:
                    created_mileage = MileageRecord(
                        user_vehicle_id=vehicle.id,
                        recorded_date=new_refuel.refuel_date.date(),
                        odometer_km=new_refuel.odometer_km,
                        distance_delta_km=round(dist, 2),
                        fuel_consumed_qty=round(total_fuel, 2),
                        calculated_mileage=actual_mileage,
                        calculation_method="full_tank_consecutive",
                        is_verified=True,
                        notes=f"Consecutive full-tank calculation: {dist:.1f} km / {total_fuel:.2f} {get_fuel_unit(new_refuel.fuel_type)}",
                    )
                    db.add(created_mileage)
                    db.flush()

    refresh_vehicle_mileage_profile(db, vehicle, measured_density_kg_m3=new_refuel.measured_density_kg_m3)
    return created_mileage
