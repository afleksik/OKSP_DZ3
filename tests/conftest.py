import pytest

from app import app as flask_app
from app import db


@pytest.fixture()
def app():
    return flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def logged(client):
    response = client.post(
        "/login", data={"login": "registrar", "password": "portal"}
    )
    assert response.status_code == 302
    return client


@pytest.fixture()
def conn(app):
    with app.app_context():
        connection = db.connection()
        try:
            yield connection
        finally:
            connection.rollback()
            db.release(None)
