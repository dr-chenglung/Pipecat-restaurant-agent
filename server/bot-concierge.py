#
# Copyright (c) 2024–2025, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""悅來餐廳語音訂位客服 - Pipecat Voice Agent

以 Google Gemini Live + function calling 打造的餐廳訂位語音客服:
- 透過 WebRTC 與瀏覽器即時語音對話,體驗如同打電話到餐廳
- 角色為訂位專員「小悅」,可查空位、訂位、查詢、改期、取消
- 所有訂位異動透過工具呼叫寫入 SQLite(server/data/bookings.db),
  可於管理後台 http://localhost:7861/admin 即時檢視

Required AI services:
- Gemini Live (LLM)

Run the bot using::

    uv run bot-concierge.py
"""

import os
import re
import time
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    LLMRunFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frameworks.rtvi import RTVIObserverParams
from pipecat.processors.frameworks.rtvi.observer import RTVIFunctionCallReportLevel
from pipecat.runner.types import RunnerArguments, SmallWebRTCRunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService, GeminiVADParams
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_mute import BaseUserMuteStrategy
from pipecat.workers.runner import WorkerRunner

import booking_db

load_dotenv(override=True)

DB_PATH = booking_db.DEFAULT_DB_PATH

# We use lambdas to defer transport parameter creation until the transport
# type is selected at runtime.
transport_params = {
    "webrtc": lambda: TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
}

PROMPT_PATH = Path(__file__).parent / "prompts" / "system_prompt.md"


def build_system_instruction() -> str:
    """讀取 prompts/system_prompt.md,注入今天日期讓「明天」「下週五」能正確換算。"""
    today = date.today()
    weekday = "一二三四五六日"[today.weekday()]
    text = PROMPT_PATH.read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->\s*", "", text, flags=re.S)  # 去掉檔頭說明註解
    return text.replace("{{TODAY}}", today.isoformat()).replace("{{WEEKDAY}}", weekday)


# ---------------------------------------------------------------------------
# 工具(direct functions):Pipecat 會自動從函式簽名與 docstring 產生 schema,
# 並在 Gemini Live 發出 function call 時執行,結果經 result_callback 回給模型。
# ---------------------------------------------------------------------------


async def check_availability(params: FunctionCallParams, date: str, time: str, party_size: int):
    """查詢某個日期與時段是否還有位子;客滿時會回傳同一天可以改訂的替代時段。

    Args:
        date: 日期,格式 YYYY-MM-DD。
        time: 時段,格式 HH:MM,必須是三十分鐘整的營業時段。
        party_size: 用餐人數。
    """
    result = booking_db.check_availability(DB_PATH, date, time, party_size)
    logger.info(f"tool check_availability({date}, {time}, {party_size}) -> {result}")
    await params.result_callback(result)


async def create_booking(
    params: FunctionCallParams, name: str, phone: str, date: str, time: str, party_size: int
):
    """建立訂位。務必先向客人覆誦確認所有資訊後才呼叫。成功會回傳訂位編號。

    Args:
        name: 訂位人姓名。
        phone: 訂位人電話號碼。
        date: 日期,格式 YYYY-MM-DD。
        time: 時段,格式 HH:MM。
        party_size: 用餐人數。
    """
    result = booking_db.create_booking(DB_PATH, name, phone, date, time, party_size)
    logger.info(f"tool create_booking({name}, {phone}, {date}, {time}, {party_size}) -> {result}")
    await params.result_callback(result)


async def find_bookings(params: FunctionCallParams, phone: str):
    """用電話號碼查詢客人所有有效的訂位。

    Args:
        phone: 訂位時留的電話號碼。
    """
    result = booking_db.find_bookings(DB_PATH, phone)
    logger.info(f"tool find_bookings({phone}) -> {result}")
    await params.result_callback(result)


async def update_booking(
    params: FunctionCallParams,
    booking_id: int,
    new_date: str | None = None,
    new_time: str | None = None,
    new_party_size: int | None = None,
):
    """修改既有訂位的日期、時段或人數,只需要傳想改的欄位。

    Args:
        booking_id: 訂位編號(先用 find_bookings 查出)。
        new_date: 新日期,格式 YYYY-MM-DD,不改就不要傳。
        new_time: 新時段,格式 HH:MM,不改就不要傳。
        new_party_size: 新人數,不改就不要傳。
    """
    result = booking_db.update_booking(
        DB_PATH, booking_id, new_date=new_date, new_time=new_time, new_party_size=new_party_size
    )
    logger.info(f"tool update_booking({booking_id}, {new_date}, {new_time}, {new_party_size}) -> {result}")
    await params.result_callback(result)


async def cancel_booking(params: FunctionCallParams, booking_id: int):
    """取消訂位。務必先向客人確認是哪一筆訂位後才呼叫。

    Args:
        booking_id: 訂位編號(先用 find_bookings 查出)。
    """
    result = booking_db.cancel_booking(DB_PATH, booking_id)
    logger.info(f"tool cancel_booking({booking_id}) -> {result}")
    await params.result_callback(result)


def build_gemini_vad_params() -> GeminiVADParams:
    """關掉 Gemini 伺服器端的說話偵測,改由 Pipecat 在本機判斷。

    Gemini 自己判斷「客人開始說話」時,常會吃掉句子開頭的一兩個字(例如「我姓王」)。
    改由本機的 Silero VAD 判斷後,Pipecat 會把開頭的聲音先存起來,
    送出「開始說話」之後再補送給 Gemini,句子就不會被切掉。
    """
    return GeminiVADParams(disabled=True)


def build_vad_analyzer() -> SileroVADAnalyzer:
    """本機的說話偵測。stop_secs 比預設的 0.2 秒長,客人句中停頓時比較不會被當成講完。"""
    return SileroVADAnalyzer(params=VADParams(stop_secs=0.5))


class EchoGuardUserMuteStrategy(BaseUserMuteStrategy):
    """回音防護(選用):小悅說話時,以及說完後的一小段時間,不收客人的聲音。

    預設不使用。一般情況下,瀏覽器的回音消除會扣掉喇叭傳回麥克風的大部分聲音,
    剩下的殘音小聲又失真,過不了本機 Silero VAD 的門檻,所以客人可以直接插話。
    回音消除不夠好的環境(例如沒有回音消除的裝置、喇叭緊貼麥克風),殘音會被當成
    客人插話,讓小悅一直被自己打斷;這時在 .env 設 ECHO_GUARD=1,這段時間的聲音
    直接丟掉,既不會觸發說話偵測,也不會送給 Gemini。
    代價是客人不能在小悅說話時插話,要等她說完。
    tail_secs 涵蓋播放的延遲,避免最後一個字的回音漏進來。透過遠端桌面使用時,
    聲音要先傳到遠端電腦播放再收回來,延遲較長,可以在 .env 設 ECHO_GUARD_TAIL_SECS 調長。
    """

    def __init__(self, tail_secs: float = 0.6, clock=time.monotonic, **kwargs):
        super().__init__(**kwargs)
        self.tail_secs = tail_secs
        self._clock = clock
        self._bot_speaking = False
        self._muted_until = 0.0

    async def process_frame(self, frame: Frame) -> bool:
        await super().process_frame(frame)
        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
            self._muted_until = self._clock() + self.tail_secs
        return self._bot_speaking or self._clock() < self._muted_until


def build_user_mute_strategies() -> list[BaseUserMuteStrategy]:
    """預設可以插話(不靜音);在 .env 設 ECHO_GUARD=1 才開啟回音防護。

    回音防護的保護時間預設 0.6 秒;遠端桌面等播放延遲較長時,
    在 .env 設 ECHO_GUARD_TAIL_SECS(例如 1.5)。
    """
    if os.getenv("ECHO_GUARD") != "1":
        return []
    return [EchoGuardUserMuteStrategy(tail_secs=float(os.getenv("ECHO_GUARD_TAIL_SECS", "0.6")))]


def build_rtvi_observer_params() -> RTVIObserverParams:
    """讓前端收到完整的工具呼叫事件(工具名稱、參數、回傳結果)。

    Pipecat 預設是 NONE:只送出 tool_call_id,不透露工具名稱與內容,這是為了安全。
    這個專案是教學展示頁,要讓學生看到模型呼叫了哪個工具,所以開到 FULL。
    正式產品請只對不含個資、不含機密的工具開放 FULL,其他維持 NONE 或 NAME。
    """
    return RTVIObserverParams(
        function_call_report_level={"*": RTVIFunctionCallReportLevel.FULL},
    )


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments):
    """Main bot execution function.

    Sets up and runs the bot pipeline including:
    - Gemini Live model integration
    - Voice activity detection
    - 工具呼叫事件回報(讓前端顯示 AI 工具呼叫紀錄)
    - RTVI event handling
    """

    # Prepare the booking database (idempotent)
    booking_db.init_db(DB_PATH)
    booking_db.seed_db(DB_PATH)

    # Initialize the Gemini Live model
    llm = GeminiLiveLLMService(
        api_key=os.getenv("GOOGLE_API_KEY"),
        settings=GeminiLiveLLMService.Settings(
            model=os.getenv("GEMINI_LIVE_MODEL", "models/gemini-3.1-flash-live-preview"),
            system_instruction=build_system_instruction(),
            voice=os.getenv("GEMINI_LIVE_VOICE", "Kore"),  # Aoede, Charon, Fenrir, Kore, Puck
            vad=build_gemini_vad_params(),
        ),
    )

    # Direct functions: auto-registered as callable tools for the LLM
    context = LLMContext(
        tools=[
            check_availability,
            create_booking,
            find_bookings,
            update_booking,
            cancel_booking,
        ]
    )
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        realtime_service_mode=True,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=build_vad_analyzer(),
            user_mute_strategies=build_user_mute_strategies(),
        ),
    )

    # Pipeline - assembled from reusable components
    pipeline = Pipeline(
        [
            transport.input(),
            user_aggregator,
            llm,
            transport.output(),
            assistant_aggregator,
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
        rtvi_observer_params=build_rtvi_observer_params(),
    )

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        # Kick off the conversation
        context.add_message(
            {"role": "developer", "content": "電話接通了,請接聽並開始服務。"},
        )
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected")

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)

    await runner.add_workers(worker)
    await runner.run()


async def bot(runner_args: RunnerArguments):
    """Main bot entry point compatible with Pipecat Cloud."""
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
