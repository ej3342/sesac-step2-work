"""합성 응답으로 사용량 계산과 판사 입력을 검사합니다."""
import sys
import json
from pathlib import Path
from unittest.mock import Mock
from datetime import date

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_workflow import call, reply, ReplayModel
from supervisor import run
from comparison import CHECKS, blind, grade, render, summary

if __name__ == "__main__":
    print("모의 자료만 사용. 아래 검사는 실제 모델 성능 측정이 아닙니다.")
    single = run("질문", ReplayModel(responses=[reply("답")]), date.today(), single=True)
    team = run("질문", ReplayModel(responses=[call("weather", "예보"), reply("예보"),
               reply("답")]), date.today())
    assert summary(single)[:3] == (1, 2, 1)
    assert summary(team)[:3] == (3, 6, 3)
    assert blind(single) == blind(team)
    team["calls"][0]["input"] = None
    assert summary(team)[1] == "미제공"
    print("PASS 단일·전문가 포함 호출 및 토큰 합계, 누락 처리, 판사 입력 분리")
    fake = Mock()
    msg = Mock()
    fake.chat.completions.create.return_value.choices = [msg]
    data = {k: {"판정": [1] * len(items), "이유": "모의 근거"} for k, items in CHECKS.items()}

    def evaluate():
        msg.message.content = json.dumps(data, ensure_ascii=False)
        return grade(fake, team)

    assert evaluate()["총점"] == 100
    for name in ("날씨와 정보", "예산과 예비비", "동선과 시간"):
        data[name]["판정"] = [0] * 5
        assert evaluate()["총점"] == 75
        data[name]["판정"] = [1] * 5
    data["예산과 예비비"]["판정"][3] = 0
    score = evaluate()
    assert score["총점"] == 95
    table = render({"시험": team}, {"시험": score})
    assert "예비비 별도 확보" in table and "점수 / 100" in table and "20/25" in table
    print("PASS 총 100점, 핵심 세 항목 각 25점, 예비비 누락 시 5점 차감 및 이유 표시")
    for invalid in ({}, {"판정": [2]}, {"판정": [True]}, {"판정": [1], "이유": ""}):
        data["가독성"] = {"이유": "예시", **invalid}
        try:
            evaluate()
        except ValueError:
            continue
        raise AssertionError("잘못된 입력을 허용했습니다.")
    print("PASS 누락, 범위 오류, 불리언, 빈 이유 거부")
