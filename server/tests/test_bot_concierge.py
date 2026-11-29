"""bot-concierge.py 設定測試:確認動畫已移除、工具呼叫會完整回報給前端、回音不會打斷小悅。"""

import asyncio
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


def test_gemini_server_vad_disabled(bot):
    # 說話的開始與結束改由 Pipecat 在本機判斷(Silero VAD),
    # Gemini 伺服器端的偵測會吃掉句子開頭,所以關掉
    assert bot.build_gemini_vad_params().disabled is True


def test_local_vad_pads_end_of_speech(bot):
    assert bot.build_vad_analyzer().params.stop_secs == 0.5


def test_barge_in_by_default(bot, monkeypatch):
    # 預設可以插話:瀏覽器的回音消除加上本機的 Silero VAD,開喇叭也不會被自己打斷
    monkeypatch.delenv("ECHO_GUARD", raising=False)
    assert bot.build_user_mute_strategies() == []


def test_echo_guard_option(bot, monkeypatch):
    # 回音消除不夠好的環境,可以打開回音防護(小悅說話時不收麥克風的聲音)
    monkeypatch.setenv("ECHO_GUARD", "1")
    strategies = bot.build_user_mute_strategies()
    assert len(strategies) == 1
    assert isinstance(strategies[0], bot.EchoGuardUserMuteStrategy)


def test_echo_guard_mutes_while_bot_speaks_and_briefly_after(bot):
    from pipecat.frames.frames import (
        BotStartedSpeakingFrame,
        BotStoppedSpeakingFrame,
        InputAudioRawFrame,
    )

    now = [100.0]
    guard = bot.EchoGuardUserMuteStrategy(tail_secs=0.6, clock=lambda: now[0])
    audio = InputAudioRawFrame(audio=bytes(320), sample_rate=16000, num_channels=1)

    async def run():
        assert await guard.process_frame(audio) is False
        assert await guard.process_frame(BotStartedSpeakingFrame()) is True
        assert await guard.process_frame(audio) is True
        assert await guard.process_frame(BotStoppedSpeakingFrame()) is True
        now[0] += 0.3
        assert await guard.process_frame(audio) is True  # 喇叭的回音尾巴
        now[0] += 0.4
        assert await guard.process_frame(audio) is False

    asyncio.run(run())


def test_echo_guard_tail_from_env(bot, monkeypatch):
    # 遠端桌面等播放延遲較長的環境,可以把保護時間調長
    monkeypatch.setenv("ECHO_GUARD", "1")
    monkeypatch.setenv("ECHO_GUARD_TAIL_SECS", "1.5")
    assert bot.build_user_mute_strategies()[0].tail_secs == 1.5


def test_echo_guard_tail_default(bot, monkeypatch):
    monkeypatch.setenv("ECHO_GUARD", "1")
    monkeypatch.delenv("ECHO_GUARD_TAIL_SECS", raising=False)
    assert bot.build_user_mute_strategies()[0].tail_secs == 0.6
