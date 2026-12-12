"""SQLAlchemy ORM Models for all 18 FuelWise AI tables."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# 1. Users
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    firebase_uid: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    preferred_fuel_company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    default_safety_reserve_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    font_scale: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    vehicles: Mapped[list["UserVehicle"]] = relationship(back_populates="user", cascade="all, delete-orphan")


# 2. VehicleCategories
class VehicleCategory(Base):
    __tablename__ = "vehicle_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    default_fuel_unit: Mapped[str] = mapped_column(String(20), default="litres", nullable=False)


# 3. VehicleModels
class VehicleModel(Base):
    __tablename__ = "vehicle_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("vehicle_categories.id"), nullable=False)
    subcategory: Mapped[str] = mapped_column(String(80), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    engine_variant: Mapped[str] = mapped_column(String(100), nullable=False)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    engine_capacity_cc: Mapped[int] = mapped_column(Integer, nullable=False)
    claimed_mileage: Mapped[float] = mapped_column(Float, nullable=False)
    mileage_unit: Mapped[str] = mapped_column(String(20), default="km/l", nullable=False)
    tank_capacity: Mapped[float] = mapped_column(Float, nullable=False)
    optimal_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    max_safe_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    kerb_weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    transmission: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    capacity_unit: Mapped[str] = mapped_column(String(20), default="litres", nullable=False)
    data_source: Mapped[str] = mapped_column(String(200), default="Official Manufacturer Specification", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="verified", nullable=False)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    category: Mapped["VehicleCategory"] = relationship()


# 4. UserVehicles
class UserVehicle(Base):
    __tablename__ = "user_vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    model_id: Mapped[int] = mapped_column(ForeignKey("vehicle_models.id"), nullable=False)
    nickname: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    registration_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    manufacturing_year: Mapped[int] = mapped_column(Integer, nullable=False)
    current_odometer_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    user_known_mileage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    personalized_mileage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mileage_source: Mapped[str] = mapped_column(String(40), default="estimated_baseline", nullable=False)
    available_fuel_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    preferred_fuel_company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    preferred_fuel_grade_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped["User"] = relationship(back_populates="vehicles")
    model: Mapped["VehicleModel"] = relationship()
    health: Mapped[Optional["VehicleHealth"]] = relationship(
        back_populates="vehicle", uselist=False, cascade="all, delete-orphan"
    )


# 5. VehicleHealth
class VehicleHealth(Base):
    __tablename__ = "vehicle_health"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    health_score: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    condition_status: Mapped[str] = mapped_column(String(40), default="good", nullable=False)
    wear_factor: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    last_service_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_service_odometer_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    next_recommended_service_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    has_accident_history: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    vehicle: Mapped["UserVehicle"] = relationship(back_populates="health")


# 6. MaintenanceRecords
class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    service_type: Mapped[str] = mapped_column(String(80), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    odometer_km: Mapped[float] = mapped_column(Float, nullable=False)
    cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    service_center: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 7. RepairRecords
class RepairRecord(Base):
    __tablename__ = "repair_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    repair_category: Mapped[str] = mapped_column(String(80), nullable=False)
    incident_date: Mapped[date] = mapped_column(Date, nullable=False)
    repair_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    odometer_km: Mapped[float] = mapped_column(Float, nullable=False)
    is_accident_related: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    damage_severity: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    mileage_before_repair: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mileage_after_repair: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    repair_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 8. MileageRecords
class MileageRecord(Base):
    __tablename__ = "mileage_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    recorded_date: Mapped[date] = mapped_column(Date, nullable=False)
    odometer_km: Mapped[float] = mapped_column(Float, nullable=False)
    distance_delta_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fuel_consumed_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    calculated_mileage: Mapped[float] = mapped_column(Float, nullable=False)
    calculation_method: Mapped[str] = mapped_column(String(40), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 9. FuelCompanies
class FuelCompany(Base):
    __tablename__ = "fuel_companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_name: Mapped[str] = mapped_column(String(40), nullable=False)
    website: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


# 10. FuelGrades
class FuelGrade(Base):
    __tablename__ = "fuel_grades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("fuel_companies.id", ondelete="CASCADE"), nullable=False)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    grade_name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    octane_or_cetane_rating: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)


# 11. FuelSpecifications
class FuelSpecification(Base):
    __tablename__ = "fuel_specifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("fuel_companies.id", ondelete="CASCADE"), nullable=False)
    grade_id: Mapped[int] = mapped_column(ForeignKey("fuel_grades.id", ondelete="CASCADE"), nullable=False)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    min_density_kg_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_density_kg_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_temp_c: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    measured_density_kg_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_measured_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    uploaded_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    data_source: Mapped[str] = mapped_column(String(200), nullable=False)
    last_verification_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 12. RefuellingRecords
class RefuellingRecord(Base):
    __tablename__ = "refuelling_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    company_id: Mapped[int] = mapped_column(ForeignKey("fuel_companies.id"), nullable=False)
    grade_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fuel_grades.id"), nullable=True)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="litres", nullable=False)
    price_per_unit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    odometer_km: Mapped[float] = mapped_column(Float, nullable=False)
    is_full_tank: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    station_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    measured_density_kg_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    refuel_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# 13. FuelPrices
class FuelPrice(Base):
    __tablename__ = "fuel_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fuel_companies.id"), nullable=True)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    grade_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    city: Mapped[str] = mapped_column(String(100), default="Default", nullable=False)
    price_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="litres", nullable=False)
    source: Mapped[str] = mapped_column(String(80), default="manual_user_entry", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 14. Trips
class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    user_vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("user_vehicles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    origin_name: Mapped[str] = mapped_column(String(255), nullable=False)
    origin_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    origin_lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    destination_name: Mapped[str] = mapped_column(String(255), nullable=False)
    destination_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    destination_lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_round_trip: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    expected_speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    traffic_level: Mapped[str] = mapped_column(String(30), default="unknown", nullable=False)
    predicted_mileage: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_fuel_required: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    feasibility_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    selected_route_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_saved_route: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trip_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 15. RoutePredictions
class RoutePrediction(Base):
    __tablename__ = "route_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trip_id: Mapped[Optional[int]] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), nullable=True)
    user_vehicle_id: Mapped[int] = mapped_column(ForeignKey("user_vehicles.id", ondelete="CASCADE"), nullable=False)
    route_label: Mapped[str] = mapped_column(String(40), nullable=False)
    route_summary: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    duration_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    traffic_condition: Mapped[str] = mapped_column(String(40), nullable=False)
    traffic_data_source: Mapped[str] = mapped_column(String(60), nullable=False)
    estimated_fuel_consumed: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    remaining_fuel_after: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    polyline_encoded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 16. FuelConsumptionRecords
class FuelConsumptionRecord(Base):
    __tablename__ = "fuel_consumption_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    user_vehicle_id: Mapped[int] = mapped_column(ForeignKey("user_vehicles.id", ondelete="CASCADE"), nullable=False)
    trip_id: Mapped[Optional[int]] = mapped_column(ForeignKey("trips.id", ondelete="SET NULL"), nullable=True)
    actual_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    actual_fuel_consumed: Mapped[float] = mapped_column(Float, nullable=False)
    actual_mileage: Mapped[float] = mapped_column(Float, nullable=False)
    average_speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    traffic_condition: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    fuel_company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fuel_companies.id"), nullable=True)
    is_validated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 17. PredictionFeedback
class PredictionFeedback(Base):
    __tablename__ = "prediction_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), nullable=False)
    user_vehicle_id: Mapped[int] = mapped_column(ForeignKey("user_vehicles.id", ondelete="CASCADE"), nullable=False)
    predicted_fuel_consumed: Mapped[float] = mapped_column(Float, nullable=False)
    actual_fuel_consumed: Mapped[float] = mapped_column(Float, nullable=False)
    actual_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    actual_remaining_fuel: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    average_speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    traffic_condition: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    accuracy_rating: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    comments: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_cleaned_for_training: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 18. MLModelVersions
class MLModelVersion(Base):
    __tablename__ = "ml_model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    training_data_source: Mapped[str] = mapped_column(String(120), nullable=False)
    train_samples: Mapped[int] = mapped_column(Integer, nullable=False)
    test_samples: Mapped[int] = mapped_column(Integer, nullable=False)
    mae: Mapped[float] = mapped_column(Float, nullable=False)
    rmse: Mapped[float] = mapped_column(Float, nullable=False)
    r2_score: Mapped[float] = mapped_column(Float, nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# 19. VehicleManufacturers
class VehicleManufacturer(Base):
    __tablename__ = "vehicle_manufacturers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    country: Mapped[Optional[str]] = mapped_column(String(80), default="India")
    website: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    models: Mapped[list["VehicleCatalogueModel"]] = relationship(back_populates="manufacturer", cascade="all, delete-orphan")


# 20. VehicleCatalogueModels
class VehicleCatalogueModel(Base):
    __tablename__ = "vehicle_catalogue_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("vehicle_categories.id"), index=True, nullable=False)
    manufacturer_id: Mapped[int] = mapped_column(ForeignKey("vehicle_manufacturers.id", ondelete="CASCADE"), index=True, nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    subcategory: Mapped[str] = mapped_column(String(80), nullable=False)
    image_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    data_source: Mapped[str] = mapped_column(String(200), default="Official Manufacturer Specification", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="verified", nullable=False)
    last_updated_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)

    category: Mapped["VehicleCategory"] = relationship()
    manufacturer: Mapped["VehicleManufacturer"] = relationship(back_populates="models")
    variants: Mapped[list["VehicleCatalogueVariant"]] = relationship(back_populates="catalogue_model", cascade="all, delete-orphan")


# 21. VehicleCatalogueVariants
class VehicleCatalogueVariant(Base):
    __tablename__ = "vehicle_catalogue_variants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    catalogue_model_id: Mapped[int] = mapped_column(ForeignKey("vehicle_catalogue_models.id", ondelete="CASCADE"), index=True, nullable=False)
    model_year: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    variant_name: Mapped[str] = mapped_column(String(120), nullable=False)
    fuel_type: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    engine_or_motor_capacity: Mapped[str] = mapped_column(String(80), nullable=False)
    engine_capacity_cc: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    motor_power_kw: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    transmission: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    tank_or_battery_capacity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    capacity_unit: Mapped[str] = mapped_column(String(20), default="litres", nullable=False)
    claimed_mileage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mileage_unit: Mapped[str] = mapped_column(String(20), default="km/l", nullable=False)
    optimal_speed_kmh: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    max_safe_speed_kmh: Mapped[float] = mapped_column(Float, default=90.0, nullable=False)
    kerb_weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    data_source: Mapped[str] = mapped_column(String(200), default="Official Manufacturer Specification", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="verified", nullable=False)
    last_updated_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    linked_vehicle_model_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vehicle_models.id"), nullable=True)

    catalogue_model: Mapped["VehicleCatalogueModel"] = relationship(back_populates="variants")
