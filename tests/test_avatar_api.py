"""人格分身 API 全链路测试（fake LLM + TestClient，无网络）。"""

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
    path = tmp_path_factory.mktemp("avatarhome")
    old = os.getcwd()
    os.chdir(path)
    yield path
    os.chdir(old)


@pytest.fixture(scope="module")
def client():
    from mystic.api.app import app
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"username": "tester", "password": "secret123"})
        assert r.status_code == 200, r.text
        yield c


BIRTH = {"date": "1990-05-21", "time": "10:00", "gender": "male",
         "calendar": "solar", "time_unknown": False, "birthplace": "北京"}


def _answer_l1(client):
    """答完快速档全部 10 题（选择题选 a，文本随便填）。"""
    while True:
        d = client.get("/api/avatar/interview/next?target=L1_quick").json()
        q = d["question"]
        if not q:
            break
        if q["kind"] == "choice":
            body = {"question_id": q["id"], "option_id": "a"}
        elif q["kind"] == "event":
            body = {"question_id": q["id"], "text": "当年选择离开体制", "tag": "主动求变"}
        else:
            body = {"question_id": q["id"], "text": "测试作答"}
        r = client.post("/api/avatar/interview/answer", json=body)
        assert r.status_code == 200, r.text


def test_avatar_full_pipeline(client):
    # 0) 初始画像为空档
    r = client.get("/api/avatar/profile").json()
    assert r["profile"]["version"] == 0

    # 1) 生辰档案 + 存量挖掘
    client.post("/api/memory/profile", json={"birth": BIRTH, "name": "张伟", "extras": {}})
    r = client.post("/api/avatar/profile/seed").json()
    assert r["seed"]["material_stats"]["has_birth"] is True
    assert r["profile"]["facts"]["birth"] == "1990-05-21"
    assert r["profile"]["version"] >= 1

    # 2) 命理层（确定性引擎）
    r = client.post("/api/avatar/profile/mystic").json()
    assert "bazi" in r["mystic"]["ok"]

    # 3) 访谈到快速档
    _answer_l1(client)
    d = client.get("/api/avatar/profile").json()
    assert d["profile"]["completeness"] == "L1_quick"
    assert d["profile"]["answered"] == 10

    # 4) 分身对话
    r = client.post("/api/avatar/chat", json={"message": "有个跳槽机会你去不去"}).json()
    assert r["reply"]

    # 5) 校准：start → 2 题作答 → finish
    d = client.post("/api/avatar/calibrate/start", json={"n": 2}).json()
    assert len(d["questions"]) == 2
    for q in d["questions"]:
        rr = client.post("/api/avatar/calibrate/answer",
                         json={"question_id": q["id"], "option_id": q["options"][0]["id"]}).json()
        assert "result" in rr and "score" in rr["result"]
    rep = client.post("/api/avatar/calibrate/finish").json()
    cal = rep["calibration"]
    assert 0 <= cal["score"] <= 100
    assert cal["qa_score"] is not None

    # 6) 纠错回路
    r = client.post("/api/avatar/correction",
                    json={"statement": "面对机会我从不观望，一定先试"}).json()
    assert r["suggestions"]
    r2 = client.post("/api/avatar/profile/patch", json={"index": 0}).json()
    assert r2["patched"]

    # 7) 方向选择（用户指定）
    r = client.post("/api/avatar/direction",
                    json={"override_domains": ["career"], "horizon_years": 10}).json()
    assert r["direction"]["domains"] == ["career"]

    # 8) 轨迹推演（BackgroundTasks 在 TestClient 响应后同步执行）
    r = client.post("/api/avatar/trajectory/start",
                    json={"domains": ["career"], "horizon_years": 10, "node_budget": 4,
                          "schools_per_node": 2, "fork": True, "auto_direction": False}).json()
    run_id = r["run_id"]
    run = client.get(f"/api/avatar/trajectory/{run_id}").json()
    assert run["status"] == "done", run["progress"]["events"]
    tl = run["timeline"]
    assert 3 <= len(tl["nodes"]) <= 4
    assert all(n["readings"] for n in tl["nodes"])
    assert len(tl["branches"]) == 2
    assert client.get("/api/avatar/trajectory").json()  # 历史列表


def test_avatar_validation_errors(client):
    # 未建档不能直接推演（上面的用例已建档，此处用独立场景验证参数校验）
    r = client.post("/api/avatar/trajectory/start", json={"node_budget": 99})
    assert r.status_code == 422  # pydantic 上限 10
    r = client.post("/api/avatar/interview/answer",
                    json={"question_id": "t1_edu", "option_id": "zzz"})
    assert r.status_code == 400
    r = client.post("/api/avatar/correction", json={"statement": " "})
    assert r.status_code == 400
    r = client.get("/api/avatar/trajectory/not-exist")
    assert r.status_code == 404
