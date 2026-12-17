import socket

import pytest


class NetworkAccessError(RuntimeError):
    pass


def _blocked(*args, **kwargs):
    raise NetworkAccessError(
        "Tests must not use the network; stub the download instead."
    )


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that reaches for the network.

    Python sockets are blocked, which covers urllib and other pure-Python clients. The
    database is unaffected: psycopg connects through libpq, not Python sockets. DuckDB
    does its own networking in C++, so Overture connections are blocked directly.
    """
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr("pipeline.overture.connect", _blocked)
