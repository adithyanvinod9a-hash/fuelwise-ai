"""Searchable, Expandable Indian Vehicle Catalogue Endpoints."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import (
    User,
    VehicleCatalogueModel,
    VehicleCatalogueVariant,
    VehicleCategory,
    VehicleManufacturer,
    VehicleModel,
)
from ..schemas import AdminCatalogueCreateRequest
from ..security import get_current_user
from ..services.vehicle_intelligence import get_fuel_unit, get_mileage_unit

router = APIRouter(prefix="/catalogue", tags=["Indian Vehicle Catalogue"])

_POPULAR_SUGGESTIONS = [
    "Pulsar",
    "Activa",
    "Apache",
    "Splendor",
    "Classic 350",
    "Swift",
    "Nexon",
    "Creta",
    "i20",
    "Scorpio",
    "Thar",
    "Innova",
    "Fortuner",
    "Nexon EV",
]


@router.get("/categories")
def list_catalogue_categories(db: Session = Depends(get_db)):
    cats = db.query(VehicleCategory).order_by(VehicleCategory.id.asc()).all()
    counts = dict(
        db.query(VehicleCatalogueModel.category_id, func.count(VehicleCatalogueModel.id))
        .group_by(VehicleCatalogueModel.category_id)
        .all()
    )
    return [
        {
            "id": c.id,
            "code": c.code,
            "display_name": c.display_name,
            "description": c.description,
            "model_count": int(counts.get(c.id, 0)),
        }
        for c in cats
    ]


@router.get("/search")
def search_catalogue(
    q: Optional[str] = Query(default=None, description="Search manufacturer, model, or vehicle name"),
    category_code: Optional[str] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=12, ge=1, le=30),
    db: Session = Depends(get_db),
):
    query = (
        db.query(VehicleCatalogueModel)
        .join(VehicleManufacturer)
        .join(VehicleCategory)
        .options(
            joinedload(VehicleCatalogueModel.manufacturer),
            joinedload(VehicleCatalogueModel.category),
            joinedload(VehicleCatalogueModel.variants),
        )
    )

    if category_code:
        query = query.filter(VehicleCategory.code == category_code)
    if fuel_type:
        query = query.filter(
            VehicleCatalogueModel.variants.any(VehicleCatalogueVariant.fuel_type == fuel_type.lower())
        )
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                VehicleManufacturer.name.ilike(term),
                VehicleCatalogueModel.model_name.ilike(term),
                VehicleCatalogueModel.subcategory.ilike(term),
                func.concat(VehicleManufacturer.name, " ", VehicleCatalogueModel.model_name).ilike(term)
                if db.bind.dialect.name != "sqlite"
                else (VehicleManufacturer.name + " " + VehicleCatalogueModel.model_name).ilike(term),
            )
        )

    total = query.count()
    offset = (page - 1) * limit
    models = (
        query.order_by(VehicleManufacturer.name.asc(), VehicleCatalogueModel.model_name.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = []
    for m in models:
        years = sorted({v.model_year for v in m.variants}, reverse=True)
        fuels = sorted({v.fuel_type for v in m.variants})
        items.append(
            {
                "catalogue_model_id": m.id,
                "category_code": m.category.code,
                "category_name": m.category.display_name,
                "subcategory": m.subcategory,
                "manufacturer_id": m.manufacturer_id,
                "manufacturer": m.manufacturer.name,
                "model_name": m.model_name,
                "image_ref": m.image_ref,
                "available_years": years,
                "fuel_types": fuels,
                "variant_count": len({v.variant_name for v in m.variants}),
                "data_source": m.data_source,
                "verification_status": m.verification_status,
                "last_updated_date": m.last_updated_date.isoformat(),
            }
        )

    # Dynamic autocomplete suggestions matching typed prefix
    suggestions: list[str] = []
    if q and q.strip():
        qt = q.strip().lower()
        for m in items:
            label = f"{m['manufacturer']} {m['model_name']}"
            if label not in suggestions:
                suggestions.append(label)
        for p in _POPULAR_SUGGESTIONS:
            if qt in p.lower() and p not in suggestions:
                suggestions.append(p)
        suggestions = suggestions[:8]
    else:
        suggestions = _POPULAR_SUGGESTIONS

    return {
        "page": page,
        "limit": limit,
        "total": total,
        "has_more": (offset + len(items)) < total,
        "suggestions": suggestions,
        "items": items,
    }


@router.get("/manufacturers")
def list_manufacturers(
    category_code: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(VehicleManufacturer).filter(VehicleManufacturer.is_active.is_(True))
    if category_code:
        query = query.filter(
            VehicleManufacturer.models.any(
                VehicleCatalogueModel.category.has(VehicleCategory.code == category_code)
            )
        )
    if q and q.strip():
        query = query.filter(VehicleManufacturer.name.ilike(f"%{q.strip()}%"))

    mfgs = query.order_by(VehicleManufacturer.name.asc()).all()
    results = []
    for mfg in mfgs:
        model_q = db.query(VehicleCatalogueModel).filter(VehicleCatalogueModel.manufacturer_id == mfg.id)
        if category_code:
            model_q = model_q.filter(VehicleCatalogueModel.category.has(VehicleCategory.code == category_code))
        results.append(
            {
                "id": mfg.id,
                "name": mfg.name,
                "country": mfg.country,
                "model_count": model_q.count(),
            }
        )
    return results


@router.get("/models")
def list_manufacturer_models(
    manufacturer_id: Optional[int] = Query(default=None),
    category_code: Optional[str] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = (
        db.query(VehicleCatalogueModel)
        .options(
            joinedload(VehicleCatalogueModel.manufacturer),
            joinedload(VehicleCatalogueModel.category),
            joinedload(VehicleCatalogueModel.variants),
        )
    )
    if manufacturer_id is not None:
        query = query.filter(VehicleCatalogueModel.manufacturer_id == manufacturer_id)
    if category_code:
        query = query.filter(VehicleCatalogueModel.category.has(VehicleCategory.code == category_code))
    if fuel_type:
        query = query.filter(
            VehicleCatalogueModel.variants.any(VehicleCatalogueVariant.fuel_type == fuel_type.lower())
        )
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                VehicleCatalogueModel.model_name.ilike(term),
                VehicleCatalogueModel.subcategory.ilike(term),
            )
        )
    rows = query.order_by(VehicleCatalogueModel.model_name.asc()).all()
    return [
        {
            "catalogue_model_id": m.id,
            "category_code": m.category.code,
            "category_name": m.category.display_name,
            "subcategory": m.subcategory,
            "manufacturer": m.manufacturer.name,
            "model_name": m.model_name,
            "available_years": sorted({v.model_year for v in m.variants}, reverse=True),
            "fuel_types": sorted({v.fuel_type for v in m.variants}),
            "verification_status": m.verification_status,
            "data_source": m.data_source,
        }
        for m in rows
    ]


@router.get("/models/{catalogue_model_id}/years")
def list_model_years(catalogue_model_id: int, db: Session = Depends(get_db)):
    model = db.get(VehicleCatalogueModel, catalogue_model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Catalogue model not found.")
    years = (
        db.query(VehicleCatalogueVariant.model_year)
        .filter(VehicleCatalogueVariant.catalogue_model_id == catalogue_model_id)
        .distinct()
        .order_by(VehicleCatalogueVariant.model_year.desc())
        .all()
    )
    return {"catalogue_model_id": catalogue_model_id, "years": [y[0] for y in years]}


@router.get("/models/{catalogue_model_id}/variants")
def list_model_variants(
    catalogue_model_id: int,
    year: Optional[int] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    model = (
        db.query(VehicleCatalogueModel)
        .options(joinedload(VehicleCatalogueModel.manufacturer), joinedload(VehicleCatalogueModel.category))
        .filter(VehicleCatalogueModel.id == catalogue_model_id)
        .first()
    )
    if not model:
        raise HTTPException(status_code=404, detail="Catalogue model not found.")

    q = db.query(VehicleCatalogueVariant).filter(VehicleCatalogueVariant.catalogue_model_id == catalogue_model_id)
    if year is not None:
        q = q.filter(VehicleCatalogueVariant.model_year == year)
    if fuel_type:
        q = q.filter(VehicleCatalogueVariant.fuel_type == fuel_type.lower())

    variants = q.order_by(VehicleCatalogueVariant.model_year.desc(), VehicleCatalogueVariant.variant_name.asc()).all()
    return {
        "catalogue_model_id": model.id,
        "category_code": model.category.code,
        "category_name": model.category.display_name,
        "subcategory": model.subcategory,
        "manufacturer": model.manufacturer.name,
        "model_name": model.model_name,
        "variants": [
            {
                "id": v.id,
                "model_year": v.model_year,
                "variant_name": v.variant_name,
                "fuel_type": v.fuel_type,
                "engine_or_motor_capacity": v.engine_or_motor_capacity,
                "engine_capacity_cc": v.engine_capacity_cc,
                "motor_power_kw": v.motor_power_kw,
                "transmission": v.transmission,
                "tank_or_battery_capacity": v.tank_or_battery_capacity,
                "capacity_unit": v.capacity_unit,
                "claimed_mileage": v.claimed_mileage,
                "mileage_unit": v.mileage_unit,
                "data_source": v.data_source,
                "verification_status": v.verification_status,
                "last_updated_date": v.last_updated_date.isoformat(),
                "linked_vehicle_model_id": v.linked_vehicle_model_id,
            }
            for v in variants
        ],
    }


@router.post("/admin/models", status_code=status.HTTP_201_CREATED)
def add_catalogue_entry(
    payload: AdminCatalogueCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Expandable admin-friendly endpoint to add new manufacturers, models, years, and variants."""
    cat = db.query(VehicleCategory).filter_by(code=payload.category_code).first()
    if not cat:
        raise HTTPException(status_code=400, detail="Invalid vehicle category code.")

    mfg = db.query(VehicleManufacturer).filter(func.lower(VehicleManufacturer.name) == payload.manufacturer.strip().lower()).first()
    if not mfg:
        mfg = VehicleManufacturer(name=payload.manufacturer.strip(), country="India")
        db.add(mfg)
        db.flush()

    cat_model = (
        db.query(VehicleCatalogueModel)
        .filter(
            VehicleCatalogueModel.manufacturer_id == mfg.id,
            func.lower(VehicleCatalogueModel.model_name) == payload.model_name.strip().lower(),
        )
        .first()
    )
    if not cat_model:
        cat_model = VehicleCatalogueModel(
            category_id=cat.id,
            manufacturer_id=mfg.id,
            model_name=payload.model_name.strip(),
            subcategory=payload.subcategory.strip(),
            data_source=payload.data_source,
            verification_status=payload.verification_status,
            last_updated_date=date.today(),
        )
        db.add(cat_model)
        db.flush()

    cap_unit = payload.capacity_unit or get_fuel_unit(payload.fuel_type)
    mil_unit = get_mileage_unit(payload.fuel_type)
    fallback_mil = payload.claimed_mileage if payload.claimed_mileage is not None else 15.0
    tank_cap = payload.tank_or_battery_capacity or 30.0

    vm = VehicleModel(
        category_id=cat.id,
        subcategory=payload.subcategory.strip(),
        manufacturer=mfg.name,
        model_name=cat_model.model_name,
        engine_variant=payload.variant_name.strip(),
        fuel_type=payload.fuel_type.lower(),
        engine_capacity_cc=payload.engine_capacity_cc,
        claimed_mileage=float(fallback_mil),
        mileage_unit=mil_unit,
        tank_capacity=float(tank_cap),
        optimal_speed_kmh=50.0,
        max_safe_speed_kmh=90.0,
        transmission=payload.transmission,
        capacity_unit=cap_unit,
        data_source=payload.data_source,
        verification_status=payload.verification_status,
        is_custom=False,
        created_by_user_id=current_user.id,
    )
    db.add(vm)
    db.flush()

    created_ids = []
    for yr in payload.model_years:
        var = VehicleCatalogueVariant(
            catalogue_model_id=cat_model.id,
            model_year=int(yr),
            variant_name=payload.variant_name.strip(),
            fuel_type=payload.fuel_type.lower(),
            engine_or_motor_capacity=payload.engine_or_motor_capacity.strip(),
            engine_capacity_cc=payload.engine_capacity_cc,
            motor_power_kw=payload.motor_power_kw,
            transmission=payload.transmission,
            tank_or_battery_capacity=payload.tank_or_battery_capacity,
            capacity_unit=cap_unit,
            claimed_mileage=payload.claimed_mileage,
            mileage_unit=mil_unit,
            data_source=payload.data_source,
            verification_status=payload.verification_status,
            last_updated_date=date.today(),
            linked_vehicle_model_id=vm.id,
        )
        db.add(var)
        db.flush()
        created_ids.append(var.id)

    db.commit()
    return {
        "catalogue_model_id": cat_model.id,
        "manufacturer": mfg.name,
        "model_name": cat_model.model_name,
        "created_variant_ids": created_ids,
    }
