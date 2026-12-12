"""FuelWise AI — Runtime ML Inference & Personalized Calibration Engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"


class FuelWiseMLPredictor:
    """Loads trained scikit-learn/XGBoost pipelines and performs calibrated inference."""

    def __init__(self, artifacts_dir: Path | str | None = None) -> None:
        self.artifacts_dir = Path(artifacts_dir) if artifacts_dir else ARTIFACTS_DIR
        self._mileage_model = None
        self._speed_model = None
        self._traffic_model = None
        self._report: dict[str, Any] | None = None
        self.load_models()

    def load_models(self) -> None:
        m_path = self.artifacts_dir / "mileage_predictor.joblib"
        s_path = self.artifacts_dir / "speed_efficiency_predictor.joblib"
        t_path = self.artifacts_dir / "traffic_consumption_predictor.joblib"
        r_path = self.artifacts_dir / "evaluation_report.json"

        if m_path.exists():
            self._mileage_model = joblib.load(m_path)
        if s_path.exists():
            self._speed_model = joblib.load(s_path)
        if t_path.exists():
            self._traffic_model = joblib.load(t_path)
        if r_path.exists():
            self._report = json.loads(r_path.read_text(encoding="utf-8"))

    @property
    def is_ready(self) -> bool:
        return all([self._mileage_model is not None, self._speed_model is not None, self._traffic_model is not None])

    def get_evaluation_report(self) -> dict[str, Any]:
        if self._report:
            return self._report
        return {"status": "not_trained", "components": []}

    @staticmethod
    def _personal_calibration(
        ml_mileage: float,
        claimed_mileage: float,
        measured_history: list[float] | None,
        user_known_mileage: float | None,
    ) -> tuple[float, float, str]:
        """Blend ML prediction with verified historical vehicle observations.

        Returns (calibrated_mileage, uncertainty_pct, source_label).
        """
        if measured_history and len(measured_history) >= 2:
            recent_avg = float(np.mean(measured_history[-5:]))
            # Strong weight on verified consecutive full-tank measurements
            calibrated = 0.70 * recent_avg + 0.30 * ml_mileage
            return round(max(1.0, calibrated), 2), 6.0, "personalized_ml_and_measured_history"
        if measured_history and len(measured_history) == 1:
            calibrated = 0.55 * measured_history[0] + 0.45 * ml_mileage
            return round(max(1.0, calibrated), 2), 9.0, "ml_blended_with_single_measurement"
        if user_known_mileage and user_known_mileage > 0:
            calibrated = 0.45 * user_known_mileage + 0.55 * ml_mileage
            return round(max(1.0, calibrated), 2), 11.0, "ml_blended_with_user_reported"
        # Pure ML estimate when no real vehicle history exists yet
        return round(max(1.0, ml_mileage), 2), 15.0, "ml_estimated_baseline"

    def predict_condition_mileage(
        self,
        *,
        category_code: str,
        fuel_type: str,
        engine_capacity_cc: int,
        claimed_mileage: float,
        kerb_weight_kg: float | None,
        vehicle_age_years: float,
        odometer_km: float,
        health_score: float,
        maintenance_score: float,
        major_repairs: int,
        measured_density_kg_m3: float | None = None,
        measured_history: list[float] | None = None,
        user_known_mileage: float | None = None,
    ) -> dict[str, Any]:
        missing_features: list[str] = []
        if measured_density_kg_m3 is None:
            missing_features.append("measured_fuel_density_kg_m3")
        if not measured_history:
            missing_features.append("verified_full_tank_mileage_history")
        if kerb_weight_kg is None:
            missing_features.append("kerb_weight_kg")

        weight = kerb_weight_kg if kerb_weight_kg is not None else {
            "two_wheeler": 135.0,
            "three_wheeler": 380.0,
            "four_wheeler": 1200.0,
            "heavy_vehicle": 6500.0,
        }.get(category_code, 1000.0)

        row = pd.DataFrame(
            [
                {
                    "category_code": category_code,
                    "fuel_type": fuel_type,
                    "engine_capacity_cc": float(engine_capacity_cc),
                    "claimed_mileage": float(claimed_mileage),
                    "kerb_weight_kg": float(weight),
                    "vehicle_age_years": float(vehicle_age_years),
                    "odometer_km": float(odometer_km),
                    "health_score": float(health_score),
                    "maintenance_score": float(maintenance_score),
                    "major_repairs": int(major_repairs),
                    "measured_density_kg_m3": float(measured_density_kg_m3)
                    if measured_density_kg_m3 is not None
                    else np.nan,
                }
            ]
        )

        if self._mileage_model is not None:
            ml_pred = float(self._mileage_model.predict(row)[0])
        else:
            ml_pred = float(claimed_mileage) * (0.75 + 0.25 * (health_score / 100.0))

        calibrated, uncertainty_pct, source_label = self._personal_calibration(
            ml_pred, claimed_mileage, measured_history, user_known_mileage
        )

        return {
            "ml_raw_mileage": round(max(1.0, ml_pred), 2),
            "predicted_mileage": calibrated,
            "claimed_mileage": round(float(claimed_mileage), 2),
            "uncertainty_pct": uncertainty_pct,
            "range_low_mileage": round(calibrated * (1 - uncertainty_pct / 100.0), 2),
            "range_high_mileage": round(calibrated * (1 + uncertainty_pct / 100.0), 2),
            "prediction_source": source_label,
            "missing_features": missing_features,
        }

    def predict_speed_efficiency(
        self,
        *,
        category_code: str,
        fuel_type: str,
        engine_capacity_cc: int,
        claimed_mileage: float,
        optimal_speed_kmh: float,
        max_safe_speed_kmh: float,
        kerb_weight_kg: float | None,
        health_score: float,
        speed_kmh: float,
        load_factor: float = 0.35,
        personalized_base_mileage: float | None = None,
        road_speed_limit_kmh: float | None = None,
    ) -> dict[str, Any]:
        weight = kerb_weight_kg if kerb_weight_kg is not None else 1100.0
        speeds_to_eval = sorted(set([20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0, float(speed_kmh)]))

        rows = [
            {
                "category_code": category_code,
                "fuel_type": fuel_type,
                "engine_capacity_cc": float(engine_capacity_cc),
                "claimed_mileage": float(claimed_mileage),
                "optimal_speed_kmh": float(optimal_speed_kmh),
                "kerb_weight_kg": float(weight),
                "health_score": float(health_score),
                "speed_kmh": s,
                "load_factor": float(load_factor),
            }
            for s in speeds_to_eval
        ]
        df_eval = pd.DataFrame(rows)

        if self._speed_model is not None:
            preds = self._speed_model.predict(df_eval)
        else:
            preds = np.array([claimed_mileage * 0.9 for _ in speeds_to_eval])

        # Anchor curve to personalized baseline if available so individual vehicle wear is preserved
        opt_row = pd.DataFrame(
            [
                {
                    "category_code": category_code,
                    "fuel_type": fuel_type,
                    "engine_capacity_cc": float(engine_capacity_cc),
                    "claimed_mileage": float(claimed_mileage),
                    "optimal_speed_kmh": float(optimal_speed_kmh),
                    "kerb_weight_kg": float(weight),
                    "health_score": float(health_score),
                    "speed_kmh": float(optimal_speed_kmh),
                    "load_factor": float(load_factor),
                }
            ]
        )
        scale = 1.0
        if personalized_base_mileage and personalized_base_mileage > 0 and self._speed_model is not None:
            opt_pred = float(self._speed_model.predict(opt_row)[0])
            if opt_pred > 0:
                scale = personalized_base_mileage / opt_pred

        curve = []
        selected_mileage = claimed_mileage
        for s, p in zip(speeds_to_eval, preds):
            adj = round(max(1.0, float(p) * scale), 2)
            curve.append({"speed_kmh": s, "predicted_mileage": adj})
            if abs(s - float(speed_kmh)) < 1e-6:
                selected_mileage = adj

        warnings: list[str] = []
        effective_limit = road_speed_limit_kmh or max_safe_speed_kmh
        if speed_kmh > max_safe_speed_kmh:
            warnings.append(
                f"Selected speed ({speed_kmh:.0f} km/h) exceeds this vehicle's safe efficient operating speed ({max_safe_speed_kmh:.0f} km/h)."
            )
        if road_speed_limit_kmh and speed_kmh > road_speed_limit_kmh:
            warnings.append(
                f"Selected speed ({speed_kmh:.0f} km/h) exceeds the road speed limit ({road_speed_limit_kmh:.0f} km/h). Always obey legal speed limits."
            )
        if speed_kmh > optimal_speed_kmh + 15:
            warnings.append(
                "Aerodynamic drag rises sharply above moderate cruising speeds, reducing fuel economy."
            )

        return {
            "selected_speed_kmh": float(speed_kmh),
            "predicted_mileage": selected_mileage,
            "vehicle_optimal_speed_kmh": float(optimal_speed_kmh),
            "max_safe_speed_kmh": float(max_safe_speed_kmh),
            "effective_speed_limit_kmh": float(effective_limit),
            "speed_curve": [pt for pt in curve if pt["speed_kmh"] in {20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0}],
            "warnings": warnings,
        }

    def predict_traffic_consumption(
        self,
        *,
        category_code: str,
        fuel_type: str,
        engine_capacity_cc: int,
        claimed_mileage: float,
        optimal_speed_kmh: float,
        vehicle_age_years: float,
        health_score: float,
        speed_kmh: float,
        traffic_level: str = "moderate",
        road_type: str = "mixed",
        road_gradient: str = "flat",
        load_factor: float = 0.35,
        personalized_base_mileage: float | None = None,
    ) -> dict[str, Any]:
        row = pd.DataFrame(
            [
                {
                    "category_code": category_code,
                    "fuel_type": fuel_type,
                    "engine_capacity_cc": float(engine_capacity_cc),
                    "claimed_mileage": float(claimed_mileage),
                    "optimal_speed_kmh": float(optimal_speed_kmh),
                    "vehicle_age_years": float(vehicle_age_years),
                    "health_score": float(health_score),
                    "speed_kmh": float(speed_kmh),
                    "traffic_level": traffic_level,
                    "road_type": road_type,
                    "road_gradient": road_gradient,
                    "load_factor": float(load_factor),
                }
            ]
        )

        if self._traffic_model is not None:
            pred = float(self._traffic_model.predict(row)[0])
        else:
            pred = float(claimed_mileage) * 0.85

        if personalized_base_mileage and personalized_base_mileage > 0:
            # Compare against baseline low-traffic flat highway prediction for relative scaling
            baseline_row = row.copy()
            baseline_row["traffic_level"] = "low"
            baseline_row["road_type"] = "mixed"
            baseline_row["road_gradient"] = "flat"
            baseline_row["speed_kmh"] = float(optimal_speed_kmh)
            base_pred = float(self._traffic_model.predict(baseline_row)[0]) if self._traffic_model else claimed_mileage
            if base_pred > 0:
                pred = pred * (personalized_base_mileage / base_pred)

        return {
            "effective_mileage": round(max(1.0, pred), 2),
            "traffic_level": traffic_level,
            "road_type": road_type,
            "road_gradient": road_gradient,
            "speed_kmh": float(speed_kmh),
        }
