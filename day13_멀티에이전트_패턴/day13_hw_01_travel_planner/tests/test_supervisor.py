"""실제 Solar에 과제의 대표 요청 세 개를 독립적으로 보냅니다."""
import sys
import json
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from specialists import make_model
from supervisor import OUTPUT, QUESTIONS, require_keys, run


def main() -> None:
    """위임 내용과 응답을 순서대로 출력하고 첫 일정을 별도 보존합니다."""
    sys.stdout.reconfigure(encoding="utf-8")
    require_keys("UPSTAGE_API_KEY")
    OUTPUT.mkdir(exist_ok=True)
    model = make_model()
    today = date.today()
    for i, question in enumerate(QUESTIONS[:3], 1):
        print(question, flush=True)
        report = run(question, model, today)
        (OUTPUT / f"supervisor_{i}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        for step in report["steps"]:
            print(step["role"], step["request"], step["answer"], sep="\n")
        print(report["answer"])
        if i == 1:
            (OUTPUT / "tokyo.md").write_text(report["answer"], encoding="utf-8")
        if i <= 2:
            roles = [step["role"] for step in report["steps"]]
            if set(roles[:2]) != {"weather", "budget"} or roles[2:5] != ["places", "itinerary", "review"]:
                raise AssertionError("새 일정에서 C안 경로를 거치지 않았습니다. 위임 기록을 확인하세요.")
        if i == 3 and [s["role"] for s in report["steps"]] != ["weather"]:
            raise AssertionError("날씨 전용 요청 경로 확인 필요")


if __name__ == "__main__":
    main()
