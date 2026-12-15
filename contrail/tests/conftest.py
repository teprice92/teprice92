import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="contrail-test-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_TMP}/test.sqlite3",
    "LLM_PROVIDER": "fake",
    "CONTRAIL_DISABLE_WORKER": "1",
    "CONTRAIL_ADMINS": "admin@example.com",
    "CONTRAIL_EMAIL_DOMAIN": "example.com",
    "CONTRAIL_TRUSTED_PROXIES": "testclient,127.0.0.1",
    "GITLAB_URL": "https://gitlab.test",
    "GITLAB_TOKEN": "glpat-test",
    "GITLAB_WEBHOOK_SECRET": "s3cret",
    "CONTRAIL_PUBLIC_URL": "http://contrail.test",
    "CONTRAIL_DATA_DIR": _TMP,
    "CONTRAIL_ENV_FILE": "/nonexistent",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contrail import db  # noqa: E402
from contrail.llm import FakeLLM, set_llm  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    engine = db.init_engine(os.environ["DATABASE_URL"])
    db.Base.metadata.drop_all(engine)
    db.Base.metadata.create_all(engine)
    set_llm(FakeLLM())
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from contrail.main import app
    with TestClient(app) as c:
        yield c


def user(email: str) -> dict:
    return {"X-OOO-User": email, "X-Requested-With": "test"}


@pytest.fixture
def seeded():
    from contrail.demo import seed
    with db.session_scope() as s:
        seed(s)
