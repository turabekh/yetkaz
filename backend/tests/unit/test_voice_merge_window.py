from datetime import UTC, datetime, timedelta

import pytest

from app.core.voice.proposals import Proposal, within_merge_window

NOW = datetime(2026, 12, 14, 16, 9, tzinfo=UTC)


def proposal_changed(minutes_ago):
    changed = NOW - timedelta(minutes=minutes_ago)
    created = changed - timedelta(hours=3)
    return Proposal(
        "p", "s", "r", "c", "open", (), None, NOW + timedelta(hours=1), created, changed
    )


@pytest.mark.parametrize(
    ("age_minutes", "window", "merges"),
    [
        (0, 10, True),
        (9, 10, True),
        (10, 10, True),
        (11, 10, False),
        (119, 10, False),
        (0, 0, False),
        (200, 240, True),
    ],
)
def test_merge_window_counts_from_the_last_change(age_minutes, window, merges):
    assert within_merge_window(proposal_changed(age_minutes), NOW, window) is merges
