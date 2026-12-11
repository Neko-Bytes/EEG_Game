import pytest

from shocksim.core.response import check_response_table, invert_response

TABLE = [[0.0, 0.0], [0.2, 0.0], [0.5, 0.2], [0.8, 0.6], [1.0, 1.0]]


def test_ends_are_fixed():
    assert invert_response(TABLE, 0.0) == 0.0
    assert invert_response(TABLE, 1.0) == 1.0


def test_interpolates_between_rows():
    assert invert_response(TABLE, 0.2) == pytest.approx(0.5)
    assert invert_response(TABLE, 0.4) == pytest.approx(0.65)
    assert invert_response(TABLE, 0.1) == pytest.approx(0.35)


def test_is_monotonic():
    values = [invert_response(TABLE, w / 100) for w in range(101)]
    assert values == sorted(values)


def test_out_of_range_is_clamped():
    assert invert_response(TABLE, -0.5) == 0.0
    assert invert_response(TABLE, 2.0) == 1.0


@pytest.mark.parametrize(
    "table",
    [
        [[0.0, 0.0]],
        [[0.1, 0.0], [1.0, 1.0]],
        [[0.0, 0.0], [0.5, 0.6], [0.4, 0.7], [1.0, 1.0]],
        [[0.0, 0.0], [0.5, 0.6], [0.7, 0.5], [1.0, 1.0]],
    ],
)
def test_bad_tables_are_rejected(table):
    assert check_response_table(table) is not None


def test_good_table_passes():
    assert check_response_table(TABLE) is None
