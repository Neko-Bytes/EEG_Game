"""Per-participant event plan: which event type goes into which route slot.

The plan is random but reproducible: the participant ID fixes the seed, so the
same ID always gives the same plan. Rules enforced here:

* every event type appears equally often (counts differ by at most one);
* the same event type never appears twice in a row (catch slots ignored);
* each block has exactly ``catch_per_block`` harmless look-alike slots.

Timing rules (minimum gap between onsets) depend on where the car is, so they
are enforced while driving, not here.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from .markers import CATCH

MAX_ATTEMPTS = 10_000


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    participant_id: str
    seed: int
    blocks: list[list[str]]  # blocks[b][slot] = event type or CATCH

    @property
    def events_in_order(self) -> list[str]:
        """All real events across blocks, catches removed."""
        return [e for block in self.blocks for e in block if e != CATCH]

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Plan:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["participant_id"], int(data["seed"]), [list(b) for b in data["blocks"]])


def seed_for(participant_id: str) -> int:
    """Stable seed from a participant ID (Python's hash() changes between runs)."""
    if not participant_id.strip():
        raise ScheduleError("participant ID must not be empty")
    digest = hashlib.sha256(participant_id.strip().encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _balanced_pool(event_types: list[str], n: int, rng: random.Random) -> list[str]:
    """n event types where each type appears floor(n/k) or ceil(n/k) times."""
    full, rest = divmod(n, len(event_types))
    pool = list(event_types) * full + rng.sample(event_types, rest)
    rng.shuffle(pool)
    return pool


def _has_repeat(seq: list[str]) -> bool:
    return any(a == b for a, b in zip(seq, seq[1:], strict=False))


def build_plan(
    participant_id: str,
    event_types: list[str],
    blocks: int,
    slots_per_block: int,
    catch_per_block: int,
) -> Plan:
    if not event_types:
        raise ScheduleError("event_types must not be empty")
    if len(set(event_types)) != len(event_types):
        raise ScheduleError("event_types contains duplicates")
    if CATCH in event_types:
        raise ScheduleError(f"{CATCH!r} is reserved for catch slots")
    if blocks < 1 or slots_per_block < 1:
        raise ScheduleError("blocks and slots_per_block must be at least 1")
    if not 0 <= catch_per_block < slots_per_block:
        raise ScheduleError("catch_per_block must be between 0 and slots_per_block - 1")

    seed = seed_for(participant_id)
    rng = random.Random(seed)
    events_per_block = slots_per_block - catch_per_block
    n_events = blocks * events_per_block

    if len(event_types) == 1 and n_events > 1:
        raise ScheduleError("need at least two event types to avoid repeats")

    for _ in range(MAX_ATTEMPTS):
        pool = _balanced_pool(event_types, n_events, rng)
        if not _has_repeat(pool):
            break
    else:  # pragma: no cover - practically unreachable with >= 2 types
        raise ScheduleError("could not build a plan without repeats")

    plan_blocks: list[list[str]] = []
    for b in range(blocks):
        block = pool[b * events_per_block : (b + 1) * events_per_block]
        for _ in range(catch_per_block):
            block.insert(rng.randint(0, len(block)), CATCH)
        plan_blocks.append(block)

    plan = Plan(participant_id.strip(), seed, plan_blocks)
    validate_plan(plan, event_types, catch_per_block)
    return plan


def validate_plan(plan: Plan, event_types: list[str], catch_per_block: int) -> None:
    """Raise ScheduleError if a plan breaks any rule. Also used on loaded plans."""
    allowed = set(event_types) | {CATCH}
    for i, block in enumerate(plan.blocks, start=1):
        unknown = set(block) - allowed
        if unknown:
            raise ScheduleError(f"block {i}: unknown event type(s) {sorted(unknown)}")
        if block.count(CATCH) != catch_per_block:
            raise ScheduleError(f"block {i}: expected {catch_per_block} catch slot(s)")
    seq = plan.events_in_order
    if _has_repeat(seq):
        raise ScheduleError("the same event type appears twice in a row")
    counts = [seq.count(t) for t in event_types]
    if counts and max(counts) - min(counts) > 1:
        raise ScheduleError(
            f"event types are not balanced: {dict(zip(event_types, counts, strict=True))}"
        )
