import uuid
from collections.abc import Callable, Iterator

import pytest
from django.core.cache import cache
from django.db import connection
from psycopg import sql

SwitchRole = Callable[[], None]


@pytest.fixture(autouse=True)
def clear_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def as_application_role() -> SwitchRole:
    def switch() -> None:
        role = sql.Identifier(f"rls_probe_{uuid.uuid4().hex[:12]}")
        statements = (
            sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER NOBYPASSRLS").format(role),
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role),
            sql.SQL("GRANT ALL ON ALL TABLES IN SCHEMA public TO {}").format(role),
            sql.SQL("GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO {}").format(role),
            sql.SQL("SET LOCAL ROLE {}").format(role),
        )
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)

    return switch
