"""记忆系统与单派详卦 API 测试（fake LLM，无网络）。"""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, chdir_tmp):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def chdir_tmp(tmp_path_factory):
    import os
    path = tmp_path_factory.mktemp("apihome")
    old = os.getcwd()
    os.chdir(path)  # 模块内共享工作目录，记忆库连续
    yield path
    os.chdir(old)


@pytest.fixture(scope="module")
def client():
    from mystic.api.app import app

    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"username": "tester", "password": "secret123"})
        assert r.status_code == 200, r.text
        yield c


def test_profile_roundtrip(client):
    r = client.get("/api/memory/profile").json()
    assert r == {} or "birth" in r
    client.post("/api/memory/profile", json={
        "birth": {"date": "1990-05-21", "time": "10:00", "gender": "male", "calendar": "solar",
                  "time_unknown": False, "birthplace": "北京"},
        "name": "张伟", "extras": {"char": "成"},
    })
    p = client.get("/api/memory/profile").json()
    assert p["birth"]["date"] == "1990-05-21"
    assert p["name"] == "张伟"


def test_chat_prepare(client):
    client.post("/api/memory/profile", json={
        "birth": {"date": "1990-05-21", "time": "10:00", "gender": "male"},
        "name": None, "extras": {}})
    r = client.post("/api/chat/prepare", json={"message": "今年换工作是否可行"}).json()
    assert r["question_type"] == "career"
    assert r["profile_ready"] is True
    assert r["recommended_count"] >= 10


def test_solo_cast_and_chat(client):
    # 六爻：需要仪式数据
    r = client.post("/api/solo/cast", json={
        "school_id": "liuyao", "question": "这周谈判能否成", "question_type": "event",
        "birth": {}, "ritual": {"tosses": [3, 1, 2, 0, 1, 3]},
    })
    assert r.status_code == 200
    data = r.json()
    assert data["board"]["本卦"]["卦名"]
    assert data["session_id"].startswith("solo-")
    # 追问（有记忆）
    r2 = client.post("/api/solo/chat", json={
        "session_id": data["session_id"], "message": "应期在哪天？"})
    assert r2.status_code == 200
    assert r2.json()["reply"]
    # 会话可恢复
    r3 = client.get(f"/api/solo/session/{data['session_id']}")
    assert r3.status_code == 200
    assert len(r3.json()["chat"]) >= 3  # 原始问+答+追问+答


def test_solo_missing_input_rejected(client):
    r = client.post("/api/solo/cast", json={
        "school_id": "bazi", "question": "test", "birth": {},
    })
    assert r.status_code == 400
    assert "缺少必需输入" in r.json()["detail"]


def test_sessions_recorded(client):
    r = client.get("/api/memory/sessions").json()
    assert any(s["kind"] == "solo" for s in r)
