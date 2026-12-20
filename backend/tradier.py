import datetime
import os

import requests
from dotenv import load_dotenv

load_dotenv()

TRADIER_TOKEN = os.getenv("TRADIER_TOKEN")
BASE_URL = "https://sandbox.tradier.com/v1"

HEADERS = {
    "Authorization": f"Bearer {TRADIER_TOKEN}",
    "Accept": "application/json",
}

# One pooled session for all Tradier calls: the expirations and chain
# requests (and later requests) reuse the same keep-alive HTTPS connection
# instead of paying a fresh TCP + TLS handshake every time.
_session = requests.Session()
_session.headers.update(HEADERS)

# Without a timeout a stalled upstream would hang the request forever.
REQUEST_TIMEOUT = (5, 20)  # (connect, read) seconds


def get_options_chain(ticker: str, expiration: str = None):
    """
    Returns (contracts, expirations) tuple.
    If expiration is provided, fetches that specific expiry.
    Otherwise fetches the nearest future expiry.
    """
    # Step 1: get all available expiry dates
    exp_resp = _session.get(
        f"{BASE_URL}/markets/options/expirations",
        params={"symbol": ticker},
        timeout=REQUEST_TIMEOUT,
    )
    exp_resp.raise_for_status()
    # Tradier sends null rather than an empty object when it has nothing
    # (e.g. an unknown ticker), so .get() defaults alone aren't enough.
    expirations = (exp_resp.json().get("expirations") or {}).get("date") or []

    # ...and a bare string instead of a list when only one expiry exists
    if isinstance(expirations, str):
        expirations = [expirations]

    if not expirations:
        return [], []

    # Step 2: pick expiry — use provided one or nearest future
    if expiration and expiration in expirations:
        selected_expiry = expiration
    else:
        today = datetime.date.today().isoformat()
        future_expiries = [e for e in expirations if e > today]
        selected_expiry = future_expiries[0] if future_expiries else expirations[0]

    # Step 3: fetch the options chain
    chain_resp = _session.get(
        f"{BASE_URL}/markets/options/chains",
        params={"symbol": ticker, "expiration": selected_expiry, "greeks": "true"},
        timeout=REQUEST_TIMEOUT,
    )
    chain_resp.raise_for_status()

    options = (chain_resp.json().get("options") or {}).get("option") or []

    # Tradier returns a dict instead of list when only one contract exists
    if isinstance(options, dict):
        options = [options]

    # A contract with no strike or expiry can't be priced or displayed. Skip
    # it so one malformed row doesn't fail the request for the whole chain.
    options = [o for o in options if o.get("strike") and o.get("expiration_date")]

    return options, expirations
