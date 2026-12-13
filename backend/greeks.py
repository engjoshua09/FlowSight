"""
Black-Scholes Greeks.

Implemented with the standard library's `math` module instead of
numpy/scipy: importing scipy.stats alone added ~1s to process start-up
(far more on a small cloud instance), and these are scalar calculations
where plain floats are just as accurate and faster.
"""

import math

_SQRT_2 = math.sqrt(2.0)
_INV_SQRT_2PI = 1.0 / math.sqrt(2.0 * math.pi)


def _norm_cdf(x: float) -> float:
    """Standard normal CDF. erfc keeps full precision in the far left tail."""
    return 0.5 * math.erfc(-x / _SQRT_2)


def _norm_pdf(x: float) -> float:
    """Standard normal PDF."""
    return _INV_SQRT_2PI * math.exp(-0.5 * x * x)


def compute_greeks(
    S, K, T, r, sigma, option_type="call"
):  # option_type automatically becomes "call" if no input
    MIN_T = 1e-4  # prevents division by zero at expiry
    MIN_SIGMA = 1e-4  # prevents division by zero at near-zero volatility
    T = max(T, MIN_T)
    sigma = max(sigma, MIN_SIGMA)

    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T

    pdf_d1 = _norm_pdf(d1)
    cdf_d1 = _norm_cdf(d1)

    if option_type == "call":
        delta = cdf_d1
    else:
        delta = cdf_d1 - 1

    gamma = pdf_d1 / (S * sigma * sqrt_T)

    discount = math.exp(-r * T)
    theta_call = -(S * pdf_d1 * sigma) / (2 * sqrt_T) - r * K * discount * _norm_cdf(d2)
    theta_put = theta_call + r * K * discount
    theta_year = theta_call if option_type == "call" else theta_put
    theta = theta_year / 365

    vega = S * pdf_d1 * sqrt_T / 100

    return {
        "delta": round(float(delta), 4),
        "gamma": round(float(gamma), 4),
        "theta": round(float(theta), 4),
        "vega": round(float(vega), 4),
    }
