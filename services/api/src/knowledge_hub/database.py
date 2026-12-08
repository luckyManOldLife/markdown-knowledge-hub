from dataclasses import dataclass

import psycopg


class DatabaseUnavailable(Exception):
    pass


@dataclass(frozen=True)
class DatabaseStatus:
    database: str
    user: str
    schema: str
    vector_version: str


def probe_database(database_url: str, expected_schema: str) -> DatabaseStatus:
    try:
        with psycopg.connect(database_url, connect_timeout=3) as connection:
            row = connection.execute(
                """
                SELECT
                    current_database(),
                    current_user,
                    current_schema(),
                    (SELECT extversion FROM pg_extension WHERE extname = 'vector')
                """
            ).fetchone()
    except psycopg.Error as error:
        raise DatabaseUnavailable("Database connection failed") from error

    if row is None or row[2] != expected_schema or row[3] is None:
        raise DatabaseUnavailable("Database configuration is incomplete")

    return DatabaseStatus(
        database=str(row[0]),
        user=str(row[1]),
        schema=str(row[2]),
        vector_version=str(row[3]),
    )
