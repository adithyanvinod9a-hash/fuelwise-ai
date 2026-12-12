"""FuelWise AI — ML Dataset Generation, Training & Evaluation Pipeline.

Trains and benchmarks RandomForestRegressor, GradientBoostingRegressor, and
XGBRegressor across three logical prediction components:
  1. Vehicle Health & Condition-Adjusted Mileage Model
  2. Speed-Aware Fuel Efficiency Model
  3. Traffic & Route Consumption Multiplier Model

All training uses strict train/test separation (80/20 split, no data leakage)
and evaluates MAE, RMSE, and R^2 on the held-out test set.

IMPORTANT SCIENTIFIC NOTE:
Because real-world multi-year telemetry across all Indian vehicle classes is
not bundled, this script generates a clearly labelled physics-grounded
SYNTHETIC/SAMPLE dataset derived from vehicle catalog specifications,
aerodynamic drag scaling, engine load curves, and BS-VI fuel ranges.
Evaluation metrics reflect performance on this held-out synthetic test split
and are never claimed as real-world fleet validation.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    from .xgb_compat import CompatibleXGBRegressor
except ImportError:
    from xgb_compat import CompatibleXGBRegressor

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ARTIFACTS_DIR = BASE_DIR / "artifacts"


def _load_vehicle_catalog() -> pd.DataFrame:
    catalog_path = DATA_DIR / "vehicles_dataset.csv"
    if not catalog_path.exists():
        raise FileNotFoundError(f"Missing vehicle catalog at {catalog_path}")
    return pd.read_csv(catalog_path)


def generate_synthetic_training_data(
    n_samples: int = 4500, random_state: int = 42
) -> pd.DataFrame:
    """Generate physics-grounded synthetic vehicle consumption observations.

    Clearly labelled as synthetic sample data for training baseline ML models.
    """
    rng = np.random.default_rng(random_state)
    catalog = _load_vehicle_catalog()

    sampled_indices = rng.integers(0, len(catalog), size=n_samples)
    rows: list[dict[str, Any]] = []

    traffic_levels = ["low", "moderate", "heavy"]
    road_types = ["highway", "city", "mixed", "hilly"]
    road_gradients = ["flat", "moderate_climb", "steep_climb"]

    for idx in sampled_indices:
        v = catalog.iloc[idx]
        cat = str(v["category_code"])
        fuel_type = str(v["fuel_type"])
        claimed = float(v["claimed_mileage"])
        optimal_speed = float(v["optimal_speed_kmh"])
        max_safe_speed = float(v["max_safe_speed_kmh"])
        cc = float(v["engine_capacity_cc"])
        kerb_weight = float(v["kerb_weight_kg"])

        age_years = float(rng.uniform(0.0, 14.0))
        annual_km = {"two_wheeler": 6500, "three_wheeler": 24000, "four_wheeler": 12000, "heavy_vehicle": 55000}[cat]
        odometer_km = float(max(200.0, age_years * annual_km * rng.uniform(0.5, 1.5)))

        # Vehicle health & maintenance indicators
        months_since_service = float(rng.uniform(0.5, 24.0))
        maintenance_score = float(np.clip(100.0 - max(0.0, months_since_service - 4.0) * 2.5 + rng.normal(0, 4), 35.0, 100.0))
        major_repairs = int(rng.choice([0, 0, 0, 1, 2, 3], p=[0.55, 0.15, 0.10, 0.12, 0.05, 0.03]))
        # Not every repair/accident reduces mileage; effect depends on quality/severity
        repair_effect = float(rng.normal(0.97, 0.04)) if major_repairs > 0 else 1.0
        repair_effect = float(np.clip(repair_effect - max(0, major_repairs - 1) * 0.02, 0.72, 1.03))

        wear_penalty = max(0.70, 1.0 - 0.008 * age_years - 0.0000008 * odometer_km)
        health_score = float(np.clip(
            0.55 * maintenance_score + 0.45 * (wear_penalty * 100.0) * repair_effect,
            30.0,
            100.0,
        ))

        # Condition-adjusted baseline mileage
        condition_factor = (
            0.72
            + 0.28 * (health_score / 100.0)
            + 0.03 * ((maintenance_score - 70.0) / 30.0)
        )
        condition_factor = float(np.clip(condition_factor * repair_effect, 0.62, 1.04))

        # Fuel density (missing in ~40% of samples so model learns missingness cleanly)
        has_density = rng.random() > 0.40
        if not has_density or fuel_type == "cng":
            measured_density = np.nan
            density_factor = 1.0
        elif fuel_type == "petrol":
            measured_density = float(rng.uniform(725.0, 770.0))
            # Subtle physical energy density effect (< +/- 1.2%), never exaggerated
            density_factor = 1.0 + (measured_density - 747.5) * 0.0003
        elif fuel_type == "diesel":
            measured_density = float(rng.uniform(818.0, 843.0))
            density_factor = 1.0 + (measured_density - 830.5) * 0.0003
        else:
            measured_density = float(rng.uniform(520.0, 570.0))
            density_factor = 1.0 + (measured_density - 545.0) * 0.0002

        condition_mileage = float(claimed * condition_factor * density_factor * rng.normal(1.0, 0.022))

        # Speed & driving context
        speed_kmh = float(rng.uniform(15.0, min(115.0, max_safe_speed + 15.0)))
        traffic = str(rng.choice(traffic_levels, p=[0.40, 0.38, 0.22]))
        road_type = str(rng.choice(road_types, p=[0.30, 0.35, 0.25, 0.10]))
        gradient = str(rng.choice(road_gradients, p=[0.70, 0.22, 0.08]))
        load_factor = float(rng.uniform(0.15, 1.0))  # 0.15 = light solo, 1.0 = full payload

        # Aerodynamic + rolling efficiency curve around vehicle-specific optimal speed
        speed_diff = speed_kmh - optimal_speed
        if speed_kmh < optimal_speed:
            # Low speed: engine pumping/lower gear inefficiency
            speed_efficiency = 1.0 - 0.00035 * (speed_diff ** 2) - 0.002 * abs(speed_diff)
        else:
            # High speed: aerodynamic drag grows quadratically
            drag_coeff = {"two_wheeler": 0.00018, "three_wheeler": 0.00032, "four_wheeler": 0.00013, "heavy_vehicle": 0.00024}[cat]
            speed_efficiency = 1.0 - drag_coeff * (speed_diff ** 2) - 0.0012 * speed_diff
        speed_efficiency = float(np.clip(speed_efficiency, 0.45, 1.04))

        traffic_mult = {"low": 1.0, "moderate": 0.86, "heavy": 0.69}[traffic]
        road_mult = {"highway": 1.04, "mixed": 0.96, "city": 0.87, "hilly": 0.78}[road_type]
        grad_mult = {"flat": 1.0, "moderate_climb": 0.88, "steep_climb": 0.74}[gradient]
        load_penalty = 1.0 - (load_factor - 0.3) * {"two_wheeler": 0.08, "three_wheeler": 0.14, "four_wheeler": 0.10, "heavy_vehicle": 0.22}[cat]

        traffic_route_multiplier = float(np.clip(traffic_mult * road_mult * grad_mult * load_penalty, 0.42, 1.08))
        effective_mileage = float(max(1.2, condition_mileage * speed_efficiency * traffic_route_multiplier * rng.normal(1.0, 0.025)))

        rows.append(
            {
                "data_origin": "synthetic_physics_sample",
                "category_code": cat,
                "fuel_type": fuel_type,
                "engine_capacity_cc": cc,
                "claimed_mileage": claimed,
                "optimal_speed_kmh": optimal_speed,
                "kerb_weight_kg": kerb_weight,
                "vehicle_age_years": round(age_years, 2),
                "odometer_km": round(odometer_km, 1),
                "health_score": round(health_score, 2),
                "maintenance_score": round(maintenance_score, 2),
                "major_repairs": major_repairs,
                "measured_density_kg_m3": round(measured_density, 2) if not np.isnan(measured_density) else np.nan,
                "speed_kmh": round(speed_kmh, 1),
                "traffic_level": traffic,
                "road_type": road_type,
                "road_gradient": gradient,
                "load_factor": round(load_factor, 2),
                "target_condition_mileage": round(condition_mileage, 3),
                "target_speed_adjusted_mileage": round(condition_mileage * speed_efficiency, 3),
                "target_effective_mileage": round(effective_mileage, 3),
            }
        )

    df = pd.DataFrame(rows)
    df.to_csv(DATA_DIR / "synthetic_observations_training.csv", index=False)
    return df


def _build_preprocessor(numeric_cols: list[str], categorical_cols: list[str]) -> ColumnTransformer:
    numeric_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, numeric_cols),
            ("cat", categorical_pipe, categorical_cols),
        ]
    )


def _train_and_benchmark_component(
    df: pd.DataFrame,
    feature_cols: list[str],
    numeric_cols: list[str],
    categorical_cols: list[str],
    target_col: str,
    component_name: str,
) -> dict[str, Any]:
    X = df[feature_cols]
    y = df[target_col]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )

    candidates = {
        "RandomForestRegressor": RandomForestRegressor(
            n_estimators=180, max_depth=14, min_samples_leaf=3, random_state=42, n_jobs=-1
        ),
        "GradientBoostingRegressor": GradientBoostingRegressor(
            n_estimators=200, learning_rate=0.06, max_depth=5, random_state=42
        ),
        "XGBRegressor": CompatibleXGBRegressor(
            n_estimators=220,
            learning_rate=0.06,
            max_depth=6,
            subsample=0.85,
            colsample_bytree=0.85,
            random_state=42,
            n_jobs=-1,
        ),
    }

    benchmarks: list[dict[str, Any]] = []
    best_model_name = ""
    best_pipeline = None
    best_rmse = float("inf")

    for algo_name, estimator in candidates.items():
        preprocessor = _build_preprocessor(numeric_cols, categorical_cols)
        pipe = Pipeline(steps=[("preprocessor", preprocessor), ("model", estimator)])
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)

        mae = float(mean_absolute_error(y_test, preds))
        rmse = float(root_mean_squared_error(y_test, preds))
        r2 = float(r2_score(y_test, preds))

        benchmarks.append(
            {
                "algorithm": algo_name,
                "mae": round(mae, 4),
                "rmse": round(rmse, 4),
                "r2_score": round(r2, 4),
                "train_samples": int(len(X_train)),
                "test_samples": int(len(X_test)),
            }
        )

        if rmse < best_rmse:
            best_rmse = rmse
            best_model_name = algo_name
            best_pipeline = pipe

    artifact_path = ARTIFACTS_DIR / f"{component_name}.joblib"
    joblib.dump(best_pipeline, artifact_path)

    return {
        "component": component_name,
        "selected_algorithm": best_model_name,
        "artifact_path": str(artifact_path.name),
        "features": feature_cols,
        "target": target_col,
        "benchmarks": benchmarks,
    }


def train_all_models() -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df = generate_synthetic_training_data(n_samples=4500, random_state=42)

    # 1. Vehicle Health & Condition-Adjusted Mileage Predictor
    c1 = _train_and_benchmark_component(
        df=df,
        feature_cols=[
            "category_code",
            "fuel_type",
            "engine_capacity_cc",
            "claimed_mileage",
            "kerb_weight_kg",
            "vehicle_age_years",
            "odometer_km",
            "health_score",
            "maintenance_score",
            "major_repairs",
            "measured_density_kg_m3",
        ],
        numeric_cols=[
            "engine_capacity_cc",
            "claimed_mileage",
            "kerb_weight_kg",
            "vehicle_age_years",
            "odometer_km",
            "health_score",
            "maintenance_score",
            "major_repairs",
            "measured_density_kg_m3",
        ],
        categorical_cols=["category_code", "fuel_type"],
        target_col="target_condition_mileage",
        component_name="mileage_predictor",
    )

    # 2. Speed-Based Fuel Efficiency Predictor
    c2 = _train_and_benchmark_component(
        df=df,
        feature_cols=[
            "category_code",
            "fuel_type",
            "engine_capacity_cc",
            "claimed_mileage",
            "optimal_speed_kmh",
            "kerb_weight_kg",
            "health_score",
            "speed_kmh",
            "load_factor",
        ],
        numeric_cols=[
            "engine_capacity_cc",
            "claimed_mileage",
            "optimal_speed_kmh",
            "kerb_weight_kg",
            "health_score",
            "speed_kmh",
            "load_factor",
        ],
        categorical_cols=["category_code", "fuel_type"],
        target_col="target_speed_adjusted_mileage",
        component_name="speed_efficiency_predictor",
    )

    # 3. Traffic & Route-Aware Consumption Predictor
    c3 = _train_and_benchmark_component(
        df=df,
        feature_cols=[
            "category_code",
            "fuel_type",
            "engine_capacity_cc",
            "claimed_mileage",
            "optimal_speed_kmh",
            "vehicle_age_years",
            "health_score",
            "speed_kmh",
            "traffic_level",
            "road_type",
            "road_gradient",
            "load_factor",
        ],
        numeric_cols=[
            "engine_capacity_cc",
            "claimed_mileage",
            "optimal_speed_kmh",
            "vehicle_age_years",
            "health_score",
            "speed_kmh",
            "load_factor",
        ],
        categorical_cols=["category_code", "fuel_type", "traffic_level", "road_type", "road_gradient"],
        target_col="target_effective_mileage",
        component_name="traffic_consumption_predictor",
    )

    report = {
        "version": "1.0.0",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "data_disclaimer": (
            "Models were trained and evaluated on 4,500 physics-grounded synthetic observations "
            "(80% train / 20% held-out test split, zero data leakage). Real-world accuracy "
            "improves per vehicle via verified consecutive full-tank mileage calibration."
        ),
        "components": [c1, c2, c3],
    }

    report_path = ARTIFACTS_DIR / "evaluation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = train_all_models()
    print(json.dumps(summary, indent=2))
