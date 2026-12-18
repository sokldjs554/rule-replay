from budget import Budget, Event, check_budget


def test_late_duplicate_reservation():
    reservation = Event("first", "reserve", 500_000)
    events = (reservation, Event("first", "settle", 250_000))
    before = check_budget(1_000_000, events, 396_000)
    after = check_budget(1_000_000, events + (reservation,), 396_000)

    assert after == before
    assert after.reserved == 0
    assert after.spent == 250_000


def test_settlement_releases_unused_budget():
    events = (Event("waiting", "reserve", 700_000),)
    before = check_budget(1_000_000, events, 396_000)
    settled = events + (Event("waiting", "settle", 604_000),)
    after = check_budget(1_000_000, settled, 396_000)

    assert before == Budget(0, 700_000, 300_000, 96_000, False)
    assert after == Budget(604_000, 0, 396_000, 0, True)
