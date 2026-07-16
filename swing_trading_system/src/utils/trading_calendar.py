"""NSE (Bombay/National Stock Exchange, India) trading-day calendar.

Used by the data validation layer to tell a genuinely missing candle
apart from a normal non-trading day, and later (Phase 3 reliability
layer, M6) to make the daily scheduler skip cleanly on holidays instead
of running into empty data.

Design note: holiday lists are only reliably known for *past* years --
NSE publishes each year's holiday circular a few months in advance, and
that circular is the only authoritative source (it is not fully
predictable from fixed-date national holidays, since NSE does not
close for all of them, and sometimes closes for special one-off
reasons such as a state election or a change in settlement day).

NSE_HOLIDAYS below is therefore a set of *researched, source-dated*
holiday lists for the years the current database actually holds data
for (2024-2025). For any year not present in this dict, calendar
functions fall back to a weekend-only definition of a trading day and
log a warning -- this under-detects holidays (a few "missing candles"
around unlisted holidays will be false positives) rather than
over-detecting on invented dates, which is the safer failure mode for
a data-quality check. Update NSE_HOLIDAYS from the official NSE
holiday circular (nseindia.com) each year.
"""
from datetime import date, timedelta
from src.utils.logger import get_logger

logger = get_logger("trading_calendar")

# Source: NSE equity segment trading holiday circulars for the given
# year. Re-verify and extend this dict at the start of each calendar
# year -- do not guess future-year dates.
NSE_HOLIDAYS = {
    2024: {
        date(2024, 1, 22), date(2024, 1, 26), date(2024, 3, 8), date(2024, 3, 25),
        date(2024, 3, 29), date(2024, 4, 11), date(2024, 4, 17), date(2024, 5, 1),
        date(2024, 5, 20), date(2024, 6, 17), date(2024, 7, 17), date(2024, 8, 15),
        date(2024, 10, 2), date(2024, 11, 1), date(2024, 11, 15), date(2024, 12, 25),
    },
    2025: {
        date(2025, 2, 26), date(2025, 3, 14), date(2025, 3, 31), date(2025, 4, 10),
        date(2025, 4, 14), date(2025, 4, 18), date(2025, 5, 1), date(2025, 8, 15),
        date(2025, 8, 27), date(2025, 10, 2), date(2025, 10, 21), date(2025, 10, 22),
        date(2025, 11, 5), date(2025, 12, 25),
    },
}

_WARNED_YEARS = set()


def is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:  # Saturday/Sunday
        return False
    year_holidays = NSE_HOLIDAYS.get(d.year)
    if year_holidays is None:
        if d.year not in _WARNED_YEARS:
            logger.warning(
                f"No verified NSE holiday list for {d.year} -- falling back to "
                f"weekend-only trading-day detection for this year. Update "
                f"NSE_HOLIDAYS from the official NSE circular."
            )
            _WARNED_YEARS.add(d.year)
        return True
    return d not in year_holidays


def trading_days_between(start: date, end: date) -> list:
    days = []
    current = start
    while current <= end:
        if is_trading_day(current):
            days.append(current)
        current += timedelta(days=1)
    return days
