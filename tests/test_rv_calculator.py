import numpy as np
import pandas as pd
import pytest

from src.module_volatility.rv_calculator import (
    MU_1_INV_SQ,
    compute_daily_realized_volatility,
)


def make_intraday_data(prices):
    """Create intraday data for a single trading day."""
    return pd.DataFrame(
        {
            "symbol": ["NIFTY"] * len(prices),
            "datetime": pd.date_range(
                "2026-01-02 09:15",
                periods=len(prices),
                freq="5min",
            ),
            "close": prices,
        }
    )


def test_empty_input_returns_empty_dataframe():
    result = compute_daily_realized_volatility(pd.DataFrame())
    assert result.empty


def test_insufficient_observations_are_skipped():
    result = compute_daily_realized_volatility(make_intraday_data([100, 101]))
    assert result.empty


def test_zero_returns_produce_zero_variance():
    result = compute_daily_realized_volatility(make_intraday_data([100, 100, 100, 100]))

    assert len(result) == 1
    assert result.iloc[0]["rv_daily"] == pytest.approx(0.0)
    assert result.iloc[0]["bv_daily"] == pytest.approx(0.0)
    assert result.iloc[0]["jump_component"] == pytest.approx(0.0)
    assert result.iloc[0]["rv_annualized"] == pytest.approx(0.0)


def test_known_rv_bv_and_jump_values():
    prices = [100, 110, 121, 133.1]
    result = compute_daily_realized_volatility(make_intraday_data(prices))

    returns = np.log(np.asarray(prices[1:]) / np.asarray(prices[:-1]))
    expected_rv = np.sum(returns**2)
    expected_bv = MU_1_INV_SQ * np.sum(np.abs(returns[1:]) * np.abs(returns[:-1]))

    assert len(result) == 1
    assert result.iloc[0]["rv_daily"] == pytest.approx(expected_rv)
    assert result.iloc[0]["bv_daily"] == pytest.approx(expected_bv)
    assert result.iloc[0]["jump_component"] == pytest.approx(
        max(0.0, expected_rv - expected_bv)
    )
    assert result.iloc[0]["rv_annualized"] == pytest.approx(
        np.sqrt(expected_rv * 252.0)
    )


@pytest.mark.parametrize(
    "prices",
    [
        [100, np.nan, 102, 103],
        [100, np.inf, 102, 103],
        [100, 101, np.nan, 103],
    ],
)
def test_non_finite_prices_are_skipped_when_insufficient_returns_remain(prices):
    result = compute_daily_realized_volatility(make_intraday_data(prices))
    assert result.empty


def test_all_invalid_prices_are_skipped():
    result = compute_daily_realized_volatility(
        make_intraday_data([np.nan, np.inf, -np.inf])
    )
    assert result.empty


def test_very_small_returns_produce_finite_metrics():
    prices = [100.0, 100.00000001, 100.00000002, 100.00000003]
    result = compute_daily_realized_volatility(make_intraday_data(prices))

    assert len(result) == 1
    metrics = result[
        ["rv_daily", "rv_annualized", "bv_daily", "jump_component"]
    ].to_numpy()
    assert np.isfinite(metrics).all()
    assert (metrics >= 0).all()


@pytest.mark.parametrize(
    "prices",
    [
        [100, 0, 101, 102],
        [100, -5, 101, 102],
        [0, 0, 0, 0],
        [-10, -20, -30, -40],
    ],
)
def test_non_positive_prices_are_skipped_when_insufficient_returns_remain(prices):
    result = compute_daily_realized_volatility(make_intraday_data(prices))
    assert result.empty


def test_jump_component_with_known_price_jump():
    prices = [100.0, 101.0, 102.0, 120.0]
    result = compute_daily_realized_volatility(make_intraday_data(prices))

    returns = np.log(np.asarray(prices[1:]) / np.asarray(prices[:-1]))
    expected_rv = np.sum(returns**2)
    expected_bv = MU_1_INV_SQ * np.sum(np.abs(returns[1:]) * np.abs(returns[:-1]))
    expected_jump = max(0.0, expected_rv - expected_bv)

    assert len(result) == 1
    assert expected_rv > expected_bv
    assert result.iloc[0]["jump_component"] == pytest.approx(expected_jump)
    assert result.iloc[0]["jump_component"] > 0


def test_bipower_variation_does_not_bridge_invalid_returns():
    prices = [100.0, 101.0, np.nan, 103.0, 104.0, 105.0]
    result = compute_daily_realized_volatility(make_intraday_data(prices))

    returns = np.log(
        np.asarray(
            [
                101.0 / 100.0,
                104.0 / 103.0,
                105.0 / 104.0,
            ]
        )
    )
    expected_rv = np.sum(returns**2)
    expected_bv = MU_1_INV_SQ * abs(returns[1]) * abs(returns[2])

    assert len(result) == 1
    assert result.iloc[0]["rv_daily"] == pytest.approx(expected_rv)
    assert result.iloc[0]["bv_daily"] == pytest.approx(expected_bv)


def test_invalid_final_price_uses_latest_valid_close():
    result = compute_daily_realized_volatility(
        make_intraday_data([100.0, 101.0, 102.0, np.nan])
    )

    assert len(result) == 1
    assert result.iloc[0]["close_price"] == pytest.approx(102.0)
    assert np.isfinite(result.iloc[0]["close_price"])


def test_extreme_finite_prices_produce_finite_metrics():
    prices = [1e-200, 1e200, 1e-200, 1e200]
    result = compute_daily_realized_volatility(make_intraday_data(prices))

    assert len(result) == 1
    metrics = result[
        ["rv_daily", "rv_annualized", "bv_daily", "jump_component"]
    ].to_numpy()
    assert np.isfinite(metrics).all()
