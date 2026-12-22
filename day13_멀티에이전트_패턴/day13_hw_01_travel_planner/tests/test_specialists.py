"""기본 실행은 실제 Solar를 사용합니다. --offline은 저장된 응답으로 연결만 검사합니다."""
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from langchain_core.messages import ToolMessage
from specialists import make_model, make_specialists


def run_trip(agents: dict, today: date) -> list:
    """앞의 세 답을 일정표에 전달하고 요청, 도구 호출과 최종 답을 수집합니다."""
    start = today + timedelta(days=(4 - today.weekday()) % 7)
    trip = f"일본 도쿄(Tokyo) {start}부터 {start + timedelta(days=2)}까지 2박 3일."
    records = []

    def ask(name: str, question: str) -> str:
        """한 담당자의 호출 인자와 도구 결과를 답변과 함께 기록합니다."""
        print(f"\n[{name}] {question}", flush=True)
        messages = agents[name].invoke(
            {"messages": [("user", question)]}, config={"recursion_limit": 16}
        )["messages"]
        calls = {call["id"]: call["args"] for msg in messages
                 for call in getattr(msg, "tool_calls", [])}
        tools = [{"name": msg.name, "args": calls[msg.tool_call_id], "result": msg.content}
                 for msg in messages if isinstance(msg, ToolMessage)]
        for tool in tools:
            print("도구", tool["name"], tool["args"], "\n", tool["result"])
        if not tools:
            print("도구 호출 없음")
        answer = messages[-1].text
        print("답변", answer)
        records.append(dict(role=name, question=question, tools=tools, answer=answer))
        return answer

    weather = ask("weather", trip + " 날짜별 날씨와 비나 눈이 오는 날을 알려 주세요.")
    budget = ask("budget", trip + " 항공권 제외 800000원을 엔으로 환산하고, 1박 상한을 "
                 "20000엔으로 가정해 숙박비 제외 하루 예산을 계산하세요.")
    places = ask("places", trip + " 볼거리, 실내 활동, 숙소 후보를 찾아 주세요."
                 + f"\n날씨 담당 답변\n{weather}\n예산 담당 답변\n{budget}")
    ask("itinerary", trip + f"\n날씨\n{weather}\n예산\n{budget}\n여행지\n{places}")
    return records


def main() -> None:
    """실제 모델 실행과 모의 연결 시험을 분리합니다."""
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["--offline"]:
        from test_replay import check_replay
        check_replay(run_trip)
        return
    if sys.argv[1:]:
        raise SystemExit("옵션은 --offline만 사용할 수 있습니다.")
    if not os.getenv("UPSTAGE_API_KEY"):
        for folder in ROOT.parents:
            if (folder / "pyproject.toml").is_file() and (folder / ".env").is_file():
                load_dotenv(folder / ".env", override=False)
                break
    if not os.getenv("UPSTAGE_API_KEY"):
        raise SystemExit("UPSTAGE_API_KEY 미설정. 수업 저장소 최상위 설정을 확인하거나 --offline을 사용하세요.")
    records = run_trip(make_specialists(make_model()), date.today())
    target = ROOT / "outputs" / "specialists.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print("저장 완료", target.name)
    for record, required in zip(records, [{"get_forecast"}, {"convert_currency", "calculate"},
                                          {"travel_guide"}, set()]):
        if {t["name"] for t in record["tools"]} != required or not record["answer"].strip():
            raise SystemExit(f"{record['role']}의 도구 사용·답변을 다시 확인하세요.")


if __name__ == "__main__":
    main()
