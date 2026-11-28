import { PipecatClient, RTVIEvent } from '@pipecat-ai/client-js';
import {
  AVAILABLE_TRANSPORTS,
  DEFAULT_TRANSPORT,
  TRANSPORT_CONFIG,
  createTransport,
} from './config';
import { createToolCallLog, STATUS_LABELS } from './toolCallLog.js';

// 通話狀態 → 畫面文字(圓形指示的動畫由 style.css 依 data-state 決定)
const STATE_TEXT = {
  idle: '尚未撥打',
  connecting: '接通中…',
  listening: '聆聽中',
  'user-speaking': '您正在說話',
  'bot-speaking': '小悅說話中',
  error: '連線錯誤',
};

class VoiceChatClient {
  constructor() {
    this.client = null;
    this.transportType = DEFAULT_TRANSPORT;
    this.isConnected = false;
    this.toolLog = createToolCallLog();

    this.setupDOM();
    this.setupEventListeners();
    this.setStatus('idle');
    this.renderToolLog();
  }

  setupDOM() {
    this.transportSelect = document.getElementById('transport-select');
    this.connectBtn = document.getElementById('connect-btn');
    this.micBtn = document.getElementById('mic-btn');
    this.micStatus = document.getElementById('mic-status');
    this.conversationLog = document.getElementById('conversation-log');
    this.statusOrb = document.querySelector('#call-status .status-orb');
    this.statusText = document.getElementById('status-text');
    this.toolLogEl = document.getElementById('tool-log');

    // Populate transport selector with available transports
    this.transportSelect.innerHTML = '';
    AVAILABLE_TRANSPORTS.forEach((transport) => {
      const option = document.createElement('option');
      option.value = transport;
      option.textContent = transport === 'smallwebrtc' ? 'SmallWebRTC' : transport;
      this.transportSelect.appendChild(option);
    });

    // Hide transport selector if only one transport
    if (AVAILABLE_TRANSPORTS.length === 1) {
      this.transportSelect.parentElement.style.display = 'none';
    }

    this.showConversationPlaceholder();
  }

  setupEventListeners() {
    this.transportSelect.addEventListener('change', (e) => {
      this.transportType = e.target.value;
    });

    this.connectBtn.addEventListener('click', () => {
      if (this.isConnected) {
        this.disconnect();
      } else {
        this.connect();
      }
    });

    this.micBtn.addEventListener('click', () => {
      if (this.client) {
        const newState = !this.client.isMicEnabled;
        this.client.enableMic(newState);
        this.updateMicButton(newState);
      }
    });
  }

  async connect() {
    // 新的一通電話:清空上一通的紀錄
    this.toolLog.clear();
    this.renderToolLog();
    this.conversationLog.innerHTML = '';
    this.setStatus('connecting');

    try {
      const transport = await createTransport(this.transportType);

      this.client = new PipecatClient({
        transport,
        enableMic: true,
        enableCam: false,
        callbacks: {
          onConnected: () => this.onConnected(),
          onDisconnected: () => this.onDisconnected(),
          onBotStartedSpeaking: () => this.setStatus('bot-speaking'),
          onBotStoppedSpeaking: () => this.setStatus('listening'),
          onUserStartedSpeaking: () => this.setStatus('user-speaking'),
          onUserStoppedSpeaking: () => this.setStatus('listening'),
          onUserTranscript: (data) => {
            if (data.final) {
              this.addConversationMessage(data.text, 'user');
            }
          },
          onBotTranscript: (data) => {
            this.addConversationMessage(data.text, 'bot');
          },
          // 模型決定呼叫工具(含參數)
          onLLMFunctionCallInProgress: (data) => {
            this.toolLog.start(data);
            this.renderToolLog();
          },
          // 程式執行完工具(含結果)
          onLLMFunctionCallStopped: (data) => {
            this.toolLog.finish(data);
            this.renderToolLog();
          },
          onError: (error) => {
            this.setStatus('error', error?.message ?? String(error));
          },
        },
      });

      this.setupAudio();

      const connectParams = TRANSPORT_CONFIG[this.transportType];
      await this.client.startBotAndConnect(connectParams);
    } catch (error) {
      console.error('Connection error:', error);
      this.setStatus('error', error?.message ?? String(error));
    }
  }

