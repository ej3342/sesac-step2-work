"""두 방식의 실행과 판사 채점을 분리해 다시 실행할 비용을 줄입니다."""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from comparison import judge, render
from specialists import make_model
from supervisor import OUTPUT, QUESTIONS, require_keys, run
from travel_tools import guide_sections


def main() -> None:
    """공통 요청을 실행하고 채점 전에 원본과 측정값을 보존합니다."""
    sys.stdout.reconfigure(encoding="utf-8")
    path = OUTPUT / "comparison.json"
    if sys.argv[1:] == ["--judge-only"]:
        require_keys("TIMELY_API_KEY")
        judge(json.loads(path.read_text(encoding="utf-8")))
        return
    if sys.argv[1:]:
        raise SystemExit("채점만 다시 할 때 --judge-only를 사용하세요.")
    require_keys("UPSTAGE_API_KEY", "TIMELY_API_KEY")
    OUTPUT.mkdir(exist_ok=True)
    reports = {}
    today = date.today()
    model = make_model()
    for name in ["단일", "수퍼바이저"]:
        guide_sections.cache_clear()
        reports[name] = run(QUESTIONS[0], model, today, single=name == "단일")
        (OUTPUT / f"{name}_일정.md").write_text(reports[name]["answer"], encoding="utf-8")
    path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUTPUT / "comparison.md").write_text(render(reports, {}), encoding="utf-8")
    print(render(reports, {}))
    judge(reports)


if __name__ == "__main__":
    main()
