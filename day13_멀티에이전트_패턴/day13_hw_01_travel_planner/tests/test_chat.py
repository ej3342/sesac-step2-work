"""임시 폴더에서 모의 모델로 Streamlit 입력과 SQLite를 함께 확인합니다."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
from test_workflow import ReplayModel, reply, call
from supervisor import QUESTIONS, ROOT


def check() -> None:
    """모의 대화 두 번과 새 대화의 상태를 비교합니다."""
    initial = "모의 일정 | 첫날 A | 둘째 날 오후 B | 셋째 날 C"
    changed = initial.replace("오후 B", "오후 쇼핑")
    model = ReplayModel(responses=[
        call("itinerary", "모의 일정 생성"), reply(initial), reply(initial),
        call("itinerary", initial + " 둘째 날 오후만 쇼핑"), reply(changed), reply(changed),
        reply("모의 응답 | 기존 일정을 알려 주세요.")])
    with TemporaryDirectory() as tmp, patch.dict(os.environ, UPSTAGE_API_KEY="offline"), \
         patch("langchain_upstage.ChatUpstage", return_value=model), \
         patch("dotenv.dotenv_values", return_value={}):
        path = Path(tmp) / "streamlit_app.py"
        path.write_bytes((ROOT / path.name).read_bytes())
        app = AppTest.from_file(str(path), default_timeout=60).run()
        assert not app.exception and app.chat_input
        old = app.session_state["thread_id"]
        app.chat_input[0].set_value(QUESTIONS[0]).run()
        assert not app.exception and len(app.expander) == 1
        assert app.session_state["messages"][-1]["content"] == initial
        app.chat_input[0].set_value(QUESTIONS[3]).run()
        assert len(app.expander) == 2 and not app.exception
        assert app.session_state["messages"][-1]["content"] == changed
        assert app.session_state["messages"][-1]["steps"] == ["itinerary"]
        assert (Path(tmp) / "checkpoint.db").exists()
        print("PASS 모의 응답으로 두 번 입력, 답변별 호출 내역, 임시 DB 확인")
        app.sidebar.button[0].click().run()
        assert not app.exception and not app.expander and not app.session_state["messages"]
        assert app.session_state["thread_id"] != old
        app.chat_input[0].set_value(QUESTIONS[3]).run()
        assert not app.exception and len(app.session_state["messages"]) == 2
        assert app.session_state["messages"][-1]["steps"] == []
        from langgraph.checkpoint.sqlite import SqliteSaver
        with SqliteSaver.from_conn_string(str(Path(tmp) / "checkpoint.db")) as saver:
            config = {"configurable": {"thread_id": app.session_state["thread_id"]}}
            history = saver.get(config)["channel_values"]["messages"]
            assert len(history) == 2 and history[0].text == QUESTIONS[3]
        print("PASS 새 대화 후 수정 요청만 전송, 이전 대화가 새 DB 기록에 없음")


if __name__ == "__main__":
    check()
