import json
import logging
from collections.abc import Iterator
from unittest.mock import patch

import pytest
import structlog
from django.conf import settings
from django.utils.log import configure_logging as configure_django_logging

from config.logging import configure_logging
from config.sentry import configure_sentry


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    yield
    structlog.reset_defaults()
    configure_django_logging(
        settings.LOGGING_CONFIG, configure_logging(json=True, level="INFO", cache_loggers=False)
    )


def test_json_logs_include_context_and_level(capsys: pytest.CaptureFixture[str]) -> None:
    logging.config.dictConfig(configure_logging(json=True, level="INFO", cache_loggers=False))
    structlog.contextvars.bind_contextvars(request_id="req-12345678")
    try:
        structlog.get_logger("takhti.test").info("challan_issued", count=3)
        logging.getLogger("django.security").warning("stdlib message")
    finally:
        structlog.contextvars.clear_contextvars()

    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert lines[0] | {"timestamp": None} == {
        "event": "challan_issued",
        "count": 3,
        "request_id": "req-12345678",
        "level": "info",
        "logger": "takhti.test",
        "timestamp": None,
    }
    assert lines[1]["event"] == "stdlib message"
    assert lines[1]["level"] == "warning"
    assert lines[1]["request_id"] == "req-12345678"


def test_log_level_is_configurable() -> None:
    config = configure_logging(json=False, level="WARNING")

    assert config["root"]["level"] == "WARNING"


def test_sentry_stays_off_without_a_dsn() -> None:
    with patch("config.sentry.sentry_sdk.init") as init:
        enabled = configure_sentry(dsn="", environment="test", release="", traces_sample_rate=0)

    assert not enabled
    init.assert_not_called()


def test_sentry_never_collects_personal_data() -> None:
    with patch("config.sentry.sentry_sdk.init") as init:
        enabled = configure_sentry(
            dsn="https://key@sentry.example/1",
            environment="production",
            release="1.2.3",
            traces_sample_rate=0.1,
        )

    assert enabled
    options = init.call_args.kwargs
    assert options["environment"] == "production"
    assert options["release"] == "1.2.3"
    assert options["max_request_body_size"] == "never"
    assert options["data_collection"]["user_info"] is False
    assert options["data_collection"]["http_bodies"] == []
    assert options["data_collection"]["stack_frame_variables"] is False
