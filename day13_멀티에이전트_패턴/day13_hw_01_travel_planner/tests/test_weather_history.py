"""기본 실행은 모의 검사, --live는 오사카 과거 자료를 한 번 조회한다."""
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.stdout.reconfigure(encoding="utf-8")
import weather_history as w

today = date(2026, 12, 22)
start, end = date(2027, 1, 16), date(2027, 1, 17)
if sys.argv[1:] == ["--live"]:
    result = w.lookup("Osaka", start, end, today)
    print(result)
    assert result.count("지난 3년 기록") == 2 and "일본" in result
    (root/"outputs").mkdir(exist_ok=True)
    (root/"outputs"/"osaka_live.txt").write_text(result, encoding="utf-8")
    sys.exit(0)

keys = w.reference_days(start, today)
assert keys == ["2024-01-16","2025-01-16","2026-01-16"]
for n, guide in enumerate(["야외 중심 + 실내 대안","야외와 실내 균형","실내 중심 + 야외 대안","실내 우선"]):
    points = {day: (i+2, 0.1 if i<n else 0) for i, day in enumerate(keys)}
    text = w.summarize(keys, points)
    assert "평균 3.0°C" in text and f"{n}/3" in text and guide in text
    print("PASS", n, "회", guide)
points[keys[0]] = (1, None)
assert w.summarize(keys, points) == w.UNKNOWN
assert w.reference_days(date(2028,2,29),today) == []
assert w.summarize(keys,{}) == w.UNKNOWN
print("PASS 결측, 누락, 윤일에 0회로 오판하지 않음")
with patch.object(w, "forecast") as fc, patch.object(w,"find_city") as city, patch.object(w.requests,"get") as get:
    fc.invoke.return_value = "실제 예보 구간 모의 응답"
    assert w.lookup("Osaka",today,today,today) == fc.invoke.return_value
    city.assert_not_called()
    city.return_value = dict(name="Osaka",country="Japan",latitude=34.69,longitude=135.5,timezone="Asia/Tokyo")
    get.return_value.json.return_value = {"daily":dict(time=keys,temperature_2m_mean=[3.6,3.5,9.8],rain_sum=[0,0,1])}
    text = w.lookup("Osaka",start,end,today)
    assert "평균 5.6°C" in text and "1/3" in text and w.UNKNOWN in text
    assert fc.invoke.call_count == 1
    get.assert_called_once()
    mixed = w.lookup("Osaka",date(2027,1,6),date(2027,1,7),today)
    assert fc.invoke.call_args.args[0]["end_date"] == "2027-01-06"
    assert fc.invoke.return_value in mixed and "2027-01-07 예보 미확인" in mixed
    get.side_effect = w.requests.Timeout()
    assert w.UNKNOWN in w.lookup("Osaka",start,end,today)
    print("PASS 예보만, 기록만, 두 구간 혼합, 조회 시간 초과")
