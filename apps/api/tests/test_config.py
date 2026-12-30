import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    ("database_url", "expected"),
    [
        (
            "postgresql://user:password@db.example:5432/agent_os",
            "postgresql+psycopg://user:password@db.example:5432/agent_os",
        ),
        (
            "postgres://user:password@db.example:5432/agent_os",
            "postgresql+psycopg://user:password@db.example:5432/agent_os",
        ),
        (
            "postgresql+psycopg://user:password@db.example:5432/agent_os",
            "postgresql+psycopg://user:password@db.example:5432/agent_os",
        ),
    ],
)
def test_database_url_uses_psycopg3_driver(database_url: str, expected: str) -> None:
    settings = Settings(_env_file=None, database_url=database_url)

    assert settings.database_url == expected
