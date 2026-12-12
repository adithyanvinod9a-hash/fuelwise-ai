# FuelWise AI — ML Model Training & Evaluation Report

## Methodology & Data Integrity

- **Dataset**: 4,500 physics-grounded synthetic vehicle consumption observations (`ml/data/synthetic_observations_training.csv`) derived from the 45-model vehicle catalog (`ml/data/vehicles_dataset.csv`).
- **Train/Test Split**: Strict 80% / 20% split (`3,600` training samples, `900` held-out test samples, `random_state=42`).
- **Leakage Prevention**: Median imputation, standard scaling, and one-hot encoding are encapsulated inside `sklearn.pipeline.Pipeline` + `ColumnTransformer` fitted exclusively on the training split.
- **Missing Value Handling**: `measured_density_kg_m3` is intentionally missing in ~40% of training rows so models learn graceful imputation without fabricating measured values.
- **Important Disclaimer**: Evaluation metrics below measure performance on the held-out synthetic test split, not real-world fleet telemetry. In production, per-vehicle accuracy continuously adapts through verified consecutive full-tank measurements and cleaned post-trip feedback.

## Benchmark Results (Held-Out Test Split, N = 900)

### 1. `mileage_predictor` (Target: Condition-Adjusted Mileage)
| Algorithm | MAE | RMSE | R² Score | Selected |
| :--- | :---: | :---: | :---: | :---: |
| RandomForestRegressor | 0.6305 | 0.9716 | 0.9959 | |
| GradientBoostingRegressor | 0.5869 | 0.9054 | 0.9964 | |
| **XGBRegressor** | **0.5892** | **0.9027** | **0.9965** | **Yes** |

### 2. `speed_efficiency_predictor` (Target: Speed-Adjusted Mileage)
| Algorithm | MAE | RMSE | R² Score | Selected |
| :--- | :---: | :---: | :---: | :---: |
| RandomForestRegressor | 0.8063 | 1.1999 | 0.9920 | |
| GradientBoostingRegressor | 0.8249 | 1.2122 | 0.9918 | |
| **XGBRegressor** | **0.7263** | **1.0760** | **0.9935** | **Yes** |

### 3. `traffic_consumption_predictor` (Target: Effective Traffic/Route Mileage)
| Algorithm | MAE | RMSE | R² Score | Selected |
| :--- | :---: | :---: | :---: | :---: |
| RandomForestRegressor | 1.6944 | 2.4053 | 0.9489 | |
| GradientBoostingRegressor | 0.9989 | 1.4306 | 0.9819 | |
| **XGBRegressor** | **0.8773** | **1.2896** | **0.9853** | **Yes** |

## Reproducing Training

```powershell
cd C:\Users\VINODKUMAR\.gemini\antigravity\scratch\fuelwise_ai
.\backend\.venv\Scripts\python.exe -m ml.train_models
```
