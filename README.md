# FuelWise AI

**Intelligent Fuel Prediction, Vehicle Health Monitoring & Smart Journey Optimization System**

FuelWise AI is a full-stack, AI/ML-powered mobile application built with **Flutter (Dart)**, **FastAPI (Python)**, **Scikit-learn / XGBoost**, **PostgreSQL / SQLite**, and **Google Maps Platform**.

Unlike generic navigation apps or static calculators that rely permanently on manufacturer-claimed mileage, FuelWise AI learns from a vehicle's real-world performance: consecutive full-tank refuelling logs, vehicle age, odometer wear, maintenance and repair history (including before/after accident comparison), speed-efficiency curves, traffic conditions, and verified fuel specifications.

## Project Structure

- `frontend/` — Complete Flutter/Dart mobile application (23 screens, dark navy & emerald green theme, charts, Google Maps integration + Development Mode fallback)
- `backend/` — FastAPI REST backend, SQLAlchemy ORM (18 tables), JWT/Firebase-compatible auth, Google Maps Platform integration, fuel & journey engines
- `ml/` — Vehicle catalog dataset, fuel specification dataset, training & evaluation pipeline (Random Forest, Gradient Boosting, XGBoost), saved model artifacts
- `database/` — PostgreSQL DDL schema (`schema.sql`)
- `docs/` — Architecture, API reference, model evaluation report, and Android APK build guide

## Quick Start

1. **Backend & ML**:
   ```powershell
   cd backend
   pip install -r requirements.txt
   python ../ml/train_models.py
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
2. **Run Tests**:
   ```powershell
   cd backend
   pytest -v
   ```
3. **Frontend (Flutter)**:
   ```powershell
   cd frontend
   flutter pub get
   flutter run
   ```
See [docs/ANDROID_APK_GUIDE.md](docs/ANDROID_APK_GUIDE.md) for APK build instructions and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for system design.
