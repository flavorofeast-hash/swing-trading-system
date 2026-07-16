"""M0 foundations: logger creation is idempotent and doesn't duplicate
handlers on repeated calls (a real source of duplicated log lines if
get_logger() is called more than once for the same name, which happens
routinely since most modules call it at import time)."""


def test_get_logger_does_not_duplicate_handlers():
    from src.utils.logger import get_logger

    logger_a = get_logger("test_logger_m0")
    handlers_after_first = len(logger_a.handlers)

    logger_b = get_logger("test_logger_m0")
    handlers_after_second = len(logger_b.handlers)

    assert logger_a is logger_b
    assert handlers_after_first == handlers_after_second
    assert handlers_after_first == 2  # file handler + console handler
