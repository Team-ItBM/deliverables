"""요청 추적 기록(logs/trace.jsonl): 문항·협약서 생성 작업마다 한 줄이 남고, 이름·메모·선택 프로필 값은 없다.

TEST_DATABASE_URL이 없으면 srv fixture가 skip한다.
"""

import json

from harness.server import pact_outputs as po
from harness.server.api import default_profiles

REQUIRED = {"request_id", "ts", "stage", "input", "steps", "output", "outcome", "commit", "model", "prompt_version",
            "latency_ms", "error"}


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _profiles():
    profiles = default_profiles(None, 2)
    profiles[0].update({"display_name": "가람트레이스", "gender": "female", "mbti": "INFP"})
    return profiles


def test_each_generation_writes_one_trace_line(srv, tmp_path):
    path = tmp_path / "logs" / "trace.jsonl"
    app = srv.open_app(trace_path=str(path), commit="abc1234")
    _, room = app.create_room(profiles=_profiles())
    app.replay.push("pact", po.pact_item())
    submitted = [app.submit_new(room, p["profile_id"], choose=0) for p in room.profiles]
    for s in submitted:
        assert s.resp.status_code == 201
    app.join()
    lines = _lines(path)
    assert [line["stage"] for line in lines] == ["scenarios", "pact"]
    for line in lines:
        assert REQUIRED <= set(line), line.keys()
        assert line["commit"] == "abc1234"
        assert line["outcome"] == "ready" and line["error"] is None
        assert line["ts"].endswith("+09:00")
        assert [s for s in line["steps"] if s["step"] == "model_call"]
    attempt_ids = {str(r["attempt_id"]) for r in srv.sql("SELECT attempt_id FROM llm_calls")}
    assert {line["request_id"] for line in lines} <= attempt_ids
    text = path.read_text(encoding="utf-8")
    assert "가람트레이스" not in text and "INFP" not in text and "female" not in text
    memos = [a["memo"] for s in submitted for a in s.answers if a.get("memo")]
    assert memos and not any(memo in text for memo in memos)
    scenario_line, pact_line = lines
    assert {"gender", "mbti"} <= set(scenario_line["input"]["participant_profiles"][0]["optional_fields"])
    assert pact_line["output"]["status"] == "ready"
    assert all("memo" not in r for r in pact_line["input"]["responses"])
    assert pact_line["steps"][0]["step"] == "showdown"


def test_failed_generation_is_traced_with_error(srv, tmp_path):
    path = tmp_path / "trace.jsonl"
    app = srv.open_app(trace_path=str(path))
    _, room = app.create_room()
    app.replay.push("pact", po.pact_item("extra_key"), po.pact_item("extra_key"))
    for p in room.profiles:
        app.submit_new(room, p["profile_id"])
    app.join()
    pact_line = _lines(path)[-1]
    assert pact_line["stage"] == "pact"
    assert pact_line["outcome"] == "failed" and pact_line["error"] == "output_invalid"
    calls = [s for s in pact_line["steps"] if s["step"] == "model_call"]
    assert [c["round"] for c in calls] == [0, 1]
    assert all(c["validator_errors"] for c in calls)
    assert "last_invalid_output" in pact_line


def test_trace_is_off_without_path(srv, tmp_path):
    app = srv.open_app()
    assert app.app.state.jobs.trace_writer is None
