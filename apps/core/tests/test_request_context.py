import pytest
import structlog
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory
from pytest_django.fixtures import Settings
from structlog.testing import capture_logs

from apps.core.middleware import RequestContextMiddleware, client_ip
from apps.core.request_context import RequestContext, current_request_context

seen: list[RequestContext | None] = []


def view(request: HttpRequest) -> HttpResponse:
    seen.append(current_request_context())
    return HttpResponse(status=201)


def run(**headers: str) -> tuple[HttpResponse, RequestContext]:
    seen.clear()
    request = RequestFactory().get(
        "/api/v1/students/?token=secret", headers=headers, REMOTE_ADDR="10.0.0.5"
    )
    response = RequestContextMiddleware(view)(request)
    context = seen[0]
    assert context is not None
    return response, context


def test_every_response_carries_a_generated_request_id() -> None:
    response, context = run()

    assert len(context.request_id) == 32
    assert response["X-Request-ID"] == context.request_id


def test_a_well_formed_incoming_request_id_is_kept() -> None:
    response, context = run(**{"X-Request-ID": "edge-7f3a9c21"})

    assert context.request_id == "edge-7f3a9c21"
    assert response["X-Request-ID"] == "edge-7f3a9c21"


@pytest.mark.parametrize(
    "incoming", ["short", "has spaces in it", "x" * 65, "<script>alert</script>"]
)
def test_malformed_incoming_request_ids_are_replaced(incoming: str) -> None:
    _, context = run(**{"X-Request-ID": incoming})

    assert context.request_id != incoming


def test_context_records_the_client_and_is_cleared_afterwards() -> None:
    _, context = run(**{"User-Agent": "Mozilla/5.0 " + "x" * 400})

    assert context.ip_address == "10.0.0.5"
    assert len(context.user_agent) == 256
    assert current_request_context() is None
    assert structlog.contextvars.get_contextvars() == {}


def test_finished_requests_are_logged_without_query_strings() -> None:
    with capture_logs() as logs:
        run()

    assert logs == [
        {
            "event": "request_finished",
            "log_level": "info",
            "method": "GET",
            "path": "/api/v1/students/",
            "status": 201,
            "duration_ms": logs[0]["duration_ms"],
        }
    ]


@pytest.mark.parametrize(
    ("proxies", "forwarded", "expected"),
    [
        (0, "203.0.113.9", "10.0.0.5"),
        (1, "203.0.113.9", "203.0.113.9"),
        (1, "198.51.100.1, 203.0.113.9", "203.0.113.9"),
        (2, "198.51.100.1, 203.0.113.9", "198.51.100.1"),
        (2, "203.0.113.9", "10.0.0.5"),
    ],
)
def test_client_ip_only_trusts_configured_proxies(
    settings: Settings, proxies: int, forwarded: str, expected: str
) -> None:
    settings.TRUSTED_PROXY_COUNT = proxies
    request = RequestFactory().get(
        "/", headers={"X-Forwarded-For": forwarded}, REMOTE_ADDR="10.0.0.5"
    )

    assert client_ip(request) == expected
