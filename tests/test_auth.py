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
    with TestClient(app, base_url="http://127.0.0.1:8420", client=("127.0.0.1", 50000)) as c:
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


def test_local_workspace_restores_existing_data(app_client):
    from mystic.api import memory_store
    from mystic.api.app import app

    memory_store.save_profile({"name": "本机档案", "birth": {"date": "1990-05-21"}})
    response = app_client.post("/api/auth/local")
    assert response.status_code == 200
    user_id = response.json()["user"]["user_id"]
    assert app_client.get("/api/memory/profile").json()["name"] == "本机档案"
    assert app_client.get("/api/avatar/profile").status_code == 200

    with app_client.websocket_connect("ws://127.0.0.1:8420/ws/local-workspace") as websocket:
        websocket.send_json({"type": "invalid"})
        assert websocket.receive_json()["kind"] == "error"

    with TestClient(app, base_url="http://localhost:8420", client=("127.0.0.1", 50001)) as fresh:
        fresh.cookies.set("mc_session", "expired-session")
        restored = fresh.post("/api/auth/local")
        assert restored.json()["user"]["user_id"] == user_id
        assert fresh.get("/api/memory/profile").json()["name"] == "本机档案"
    assert memory_store.count_users() == 1


@pytest.mark.parametrize(("peer", "headers"), [
    ("192.0.2.1", {}),
    ("127.0.0.1", {"Host": "remote.example"}),
    ("127.0.0.1", {"Origin": "https://remote.example"}),
    ("127.0.0.1", {"X-Forwarded-For": "192.0.2.1"}),
])
def test_local_workspace_rejects_nonlocal_requests(peer, headers):
    from mystic.api import memory_store
    from mystic.api.app import app

    with TestClient(app, base_url="http://127.0.0.1:8420", client=(peer, 50000)) as client:
        response = client.post("/api/auth/local", headers=headers)
    assert response.status_code == 403
    assert "mc_session" not in response.cookies
    assert memory_store.count_users() == 0


def test_concurrent_local_workspace_creation():
    from concurrent.futures import ThreadPoolExecutor
    from mystic.api import memory_store

    with ThreadPoolExecutor(max_workers=4) as pool:
        users = list(pool.map(lambda _: memory_store.get_local_user(), range(4)))
    assert len({user["user_id"] for user in users}) == 1
    assert memory_store.count_users() == 1
