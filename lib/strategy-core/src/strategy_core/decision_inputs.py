"""Optional decision inputs evaluated on an already-published feature frame."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np

from . import calendar_inputs
from .event_history import EventHistory
from .features import FeatureSpec, Unit
from .timeframes import FAST, MIDDLE, SLOW

FRAMES = (FAST, MIDDLE, SLOW)
SERIES = {"rsi": "rsi_mean_atr_3", "cvd": "cvd_atr_3"}
FIELDS = (
    ("waiting", Unit.FLAG, "No same-side indicator confirmation after the price leg began"),
    ("indicator_class", Unit.RATIO, "Matched indicator high or low: lower, equal, or higher"),
    ("agrees", Unit.FLAG, "Price and matched indicator have the same comparable class"),
    ("confirmation_lag_s", Unit.SECONDS, "Indicator confirmation minus price confirmation"),
)


def prefix(tf, scale):
    return f"{tf.name}.{tf.stream}_{scale}"


def agreement_values(features):
    """Match the latest confirmed price pivot to same-side evidence on its timeframe.

    The opposite price pivot bounds the comparison. The open direction disambiguates two
    price confirmations in one row. Cross-series confirmations in the boundary row have
    no reliable ordering and must wait for a later confirmation.
    """
    out = {}
    for tf in FRAMES:
        price = prefix(tf, "atr_3")
        direction = features[f"{price}.dir"]
        high = direction == -1

        def side(scale, field, *, opposite=False, select=high):
            high_value, low_value = (features[f"{scale}.{s}_{field}"] for s in ("high", "low"))
            return (
                np.where(select, low_value, high_value)
                if opposite
                else np.where(select, high_value, low_value)
            )

        cls = side(price, "class")
        age = side(price, "conf_age_s")
        boundary = side(price, "conf_age_s", opposite=True)
        ready = np.isin(direction, (-1, 1)) & np.isfinite(age) & np.isfinite(boundary)
        for source, scale in SERIES.items():
            indicator = prefix(tf, scale)
            ind_age = side(indicator, "conf_age_s")
            ind_cls = side(indicator, "class")
            matched = np.isfinite(ind_age) & (ind_age < boundary)
            comparable = ready & matched & np.isfinite(cls) & np.isfinite(ind_cls)
            group = f"agreement.{tf.name}.{source}."
            out[group + "waiting"] = np.where(ready, ~matched, np.nan)
            out[group + "indicator_class"] = np.where(ready & matched, ind_cls, np.nan)
            out[group + "agrees"] = np.where(comparable, cls == ind_cls, np.nan)
            out[group + "confirmation_lag_s"] = np.where(ready & matched, age - ind_age, np.nan)
    return out


@dataclass(frozen=True)
class DecisionInputs:
    agreement: bool = False
    history: EventHistory | None = None
    calendar: bool = False  # the reference calendar's session and event clocks

    @cached_property
    def specs(self):
        specs = []
        if self.agreement:
            specs.extend(
                FeatureSpec(f"agreement.{tf.name}.{src}.{field}", unit, description)
                for tf in FRAMES
                for src in SERIES
                for field, unit, description in FIELDS
            )
        if self.history:
            specs.extend(self.history.specs)
        if self.calendar:
            specs.extend(calendar_inputs.specs())
        return specs

    def identity(self):
        found = {
            "version": 1,
            "agreement": self.agreement,
            "event_history_sha256": self.history.digest if self.history else None,
        }
        if self.calendar:  # absent otherwise, so earlier models keep their identity
            found["calendar"] = {
                "version": calendar_inputs.VERSION,
                "edition": calendar_inputs.edition(),
            }
        return found

    def check(self, root, ends):
        """Refuse rows the inputs cannot describe, before any value is computed."""
        if self.calendar:
            calendar_inputs.clock(root).require_open(ends)

    def values(self, root, decision_ns, features):
        out = agreement_values(features) if self.agreement else {}
        if self.history:
            out.update(self.history.values(root, decision_ns))
        if self.calendar:
            out.update(calendar_inputs.clock(root).values(decision_ns))
        return out
