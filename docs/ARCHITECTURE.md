# FuelWise AI — System Architecture

## 1. High-Level Architecture

FuelWise AI uses a modular 4-tier architecture:

```
+-------------------------------------------------------------------+
|                   Flutter Mobile App (Dart)                       |
|  23 Screens • Provider State • fl_chart • Google Maps SDK         |
+---------------------------------+---------------------------------+
                                  | HTTPS / REST JSON (Bearer JWT)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Backend (Python)                      |
|  Auth • Vehicles & Health • Fuel & Density • Predictions • Routes |
+----------------+----------------------------------+---------------+
                 |                                  |
                 v                                  v
+---------------------------------+   +-----------------------------+
|  AI/ML Prediction Engine        |   | External Integrations       |
|  - mileage_predictor            |   | - Google Routes API v2      |
|  - speed_efficiency_predictor   |   | - Google Places API         |
|  - traffic_consumption_predictor|   | - Google Geocoding API      |
|  - Personal Calibration Layer   |   | - Dev Mode Fallback         |
+----------------+----------------+   +-----------------------------+
                 |
                 v
+-------------------------------------------------------------------+
|        PostgreSQL / SQLite Database (18 Relational Tables)        |
+-------------------------------------------------------------------+
```

## 2. Core Innovations

1. **Personalized Vehicle Calibration (Beyond Brochure Mileage)**:
   - Manufacturer-claimed mileage is treated only as an initial structural prior, never a permanent assumption.
   - Consecutive full-tank refuelling logs compute exact real-world mileage: `(odometer_current - odometer_previous) / total_fuel_added`.
   - Validated post-trip feedback (`PredictionFeedback`) calibrates individual vehicle profiles while keeping the shared production ML artifacts isolated from unverified outliers.

2. **Vehicle Health & Before/After Repair Monitoring**:
   - Tracks vehicle age, odometer wear, service intervals, and repair/accident logs.
   - Supports recording pre-repair and post-repair mileage without assuming every accident reduces mileage or claiming unverified mechanical faults.

3. **Speed & Traffic-Aware ML Predictions**:
   - Captures quadratic aerodynamic drag penalties at higher speeds and pumping/gear inefficiencies at very low speeds around each vehicle's operating range.
   - Warns users when selected speeds exceed safe vehicle operating limits or legal road speed limits.

4. **Scientific Fuel Density Intelligence**:
   - Stores published BIS BS-VI / PNGRB specifications (`min_density_kg_m3`, `max_density_kg_m3`, `reference_temp_c`).
   - Explicitly separates missing live pump measurements from user-recorded measured density (`kg/m³`) and never claims one fuel company automatically delivers superior mileage.
