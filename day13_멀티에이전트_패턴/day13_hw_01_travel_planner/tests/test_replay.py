"""1단계 응답을 재생하며 외부 호출 없이 전문가별 도구와 전달 경로를 검사합니다."""
import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from specialists import ROLES, make_specialists


class ReplayModel(FakeMessagesListChatModel):
    """도구 선택과 최종 답을 미리 지정한 모의 모델입니다."""

    def bind_tools(self, tools: list, **kwargs):
        """에이전트가 제공한 실제 도구를 그대로 사용합니다."""
        return self


def check_replay(run_trip) -> None:
    """저장된 세 공개 API 응답과 실제 계산 도구로 호출을 검사합니다."""
    path = Path(__file__).resolve().parents[1] / "outputs" / "travel_tools.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    checks = data["checks"]
    weather, money, guide = [checks[i] for i in (0, 3, 7)]
    amount = money["result"].split(" = ")[1].split(" ")[0].replace(",", "")
    expression = f"({amount} - 2 * 20000) / 3"
    print("모의 시험 | Solar 미호출 | 저장된 공개 API 응답과 실제 calculate 사용")

    def call(name: str, args: dict) -> AIMessage:
        """모형이 호출할 도구와 입력값을 고정합니다."""
        return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=name)])

    model = ReplayModel(responses=[
        call("get_forecast", weather["args"]), AIMessage(content=weather["result"]),
        call("convert_currency", money["args"]), call("calculate", {"expression": expression}),
        AIMessage(content=money["result"]), call("travel_guide", guide["args"]),
        AIMessage(content=guide["result"][:160]), AIMessage(content="모의 일정표 전달 확인")])
    expected = {"weather": ["get_forecast"], "budget": ["convert_currency", "calculate"],
                "places": ["travel_guide"], "itinerary": []}
    assert {k: [t.name for t in v[0]] for k, v in ROLES.items()} == expected
    with patch.object(ROLES["weather"][0][0], "func", new=lambda **kwargs: weather["result"]), \
         patch.object(ROLES["budget"][0][0], "func", new=lambda **kwargs: money["result"]), \
         patch.object(ROLES["places"][0][0], "func", new=lambda **kwargs: guide["result"]):
        records = run_trip(make_specialists(model), date.fromisoformat(data["today"]))
    assert [r["role"] for r in records] == list(expected)
    for row in records:
        assert [t["name"] for t in row["tools"]] == expected[row["role"]]
    assert all(r["answer"] in records[2]["question"] for r in records[:2])
    assert all(r["answer"] in records[3]["question"] for r in records[:3])
    assert records[1]["tools"][1]["result"].endswith(f"= {round((int(amount)-40000)/3):,}")
    print("PASS | 전문가 4개 도구 배분, 호출 순서, 계산, 여행지와 일정표로 답변 전달")
