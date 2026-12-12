FROM python:3.12-slim

WORKDIR /app

# Required by scikit-learn / xgboost OpenMP runtime
RUN apt-get update && \
    apt-get install -y --no-install-recommends libgomp1 && \
    rm -rf /var/lib/apt/lists/*

# Install backend dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy ML models, datasets & FastAPI application
COPY ml /app/ml
COPY backend /app/backend
COPY database /app/database

# Train & verify ML artifacts inside image
RUN python -m ml.train_models

WORKDIR /app/backend
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
