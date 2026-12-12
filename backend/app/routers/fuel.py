"""Fuel Companies, Grades, Density Specifications, Refuelling & Cost Calculator."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    FuelCompany,
    FuelGrade,
    FuelPrice,
    FuelSpecification,
    RefuellingRecord,
    User,
    UserVehicle,
)
from ..schemas import (
    FuelCompanyOut,
    FuelCostCalcRequest,
    FuelDensityCreate,
    FuelPriceCreate,
    FuelSpecificationOut,
    RefuelCreate,
)
from ..security import get_current_user
from ..services.vehicle_intelligence import (
    get_fuel_unit,
    record_refuel_and_compute_full_tank_mileage,
)

router = APIRouter(prefix="/fuel", tags=["Fuel & Density Intelligence"])


@router.get("/companies", response_model=list[FuelCompanyOut])
def list_fuel_companies(db: Session = Depends(get_db)):
    return db.query(FuelCompany).order_by(FuelCompany.id.asc()).all()


@router.get("/grades")
def list_fuel_grades(
    company_id: Optional[int] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(FuelGrade)
    if company_id is not None:
        q = q.filter(FuelGrade.company_id == company_id)
    if fuel_type is not None:
        q = q.filter(FuelGrade.fuel_type == fuel_type.lower())
    grades = q.order_by(FuelGrade.company_id.asc(), FuelGrade.id.asc()).all()
    return [
        {
            "id": g.id,
            "company_id": g.company_id,
            "fuel_type": g.fuel_type,
            "grade_name": g.grade_name,
            "is_premium": g.is_premium,
            "octane_or_cetane_rating": g.octane_or_cetane_rating,
        }
        for g in grades
    ]


@router.get("/specifications")
def list_fuel_specifications(
    fuel_type: Optional[str] = Query(default=None),
    company_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(FuelSpecification)
    if fuel_type:
        q = q.filter(FuelSpecification.fuel_type == fuel_type.lower())
    if company_id:
        q = q.filter(FuelSpecification.company_id == company_id)

    specs = q.order_by(FuelSpecification.company_id.asc(), FuelSpecification.id.asc()).all()
    companies = {c.id: c for c in db.query(FuelCompany).all()}
    grades = {g.id: g for g in db.query(FuelGrade).all()}

    items: list[FuelSpecificationOut] = []
    for s in specs:
        comp = companies.get(s.company_id)
        grade = grades.get(s.grade_id)
        if not comp or not grade:
            continue
        if s.measured_density_kg_m3 is not None:
            status_label = "user_measured" if s.is_measured_by_user else "measured_verified"
        elif s.min_density_kg_m3 is not None and s.max_density_kg_m3 is not None:
            status_label = "published_range_only_missing_measured"
        else:
            status_label = "missing_density_data"

        items.append(
            FuelSpecificationOut(
                id=s.id,
                company_id=s.company_id,
                company_name=comp.name,
                company_code=comp.code,
                grade_id=s.grade_id,
                grade_name=grade.grade_name,
                is_premium=grade.is_premium,
                fuel_type=s.fuel_type,
                min_density_kg_m3=s.min_density_kg_m3,
                max_density_kg_m3=s.max_density_kg_m3,
                reference_temp_c=s.reference_temp_c,
                measured_density_kg_m3=s.measured_density_kg_m3,
                is_measured_by_user=s.is_measured_by_user,
                data_source=s.data_source,
                last_verification_date=s.last_verification_date,
                notes=s.notes,
                density_status=status_label,
            )
        )

    return {
        "scientific_note": (
            "Fuel density (kg/m3) alone does not determine vehicle mileage. Actual energy content, "
            "hydrocarbon composition, engine compression compatibility, driving speed, and vehicle condition "
            "all influence combustion efficiency. FuelWise AI never claims one company automatically provides higher mileage."
        ),
        "specifications": items,
    }


@router.post("/density", status_code=status.HTTP_201_CREATED)
def submit_measured_density(
    payload: FuelDensityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    comp = db.get(FuelCompany, payload.company_id)
    grade = db.get(FuelGrade, payload.grade_id)
    if not comp or not grade:
        raise HTTPException(status_code=404, detail="Fuel company or grade not found.")

    base_spec = (
        db.query(FuelSpecification)
        .filter_by(company_id=comp.id, grade_id=grade.id, is_measured_by_user=False)
        .first()
    )

    within_spec = True
    warning = None
    if base_spec and base_spec.min_density_kg_m3 and base_spec.max_density_kg_m3:
        if not (base_spec.min_density_kg_m3 <= payload.measured_density_kg_m3 <= base_spec.max_density_kg_m3):
            within_spec = False
            warning = (
                f"Measured density ({payload.measured_density_kg_m3} kg/m3) falls outside published BIS range "
                f"({base_spec.min_density_kg_m3}-{base_spec.max_density_kg_m3} kg/m3 at {base_spec.reference_temp_c} C)."
            )

    spec = FuelSpecification(
        company_id=comp.id,
        grade_id=grade.id,
        fuel_type=grade.fuel_type,
        min_density_kg_m3=base_spec.min_density_kg_m3 if base_spec else None,
        max_density_kg_m3=base_spec.max_density_kg_m3 if base_spec else None,
        reference_temp_c=payload.reference_temp_c,
        measured_density_kg_m3=payload.measured_density_kg_m3,
        is_measured_by_user=True,
        uploaded_by_user_id=current_user.id,
        data_source=payload.data_source,
        last_verification_date=date.today(),
        notes=payload.notes,
    )
    db.add(spec)
    db.commit()
    db.refresh(spec)
    return {
        "id": spec.id,
        "within_published_spec": within_spec,
        "warning": warning,
        "measured_density_kg_m3": spec.measured_density_kg_m3,
        "unit": "kg/m3",
    }


@router.post("/refuel", status_code=status.HTTP_201_CREATED)
def log_refuel(
    payload: RefuelCreate,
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
    if not db.get(FuelCompany, payload.company_id):
        raise HTTPException(status_code=404, detail="Fuel company not found.")

    total_cost = (
        round(payload.quantity * payload.price_per_unit, 2)
        if payload.price_per_unit is not None
        else None
    )
    unit = get_fuel_unit(payload.fuel_type)
    rec = RefuellingRecord(
        user_id=current_user.id,
        user_vehicle_id=vehicle.id,
        company_id=payload.company_id,
        grade_id=payload.grade_id,
        fuel_type=payload.fuel_type,
        quantity=payload.quantity,
        unit=unit,
        price_per_unit=payload.price_per_unit,
        total_cost=total_cost,
        odometer_km=payload.odometer_km,
        is_full_tank=payload.is_full_tank,
        station_name=payload.station_name,
        measured_density_kg_m3=payload.measured_density_kg_m3,
        refuel_date=payload.refuel_date or datetime.now(timezone.utc),
        notes=payload.notes,
    )
    db.add(rec)
    db.flush()

    if payload.price_per_unit is not None:
        db.add(
            FuelPrice(
                company_id=payload.company_id,
                fuel_type=payload.fuel_type,
                price_per_unit=payload.price_per_unit,
                unit=unit,
                source="user_refuel_receipt",
            )
        )

    mileage_rec = record_refuel_and_compute_full_tank_mileage(db, vehicle, rec)
    db.commit()

    return {
        "refuel_id": rec.id,
        "quantity": rec.quantity,
        "unit": unit,
        "total_cost": total_cost,
        "updated_available_fuel": vehicle.available_fuel_qty,
        "updated_personalized_mileage": vehicle.personalized_mileage,
        "mileage_source": vehicle.mileage_source,
        "full_tank_mileage_calculated": (
            {
                "calculated_mileage": mileage_rec.calculated_mileage,
                "distance_delta_km": mileage_rec.distance_delta_km,
                "fuel_consumed_qty": mileage_rec.fuel_consumed_qty,
            }
            if mileage_rec
            else None
        ),
    }


@router.get("/refuel-history")
def refuel_history(
    vehicle_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(RefuellingRecord).filter(RefuellingRecord.user_id == current_user.id)
    if vehicle_id is not None:
        q = q.filter(RefuellingRecord.user_vehicle_id == vehicle_id)
    rows = q.order_by(RefuellingRecord.refuel_date.desc(), RefuellingRecord.id.desc()).all()
    companies = {c.id: c.short_name for c in db.query(FuelCompany).all()}
    return [
        {
            "id": r.id,
            "user_vehicle_id": r.user_vehicle_id,
            "company_id": r.company_id,
            "company_name": companies.get(r.company_id, "Unknown"),
            "fuel_type": r.fuel_type,
            "quantity": r.quantity,
            "unit": r.unit,
            "price_per_unit": r.price_per_unit,
            "total_cost": r.total_cost,
            "odometer_km": r.odometer_km,
            "is_full_tank": r.is_full_tank,
            "station_name": r.station_name,
            "measured_density_kg_m3": r.measured_density_kg_m3,
            "refuel_date": r.refuel_date.isoformat(),
        }
        for r in rows
    ]


@router.post("/cost-calculate")
def calculate_fuel_cost(payload: FuelCostCalcRequest):
    unit = get_fuel_unit(payload.fuel_type)
    fuel_required = round(payload.distance_km / payload.predicted_mileage, 2)
    estimated_cost = round(fuel_required * payload.fuel_price_per_unit, 2)
    remaining_fuel = round(max(0.0, payload.available_fuel_qty - fuel_required), 2)
    additional_fuel = round(max(0.0, fuel_required - payload.available_fuel_qty), 2)
    additional_money = round(additional_fuel * payload.fuel_price_per_unit, 2)

    savings = None
    if payload.alt_route_fuel_qty is not None:
        alt_cost = round(payload.alt_route_fuel_qty * payload.fuel_price_per_unit, 2)
        savings = {
            "alternative_fuel_qty": round(payload.alt_route_fuel_qty, 2),
            "alternative_cost": alt_cost,
            "fuel_saved": round(payload.alt_route_fuel_qty - fuel_required, 2),
            "money_saved": round(alt_cost - estimated_cost, 2),
        }

    return {
        "fuel_type": payload.fuel_type,
        "unit": unit,
        "fuel_price_per_unit": payload.fuel_price_per_unit,
        "price_source": "manual_user_entry",
        "distance_km": payload.distance_km,
        "predicted_mileage": payload.predicted_mileage,
        "fuel_required": fuel_required,
        "estimated_cost": estimated_cost,
        "available_fuel_qty": payload.available_fuel_qty,
        "remaining_fuel": remaining_fuel,
        "additional_fuel_required": additional_fuel,
        "additional_money_required": additional_money,
        "route_savings_comparison": savings,
    }


@router.get("/prices")
def list_fuel_prices(
    fuel_type: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    company_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(FuelPrice)
    if fuel_type:
        q = q.filter(FuelPrice.fuel_type == fuel_type.lower())
    if city and city.strip():
        q = q.filter(FuelPrice.city.ilike(f"%{city.strip()}%"))
    if company_id is not None:
        q = q.filter(FuelPrice.company_id == company_id)

    rows = q.order_by(FuelPrice.recorded_at.desc(), FuelPrice.id.desc()).all()
    companies = {c.id: c for c in db.query(FuelCompany).all()}

    # Deduplicate latest price per (company_id, fuel_type, grade_name, city)
    seen = set()
    items = []
    for r in rows:
        key = (r.company_id, r.fuel_type, r.grade_name or "", r.city.lower())
        if key in seen:
            continue
        seen.add(key)
        comp = companies.get(r.company_id) if r.company_id else None
        items.append(
            {
                "id": r.id,
                "company_id": r.company_id,
                "company_name": comp.name if comp else "General Station",
                "company_short": comp.short_name if comp else "General",
                "fuel_type": r.fuel_type,
                "grade_name": r.grade_name or f"Standard {r.fuel_type.upper()}",
                "city": r.city,
                "price_per_unit": r.price_per_unit,
                "currency": r.currency,
                "unit": r.unit,
                "source": r.source,
                "is_sample_reference": r.source == "sample_reference_price",
                "recorded_at": r.recorded_at.isoformat(),
            }
        )

    return {
        "disclaimer": (
            "Prices labelled 'sample_reference_price' are baseline reference figures, not live pump telemetry. "
            "Tap 'Update Local Price' on any company to enter today's actual pump rate in your city."
        ),
        "prices": items,
    }


@router.post("/prices", status_code=status.HTTP_201_CREATED)
def upsert_fuel_price(
    payload: FuelPriceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    unit = get_fuel_unit(payload.fuel_type)
    rec = FuelPrice(
        company_id=payload.company_id,
        fuel_type=payload.fuel_type.lower(),
        grade_name=payload.grade_name,
        city=payload.city.strip(),
        price_per_unit=payload.price_per_unit,
        currency="INR",
        unit=unit,
        source="user_entered_retail_price",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "fuel_type": rec.fuel_type,
        "city": rec.city,
        "price_per_unit": rec.price_per_unit,
        "unit": rec.unit,
        "source": rec.source,
    }
