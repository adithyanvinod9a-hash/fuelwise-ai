# FuelWise AI — REST API Reference

Base URL (local development): `http://localhost:8000` (Android Emulator: `http://10.0.2.2:8000`)

Interactive OpenAPI Swagger UI is available at `/docs` when running FastAPI.

## Authentication (`/auth`)
- `POST /auth/register` — Register a user account (`full_name`, `email`, `password`, `phone?`). Returns Bearer JWT + user profile.
- `POST /auth/login` — Authenticate and receive Bearer JWT.
- `POST /auth/forgot-password` — Reset password in development mode or trigger Firebase reset flow.
- `GET /auth/me` — Retrieve authenticated user profile.
- `PUT /auth/me` — Update profile, preferred fuel company, default safety reserve %, and accessibility font scale.

## Vehicles & Health (`/vehicles`)
- `GET /vehicles/categories` — List the 4 vehicle categories (`two_wheeler`, `three_wheeler`, `four_wheeler`, `heavy_vehicle`).
- `GET /vehicles/models?category_code=&fuel_type=&q=` — Search vehicle catalog by manufacturer, model, variant, or subcategory.
- `GET /vehicles` — List authenticated user's registered vehicles.
- `POST /vehicles` — Register a catalog vehicle (`model_id`) or custom vehicle (`custom_model`).
- `PUT /vehicles/{id}` — Edit/update vehicle details, odometer, known mileage, or available fuel.
- `DELETE /vehicles/{id}` — Remove a user vehicle.
- `GET /vehicles/{id}/health` — Get vehicle health score, service reminders, before/after repair comparisons, and maintenance/repair logs.
- `POST /vehicles/{id}/maintenance` — Log oil change, air filter, tyre replacement, wheel alignment, or general service.
- `POST /vehicles/{id}/repair` — Log accident or mechanical repair with optional `mileage_before_repair` and `mileage_after_repair`.
- `GET /vehicles/{id}/mileage-history` — Historical mileage records.
- `POST /vehicles/{id}/mileage` — Manual mileage observation entry.

## Fuel & Density (`/fuel`)
- `GET /fuel/companies` — List supported fuel companies (BPCL, Nayara, IOCL, HPCL, Reliance, Other).
- `GET /fuel/grades?company_id=&fuel_type=` — List fuel grades.
- `GET /fuel/specifications?fuel_type=&company_id=` — Compare published specifications, density ranges (`kg/m³`), missing data statuses, and scientific disclaimer.
- `POST /fuel/density` — Submit user-measured density (`kg/m³`) and validate against BIS published ranges.
- `POST /fuel/refuel` — Log refuelling; automatically calculates actual mileage on consecutive full-tank records.
- `GET /fuel/refuel-history?vehicle_id=` — Refuelling history.
- `POST /fuel/cost-calculate` — Calculate trip fuel cost, additional budget needed, and route savings.

## AI/ML Predictions (`/predict`)
- `GET /predict/model-metrics` — View trained model evaluation metrics (MAE, RMSE, R²).
- `POST /predict/mileage` — Condition-adjusted and personalized mileage prediction.
- `POST /predict/range` — Driving range prediction with uncertainty bounds and missing-feature disclosure.
- `POST /predict/speed-efficiency` — Speed-based mileage curve, speed comparison, and speed-limit warnings.
- `POST /predict/consumption` — Traffic, road-type, and gradient-aware fuel consumption estimate.
- `POST /predict/vehicle-condition` — Health-adjusted mileage summary.

## Journey Feasibility, Routes & Stations
- `POST /journey/requirements` — Fuel requirement breakdown for a journey.
- `POST /journey/feasibility` — Returns `SUFFICIENT_FUEL`, `REFUEL_RECOMMENDED`, or `INSUFFICIENT_FUEL` plus intermediate refuelling stops.
- `POST /journey/round-trip` — One-way, return, and complete round-trip fuel & reserve calculation.
- `POST /routes/alternatives` & `POST /routes/optimize` — Returns Route A (Fastest), Route B (Fuel Saver), and Route C (Balanced) with live Google Routes data or clearly labelled Development Mode estimates.
- `GET /stations/nearby` & `GET /stations/along-route` — Discover fuel stations via Google Places API or Development Mode.

## Trips & Analytics
- `POST /trips` — Log planned/completed trip.
- `GET /trips/history?vehicle_id=&saved_only=` — List trip history and saved routes.
- `DELETE /trips/{id}` — Delete trip record.
- `POST /trips/feedback` — Submit actual fuel consumed & distance; validates outliers before calibrating the user's vehicle profile.
- `GET /analytics/dashboard` — Active vehicle summary, recent trip, and last refuel (no fabricated fields).
- `GET /analytics/fuel-consumption` — Expense history, predicted vs actual, monthly distance, and company breakdown.
- `GET /analytics/mileage-history?vehicle_id=` — Speed vs mileage curve, mileage history, and repair/maintenance timeline.
