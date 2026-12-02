"""Point-in-time release histories. Each revision becomes visible at its public timestamp."""

import csv
import hashlib
import heapq
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property

import numpy as np

from .features import FeatureSpec, Unit
from .market import NS

FIELDS = ("event_id", "event_type", "products", "status", "event_at", "known_at", "source")
STAMP = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def timestamp(value: str) -> int:
    if not STAMP.fullmatch(value):
        raise ValueError(f"Expected ISO timestamp with timezone and up to six decimals: {value}")
    delta = datetime.fromisoformat(value) - EPOCH
    ns = ((delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000
    if not 0 <= ns < np.iinfo(np.int64).max:
        raise ValueError(f"Timestamp outside nanosecond range: {value}")
    return ns


@dataclass(frozen=True)
class Revision:
    event_id: str
    kind: str
    products: tuple[str, ...]
    status: str
    at: int | None
    known: int
    source: str


@dataclass(frozen=True, eq=False)
class EventHistory:
    records: tuple[Revision, ...]
    digest: str

    @classmethod
    def read(cls, content: bytes):
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""))
        if reader.fieldnames != list(FIELDS):
            raise ValueError(f"Expected CSV header {','.join(FIELDS)}")
        records, scopes, versions = [], {}, set()
        for row in reader:
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("wrong column count")
                eid, kind, scope, status, event, known, source = (row[k].strip() for k in FIELDS)
                if not eid or not source or not re.fullmatch(r"[a-z][a-z0-9_]*", kind):
                    raise ValueError("missing ID, invalid event type, or missing source")
                roots = tuple(sorted(scope.split("|")))
                if roots != ("*",) and not all(re.fullmatch(r"[A-Z0-9]+", r) for r in roots):
                    raise ValueError("use * or product roots separated by |")
                if len(set(roots)) != len(roots) or scopes.setdefault(eid, (kind, roots)) != (
                    kind,
                    roots,
                ):
                    raise ValueError("duplicate product or changed event type or scope")
                when = timestamp(known)
                at = timestamp(event) if event else None
                if status not in ("scheduled", "occurred", "cancelled") or (at is None) != (
                    status == "cancelled"
                ):
                    raise ValueError(
                        "scheduled and occurred need event_at; cancelled needs it empty"
                    )
                if (status == "scheduled" and at < when) or (status == "occurred" and at > when):
                    raise ValueError("event time inconsistent with its public status")
                if (eid, when) in versions:
                    raise ValueError("ambiguous revisions for one ID at the same known_at")
                versions.add((eid, when))
                records.append(Revision(eid, kind, roots, status, at, when, source))
            except ValueError as exc:
                raise ValueError(f"Event history line {reader.line_num}: {exc}") from exc
        if not records:
            raise ValueError("Empty event history")
        return cls(tuple(records), hashlib.sha256(content).hexdigest())

    @cached_property
    def kinds(self):
        return sorted({record.kind for record in self.records})

    @cached_property
    def specs(self):
        return [
            FeatureSpec(f"events.{kind}.{field}", Unit.SECONDS, meaning)
            for kind in self.kinds
            for field, meaning in (
                ("until_s", "Seconds until the next publicly scheduled occurrence"),
                ("since_s", "Seconds since the latest publicly reported occurrence"),
            )
        ]

    @cached_property
    def timelines(self):
        return {}

    def timeline(self, root, kind):
        key = root, kind
        if key not in self.timelines:
            self.timelines[key] = self.build_timeline(root, kind)
        return self.timelines[key]

    def build_timeline(self, root, kind):
        # A version remains current until its replacement becomes public. A schedule also
        # expires immediately after its advertised time, even without a published outcome.
        changes = defaultdict(list)
        for r in self.records:
            if r.kind == kind and (r.products == ("*",) or root in r.products):
                changes[r.known].append(r)
                if r.status == "scheduled":
                    changes[r.at + 1]
        latest, future, past = {}, [], []
        times, upcoming, preceding = [], [], []
        for now, revisions in sorted(changes.items()):
            for r in revisions:
                latest[r.event_id] = r.known
                if r.status == "scheduled":
                    heapq.heappush(future, (r.at, r.event_id, r.known))
                if r.status == "occurred":
                    heapq.heappush(past, (-r.at, r.event_id, r.known))
            while future and (future[0][0] < now or latest[future[0][1]] != future[0][2]):
                heapq.heappop(future)
            while past and latest[past[0][1]] != past[0][2]:
                heapq.heappop(past)
            times.append(now)
            upcoming.append(future[0][0] if future else -1)
            preceding.append(-past[0][0] if past else -1)
        return tuple(np.asarray(v, dtype=np.int64) for v in (times, upcoming, preceding))

    def values(self, root, decisions):
        out = {}
        for kind in self.kinds:
            times, upcoming, preceding = self.timeline(root, kind)
            idx = np.searchsorted(times, decisions, side="right") - 1
            for field, values, sign in (("until_s", upcoming, 1), ("since_s", preceding, -1)):
                result = np.full(len(decisions), np.nan)
                if len(values):
                    at = values[np.maximum(idx, 0)]
                    valid = (idx >= 0) & (at >= 0)
                    result[valid] = sign * (at[valid] - decisions[valid]) / NS
                out[f"events.{kind}.{field}"] = result
        return out
