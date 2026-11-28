"""bot-concierge.py 設定測試:確認動畫已移除、工具呼叫會完整回報給前端。"""

import importlib.util
from pathlib import Path

import pytest
from pipecat.processors.frameworks.rtvi.observer import RTVIFunctionCallReportLevel

BOT_PATH = Path(__file__).resolve().parent.parent / "bot-concierge.py"


@pytest.fixture(scope="module")
def bot():
    # 檔名有連字號,不能直接 import,改用 importlib 載入
    spec = importlib.util.spec_from_file_location("bot_concierge", BOT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_function_calls_reported_in_full(bot):
    params = bot.build_rtvi_observer_params()
    assert params.function_call_report_level == {"*": RTVIFunctionCallReportLevel.FULL}


def test_no_video_output(bot):
    assert bot.transport_params["webrtc"]().video_out_enabled is False


def test_talking_animation_removed(bot):
    assert not hasattr(bot, "TalkingAnimation")


def test_gemini_start_sensitivity_low(bot):
    # 喇叭的殘留回音不應被當成客人插話
    from google.genai.types import StartSensitivity

    vad = bot.build_gemini_vad_params()
    assert vad.start_sensitivity == StartSensitivity.START_SENSITIVITY_LOW
