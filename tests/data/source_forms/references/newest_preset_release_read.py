"""A call of `max` on a `PRESET_RELEASES` table reads the newest preset release; `max` of another table does not."""

PRESET_RELEASES = {"standard-20260101": "0.1.0", "standard-20260201": "0.2.0"}
OTHER = {"a": 1}


def test_newest():
    return max(PRESET_RELEASES)


def test_other():
    return max(OTHER)
