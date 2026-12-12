"""Vehicle Catalog, Registration, Health, Maintenance & Repair Endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import (
    MaintenanceRecord,
    MileageRecord,
    RepairRecord,
    User,
    UserVehicle,
    VehicleCatalogueVariant,
    VehicleCategory,
    VehicleHealth,
    VehicleModel,
)
from ..schemas import (
    MaintenanceCreate,
    ManualMileageEntry,
    RegisterFromCatalogueRequest,
    RepairCreate,
    UserVehicleCreate,
    UserVehicleOut,
    UserVehicleUpdate,
    VehicleCategoryOut,
    VehicleModelOut,
)
from ..security import get_current_user
from ..services.vehicle_intelligence import (
    compute_vehicle_health_metrics,
    refresh_vehicle_mileage_profile,
)

router = APIRouter(prefix="/vehicles", tags=["Vehicles & Health"])


def _get_owned_vehicle(db: Session, vehicle_id: int, user_id: int) -> UserVehicle:
    vehicle = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category), joinedload(UserVehicle.health))
        .filter(UserVehicle.id == vehicle_id, UserVehicle.user_id == user_id)
        .first()
    )
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
    return vehicle


def _serialize_user_vehicle(v: UserVehicle) -> UserVehicleOut:
    model_out = VehicleModelOut(
        id=v.model.id,
        category_id=v.model.category_id,
        category_code=v.model.category.code if v.model.category else None,
        subcategory=v.model.subcategory,
        manufacturer=v.model.manufacturer,
        model_name=v.model.model_name,
        engine_variant=v.model.engine_variant,
        fuel_type=v.model.fuel_type,
        engine_capacity_cc=v.model.engine_capacity_cc,
        claimed_mileage=v.model.claimed_mileage,
        mileage_unit=v.model.mileage_unit,
        tank_capacity=v.model.tank_capacity,
        optimal_speed_kmh=v.model.optimal_speed_kmh,
        max_safe_speed_kmh=v.model.max_safe_speed_kmh,
        kerb_weight_kg=v.model.kerb_weight_kg,
        transmission=v.model.transmission,
        capacity_unit=v.model.capacity_unit,
        data_source=v.model.data_source,
        verification_status=v.model.verification_status,
        is_custom=v.model.is_custom,
    )
    return UserVehicleOut(
        id=v.id,
        user_id=v.user_id,
        model_id=v.model_id,
        nickname=v.nickname,
        registration_number=v.registration_number,
        manufacturing_year=v.manufacturing_year,
        current_odometer_km=v.current_odometer_km,
        user_known_mileage=v.user_known_mileage,
        personalized_mileage=v.personalized_mileage,
        mileage_source=v.mileage_source,
        available_fuel_qty=v.available_fuel_qty,
        preferred_fuel_company_id=v.preferred_fuel_company_id,
        preferred_fuel_grade_id=v.preferred_fuel_grade_id,
        is_active=v.is_active,
        is_default=v.is_default,
        model=model_out,
        health_score=v.health.health_score if v.health else None,
        condition_status=v.health.condition_status if v.health else None,
    )


@router.get("/categories", response_model=list[VehicleCategoryOut])
def list_vehicle_categories(db: Session = Depends(get_db)):
    return db.query(VehicleCategory).order_by(VehicleCategory.id.asc()).all()


@router.get("/models", response_model=list[VehicleModelOut])
def search_vehicle_models(
    category_code: Optional[str] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None, description="Search manufacturer, model, or variant"),
    db: Session = Depends(get_db),
):
    query = db.query(VehicleModel).options(joinedload(VehicleModel.category))
    if category_code:
        cat = db.query(VehicleCategory).filter_by(code=category_code).first()
        if cat:
            query = query.filter(VehicleModel.category_id == cat.id)
    if fuel_type:
        query = query.filter(VehicleModel.fuel_type == fuel_type.lower())
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                VehicleModel.manufacturer.ilike(like),
                VehicleModel.model_name.ilike(like),
                VehicleModel.engine_variant.ilike(like),
                VehicleModel.subcategory.ilike(like),
            )
        )
    models = query.order_by(VehicleModel.manufacturer.asc(), VehicleModel.model_name.asc()).all()
    return [
        VehicleModelOut(
            id=m.id,
            category_id=m.category_id,
            category_code=m.category.code if m.category else None,
            subcategory=m.subcategory,
            manufacturer=m.manufacturer,
            model_name=m.model_name,
            engine_variant=m.engine_variant,
            fuel_type=m.fuel_type,
            engine_capacity_cc=m.engine_capacity_cc,
            claimed_mileage=m.claimed_mileage,
            mileage_unit=m.mileage_unit,
            tank_capacity=m.tank_capacity,
            optimal_speed_kmh=m.optimal_speed_kmh,
            max_safe_speed_kmh=m.max_safe_speed_kmh,
            kerb_weight_kg=m.kerb_weight_kg,
            is_custom=m.is_custom,
        )
        for m in models
    ]


@router.get("", response_model=list[UserVehicleOut])
def list_user_vehicles(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicles = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category), joinedload(UserVehicle.health))
        .filter(UserVehicle.user_id == current_user.id)
        .order_by(UserVehicle.is_default.desc(), UserVehicle.is_active.desc(), UserVehicle.id.desc())
        .all()
    )
    return [_serialize_user_vehicle(v) for v in vehicles]


@router.post("", response_model=UserVehicleOut, status_code=status.HTTP_201_CREATED)
def register_vehicle(
    payload: UserVehicleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    model_id = payload.model_id
    if payload.custom_model is not None:
        cat = db.query(VehicleCategory).filter_by(code=payload.custom_model.category_code).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Invalid vehicle category code.")
        ft = payload.custom_model.fuel_type.lower()
        m_unit = "km/kg" if ft == "cng" else ("km/kWh" if ft == "ev" else "km/l")
        c_unit = payload.custom_model.capacity_unit or ("kg" if ft == "cng" else ("kWh" if ft == "ev" else "litres"))
        custom = VehicleModel(
            category_id=cat.id,
            subcategory=payload.custom_model.subcategory,
            manufacturer=payload.custom_model.manufacturer,
            model_name=payload.custom_model.model_name,
            engine_variant=payload.custom_model.engine_variant,
            fuel_type=ft,
            engine_capacity_cc=payload.custom_model.engine_capacity_cc,
            claimed_mileage=payload.custom_model.claimed_mileage,
            mileage_unit=m_unit,
            tank_capacity=payload.custom_model.tank_capacity,
            optimal_speed_kmh=payload.custom_model.optimal_speed_kmh,
            max_safe_speed_kmh=payload.custom_model.max_safe_speed_kmh,
            kerb_weight_kg=payload.custom_model.kerb_weight_kg,
            transmission=payload.custom_model.transmission,
            capacity_unit=c_unit,
            data_source="User Provided (Manual Entry)",
            verification_status="user_provided",
            is_custom=True,
            created_by_user_id=current_user.id,
        )
        db.add(custom)
        db.flush()
        model_id = custom.id
    else:
        model = db.get(VehicleModel, model_id)
        if not model:
            raise HTTPException(status_code=404, detail="Selected vehicle model does not exist.")

    has_existing = db.query(UserVehicle).filter_by(user_id=current_user.id).count() > 0
    is_default = payload.set_as_default or not has_existing
    if is_default:
        db.query(UserVehicle).filter_by(user_id=current_user.id).update({"is_default": False})

    vehicle = UserVehicle(
        user_id=current_user.id,
        model_id=model_id,
        nickname=payload.nickname,
        registration_number=payload.registration_number,
        manufacturing_year=payload.manufacturing_year,
        current_odometer_km=payload.current_odometer_km,
        user_known_mileage=payload.user_known_mileage,
        available_fuel_qty=payload.available_fuel_qty,
        preferred_fuel_company_id=payload.preferred_fuel_company_id,
        preferred_fuel_grade_id=payload.preferred_fuel_grade_id,
        is_default=is_default,
    )
    db.add(vehicle)
    db.flush()

    db.refresh(vehicle)
    vehicle = _get_owned_vehicle(db, vehicle.id, current_user.id)
    refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    vehicle = _get_owned_vehicle(db, vehicle.id, current_user.id)
    return _serialize_user_vehicle(vehicle)


@router.put("/{vehicle_id}", response_model=UserVehicleOut)
def update_vehicle(
    vehicle_id: int,
    payload: UserVehicleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    if payload.model_id is not None:
        if not db.get(VehicleModel, payload.model_id):
            raise HTTPException(status_code=404, detail="Target vehicle model not found.")
        vehicle.model_id = payload.model_id
    if payload.nickname is not None:
        vehicle.nickname = payload.nickname
    if payload.registration_number is not None:
        vehicle.registration_number = payload.registration_number
    if payload.manufacturing_year is not None:
        vehicle.manufacturing_year = payload.manufacturing_year
    if payload.current_odometer_km is not None:
        vehicle.current_odometer_km = payload.current_odometer_km
    if payload.user_known_mileage is not None:
        vehicle.user_known_mileage = payload.user_known_mileage
    if payload.available_fuel_qty is not None:
        vehicle.available_fuel_qty = payload.available_fuel_qty
    if payload.preferred_fuel_company_id is not None:
        vehicle.preferred_fuel_company_id = payload.preferred_fuel_company_id
    if payload.preferred_fuel_grade_id is not None:
        vehicle.preferred_fuel_grade_id = payload.preferred_fuel_grade_id
    if payload.is_active is not None:
        vehicle.is_active = payload.is_active
    if payload.is_default is True:
        db.query(UserVehicle).filter_by(user_id=current_user.id).update({"is_default": False})
        vehicle.is_default = True

    db.flush()
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    return _serialize_user_vehicle(vehicle)


@router.post("/from-catalogue", response_model=UserVehicleOut, status_code=status.HTTP_201_CREATED)
def register_vehicle_from_catalogue(
    payload: RegisterFromCatalogueRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    variant = (
        db.query(VehicleCatalogueVariant)
        .options(joinedload(VehicleCatalogueVariant.catalogue_model))
        .filter(VehicleCatalogueVariant.id == payload.catalogue_variant_id)
        .first()
    )
    if not variant:
        raise HTTPException(status_code=404, detail="Catalogue vehicle variant not found.")

    if not variant.linked_vehicle_model_id:
        raise HTTPException(status_code=400, detail="Variant is missing runtime vehicle model linkage.")

    has_existing = db.query(UserVehicle).filter_by(user_id=current_user.id).count() > 0
    is_default = payload.set_as_default or not has_existing
    if is_default:
        db.query(UserVehicle).filter_by(user_id=current_user.id).update({"is_default": False})

    vehicle = UserVehicle(
        user_id=current_user.id,
        model_id=variant.linked_vehicle_model_id,
        nickname=payload.nickname,
        registration_number=payload.registration_number,
        manufacturing_year=variant.model_year,
        current_odometer_km=payload.current_odometer_km,
        user_known_mileage=payload.user_known_mileage,
        available_fuel_qty=payload.available_fuel_qty,
        is_default=is_default,
    )
    db.add(vehicle)
    db.flush()
    vehicle = _get_owned_vehicle(db, vehicle.id, current_user.id)
    refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    vehicle = _get_owned_vehicle(db, vehicle.id, current_user.id)
    return _serialize_user_vehicle(vehicle)


@router.post("/{vehicle_id}/set-default", response_model=UserVehicleOut)
def set_default_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    db.query(UserVehicle).filter_by(user_id=current_user.id).update({"is_default": False})
    vehicle.is_default = True
    db.commit()
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    return _serialize_user_vehicle(vehicle)


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    db.delete(vehicle)
    db.commit()
    return None


@router.get("/{vehicle_id}/health")
def get_vehicle_health(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()

    maint = (
        db.query(MaintenanceRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MaintenanceRecord.service_date.desc())
        .all()
    )
    repairs = (
        db.query(RepairRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(RepairRecord.incident_date.desc())
        .all()
    )

    health = profile["health"]
    measured_avg = (
        round(sum(health["measured_history"]) / len(health["measured_history"]), 2)
        if health["measured_history"]
        else None
    )

    return {
        "vehicle_id": vehicle.id,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "manufacturer_mileage": vehicle.model.claimed_mileage,
        "current_estimated_mileage": profile["predicted_mileage"],
        "measured_historical_mileage": measured_avg,
        "mileage_unit": vehicle.model.mileage_unit,
        "prediction_source": profile["prediction_source"],
        "predicted_driving_range_km": (
            round(vehicle.available_fuel_qty * profile["predicted_mileage"], 1)
            if vehicle.available_fuel_qty is not None
            else None
        ),
        "health_score": health["health_score"],
        "maintenance_score": health["maintenance_score"],
        "condition_status": health["condition_status"],
        "wear_factor": health["wear_factor"],
        "has_accident_history": health["has_accident_history"],
        "last_service_date": health["last_service_date"],
        "next_recommended_service_km": health["next_recommended_service_km"],
        "reminders": health["reminders"],
        "repair_comparisons": health["repair_comparisons"],
        "explanation": (
            "FuelWise AI blends vehicle age, odometer usage, logged maintenance, repair history, "
            "and verified full-tank mileage observations. It never assumes manufacturer mileage remains "
            "constant over time or claims unverified mechanical faults."
        ),
        "maintenance_records": [
            {
                "id": m.id,
                "service_type": m.service_type,
                "service_date": m.service_date.isoformat(),
                "odometer_km": m.odometer_km,
                "cost": m.cost,
                "service_center": m.service_center,
                "notes": m.notes,
            }
            for m in maint
        ],
        "repair_records": [
            {
                "id": r.id,
                "repair_category": r.repair_category,
                "incident_date": r.incident_date.isoformat(),
                "repair_date": r.repair_date.isoformat() if r.repair_date else None,
                "odometer_km": r.odometer_km,
                "is_accident_related": r.is_accident_related,
                "damage_severity": r.damage_severity,
                "mileage_before_repair": r.mileage_before_repair,
                "mileage_after_repair": r.mileage_after_repair,
                "repair_cost": r.repair_cost,
                "description": r.description,
            }
            for r in repairs
        ],
    }


@router.post("/{vehicle_id}/maintenance", status_code=status.HTTP_201_CREATED)
def add_maintenance_record(
    vehicle_id: int,
    payload: MaintenanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    record = MaintenanceRecord(
        user_vehicle_id=vehicle.id,
        service_type=payload.service_type,
        service_date=payload.service_date,
        odometer_km=payload.odometer_km,
        cost=payload.cost,
        service_center=payload.service_center,
        notes=payload.notes,
    )
    db.add(record)
    if payload.odometer_km > vehicle.current_odometer_km:
        vehicle.current_odometer_km = payload.odometer_km
    db.flush()
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    return {
        "id": record.id,
        "message": "Maintenance record saved and vehicle health profile updated.",
        "updated_health_score": profile["health"]["health_score"],
        "updated_mileage": profile["predicted_mileage"],
    }


@router.post("/{vehicle_id}/repair", status_code=status.HTTP_201_CREATED)
def add_repair_record(
    vehicle_id: int,
    payload: RepairCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    record = RepairRecord(
        user_vehicle_id=vehicle.id,
        repair_category=payload.repair_category,
        incident_date=payload.incident_date,
        repair_date=payload.repair_date,
        odometer_km=payload.odometer_km,
        is_accident_related=payload.is_accident_related,
        damage_severity=payload.damage_severity,
        mileage_before_repair=payload.mileage_before_repair,
        mileage_after_repair=payload.mileage_after_repair,
        repair_cost=payload.repair_cost,
        description=payload.description,
    )
    db.add(record)
    if payload.odometer_km > vehicle.current_odometer_km:
        vehicle.current_odometer_km = payload.odometer_km

    if payload.mileage_before_repair is not None:
        db.add(
            MileageRecord(
                user_vehicle_id=vehicle.id,
                recorded_date=payload.incident_date,
                odometer_km=payload.odometer_km,
                calculated_mileage=payload.mileage_before_repair,
                calculation_method="before_repair",
                is_verified=True,
                notes=f"Pre-repair mileage ({payload.repair_category})",
            )
        )
    if payload.mileage_after_repair is not None:
        db.add(
            MileageRecord(
                user_vehicle_id=vehicle.id,
                recorded_date=payload.repair_date or payload.incident_date,
                odometer_km=payload.odometer_km,
                calculated_mileage=payload.mileage_after_repair,
                calculation_method="after_repair",
                is_verified=True,
                notes=f"Post-repair mileage ({payload.repair_category})",
            )
        )

    db.flush()
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()

    comparison = None
    if payload.mileage_before_repair and payload.mileage_after_repair:
        diff = round(payload.mileage_after_repair - payload.mileage_before_repair, 2)
        comparison = {
            "before": payload.mileage_before_repair,
            "after": payload.mileage_after_repair,
            "change": diff,
            "summary": (
                "Mileage changed after repair; vehicle condition and maintenance may be contributing factors. "
                "Range predictions have been updated."
            ),
        }

    return {
        "id": record.id,
        "comparison": comparison,
        "updated_health_score": profile["health"]["health_score"],
        "updated_mileage": profile["predicted_mileage"],
    }


@router.get("/{vehicle_id}/mileage-history")
def get_mileage_history(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    records = (
        db.query(MileageRecord)
        .filter_by(user_vehicle_id=vehicle.id)
        .order_by(MileageRecord.recorded_date.asc(), MileageRecord.id.asc())
        .all()
    )
    return {
        "vehicle_id": vehicle.id,
        "claimed_mileage": vehicle.model.claimed_mileage,
        "current_personalized_mileage": vehicle.personalized_mileage,
        "mileage_source": vehicle.mileage_source,
        "mileage_unit": vehicle.model.mileage_unit,
        "records": [
            {
                "id": r.id,
                "recorded_date": r.recorded_date.isoformat(),
                "odometer_km": r.odometer_km,
                "distance_delta_km": r.distance_delta_km,
                "fuel_consumed_qty": r.fuel_consumed_qty,
                "calculated_mileage": r.calculated_mileage,
                "calculation_method": r.calculation_method,
                "is_verified": r.is_verified,
                "notes": r.notes,
            }
            for r in records
        ],
    }


@router.post("/{vehicle_id}/mileage", status_code=status.HTTP_201_CREATED)
def add_manual_mileage(
    vehicle_id: int,
    payload: ManualMileageEntry,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    vehicle = _get_owned_vehicle(db, vehicle_id, current_user.id)
    rec = MileageRecord(
        user_vehicle_id=vehicle.id,
        recorded_date=payload.recorded_date,
        odometer_km=payload.odometer_km,
        calculated_mileage=payload.calculated_mileage,
        calculation_method=payload.calculation_method,
        is_verified=False,
        notes=payload.notes,
    )
    db.add(rec)
    vehicle.user_known_mileage = payload.calculated_mileage
    db.flush()
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    db.commit()
    return {
        "id": rec.id,
        "updated_mileage": profile["predicted_mileage"],
        "mileage_source": profile["prediction_source"],
    }
