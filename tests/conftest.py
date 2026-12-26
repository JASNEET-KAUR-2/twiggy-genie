import os, tempfile
# a throwaway file DB: in-memory SQLite is not shared between server threads
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest
from fastapi.testclient import TestClient

@pytest.fixture(scope="session")
def client():  # one app start per test run: the MCP session manager starts only once
    from app.main import app
    with TestClient(app) as c:
        yield c
