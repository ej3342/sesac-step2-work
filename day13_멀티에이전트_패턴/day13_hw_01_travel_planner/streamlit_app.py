"""Streamlit 대화 화면 기본 예시: Solar 가 여행 계획 도우미로 대화합니다. 5단계에서 답을 만드는 자리에 3단계 수퍼바이저를 연결합니다.

이 폴더에서 실행합니다: uv run python -m streamlit run streamlit_app.py
"""

import os
from pathlib import Path

import streamlit as st
from dotenv import dotenv_values
from langchain_upstage import ChatUpstage

HERE = Path(__file__).resolve().parent  # 이 과제 폴더. 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다


def load_env():
    """이 폴더에서 위로 올라가며 .env 와 pyproject.toml 이 함께 있는 저장소 맨 위 폴더를 찾아 그 .env 를 환경 변수로 둡니다. 없으면 가장 가까운 위쪽 .env 를 읽습니다."""
    folders = [HERE, *HERE.parents]  # 이 폴더부터 맨 위 폴더까지
    tops = [folder for folder in folders if (folder / ".env").is_file() and (folder / "pyproject.toml").is_file()]  # 저장소 맨 위
    nearest = [folder for folder in folders if (folder / ".env").is_file()]  # 맨 위를 못 찾으면 가장 가까운 위쪽 .env
    for folder in (tops or nearest)[:1]:  # 찾은 폴더 하나의 .env 만 읽습니다
        for key, value in dotenv_values(folder / ".env").items():  # 키 이름과 값(UPSTAGE_API_KEY 등)
            if value:  # 빈 값은 쓰지 않습니다
                os.environ[key] = value


load_env()

SYSTEM_PROMPT = "너는 여행 계획 도우미다. 한국어 두세 문장으로 답한다."


@st.cache_resource  # 앱이 켜져 있는 동안 한 번만 실행해 모델을 다시 만들지 않습니다
def load_llm():
    """대화에 쓸 Solar 모델을 만듭니다."""
    return ChatUpstage(model="solar-mini-4-5",                # 답을 만들 채팅 모델 이름
                       base_url="https://api.upstage.ai/v1",  # 수업에서 쓰는 주소
                       api_key=os.getenv("UPSTAGE_API_KEY"),  # 저장소 맨 위 .env 에서 읽은 키
                       temperature=0)                         # 같은 질문에 되도록 같은 답을 냅니다


def make_reply(messages):
    """대화 기록을 받아 도우미의 답을 돌려줍니다."""
    from datetime import datetime, timedelta, timezone
    from langgraph.checkpoint.sqlite import SqliteSaver
    from supervisor import run

    today = datetime.now(timezone(timedelta(hours=9))).date()
    with SqliteSaver.from_conn_string(str(HERE / "checkpoint.db")) as saver:
        report = run(messages[-1]["content"], load_llm(), today, saver=saver,
                     thread_id=st.session_state.thread_id)
    return report["answer"], [step["role"] for step in report["steps"]]


def show_steps(steps):
    labels = {"weather": "날씨", "budget": "환율과 예산", "places": "여행지",
              "itinerary": "일정표", "review": "최종 검토"}
    with st.expander("이번 답변의 호출 순서"):
        st.write(" → ".join(labels.get(step, step) for step in steps)
                 or "이번 답변에서는 스페셜리스트를 호출하지 않았습니다.")


st.set_page_config(page_title="여행 계획 도우미",          # 브라우저 탭에 보이는 제목
                   page_icon=":material/travel_explore:")  # 브라우저 탭에 보이는 아이콘
st.title("여행 계획 도우미")  # 화면 맨 위 제목
st.caption("여행 일정과 날씨를 확인하고, 같은 대화에서 원하는 시간대만 바꿀 수 있습니다.")

if not os.getenv("UPSTAGE_API_KEY"):  # 값을 화면에 보이지 않고 있는지만 확인합니다
    st.warning("저장소 맨 위 .env 에 UPSTAGE_API_KEY 를 적고 앱을 다시 켭니다.")
    st.stop()

from uuid import uuid4

if st.sidebar.button("새 대화") or "thread_id" not in st.session_state:
    st.session_state.thread_id = uuid4().hex
    st.session_state.messages = []

if "messages" not in st.session_state:  # 처음 열 때만 빈 대화 기록을 만듭니다
    st.session_state.messages = []  # 대화 기록. role 은 user 또는 assistant 입니다

with st.chat_message("assistant"):  # 말풍선을 쓰는 쪽. assistant 는 도우미, user 는 나입니다
    st.markdown("여행할 도시, 날짜, 예산을 말하면 일정을 짜 드립니다.")

for message in st.session_state.messages:  # 화면이 다시 그려질 때 지난 대화를 다시 보입니다
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        if message["role"] == "assistant":
            show_steps(message["steps"])

question = st.chat_input("예: 이번 주 금요일부터 2박 3일 도쿄 여행 일정 짜 줘")  # 입력 칸에 흐리게 보이는 안내 글
if question:
    st.session_state.messages.append({"role": "user", "content": question})  # 내 말을 대화 기록에 더합니다
    with st.chat_message("user"):
        st.markdown(question)  # 내 말 말풍선
    with st.chat_message("assistant"):
        with st.spinner("답을 만들고 있습니다"):  # 답을 기다리는 동안 도는 표시
            reply, steps = make_reply(st.session_state.messages)
        st.markdown(reply)  # 답 말풍선
        show_steps(steps)
    st.session_state.messages.append({"role": "assistant", "content": reply, "steps": steps})  # 답도 기록에 더해 다음 화면에 다시 보입니다
