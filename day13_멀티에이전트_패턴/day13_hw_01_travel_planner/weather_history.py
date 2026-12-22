"""예보 가능 구간은 제공 도구에 맡기고 이후 날짜만 과거 기록으로 보완한다."""
from datetime import date, timedelta
from math import isfinite
from statistics import mean

import requests
from langchain_core.tools import tool

from travel_tools import FORECAST_DAYS, find_city, get_forecast as forecast

GUIDES = ("야외 중심 + 실내 대안", "야외와 실내 균형", "실내 중심 + 야외 대안", "실내 우선")
UNKNOWN = "3년 기록 확인 불가 · 실내·실외 대안 준비, 출발 전 예보 재확인"


def reference_days(day, today):
    # 보관 자료의 게시 지연을 고려해 최소 5일 지난 같은 월·일만 사용한다.
    cutoff = today - timedelta(days=5)
    year = cutoff.year - ((day.month, day.day) > (cutoff.month, cutoff.day))
    try:
        return [date(y, day.month, day.day).isoformat() for y in range(year-2, year+1)]
    except ValueError:  # 2월 29일을 다른 날로 대체하지 않는다.
        return []


def summarize(keys, records):
    if len(keys) != 3 or any(k not in records for k in keys):
        return UNKNOWN
    points = [records[k] for k in keys]
    if any(t is None or r is None or not isfinite(t) or not isfinite(r) or r < 0
           for t, r in points):
        return UNKNOWN
    count = sum(r > 0 for t, r in points)
    details = ", ".join(f"{k} {t}°C/{r}mm" for k, (t, r) in zip(keys, points))
    return (f"지난 3년 기록 · 평균 {mean(t for t, r in points):.1f}°C · "
            f"비가 온 해 {count}/3 (강우량 0mm 초과) · {GUIDES[count]}\n{details}")


def history(city, days, today):
    by_day = {d: reference_days(d, today) for d in days}
    keys = [k for dates in by_day.values() for k in dates]
    if not keys:
        return UNKNOWN
    place = find_city(city)
    if not place:
        return "도시 확인 필요 · " + UNKNOWN
    response = requests.get("https://archive-api.open-meteo.com/v1/archive", params={
        "latitude": place["latitude"], "longitude": place["longitude"],
        "start_date": min(keys), "end_date": max(keys),
        "daily": "temperature_2m_mean,rain_sum", "timezone": place["timezone"]}, timeout=20)
    response.raise_for_status()
    daily = response.json()["daily"]
    records = {k: (t, r) for k, t, r in zip(daily["time"], daily["temperature_2m_mean"],
                                          daily["rain_sum"], strict=True)}
    lines = [f"{place['name']}({place.get('admin1','')}, {place.get('country','')}) "
             "Open-Meteo Historical Weather · 과거 일평균기온/강우량 · 출발 전 예보 재확인"]
    for day, dates in by_day.items():
        lines.append(f"{day} 예보 미확인 · {summarize(dates, records)}")
    return "\n".join(lines)


def lookup(city, start, end, today):
    if start < today or end < start:
        return "오늘 이후의 시작일과 종료일 순서를 확인하세요."
    last = today + timedelta(days=FORECAST_DAYS-1)
    lines = []
    errors = (requests.RequestException, ValueError, KeyError, TypeError)
    if start <= last:
        try:
            lines.append(forecast.invoke(dict(city=city, start_date=str(start), end_date=str(min(end, last)))))
        except errors:
            lines.append(f"{start}~{min(end,last)} 예보 조회 실패 · 다시 확인하세요.")
    if end > last:
        first = max(start, last + timedelta(days=1))
        days = [first + timedelta(days=i) for i in range((end-first).days+1)]
        try:
            lines.append(history(city, days, today))
        except errors:
            lines.append(f"{first}~{end} 예보 미확인 · " + UNKNOWN)
    return "\n".join(lines)


@tool
def get_forecast(city: str, start_date: str, end_date: str) -> str:
    """영문 도시명과 YYYY-MM-DD 시작일·종료일로 예보와 예보 범위 밖의 지난 3년 기록을 조회합니다."""
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        return "날짜를 YYYY-MM-DD로 확인하세요."
    return lookup(city, start, end, date.today())
