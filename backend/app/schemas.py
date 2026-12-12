"""Pydantic v2 request and response schemas for FuelWise AI."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


# --- Auth & User ---
class UserRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    phone: Optional[str] = Field(default=None, max_length=30)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr
    new_password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    preferred_fuel_company_id: Optional[int] = None
    default_safety_reserve_pct: Optional[float] = Field(default=None, ge=5.0, le=40.0)
    font_scale: Optional[float] = Field(default=None, ge=0.8, le=1.5)


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: str
    phone: Optional[str]
    preferred_fuel_company_id: Optional[int]
    default_safety_reserve_pct: float
    font_scale: float
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- Vehicles ---
class VehicleCategoryOut(BaseModel):
    id: int
    code: str
    display_name: str
    description: Optional[str]
    default_fuel_unit: str

    model_config = {"from_attributes": True}


class VehicleModelOut(BaseModel):
    id: int
    category_id: int
    category_code: Optional[str] = None
    subcategory: str
    manufacturer: str
    model_name: str
    engine_variant: str
    fuel_type: str
    engine_capacity_cc: int
    claimed_mileage: float
    mileage_unit: str
    tank_capacity: float
    optimal_speed_kmh: float
    max_safe_speed_kmh: float
    kerb_weight_kg: Optional[float]
    transmission: Optional[str] = None
    capacity_unit: str = "litres"
    data_source: str = "Official Manufacturer Specification"
    verification_status: str = "verified"
    is_custom: bool

    model_config = {"from_attributes": True}


class CustomVehicleModelCreate(BaseModel):
    category_code: str = Field(..., pattern="^(two_wheeler|three_wheeler|four_wheeler|heavy_vehicle)$")
    subcategory: str = Field(..., min_length=2, max_length=80)
    manufacturer: str = Field(..., min_length=2, max_length=100)
    model_name: str = Field(..., min_length=1, max_length=120)
    engine_variant: str = Field(..., min_length=1, max_length=100)
    fuel_type: str = Field(..., pattern="^(petrol|diesel|cng|lpg|ev)$")
    engine_capacity_cc: int = Field(default=1000, gt=0, le=20000)
    motor_power_kw: Optional[float] = Field(default=None, gt=0.1, le=1000.0)
    transmission: Optional[str] = Field(default=None, max_length=60)
    claimed_mileage: float = Field(..., gt=0.5, le=150.0)
    tank_capacity: float = Field(..., gt=0.5, le=1500.0)
    capacity_unit: Optional[str] = Field(default=None, max_length=20)
    optimal_speed_kmh: float = Field(default=50.0, gt=15.0, le=120.0)
    max_safe_speed_kmh: float = Field(default=90.0, gt=25.0, le=160.0)
    kerb_weight_kg: Optional[float] = Field(default=None, gt=40.0, le=40000.0)


class UserVehicleCreate(BaseModel):
    model_id: Optional[int] = None
    custom_model: Optional[CustomVehicleModelCreate] = None
    nickname: Optional[str] = Field(default=None, max_length=100)
    registration_number: Optional[str] = Field(default=None, max_length=30)
    manufacturing_year: int = Field(..., ge=1980, le=2030)
    current_odometer_km: float = Field(default=0.0, ge=0.0)
    user_known_mileage: Optional[float] = Field(default=None, gt=0.5, le=150.0)
    available_fuel_qty: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    preferred_fuel_company_id: Optional[int] = None
    preferred_fuel_grade_id: Optional[int] = None
    set_as_default: bool = False

    @field_validator("custom_model")
    @classmethod
    def check_model_or_custom(cls, v, info):
        if v is None and info.data.get("model_id") is None:
            raise ValueError("Either model_id or custom_model must be provided.")
        return v


class UserVehicleUpdate(BaseModel):
    model_id: Optional[int] = None
    nickname: Optional[str] = Field(default=None, max_length=100)
    registration_number: Optional[str] = Field(default=None, max_length=30)
    manufacturing_year: Optional[int] = Field(default=None, ge=1980, le=2030)
    current_odometer_km: Optional[float] = Field(default=None, ge=0.0)
    user_known_mileage: Optional[float] = Field(default=None, gt=0.5, le=150.0)
    available_fuel_qty: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    preferred_fuel_company_id: Optional[int] = None
    preferred_fuel_grade_id: Optional[int] = None
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None


class UserVehicleOut(BaseModel):
    id: int
    user_id: int
    model_id: int
    nickname: Optional[str]
    registration_number: Optional[str]
    manufacturing_year: int
    current_odometer_km: float
    user_known_mileage: Optional[float]
    personalized_mileage: Optional[float]
    mileage_source: str
    available_fuel_qty: Optional[float]
    preferred_fuel_company_id: Optional[int]
    preferred_fuel_grade_id: Optional[int]
    is_active: bool
    is_default: bool = False
    model: VehicleModelOut
    health_score: Optional[float] = None
    condition_status: Optional[str] = None

    model_config = {"from_attributes": True}


class RegisterFromCatalogueRequest(BaseModel):
    catalogue_variant_id: int
    nickname: Optional[str] = Field(default=None, max_length=100)
    registration_number: Optional[str] = Field(default=None, max_length=30)
    current_odometer_km: float = Field(default=0.0, ge=0.0)
    user_known_mileage: Optional[float] = Field(default=None, gt=0.5, le=150.0)
    available_fuel_qty: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    set_as_default: bool = False


class AdminCatalogueCreateRequest(BaseModel):
    category_code: str = Field(..., pattern="^(two_wheeler|three_wheeler|four_wheeler|heavy_vehicle)$")
    manufacturer: str = Field(..., min_length=2, max_length=100)
    model_name: str = Field(..., min_length=1, max_length=120)
    subcategory: str = Field(..., min_length=2, max_length=80)
    model_years: list[int] = Field(..., min_length=1)
    variant_name: str = Field(..., min_length=1, max_length=120)
    fuel_type: str = Field(..., pattern="^(petrol|diesel|cng|lpg|ev)$")
    engine_or_motor_capacity: str = Field(..., min_length=2, max_length=80)
    engine_capacity_cc: int = Field(default=1000, gt=0, le=20000)
    motor_power_kw: Optional[float] = None
    transmission: Optional[str] = None
    tank_or_battery_capacity: Optional[float] = None
    capacity_unit: Optional[str] = None
    claimed_mileage: Optional[float] = None
    data_source: str = Field(default="Admin Verified Specification", min_length=3, max_length=200)
    verification_status: str = Field(default="verified", pattern="^(verified|manufacturer_spec|unverified)$")


# --- Vehicle Health, Maintenance & Repairs ---
class MaintenanceCreate(BaseModel):
    service_type: str = Field(..., min_length=2, max_length=80)
    service_date: date
    odometer_km: float = Field(..., ge=0.0)
    cost: Optional[float] = Field(default=None, ge=0.0)
    service_center: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None


class RepairCreate(BaseModel):
    repair_category: str = Field(..., min_length=2, max_length=80)
    incident_date: date
    repair_date: Optional[date] = None
    odometer_km: float = Field(..., ge=0.0)
    is_accident_related: bool = False
    damage_severity: Optional[str] = Field(default="none", pattern="^(none|minor|moderate|major)$")
    mileage_before_repair: Optional[float] = Field(default=None, gt=0.5, le=150.0)
    mileage_after_repair: Optional[float] = Field(default=None, gt=0.5, le=150.0)
    repair_cost: Optional[float] = Field(default=None, ge=0.0)
    description: str = Field(..., min_length=3)


class ManualMileageEntry(BaseModel):
    recorded_date: date
    odometer_km: float = Field(..., ge=0.0)
    calculated_mileage: float = Field(..., gt=0.5, le=150.0)
    calculation_method: str = Field(default="manual_entry", max_length=40)
    notes: Optional[str] = None


# --- Fuel & Specifications ---
class FuelCompanyOut(BaseModel):
    id: int
    code: str
    name: str
    short_name: str
    website: Optional[str]

    model_config = {"from_attributes": True}


class FuelSpecificationOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    company_code: str
    grade_id: int
    grade_name: str
    is_premium: bool
    fuel_type: str
    min_density_kg_m3: Optional[float]
    max_density_kg_m3: Optional[float]
    reference_temp_c: float
    measured_density_kg_m3: Optional[float]
    is_measured_by_user: bool
    data_source: str
    last_verification_date: Optional[date]
    notes: Optional[str]
    density_status: str


class FuelDensityCreate(BaseModel):
    company_id: int
    grade_id: int
    measured_density_kg_m3: float = Field(..., gt=100.0, le=1100.0)
    reference_temp_c: float = Field(default=15.0, ge=-10.0, le=55.0)
    data_source: str = Field(default="User Measured (Station Hydrometer / Receipt)", min_length=3, max_length=200)
    notes: Optional[str] = None


class RefuelCreate(BaseModel):
    user_vehicle_id: int
    company_id: int
    grade_id: Optional[int] = None
    fuel_type: str = Field(..., pattern="^(petrol|diesel|cng|lpg|ev)$")
    quantity: float = Field(..., gt=0.1, le=1500.0)
    price_per_unit: Optional[float] = Field(default=None, gt=0.0)
    odometer_km: float = Field(..., ge=0.0)
    is_full_tank: bool = False
    station_name: Optional[str] = Field(default=None, max_length=150)
    measured_density_kg_m3: Optional[float] = Field(default=None, gt=100.0, le=1100.0)
    refuel_date: Optional[datetime] = None
    notes: Optional[str] = None


# --- Predictions ---
class MileagePredictRequest(BaseModel):
    user_vehicle_id: int
    fuel_company_id: Optional[int] = None
    fuel_grade_id: Optional[int] = None
    measured_density_kg_m3: Optional[float] = Field(default=None, gt=100.0, le=1100.0)


class RangePredictRequest(BaseModel):
    user_vehicle_id: int
    available_fuel_qty: float = Field(..., gt=0.0, le=1500.0)
    expected_speed_kmh: Optional[float] = Field(default=None, ge=10.0, le=140.0)
    traffic_level: str = Field(default="moderate", pattern="^(low|moderate|heavy)$")
    road_type: str = Field(default="mixed", pattern="^(highway|city|mixed|hilly)$")
    measured_density_kg_m3: Optional[float] = None


class SpeedEfficiencyRequest(BaseModel):
    user_vehicle_id: int
    expected_speed_kmh: float = Field(..., ge=10.0, le=140.0)
    comparison_speed_kmh: Optional[float] = Field(default=None, ge=10.0, le=140.0)
    available_fuel_qty: Optional[float] = Field(default=None, gt=0.0, le=1500.0)
    journey_distance_km: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    fuel_price_per_unit: Optional[float] = Field(default=None, gt=0.0)
    road_speed_limit_kmh: Optional[float] = Field(default=None, ge=20.0, le=140.0)
    load_factor: float = Field(default=0.35, ge=0.0, le=1.0)


class ConsumptionPredictRequest(BaseModel):
    user_vehicle_id: int
    distance_km: float = Field(..., gt=0.1, le=5000.0)
    expected_speed_kmh: float = Field(default=50.0, ge=10.0, le=140.0)
    traffic_level: str = Field(default="moderate", pattern="^(low|moderate|heavy)$")
    road_type: str = Field(default="mixed", pattern="^(highway|city|mixed|hilly)$")
    road_gradient: str = Field(default="flat", pattern="^(flat|moderate_climb|steep_climb)$")
    load_factor: float = Field(default=0.35, ge=0.0, le=1.0)
    fuel_price_per_unit: Optional[float] = Field(default=None, gt=0.0)


class VehicleConditionPredictRequest(BaseModel):
    user_vehicle_id: int


# --- Journey & Routes ---
class JourneyRequirementsRequest(BaseModel):
    user_vehicle_id: int
    origin_name: str = Field(..., min_length=2, max_length=255)
    destination_name: str = Field(..., min_length=2, max_length=255)
    distance_km: Optional[float] = Field(default=None, gt=0.1, le=5000.0)
    available_fuel_qty: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    expected_speed_kmh: Optional[float] = Field(default=None, ge=10.0, le=140.0)
    traffic_level: str = Field(default="moderate", pattern="^(low|moderate|heavy)$")
    is_round_trip: bool = False
    safety_reserve_pct: float = Field(default=15.0, ge=0.0, le=45.0)
    fuel_price_per_unit: Optional[float] = Field(default=None, gt=0.0)
    fuel_company_id: Optional[int] = None


class RouteOptimizeRequest(BaseModel):
    user_vehicle_id: int
    origin_name: str = Field(..., min_length=2, max_length=255)
    destination_name: str = Field(..., min_length=2, max_length=255)
    origin_lat: Optional[float] = None
    origin_lng: Optional[float] = None
    destination_lat: Optional[float] = None
    destination_lng: Optional[float] = None
    available_fuel_qty: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    fuel_price_per_unit: Optional[float] = Field(default=None, gt=0.0)
    preference: str = Field(default="balanced", pattern="^(fuel_saver|fastest|balanced)$")


# --- Trips & Feedback ---
class TripCreate(BaseModel):
    user_vehicle_id: int
    origin_name: str = Field(..., min_length=2, max_length=255)
    origin_lat: Optional[float] = None
    origin_lng: Optional[float] = None
    destination_name: str = Field(..., min_length=2, max_length=255)
    destination_lat: Optional[float] = None
    destination_lng: Optional[float] = None
    is_round_trip: bool = False
    distance_km: float = Field(..., gt=0.1, le=5000.0)
    expected_speed_kmh: Optional[float] = None
    traffic_level: str = "moderate"
    predicted_mileage: float = Field(..., gt=0.5)
    predicted_fuel_required: float = Field(..., gt=0.0)
    predicted_cost: Optional[float] = None
    feasibility_status: Optional[str] = None
    selected_route_type: Optional[str] = None
    is_saved_route: bool = False


class TripFeedbackCreate(BaseModel):
    trip_id: int
    actual_fuel_consumed: float = Field(..., gt=0.01, le=1500.0)
    actual_distance_km: float = Field(..., gt=0.1, le=5000.0)
    actual_remaining_fuel: Optional[float] = Field(default=None, ge=0.0, le=1500.0)
    average_speed_kmh: Optional[float] = Field(default=None, ge=5.0, le=150.0)
    traffic_condition: Optional[str] = Field(default=None, pattern="^(low|moderate|heavy)$")
    accuracy_rating: Optional[int] = Field(default=None, ge=1, le=5)
    comments: Optional[str] = None


class FuelCostCalcRequest(BaseModel):
    fuel_type: str = Field(..., pattern="^(petrol|diesel|cng|lpg|ev)$")
    fuel_price_per_unit: float = Field(..., gt=1.0, le=1000.0)
    distance_km: float = Field(..., gt=0.1, le=5000.0)
    predicted_mileage: float = Field(..., gt=0.5, le=150.0)
    available_fuel_qty: float = Field(default=0.0, ge=0.0, le=1500.0)
    alt_route_fuel_qty: Optional[float] = Field(default=None, gt=0.0)


class FuelPriceCreate(BaseModel):
    company_id: Optional[int] = None
    fuel_type: str = Field(..., pattern="^(petrol|diesel|cng|lpg|ev)$")
    grade_name: Optional[str] = Field(default=None, max_length=80)
    city: str = Field(default="Bengaluru", min_length=2, max_length=100)
    price_per_unit: float = Field(..., gt=1.0, le=1000.0)