  async disconnect() {
    if (this.client) {
      await this.client.disconnect();
    }
  }

  setupAudio() {
    this.client.on(RTVIEvent.TrackStarted, (track, participant) => {
      if (!participant?.local && track.kind === 'audio') {
        const audio = document.createElement('audio');
        audio.autoplay = true;
        audio.srcObject = new MediaStream([track]);
        document.body.appendChild(audio);
      }
    });
  }

  setStatus(state, detail) {
    this.statusOrb.dataset.state = state;
    this.statusText.textContent = detail ? `${STATE_TEXT[state]}：${detail}` : STATE_TEXT[state];
  }

  onConnected() {
    this.isConnected = true;
    this.connectBtn.textContent = '掛斷';
    this.connectBtn.classList.add('disconnect');
    this.micBtn.disabled = false;
    this.transportSelect.disabled = true;
    this.updateMicButton(this.client.isMicEnabled);
    this.setStatus('listening');
  }

  onDisconnected() {
    this.isConnected = false;
    this.connectBtn.textContent = '撥打訂位專線';
    this.connectBtn.classList.remove('disconnect');
    this.micBtn.disabled = true;
    this.transportSelect.disabled = false;
    this.updateMicButton(false);
    // 掛斷時還沒回來的工具呼叫,標成「已中斷」
    this.toolLog.abortPending();
    this.renderToolLog();
    if (this.statusOrb.dataset.state !== 'error') {
      this.setStatus('idle');
    }
  }

  updateMicButton(enabled) {
    this.micStatus.textContent = enabled ? '麥克風開啟' : '麥克風關閉';
    this.micBtn.style.backgroundColor = enabled ? '#d97706' : '#2a1f18';
  }

  showConversationPlaceholder() {
    this.addConversationMessage(
      '按「撥打訂位專線」並允許麥克風權限,小悅就會接聽',
      'placeholder',
    );
  }

  addConversationMessage(text, role) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `conversation-message ${role}`;

    if (role === 'placeholder') {
      messageDiv.textContent = text;
    } else {
      const roleSpan = document.createElement('div');
      roleSpan.className = 'role';
      roleSpan.textContent = role === 'user' ? '我' : '小悅(訂位專員)';

      const textDiv = document.createElement('div');
      textDiv.textContent = text;

      messageDiv.appendChild(roleSpan);
      messageDiv.appendChild(textDiv);
    }

    this.conversationLog.appendChild(messageDiv);
    this.conversationLog.scrollTop = this.conversationLog.scrollHeight;
  }

  // 重畫整個工具呼叫紀錄;內容一律用 textContent 寫入,不用 innerHTML
  renderToolLog() {
    const entries = this.toolLog.entries();
    this.toolLogEl.replaceChildren();

    if (entries.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'tool-empty';
      empty.textContent = '小悅還沒有呼叫任何工具';
      this.toolLogEl.appendChild(empty);
      return;
    }

    for (const entry of entries) {
      const box = document.createElement('div');
      box.className = 'tool-entry';

      const head = document.createElement('div');
      head.className = 'tool-entry-head';
      const name = document.createElement('span');
      name.className = 'tool-name';
      name.textContent = entry.name;
      const status = document.createElement('span');
      status.className = `tool-status ${entry.status}`;
      status.textContent = STATUS_LABELS[entry.status];
      head.append(name, status);

      const io = document.createElement('div');
      io.className = 'tool-io';
      io.append(
        this.makeIoBlock('模型給的參數', entry.args),
        this.makeIoBlock('程式回傳的結果', entry.result),
      );

      box.append(head, io);
      this.toolLogEl.appendChild(box);
    }
    this.toolLogEl.scrollTop = this.toolLogEl.scrollHeight;
  }

  makeIoBlock(label, value) {
    const block = document.createElement('div');
    const title = document.createElement('div');
    title.className = 'tool-io-label';
    title.textContent = label;
    const pre = document.createElement('pre');
    if (value === undefined) {
      pre.textContent = '—';
    } else {
      pre.textContent = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
    }
    block.append(title, pre);
    return block;
  }
}

// Initialize when DOM is loaded
window.addEventListener('DOMContentLoaded', () => {
  new VoiceChatClient();
});
