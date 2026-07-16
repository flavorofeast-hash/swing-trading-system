from datetime import date


def test_weekends_are_never_trading_days():
    from src.utils.trading_calendar import is_trading_day
    assert is_trading_day(date(2025, 6, 7)) is False   # Saturday
    assert is_trading_day(date(2025, 6, 8)) is False   # Sunday


def test_known_2025_holiday_is_excluded():
    from src.utils.trading_calendar import is_trading_day
    assert is_trading_day(date(2025, 8, 15)) is False  # Independence Day


def test_ordinary_weekday_is_a_trading_day():
    from src.utils.trading_calendar import is_trading_day
    assert is_trading_day(date(2025, 6, 9)) is True    # Monday, not a listed holiday


def test_unlisted_year_falls_back_to_weekend_only_and_warns_once():
    from src.utils.trading_calendar import is_trading_day, _WARNED_YEARS
    _WARNED_YEARS.discard(2031)
    assert is_trading_day(date(2031, 1, 1)) is True  # no holiday list for 2031 -> conservative fallback
    assert 2031 in _WARNED_YEARS


def test_trading_days_between_excludes_weekends():
    from src.utils.trading_calendar import trading_days_between
    days = trading_days_between(date(2025, 6, 6), date(2025, 6, 9))  # Fri, Sat, Sun, Mon
    assert days == [date(2025, 6, 6), date(2025, 6, 9)]
