"""여행 전문가들에게 위임하고 한 요청 안의 호출 기록을 수집합니다."""
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter
import os

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from quality import checked_plan, make_review
from specialists import COMMON, make_specialists

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "outputs"
QUESTIONS = [
    "이번 주 금요일부터 2박 3일 도쿄 여행을 가. 항공권 빼고 예산 80만 원이야. 비 오는 날은 실내 위주로 일정 짜 줘.",
    "다음 달 셋째 주말에 오사카 1박 2일, 항공권 빼고 예산 50만 원으로 일정 짜 줘.",
    "이번 주 토요일 도쿄 날씨만 알려 줘.",
    "둘째 날 오후는 쇼핑 위주로 바꿔 줘.",
]


def require_keys(*names: str) -> None:
    """수업 저장소의 설정을 적용하고 누락된 이름만 안내합니다."""
    for parent in ROOT.parents:
        if (parent / "pyproject.toml").is_file() and (parent / ".env").is_file():
            load_dotenv(parent / ".env", override=False)
            break
    missing = [key for key in names if not os.getenv(key)]
    if missing:
        raise SystemExit("설정 필요 — " + ", ".join(missing))


def instructions(today: date) -> str:
    """두 비교 대상에 같은 날짜와 일정 작성 기준을 제공합니다."""
    first = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    weekend = first + timedelta(days=(5 - first.weekday()) % 7 + 14)
    friday = today + timedelta(days=(4 - today.weekday()) % 7)
    return COMMON + f"""
오늘 {today}, 다가오는 금요일 {friday}, 다가오는 토요일 {today + timedelta(days=(5-today.weekday())%7)}.
다음 달 셋째 주말은 셋째 토요일 {weekend}부터 다음 날까지로 해석하세요.
날씨는 영문 도시명과 정확한 날짜로 조회하고, 범위 밖 날짜는 예보 미확인으로 쓰세요.
일정 요청은 날씨와 환율을 먼저 확인하세요. 숙박비 상한이 없으면 예산의 40%를
숙박에 배정하는 가정이라고 밝히세요. 예비비는 별도 지정이 없으면 총액의 10%로 가정하여 먼저 제외하세요.
근거가 있으면 가까운 지역끼리 묶고 불필요한 왕복을 피하세요. 교통 소요 시간은 근거 없이 단정하지 마세요. 이동 및 대기 여유를 남기고 실내 대안을 제시하세요. 계산기로 현지 통화 1박 상한 및
숙박비 제외 하루 예산을 각각 구하세요. 임의 가격과 실제 숙박료를 혼동하지 마세요.
여행 안내의 볼거리, 할 거리, 숙소를 확인하고 비나 눈이 오는 날은 실내를 우선하세요.
날짜, 날씨, 오전, 오후를 표로 제시하고 숙소, 예산, 환율 기준일과 출처를 덧붙이세요.
없는 근거는 확인 필요로 남기세요. 수정은 기존 일정에서 요청한 부분만 바꾸세요."""


def collect(messages: list, role: str, report: dict) -> None:
    """도구 원문과 모델 응답별 사용량을 모으고 누락된 값은 비워 둡니다."""
    args = {}
    for msg in messages:
        if isinstance(msg, AIMessage):
            args.update({c["id"]: c["args"] for c in msg.tool_calls})
            usage = msg.usage_metadata or {}
            report["calls"].append({"role": role, "input": usage.get("input_tokens"),
                                    "output": usage.get("output_tokens")})
        if isinstance(msg, ToolMessage) and role != "supervisor":
            report["evidence"].append({"tool": msg.name, "args": args.get(msg.tool_call_id),
                                       "result": msg.text, "status": msg.status})


def build_supervisor(model, today: date, report: dict, saver=None):
    """전문가별 작업 요청과 답을 기록하는 에이전트 도구를 연결합니다."""
    experts = make_specialists(model)

    def delegate(name: str, request: str) -> str:
        """전문가에게 독립적인 대화를 열고 최종 답만 돌려줍니다."""
        row = {"role": name, "request": request}
        report["steps"].append(row)
        history = experts[name].invoke({"messages": [("user", request)]},
                                       config={"recursion_limit": 18})["messages"]
        collect(history, name, report)
        row["answer"] = history[-1].text
        return row["answer"]

    @tool
    def weather(request: str) -> str:
        """영문 도시명과 시작일, 종료일로 날씨와 강수일을 조회합니다."""
        return delegate("weather", request)

    @tool
    def budget(request: str) -> str:
        """예산, 통화, 숙박 수, 여행 일수와 숙박 배분 조건으로 환전과 예산을 계산합니다."""
        return delegate("budget", request)

    @tool
    def places(request: str) -> str:
        """도시, 강수 날짜와 1박 예산을 받아 여행지와 숙소를 조사합니다."""
        return delegate("places", request)

    @tool
    def itinerary(request: str) -> str:
        """전달한 날씨, 예산, 여행지 자료와 기존 일정을 이용해 일정을 작성하거나 수정합니다."""
        return delegate("itinerary", request)

    @tool(return_direct=True)
    def plan_trip(request: str) -> str:
        """새 여행 일정 전용. 날씨와 예산 동시 조사, 여행지 선정, 일정 작성과 검토를 맡깁니다."""
        task = instructions(today) + "\n원래 요청: " + report["question"] + "\n정리한 조건: " + request
        return checked_plan(task, {"weather": weather, "budget": budget, "places": places,
                                   "itinerary": itinerary}, make_review(model, report, collect))

    prompt = instructions(today) + """
당신은 여행 수퍼바이저입니다. 새 여행 일정이면 plan_trip 하나만 부르세요.
도시와 날짜, 예산을 정확히 전달하세요. 날씨만 물으면 weather만 부르고 끝내세요.
이전 일정 수정 시 기존 내용과 변경 조건을 itinerary에 직접 전달하고 요청한 부분만 수정하세요.
이전 일정이 없으면 수정 전에 기존 일정을 요청하세요. 자료 하나만 묻는 경우 해당 전문가만 부르세요."""
    return create_agent(model=model, tools=[plan_trip, weather, budget, places, itinerary],
                        system_prompt=prompt, checkpointer=saver, name="supervisor")


def run(question: str, model, today: date, *, single: bool = False,
        saver=None, thread_id: str | None = None) -> dict:
    """이번 요청에서 실행된 모델과 도구만 집계합니다."""
    report = {"steps": [], "calls": [], "evidence": [], "question": question}
    if single:
        from specialists import WEATHER_TOOLS
        from travel_tools import BUDGET_TOOLS, PLACE_TOOLS
        ALL_TOOLS = WEATHER_TOOLS + BUDGET_TOOLS + PLACE_TOOLS
        agent = create_agent(model=model, tools=ALL_TOOLS, system_prompt=instructions(today))
    else:
        agent = build_supervisor(model, today, report, saver)
    config = {"recursion_limit": 32, "max_concurrency": 1}
    if saver is not None:
        if not thread_id:
            raise ValueError("대화 번호가 필요합니다.")
        config["configurable"] = {"thread_id": thread_id}
    start = perf_counter()
    history = agent.invoke({"messages": [("user", question)]}, config=config)["messages"]
    report["seconds"] = round(perf_counter() - start, 3)
    last = max(i for i, msg in enumerate(history) if msg.type == "human")
    collect(history[last + 1:], "single" if single else "supervisor", report)
    report["answer"] = history[-1].text
    return report
