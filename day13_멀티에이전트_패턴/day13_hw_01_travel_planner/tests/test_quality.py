"""C안의 동시 실행, 재조사와 중단 조건을 모의 응답으로 검사합니다."""
import sys
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from tempfile import TemporaryDirectory
from langgraph.checkpoint.sqlite import SqliteSaver
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_workflow import TODAY, call, reply, ReplayModel
from supervisor import QUESTIONS, run


class Expert:
    """첫 조사 둘이 함께 시작되지 않으면 시험에 실패합니다."""

    def __init__(self, barrier, answers):
        self.barrier = barrier
        self.answers = iter(answers)

    def invoke(self, data, config):
        if self.barrier is not None:
            self.barrier.wait(timeout=8)
            self.barrier = None
        return {"messages": [reply(next(self.answers))]}


def scenario(reviews, saver=None):
    gate = Barrier(2)
    experts = {"weather": Expert(gate, ["눈", "비"]),
               "budget": Expert(gate, ["예비비와 상한 B", "변경 상한 C"]),
               "places": Expert(None, ["장소1", "장소2", "장소3"]),
               "itinerary": Expert(None, ["초안", "보완안", "재보완안"])}
    model = ReplayModel(responses=[call("plan_trip", "도쿄"), *[reply(x) for x in reviews]])
    with patch("supervisor.make_specialists", return_value=experts):
        result = run(QUESTIONS[0], model, TODAY, saver=saver, thread_id="test")
    steps = result["steps"]
    assert {s["role"] for s in steps[:2]} == {"weather", "budget"}
    assert "상한 B" in steps[2]["request"] and "눈" in steps[2]["request"]
    assert len(result["calls"]) == len(steps) + 1
    print(" → ".join(s["role"] for s in steps), "|", result["answer"].splitlines()[0])
    return result


if __name__ == "__main__":
    print("모의 시험 | 두 초기 작업은 동시 진입을 확인. 출력은 시작 기록 순서입니다.")
    ok = '{"target":"ok","reason":"검토 통과"}'
    fix = '{"target":"places","reason":"실내 대안 부족"}'
    with TemporaryDirectory() as tmp, SqliteSaver.from_conn_string(str(Path(tmp)/"test.db")) as db:
        assert scenario([ok], db)["answer"] == "초안"
        assert db.get({"configurable":{"thread_id":"test"}})["channel_values"]["messages"][-1].text == "초안"
    r = scenario([fix, ok])
    assert r["answer"] == "보완안" and "장소2" in r["steps"][-2]["request"]
    assert [x["role"] for x in r["steps"][5:]] == ["places","itinerary","review"]
    r = scenario(['{"target":"budget","reason":"예비비 누락"}', ok])
    assert "변경 상한 C" in r["steps"][6]["request"]
    for target, reason in (("weather", "도시 불일치"), ("itinerary", "이동 시간 여유 부족")):
        r = scenario(['{"target":"%s","reason":"%s"}' % (target, reason), ok])
        assert r["steps"][5]["role"] == target and reason in r["steps"][5]["request"]
        assert r["answer"] == "보완안"
    assert scenario([fix]*3)["answer"].startswith("검토 보류")
    assert scenario(["형식 오류"])["answer"].startswith("검토 보류")
    print("PASS 동시 시작, 첫 검토 통과, 실내 대안 보완, 예산 갱신, 반복 제한, 검토 오류 보류")
