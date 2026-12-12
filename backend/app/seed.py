"""Database seeding for vehicle categories, vehicle models, fuel companies, grades, and specs."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from .config import settings
from .models import (
    FuelCompany,
    FuelGrade,
    FuelPrice,
    FuelSpecification,
    MLModelVersion,
    VehicleCatalogueModel,
    VehicleCatalogueVariant,
    VehicleCategory,
    VehicleManufacturer,
    VehicleModel,
)


def seed_database(db: Session, ml_report: Optional[dict] = None) -> None:
    # 1. Vehicle Categories
    categories_seed = [
        ("two_wheeler", "Two-Wheelers", "Motorcycles, Scooters, Sports Bikes & Commuter Bikes", "litres"),
        ("three_wheeler", "Three-Wheelers", "Passenger Auto Rickshaws, Cargo Autos & Commercial Three-Wheelers", "litres"),
        ("four_wheeler", "Four-Wheelers", "Hatchbacks, Sedans, SUVs & MPVs", "litres"),
        ("heavy_vehicle", "Heavy Vehicles", "Trucks, Buses, Lorries & Heavy Commercial Vehicles", "litres"),
    ]
    cat_map: dict[str, VehicleCategory] = {}
    for code, display_name, desc, unit in categories_seed:
        existing = db.query(VehicleCategory).filter_by(code=code).first()
        if not existing:
            existing = VehicleCategory(
                code=code, display_name=display_name, description=desc, default_fuel_unit=unit
            )
            db.add(existing)
            db.flush()
        cat_map[code] = existing

    # 2. Vehicle Models from CSV
    data_dir = Path(settings.ML_DATA_DIR)
    vehicles_csv = data_dir / "vehicles_dataset.csv"
    if vehicles_csv.exists() and db.query(VehicleModel).count() == 0:
        with vehicles_csv.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                cat = cat_map.get(row["category_code"])
                if not cat:
                    continue
                db.add(
                    VehicleModel(
                        category_id=cat.id,
                        subcategory=row["subcategory"],
                        manufacturer=row["manufacturer"],
                        model_name=row["model_name"],
                        engine_variant=row["engine_variant"],
                        fuel_type=row["fuel_type"],
                        engine_capacity_cc=int(float(row["engine_capacity_cc"])),
                        claimed_mileage=float(row["claimed_mileage"]),
                        mileage_unit=row["mileage_unit"],
                        tank_capacity=float(row["tank_capacity"]),
                        optimal_speed_kmh=float(row["optimal_speed_kmh"]),
                        max_safe_speed_kmh=float(row["max_safe_speed_kmh"]),
                        kerb_weight_kg=float(row["kerb_weight_kg"]) if row.get("kerb_weight_kg") else None,
                        is_custom=False,
                    )
                )

    # 2B. Seed Normalized Indian Vehicle Catalogue from JSON
    catalogue_json = data_dir / "indian_vehicle_catalogue.json"
    if catalogue_json.exists() and db.query(VehicleCatalogueModel).count() == 0:
        entries = json.loads(catalogue_json.read_text(encoding="utf-8"))
        mfg_cache: dict[str, VehicleManufacturer] = {
            m.name: m for m in db.query(VehicleManufacturer).all()
        }
        for entry in entries:
            cat = cat_map.get(entry["category_code"])
            if not cat:
                continue
            mfg_name = entry["manufacturer"].strip()
            mfg = mfg_cache.get(mfg_name)
            if not mfg:
                mfg = VehicleManufacturer(name=mfg_name, country="India")
                db.add(mfg)
                db.flush()
                mfg_cache[mfg_name] = mfg

            cat_model = VehicleCatalogueModel(
                category_id=cat.id,
                manufacturer_id=mfg.id,
                model_name=entry["model_name"].strip(),
                subcategory=entry["subcategory"].strip(),
                data_source=entry["variants"][0].get("data_source", "Official Manufacturer Specification"),
                verification_status=entry["variants"][0].get("verification_status", "verified"),
                last_updated_date=date.today(),
            )
            db.add(cat_model)
            db.flush()

            for year in entry.get("years", [2024]):
                for var in entry.get("variants", []):
                    # Find or create matching runtime VehicleModel for ML prediction compatibility
                    fuel_type = var["fuel_type"].lower()
                    claimed = var.get("claimed_mileage")
                    fallback_mileage = claimed if claimed is not None else 15.0
                    tank_cap = var.get("tank_or_battery_capacity") or 30.0
                    vm = (
                        db.query(VehicleModel)
                        .filter_by(
                            manufacturer=mfg_name,
                            model_name=entry["model_name"].strip(),
                            engine_variant=var["variant_name"],
                            fuel_type=fuel_type,
                        )
                        .first()
                    )
                    if not vm:
                        vm = VehicleModel(
                            category_id=cat.id,
                            subcategory=entry["subcategory"].strip(),
                            manufacturer=mfg_name,
                            model_name=entry["model_name"].strip(),
                            engine_variant=var["variant_name"],
                            fuel_type=fuel_type,
                            engine_capacity_cc=int(var.get("engine_capacity_cc", 1000)),
                            claimed_mileage=float(fallback_mileage),
                            mileage_unit=var.get("mileage_unit", "km/l"),
                            tank_capacity=float(tank_cap),
                            optimal_speed_kmh=float(var.get("optimal_speed_kmh", 50.0)),
                            max_safe_speed_kmh=float(var.get("max_safe_speed_kmh", 90.0)),
                            kerb_weight_kg=var.get("kerb_weight_kg"),
                            transmission=var.get("transmission"),
                            capacity_unit=var.get("capacity_unit", "litres"),
                            data_source=var.get("data_source", "Official Manufacturer Specification"),
                            verification_status=var.get("verification_status", "verified"),
                            is_custom=False,
                        )
                        db.add(vm)
                        db.flush()

                    db.add(
                        VehicleCatalogueVariant(
                            catalogue_model_id=cat_model.id,
                            model_year=int(year),
                            variant_name=var["variant_name"],
                            fuel_type=fuel_type,
                            engine_or_motor_capacity=var["engine_or_motor_capacity"],
                            engine_capacity_cc=int(var.get("engine_capacity_cc", 1000)),
                            motor_power_kw=var.get("motor_power_kw"),
                            transmission=var.get("transmission"),
                            tank_or_battery_capacity=var.get("tank_or_battery_capacity"),
                            capacity_unit=var.get("capacity_unit", "litres"),
                            claimed_mileage=claimed,
                            mileage_unit=var.get("mileage_unit", "km/l"),
                            optimal_speed_kmh=float(var.get("optimal_speed_kmh", 50.0)),
                            max_safe_speed_kmh=float(var.get("max_safe_speed_kmh", 90.0)),
                            kerb_weight_kg=var.get("kerb_weight_kg"),
                            data_source=var.get("data_source", "Official Manufacturer Specification"),
                            verification_status=var.get("verification_status", "verified"),
                            last_updated_date=date.today(),
                            linked_vehicle_model_id=vm.id,
                        )
                    )

    # 3. Fuel Companies
    companies_seed = [
        ("bpcl", "Bharat Petroleum (BPCL)", "BPCL", "https://www.bharatpetroleum.in"),
        ("nayara", "Nayara Energy", "Nayara", "https://www.nayaraenergy.com"),
        ("iocl", "Indian Oil (IOCL)", "IndianOil", "https://iocl.com"),
        ("hpcl", "Hindustan Petroleum (HPCL)", "HPCL", "https://www.hindustanpetroleum.com"),
        ("reliance", "Reliance (Jio-bp)", "Reliance", "https://www.jiobp.com"),
        ("other", "Other Fuel Stations", "Other", None),
    ]
    comp_map: dict[str, FuelCompany] = {}
    for code, name, short_name, website in companies_seed:
        existing = db.query(FuelCompany).filter_by(code=code).first()
        if not existing:
            existing = FuelCompany(code=code, name=name, short_name=short_name, website=website)
            db.add(existing)
            db.flush()
        comp_map[code] = existing

    # 4. Fuel Grades & Specifications from CSV
    specs_csv = data_dir / "fuel_specifications.csv"
    if specs_csv.exists() and db.query(FuelSpecification).count() == 0:
        with specs_csv.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                comp = comp_map.get(row["company_code"])
                if not comp:
                    continue
                is_prem = row["is_premium"].strip().lower() == "true"
                grade = (
                    db.query(FuelGrade)
                    .filter_by(company_id=comp.id, fuel_type=row["fuel_type"], grade_name=row["fuel_grade"])
                    .first()
                )
                if not grade:
                    grade = FuelGrade(
                        company_id=comp.id,
                        fuel_type=row["fuel_type"],
                        grade_name=row["fuel_grade"],
                        is_premium=is_prem,
                        octane_or_cetane_rating="RON 95" if "95" in row["fuel_grade"] else ("RON 100" if "100" in row["fuel_grade"] else None),
                    )
                    db.add(grade)
                    db.flush()

                ver_date = None
                if row.get("last_verification_date"):
                    ver_date = date.fromisoformat(row["last_verification_date"])

                db.add(
                    FuelSpecification(
                        company_id=comp.id,
                        grade_id=grade.id,
                        fuel_type=row["fuel_type"],
                        min_density_kg_m3=float(row["min_density_kg_m3"]) if row.get("min_density_kg_m3") else None,
                        max_density_kg_m3=float(row["max_density_kg_m3"]) if row.get("max_density_kg_m3") else None,
                        reference_temp_c=float(row["reference_temp_c"]) if row.get("reference_temp_c") else 15.0,
                        measured_density_kg_m3=float(row["measured_density_kg_m3"]) if row.get("measured_density_kg_m3") else None,
                        is_measured_by_user=False,
                        data_source=row["data_source"],
                        last_verification_date=ver_date,
                        notes=row.get("notes"),
                    )
                )

    # 4B. Seed clearly labelled sample reference retail fuel prices (never claimed as live)
    if db.query(FuelPrice).filter(FuelPrice.source == "sample_reference_price").count() == 0:
        sample_prices = [
            ("bpcl", "petrol", "Regular Petrol (MS)", "Bengaluru", 102.86, "litres"),
            ("bpcl", "petrol", "Speed Petrol (Premium)", "Bengaluru", 109.90, "litres"),
            ("bpcl", "diesel", "Regular Diesel (HSD)", "Bengaluru", 88.94, "litres"),
            ("iocl", "petrol", "Regular Petrol (MS)", "Bengaluru", 102.86, "litres"),
            ("iocl", "petrol", "XP95 (95 Octane)", "Bengaluru", 109.50, "litres"),
            ("iocl", "diesel", "Regular Diesel (HSD)", "Bengaluru", 88.94, "litres"),
            ("iocl", "cng", "CNG", "Bengaluru", 89.00, "kg"),
            ("iocl", "lpg", "Auto LPG", "Bengaluru", 68.50, "litres"),
            ("hpcl", "petrol", "Regular Petrol (MS)", "Bengaluru", 102.86, "litres"),
            ("hpcl", "diesel", "Regular Diesel (HSD)", "Bengaluru", 88.94, "litres"),
            ("nayara", "petrol", "Regular Petrol (MS)", "Bengaluru", 102.80, "litres"),
            ("nayara", "diesel", "Regular Diesel (HSD)", "Bengaluru", 88.88, "litres"),
            ("reliance", "petrol", "Regular Petrol (MS)", "Bengaluru", 102.75, "litres"),
            ("reliance", "diesel", "Regular Diesel (HSD)", "Bengaluru", 88.85, "litres"),
            ("other", "ev", "Public DC Fast Charging", "Bengaluru", 18.00, "kWh"),
        ]
        for c_code, f_type, g_name, city, price, unit in sample_prices:
            comp = comp_map.get(c_code)
            if comp:
                db.add(
                    FuelPrice(
                        company_id=comp.id,
                        fuel_type=f_type,
                        grade_name=g_name,
                        city=city,
                        price_per_unit=price,
                        currency="INR",
                        unit=unit,
                        source="sample_reference_price",
                    )
                )

    # 5. Record ML Model Versions if evaluation report exists
    if ml_report and db.query(MLModelVersion).count() == 0:
        version = ml_report.get("version", "1.0.0")
        for comp_rep in ml_report.get("components", []):
            selected_algo = comp_rep["selected_algorithm"]
            best_bench = next(
                (b for b in comp_rep["benchmarks"] if b["algorithm"] == selected_algo),
                comp_rep["benchmarks"][0],
            )
            db.add(
                MLModelVersion(
                    model_name=comp_rep["component"],
                    algorithm=selected_algo,
                    version=version,
                    training_data_source="synthetic_physics_sample_80_20_split",
                    train_samples=best_bench["train_samples"],
                    test_samples=best_bench["test_samples"],
                    mae=best_bench["mae"],
                    rmse=best_bench["rmse"],
                    r2_score=best_bench["r2_score"],
                    artifact_path=comp_rep["artifact_path"],
                    is_active=True,
                )
            )

    db.commit()
