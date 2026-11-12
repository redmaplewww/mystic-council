"""账号系统测试：注册/登录/登出/隔离。"""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    import os
    old = os.getcwd()
    os.chdir(tmp_path)
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    os.chdir(old)
    get_settings.cache_clear()


@pytest.fixture
def app_client():
    from mystic.api.app import app
    with TestClient(app) as c:
        yield c


def test_auth_flow(app_client):
    c = app_client
    # 未登录
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/avatar/profile").status_code == 401
    # 注册
    r = c.post("/api/auth/register", json={"username": "alice", "password": "secret123"})
    assert r.status_code == 200 and r.json()["user"]["username"] == "alice"
    assert c.get("/api/auth/me").json()["user"]["username"] == "alice"
    # 重复注册
    r2 = c.post("/api/auth/register", json={"username": "alice", "password": "secret123"})
    assert r2.status_code == 400
    # 登出后 401
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401
    # 登录
    assert c.post("/api/auth/login", json={"username": "alice", "password": "wrongpass"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "alice", "password": "secret123"}).status_code == 200
    assert c.get("/api/avatar/profile").status_code == 200


def test_user_isolation(app_client):
    from mystic.api.app import app
    c1 = app_client
    c1.post("/api/auth/register", json={"username": "u1", "password": "secret123"})
    c1.post("/api/memory/profile", json={"birth": {"date": "1990-05-21", "gender": "male"},
                                         "name": "甲"})
    # 第二个用户独立会话
    with TestClient(app) as c2:
        c2.post("/api/auth/register", json={"username": "u2", "password": "secret123"})
        p2 = c2.get("/api/memory/profile").json()
        assert not p2, "新用户不应看到其他用户的档案"
        p1 = c1.get("/api/memory/profile").json()
        assert p1["name"] == "甲"
