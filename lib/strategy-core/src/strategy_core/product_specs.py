"""Additional product definitions, versioned per product in the source builder settings.

The original product definitions are part of market.py's stored source fingerprint.
Keep new definitions here so adding a root does not invalidate another product's rows.
"""

from .market import Product

ADDITIONAL_PRODUCTS = {
    "CL": Product("CL", "NYMEX WTI Crude Oil", "GLBX.MDP3", 10_000_000, 10.0, "CMEGlobex_CL"),
    "RB": Product("RB", "NYMEX RBOB Gasoline", "GLBX.MDP3", 100_000, 4.2, "CMEGlobex_RB"),
    "NG": Product(
        "NG", "NYMEX Henry Hub Natural Gas", "GLBX.MDP3", 1_000_000, 10.0, "CMEGlobex_NG"
    ),
}
