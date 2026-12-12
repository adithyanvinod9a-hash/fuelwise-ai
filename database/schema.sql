-- FuelWise AI PostgreSQL Database Schema (18 Core Tables)
-- Compatible with PostgreSQL 15+ (and mirrored in SQLAlchemy ORM for SQLite dev mode)

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. Users
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    firebase_uid VARCHAR(128) UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    phone VARCHAR(30),
    preferred_fuel_company_id INTEGER,
    default_safety_reserve_pct NUMERIC(5,2) NOT NULL DEFAULT 15.00,
    font_scale NUMERIC(3,2) NOT NULL DEFAULT 1.00,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. VehicleCategories
CREATE TABLE IF NOT EXISTS vehicle_categories (
    id SERIAL PRIMARY KEY,
    code VARCHAR(40) NOT NULL UNIQUE, -- two_wheeler, three_wheeler, four_wheeler, heavy_vehicle
    display_name VARCHAR(80) NOT NULL,
    description TEXT,
    default_fuel_unit VARCHAR(20) NOT NULL DEFAULT 'litres'
);

-- 3. VehicleModels
CREATE TABLE IF NOT EXISTS vehicle_models (
    id SERIAL PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES vehicle_categories(id) ON DELETE RESTRICT,
    subcategory VARCHAR(80) NOT NULL,
    manufacturer VARCHAR(100) NOT NULL,
    model_name VARCHAR(120) NOT NULL,
    engine_variant VARCHAR(100) NOT NULL,
    fuel_type VARCHAR(30) NOT NULL, -- petrol, diesel, cng, lpg
    engine_capacity_cc INTEGER NOT NULL,
    claimed_mileage NUMERIC(8,2) NOT NULL,
    mileage_unit VARCHAR(20) NOT NULL DEFAULT 'km/l',
    tank_capacity NUMERIC(8,2) NOT NULL,
    optimal_speed_kmh NUMERIC(6,2) NOT NULL,
    max_safe_speed_kmh NUMERIC(6,2) NOT NULL,
    kerb_weight_kg NUMERIC(8,2),
    is_custom BOOLEAN NOT NULL DEFAULT FALSE,
    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_vehicle_models_search ON vehicle_models(manufacturer, model_name, fuel_type);

-- 4. UserVehicles
CREATE TABLE IF NOT EXISTS user_vehicles (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model_id INTEGER NOT NULL REFERENCES vehicle_models(id) ON DELETE RESTRICT,
    nickname VARCHAR(100),
    registration_number VARCHAR(30),
    manufacturing_year INTEGER NOT NULL,
    current_odometer_km NUMERIC(12,2) NOT NULL DEFAULT 0,
    user_known_mileage NUMERIC(8,2),
    personalized_mileage NUMERIC(8,2),
    mileage_source VARCHAR(40) NOT NULL DEFAULT 'estimated_baseline', -- measured_full_tank, user_reported, ml_predicted, estimated_baseline
    available_fuel_qty NUMERIC(8,2), -- nullable: never invent if user has not entered
    preferred_fuel_company_id INTEGER,
    preferred_fuel_grade_id INTEGER,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_user_vehicles_user ON user_vehicles(user_id);

-- 5. VehicleHealth
CREATE TABLE IF NOT EXISTS vehicle_health (
    id SERIAL PRIMARY KEY,
    user_vehicle_id INTEGER NOT NULL UNIQUE REFERENCES user_vehicles(id) ON DELETE CASCADE,
    health_score NUMERIC(5,2) NOT NULL DEFAULT 100.00, -- 0-100 scale
    condition_status VARCHAR(40) NOT NULL DEFAULT 'good', -- good, fair, attention_needed
    wear_factor NUMERIC(5,4) NOT NULL DEFAULT 1.0000,
    last_service_date DATE,
    last_service_odometer_km NUMERIC(12,2),
    next_recommended_service_km NUMERIC(12,2),
    has_accident_history BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. MaintenanceRecords
CREATE TABLE IF NOT EXISTS maintenance_records (
    id SERIAL PRIMARY KEY,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    service_type VARCHAR(80) NOT NULL, -- oil_change, air_filter, tyre_replacement, wheel_alignment, general_service, other
    service_date DATE NOT NULL,
    odometer_km NUMERIC(12,2) NOT NULL,
    cost NUMERIC(10,2),
    service_center VARCHAR(120),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. RepairRecords
CREATE TABLE IF NOT EXISTS repair_records (
    id SERIAL PRIMARY KEY,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    repair_category VARCHAR(80) NOT NULL, -- accident_repair, engine_repair, transmission, suspension, brake_system, other
    incident_date DATE NOT NULL,
    repair_date DATE,
    odometer_km NUMERIC(12,2) NOT NULL,
    is_accident_related BOOLEAN NOT NULL DEFAULT FALSE,
    damage_severity VARCHAR(30), -- minor, moderate, major, none
    mileage_before_repair NUMERIC(8,2),
    mileage_after_repair NUMERIC(8,2),
    repair_cost NUMERIC(10,2),
    description TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. MileageRecords
CREATE TABLE IF NOT EXISTS mileage_records (
    id SERIAL PRIMARY KEY,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    recorded_date DATE NOT NULL,
    odometer_km NUMERIC(12,2) NOT NULL,
    distance_delta_km NUMERIC(10,2),
    fuel_consumed_qty NUMERIC(8,2),
    calculated_mileage NUMERIC(8,2) NOT NULL,
    calculation_method VARCHAR(40) NOT NULL, -- full_tank_consecutive, trip_feedback, before_repair, after_repair, manual_entry
    is_verified BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. FuelCompanies
CREATE TABLE IF NOT EXISTS fuel_companies (
    id SERIAL PRIMARY KEY,
    code VARCHAR(40) NOT NULL UNIQUE, -- bpcl, nayara, iocl, hpcl, reliance, other
    name VARCHAR(120) NOT NULL,
    short_name VARCHAR(40) NOT NULL,
    website VARCHAR(255)
);

-- 10. FuelGrades
CREATE TABLE IF NOT EXISTS fuel_grades (
    id SERIAL PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES fuel_companies(id) ON DELETE CASCADE,
    fuel_type VARCHAR(30) NOT NULL, -- petrol, diesel, cng, lpg
    grade_name VARCHAR(100) NOT NULL,
    is_premium BOOLEAN NOT NULL DEFAULT FALSE,
    octane_or_cetane_rating VARCHAR(30)
);

-- 11. FuelSpecifications
CREATE TABLE IF NOT EXISTS fuel_specifications (
    id SERIAL PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES fuel_companies(id) ON DELETE CASCADE,
    grade_id INTEGER NOT NULL REFERENCES fuel_grades(id) ON DELETE CASCADE,
    fuel_type VARCHAR(30) NOT NULL,
    min_density_kg_m3 NUMERIC(8,2),
    max_density_kg_m3 NUMERIC(8,2),
    reference_temp_c NUMERIC(5,2) NOT NULL DEFAULT 15.00,
    measured_density_kg_m3 NUMERIC(8,2), -- NULL when unmeasured
    is_measured_by_user BOOLEAN NOT NULL DEFAULT FALSE,
    uploaded_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    data_source VARCHAR(200) NOT NULL,
    last_verification_date DATE,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. RefuellingRecords
CREATE TABLE IF NOT EXISTS refuelling_records (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    company_id INTEGER NOT NULL REFERENCES fuel_companies(id),
    grade_id INTEGER REFERENCES fuel_grades(id),
    fuel_type VARCHAR(30) NOT NULL,
    quantity NUMERIC(8,2) NOT NULL,
    unit VARCHAR(20) NOT NULL DEFAULT 'litres',
    price_per_unit NUMERIC(8,2),
    total_cost NUMERIC(10,2),
    odometer_km NUMERIC(12,2) NOT NULL,
    is_full_tank BOOLEAN NOT NULL DEFAULT FALSE,
    station_name VARCHAR(150),
    measured_density_kg_m3 NUMERIC(8,2),
    refuel_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT
);

-- 13. FuelPrices
CREATE TABLE IF NOT EXISTS fuel_prices (
    id SERIAL PRIMARY KEY,
    company_id INTEGER REFERENCES fuel_companies(id) ON DELETE SET NULL,
    fuel_type VARCHAR(30) NOT NULL,
    grade_name VARCHAR(80),
    city VARCHAR(100) NOT NULL DEFAULT 'Default',
    price_per_unit NUMERIC(8,2) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'INR',
    unit VARCHAR(20) NOT NULL DEFAULT 'litres',
    source VARCHAR(80) NOT NULL DEFAULT 'manual_user_entry',
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 14. Trips
CREATE TABLE IF NOT EXISTS trips (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    origin_name VARCHAR(255) NOT NULL,
    origin_lat NUMERIC(10,7),
    origin_lng NUMERIC(10,7),
    destination_name VARCHAR(255) NOT NULL,
    destination_lat NUMERIC(10,7),
    destination_lng NUMERIC(10,7),
    is_round_trip BOOLEAN NOT NULL DEFAULT FALSE,
    distance_km NUMERIC(10,2) NOT NULL,
    expected_speed_kmh NUMERIC(6,2),
    traffic_level VARCHAR(30) DEFAULT 'unknown',
    predicted_mileage NUMERIC(8,2) NOT NULL,
    predicted_fuel_required NUMERIC(8,2) NOT NULL,
    predicted_cost NUMERIC(10,2),
    feasibility_status VARCHAR(40), -- sufficient_fuel, refuel_recommended, insufficient_fuel
    selected_route_type VARCHAR(40), -- fastest, fuel_saver, balanced, direct
    is_saved_route BOOLEAN NOT NULL DEFAULT FALSE,
    trip_date TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 15. RoutePredictions
CREATE TABLE IF NOT EXISTS route_predictions (
    id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(id) ON DELETE CASCADE,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    route_label VARCHAR(40) NOT NULL, -- fastest, fuel_saver, balanced
    route_summary VARCHAR(200),
    distance_km NUMERIC(10,2) NOT NULL,
    duration_minutes NUMERIC(8,2) NOT NULL,
    traffic_condition VARCHAR(40) NOT NULL,
    traffic_data_source VARCHAR(60) NOT NULL, -- google_routes_live, development_mode_estimate
    estimated_fuel_consumed NUMERIC(8,2) NOT NULL,
    estimated_cost NUMERIC(10,2),
    remaining_fuel_after NUMERIC(8,2),
    polyline_encoded TEXT,
    explanation TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 16. FuelConsumptionRecords
CREATE TABLE IF NOT EXISTS fuel_consumption_records (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    trip_id INTEGER REFERENCES trips(id) ON DELETE SET NULL,
    actual_distance_km NUMERIC(10,2) NOT NULL,
    actual_fuel_consumed NUMERIC(8,2) NOT NULL,
    actual_mileage NUMERIC(8,2) NOT NULL,
    average_speed_kmh NUMERIC(6,2),
    traffic_condition VARCHAR(30),
    fuel_company_id INTEGER REFERENCES fuel_companies(id),
    is_validated BOOLEAN NOT NULL DEFAULT FALSE,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 17. PredictionFeedback
CREATE TABLE IF NOT EXISTS prediction_feedback (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    user_vehicle_id INTEGER NOT NULL REFERENCES user_vehicles(id) ON DELETE CASCADE,
    predicted_fuel_consumed NUMERIC(8,2) NOT NULL,
    actual_fuel_consumed NUMERIC(8,2) NOT NULL,
    actual_distance_km NUMERIC(10,2) NOT NULL,
    actual_remaining_fuel NUMERIC(8,2),
    average_speed_kmh NUMERIC(6,2),
    traffic_condition VARCHAR(30),
    accuracy_rating INTEGER CHECK (accuracy_rating BETWEEN 1 AND 5),
    comments TEXT,
    is_cleaned_for_training BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 18. MLModelVersions
CREATE TABLE IF NOT EXISTS ml_model_versions (
    id SERIAL PRIMARY KEY,
    model_name VARCHAR(80) NOT NULL, -- mileage_predictor, speed_efficiency_predictor, traffic_consumption_predictor
    algorithm VARCHAR(80) NOT NULL, -- RandomForestRegressor, XGBRegressor, GradientBoostingRegressor
    version VARCHAR(40) NOT NULL,
    training_data_source VARCHAR(120) NOT NULL,
    train_samples INTEGER NOT NULL,
    test_samples INTEGER NOT NULL,
    mae NUMERIC(10,4) NOT NULL,
    rmse NUMERIC(10,4) NOT NULL,
    r2_score NUMERIC(8,4) NOT NULL,
    artifact_path VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    trained_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 19. VehicleManufacturers (Normalized Indian Vehicle Catalogue)
CREATE TABLE IF NOT EXISTS vehicle_manufacturers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    country VARCHAR(80) DEFAULT 'India',
    website VARCHAR(255),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

-- 20. VehicleCatalogueModels
CREATE TABLE IF NOT EXISTS vehicle_catalogue_models (
    id SERIAL PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES vehicle_categories(id) ON DELETE RESTRICT,
    manufacturer_id INTEGER NOT NULL REFERENCES vehicle_manufacturers(id) ON DELETE CASCADE,
    model_name VARCHAR(120) NOT NULL,
    subcategory VARCHAR(80) NOT NULL,
    image_ref VARCHAR(255),
    data_source VARCHAR(200) NOT NULL DEFAULT 'Official Manufacturer Specification',
    verification_status VARCHAR(40) NOT NULL DEFAULT 'verified',
    last_updated_date DATE NOT NULL DEFAULT CURRENT_DATE
);

-- 21. VehicleCatalogueVariants
CREATE TABLE IF NOT EXISTS vehicle_catalogue_variants (
    id SERIAL PRIMARY KEY,
    catalogue_model_id INTEGER NOT NULL REFERENCES vehicle_catalogue_models(id) ON DELETE CASCADE,
    model_year INTEGER NOT NULL,
    variant_name VARCHAR(120) NOT NULL,
    fuel_type VARCHAR(30) NOT NULL,
    engine_or_motor_capacity VARCHAR(80) NOT NULL,
    engine_capacity_cc INTEGER NOT NULL DEFAULT 1000,
    motor_power_kw NUMERIC(8,2),
    transmission VARCHAR(60),
    tank_or_battery_capacity NUMERIC(8,2),
    capacity_unit VARCHAR(20) NOT NULL DEFAULT 'litres',
    claimed_mileage NUMERIC(8,2),
    mileage_unit VARCHAR(20) NOT NULL DEFAULT 'km/l',
    optimal_speed_kmh NUMERIC(6,2) NOT NULL DEFAULT 50.00,
    max_safe_speed_kmh NUMERIC(6,2) NOT NULL DEFAULT 90.00,
    kerb_weight_kg NUMERIC(8,2),
    data_source VARCHAR(200) NOT NULL DEFAULT 'Official Manufacturer Specification',
    verification_status VARCHAR(40) NOT NULL DEFAULT 'verified',
    last_updated_date DATE NOT NULL DEFAULT CURRENT_DATE,
    linked_vehicle_model_id INTEGER REFERENCES vehicle_models(id) ON DELETE SET NULL
);
