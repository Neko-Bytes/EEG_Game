import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shocksim.core.clock import SimClock  # noqa: E402
from shocksim.core.context import LoopContext  # noqa: E402
from shocksim.core.sinks import MemorySink  # noqa: E402


@pytest.fixture
def sink() -> MemorySink:
    return MemorySink()


@pytest.fixture
def ctx(sink: MemorySink) -> LoopContext:
    return LoopContext(clock=SimClock(), markers=sink, dt_s=1 / 60)
