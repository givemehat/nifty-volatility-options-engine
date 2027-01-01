import numpy as np
import pandas as pd
import pytest

from src.module_volatility.features import create_har_features
from src.module_volatility.models.evaluator import evaluate_volatility_models
from src.module_volatility.models.har import StandardHAR
from src.module_volatility.models.ml_models import LightGBMVolModel, XGBoostVolModel
from src.module_volatility.models.pca_har import PCAHARBackfillModel


@pytest.fixture
def sample_har_features() -> pd.DataFrame:
    np.random.seed(42)
    n_days = 60
    dates = pd.bdate_range(end="2026-08-20", periods=n_days)
    rv_values = np.random.uniform(0.0001, 0.0005, size=n_days)

    df_rv = pd.DataFrame({
        "symbol": "NIFTY 50",
        "date": dates.date,
        "rv_daily": rv_values,
        "rv_annualized": np.sqrt(rv_values * 252.0),
        "bv_daily": rv_values * 0.9,
        "jump_component": rv_values * 0.1,
        "close_price": 24500.0 + np.cumsum(np.random.normal(0, 50, size=n_days)),
    })
    df_feat = create_har_features(df_rv)
    assert not df_feat.empty
    return df_feat


def test_missing_cluster_sector_uses_har_fallback(sample_har_features: pd.DataFrame):
    res = evaluate_volatility_models(
        symbol="NIFTY 50",
        df_features=sample_har_features,
        df_cluster_rv=None,
        df_sector_rv=None,
    )

    forecasts = res["forecasts"]
    leaderboard = res["leaderboard"]

    assert {"HAR", "Cluster-HAR", "Sector-HAR"}.issubset(set(leaderboard["model_name"]))

    har_df = forecasts[forecasts["model_name"] == "HAR"].sort_values("date")
    c_har_df = forecasts[forecasts["model_name"] == "Cluster-HAR"].sort_values("date")
    s_har_df = forecasts[forecasts["model_name"] == "Sector-HAR"].sort_values("date")

    assert np.allclose(c_har_df["forecast_rv"].values, har_df["forecast_rv"].values)
    assert np.allclose(s_har_df["forecast_rv"].values, har_df["forecast_rv"].values)
    assert not np.allclose(c_har_df["forecast_rv"].values, c_har_df["actual_rv"].values)
    assert not np.allclose(s_har_df["forecast_rv"].values, s_har_df["actual_rv"].values)


@pytest.mark.parametrize(
    "cluster_rv,sector_rv",
    [
        (None, None),
        (pd.DataFrame(), pd.DataFrame()),
    ],
)
def test_har_failure_skips_cluster_and_sector_without_leakage(
    monkeypatch,
    sample_har_features: pd.DataFrame,
    cluster_rv,
    sector_rv,
):
    def fail_fit(self, *args, **kwargs):
        raise RuntimeError("Simulated HAR fit failure")

    monkeypatch.setattr(StandardHAR, "fit", fail_fit)

    res = evaluate_volatility_models(
        symbol="NIFTY 50",
        df_features=sample_har_features,
        df_cluster_rv=cluster_rv,
        df_sector_rv=sector_rv,
    )

    forecasts = res["forecasts"]
    leaderboard = res["leaderboard"]
    dm_tests = res["dm_tests"]

    evaluated_models = set(leaderboard["model_name"])
    assert "HAR" not in evaluated_models
    assert "Cluster-HAR" not in evaluated_models
    assert "Sector-HAR" not in evaluated_models
    assert len(evaluated_models) > 0

    assert not forecasts.empty
    assert not dm_tests.empty
    assert set(forecasts["model_name"]) == evaluated_models


def test_all_models_fail_returns_empty_dataframes(
    monkeypatch,
    sample_har_features: pd.DataFrame,
):
    def fail_fit(self, *args, **kwargs):
        raise RuntimeError("Simulated model failure")

    monkeypatch.setattr(StandardHAR, "fit", fail_fit)
    monkeypatch.setattr(PCAHARBackfillModel, "fit", fail_fit)
    monkeypatch.setattr(LightGBMVolModel, "fit", fail_fit)
    monkeypatch.setattr(XGBoostVolModel, "fit", fail_fit)

    res = evaluate_volatility_models(
        symbol="NIFTY 50",
        df_features=sample_har_features,
        df_cluster_rv=None,
        df_sector_rv=None,
    )

    assert res["forecasts"].empty
    assert res["leaderboard"].empty
    assert res["dm_tests"].empty
