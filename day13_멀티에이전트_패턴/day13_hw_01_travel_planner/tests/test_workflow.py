"""고정 응답으로 위임과 기억을 검사합니다. 실제 모델의 판단과 분리합니다."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from supervisor import QUESTIONS, run
from test_replay import ReplayModel
from specialists import ROLES

TODAY = date(2026, 12, 22)


def reply(text: str) -> AIMessage:
    """집계 시험용 고정 토큰 값을 넣습니다."""
    return AIMessage(content=text, usage_metadata=dict(input_tokens=2, output_tokens=1, total_tokens=3))


def call(name: str, request: str) -> AIMessage:
    """모델의 전문가 호출을 흉내 냅니다."""
    msg = reply("")
    msg.tool_calls = [dict(name=name, args={"request": request}, id=name, type="tool_call")]
    return msg


def check() -> None:
    """정해진 호출 순서와 대화 분리를 확인합니다."""
    print("모의 시험 전용 | 실제 추론, 실제 토큰, 실제 여행 일정 없음")
    with TemporaryDirectory() as d:
        db = str(Path(d) / "memory.db")
        for i, forecast in enumerate(["25일 비", "예보 범위 밖"]):
            script = [call("weather", "예보"), reply(forecast),
                      call("budget", "숙박비 계산"), reply("상한 B"),
                      call("places", forecast + " 상한 B"), reply("장소 P"),
                      call("itinerary", forecast + " 상한 B 장소 P"), reply("일정 A"),
                      reply(forecast + " 일정 A")]
            with SqliteSaver.from_conn_string(db) as saver:
                r = run(QUESTIONS[i], ReplayModel(responses=script), TODAY,
                        saver=saver, thread_id=str(i))
            assert [row["role"] for row in r["steps"]] == list(ROLES)
            assert forecast in r["steps"][2]["request"] and "상한 B" in r["steps"][2]["request"]
            assert len(r["calls"]) == 9 and forecast in r["answer"]
            print("PASS", i+1, [row["role"] for row in r["steps"]], "위임·응답 기록")
        tool_call = reply("")
        tool_call.tool_calls = [dict(name="get_forecast", args=dict(city="Tokyo",
            start_date="2026-12-26", end_date="2026-12-26"), id="forecast", type="tool_call")]
        script = [call("weather", "Tokyo"), tool_call, reply("모의 예보"), reply("날씨 답변")]
        with patch.object(ROLES["weather"][0][0], "func", new=lambda **kw: "저장한 예보 예시"):
            r = run(QUESTIONS[2], ReplayModel(responses=script), TODAY)
        assert [s["role"] for s in r["steps"]] == ["weather"]
        assert r["evidence"][0]["tool"] == "get_forecast" and len(r["calls"]) == 4
        print("PASS 3 날씨만 위임, 내부 도구 기록")
        with SqliteSaver.from_conn_string(db) as saver:
            config = {"configurable": {"thread_id": "0"}}
            assert "일정 A" in saver.get(config)["channel_values"]["messages"][-1].text
            r = run(QUESTIONS[3], ReplayModel(responses=[call("itinerary", "일정 A 수정"),
                    reply("수정안"), reply("수정안")]), TODAY, saver=saver, thread_id="0")
            assert len(r["calls"]) == 3 and len(r["steps"]) == 1
            assert saver.get({"configurable": {"thread_id": "new"}}) is None
            assert saver.get(config)["channel_values"]["messages"][-1].text == "수정안"
        print("PASS 4 SQLite 재접속, 이번 호출만 집계, 새 대화 분리")


if __name__ == "__main__":
    check()
