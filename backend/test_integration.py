from unittest.mock import MagicMock, patch

import pytest
import tradier
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

MOCK_CONTRACTS = [
    {
        "symbol": "AAPL240119C00150000",
        "option_type": "call",
        "strike": 150.0,
        "expiration_date": "2026-09-19",
        "bid": 5.20,
        "ask": 5.35,
        "volume": 1200,
        "open_interest": 5000,
        "implied_volatility": 0.28,
    },
    {
        "symbol": "AAPL240119P00150000",
        "option_type": "put",
        "strike": 150.0,
        "expiration_date": "2026-09-19",
        "bid": 3.10,
        "ask": 3.25,
        "volume": 800,
        "open_interest": 3000,
        "implied_volatility": 0.30,
    },
    {
        "symbol": "AAPL240119C00160000",
        "option_type": "call",
        "strike": 160.0,
        "expiration_date": "2026-09-19",
        "bid": 2.50,
        "ask": 2.65,
        "volume": 500,
        "open_interest": 2000,
        "implied_volatility": 0.25,
    },
]

MOCK_SPOT = 155.0
MOCK_EXPIRATIONS = ["2026-09-19", "2026-10-17", "2026-11-21"]


@pytest.fixture(autouse=True)
def mock_tradier_and_yfinance():
    # get_options_chain now returns (contracts, expirations) tuple
    with (
        patch("main.get_options_chain", return_value=(MOCK_CONTRACTS, MOCK_EXPIRATIONS)),
        patch("main.get_spot_price", return_value=MOCK_SPOT),
        patch("main.cache_get", return_value=None),
        patch("main.cache_set", return_value=None),
    ):
        yield


def test_options_endpoint_returns_200():
    res = client.get("/options/AAPL")
    assert res.status_code == 200


def test_options_endpoint_returns_correct_ticker():
    res = client.get("/options/AAPL")
    assert res.json()["ticker"] == "AAPL"


def test_options_endpoint_returns_spot_price():
    res = client.get("/options/AAPL")
    assert res.json()["spot_price"] == MOCK_SPOT


def test_options_endpoint_returns_contracts():
    res = client.get("/options/AAPL")
    contracts = res.json()["contracts"]
    assert len(contracts) > 0


def test_options_endpoint_returns_expirations():
    res = client.get("/options/AAPL")
    assert "expirations" in res.json()
    assert len(res.json()["expirations"]) > 0


def test_greeks_are_present_on_contracts():
    res = client.get("/options/AAPL")
    for contract in res.json()["contracts"]:
        assert "strike" in contract
        assert "uoa_score" in contract


def test_call_contracts_are_present():
    res = client.get("/options/AAPL")
    calls = [c for c in res.json()["contracts"] if c["option_type"] == "call"]
    assert len(calls) > 0


def test_put_contracts_are_present():
    res = client.get("/options/AAPL")
    puts = [c for c in res.json()["contracts"] if c["option_type"] == "put"]
    assert len(puts) > 0


def test_uoa_fields_are_present():
    res = client.get("/options/AAPL")
    for contract in res.json()["contracts"]:
        assert "uoa_score" in contract
        assert "is_flagged" in contract
        assert "volume_oi_ratio" in contract


def test_implied_bias_is_valid_value():
    res = client.get("/options/AAPL")
    bias = res.json()["implied_bias"]
    assert bias in ("bullish", "bearish", "neutral")


def test_call_put_ratio_is_present():
    res = client.get("/options/AAPL")
    data = res.json()
    assert "call_put_ratio" in data
    assert "call_volume" in data
    assert "put_volume" in data


def test_ticker_is_uppercased():
    res = client.get("/options/aapl")
    assert res.json()["ticker"] == "AAPL"


def test_invalid_ticker_returns_404():
    with patch("main.get_options_chain", return_value=([], [])):
        res = client.get("/options/INVALIDTICKER")
        assert res.status_code == 404


def test_health_endpoint_returns_200():
    res = client.get("/health")
    assert res.status_code == 200


def test_health_endpoint_returns_ok_status():
    res = client.get("/health")
    assert res.json()["status"] == "ok"


# ─── Real Tradier response shapes ────────────────────────────────────────────
# These go through the real get_options_chain with only the HTTP call faked,
# because Tradier sends null (not an empty object) when it has nothing.


def get_with_tradier_responses(path, *payloads):
    """Call the API with Tradier returning `payloads`, one per HTTP request."""
    responses = [MagicMock(**{"json.return_value": p}) for p in payloads]
    with (
        patch("main.get_options_chain", tradier.get_options_chain),
        patch.object(tradier._session, "get", side_effect=responses) as http_get,
    ):
        return client.get(path), http_get


def test_unknown_ticker_returns_404_not_502():
    res, _ = get_with_tradier_responses("/options/APPL", {"expirations": None})
    assert res.status_code == 404
    assert res.json()["detail"] == "No options found for APPL"


def test_expiry_without_contracts_returns_404():
    res, _ = get_with_tradier_responses(
        "/options/AAPL", {"expirations": {"date": MOCK_EXPIRATIONS}}, {"options": None}
    )
    assert res.status_code == 404


def test_single_expiry_sent_as_string():
    res, http_get = get_with_tradier_responses(
        "/options/AAPL",
        {"expirations": {"date": "2099-01-16"}},
        {"options": {"option": MOCK_CONTRACTS}},
    )
    assert res.status_code == 200
    assert res.json()["expirations"] == ["2099-01-16"]
    assert http_get.call_args.kwargs["params"]["expiration"] == "2099-01-16"


@pytest.mark.parametrize("field", ["strike", "expiration_date"])
def test_malformed_contract_is_skipped(field):
    bad = {**MOCK_CONTRACTS[0], "symbol": "BAD", field: None}
    res, _ = get_with_tradier_responses(
        "/options/AAPL",
        {"expirations": {"date": MOCK_EXPIRATIONS}},
        {"options": {"option": [bad, *MOCK_CONTRACTS]}},
    )
    assert res.status_code == 200
    symbols = [c["symbol"] for c in res.json()["contracts"]]
    assert len(symbols) == len(MOCK_CONTRACTS)
    assert "BAD" not in symbols


def test_tradier_failure_still_returns_502():
    with patch("main.get_options_chain", side_effect=RuntimeError("down")):
        assert client.get("/options/AAPL").status_code == 502


def test_contract_with_blank_volume_does_not_crash():
    blank = {**MOCK_CONTRACTS[0], "strike": 152.5, "volume": None}
    with patch("main.get_options_chain", return_value=([*MOCK_CONTRACTS, blank], MOCK_EXPIRATIONS)):
        res = client.get("/options/AAPL")
    assert res.status_code == 200
    assert res.json()["call_volume"] == 1700  # 1200 + 500, blank counts as 0
    assert res.json()["put_volume"] == 800
