"""Scikit-learn 1.6+ compatibility wrapper for XGBRegressor."""

from __future__ import annotations

from sklearn.base import BaseEstimator, RegressorMixin
from xgboost import XGBRegressor


class CompatibleXGBRegressor(BaseEstimator, RegressorMixin):
    """Wraps XGBRegressor with scikit-learn 1.6+ BaseEstimator/RegressorMixin tags."""

    def __init__(
        self,
        n_estimators: int = 220,
        learning_rate: float = 0.06,
        max_depth: int = 6,
        subsample: float = 0.85,
        colsample_bytree: float = 0.85,
        random_state: int = 42,
        n_jobs: int = -1,
    ) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.subsample = subsample
        self.colsample_bytree = colsample_bytree
        self.random_state = random_state
        self.n_jobs = n_jobs
        self.model_ = None

    def fit(self, X, y):
        self.model_ = XGBRegressor(
            n_estimators=self.n_estimators,
            learning_rate=self.learning_rate,
            max_depth=self.max_depth,
            subsample=self.subsample,
            colsample_bytree=self.colsample_bytree,
            random_state=self.random_state,
            n_jobs=self.n_jobs,
        )
        self.model_.fit(X, y)
        return self

    def predict(self, X):
        return self.model_.predict(X)
