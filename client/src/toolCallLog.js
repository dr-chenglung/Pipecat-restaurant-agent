/**
 * AI 工具呼叫紀錄(純資料,不碰畫面)
 *
 * 伺服器把 function_call_report_level 設成 FULL 之後,Pipecat 會送來兩種事件:
 *   - onLLMFunctionCallInProgress:模型決定呼叫哪個工具、帶什麼參數 → start()
 *   - onLLMFunctionCallStopped:程式執行完工具,回傳結果     → finish()
 * 兩個事件用 tool_call_id 對應到同一筆紀錄。
 */

export const STATUS_LABELS = {
  pending: '呼叫中',
  done: '成功',
  failed: '失敗',
  cancelled: '已取消',
  aborted: '已中斷',
  'no-result': '無回傳',
};

// 工具一律回傳 dict;錯誤時回傳 {ok: false} 或帶有 error 欄位,就當作失敗。
// 工具逾時或沒有回傳值時,Pipecat 不會送 result 欄位,標成「無回傳」。
function statusOf(data) {
  if (data.cancelled) return 'cancelled';
  const r = data.result;
  if (r === undefined || r === null) return 'no-result';
  if (r && typeof r === 'object' && (r.ok === false || 'error' in r)) return 'failed';
  return 'done';
}

export function createToolCallLog() {
  const calls = new Map(); // tool_call_id -> 紀錄;Map 會保持加入的順序

  function getOrCreate(id, name) {
    if (!calls.has(id)) {
      calls.set(id, { id, name: name ?? '(未知工具)', args: undefined, result: undefined, status: 'pending' });
    }
    const entry = calls.get(id);
    if (name) entry.name = name;
    return entry;
  }

  return {
    start(data) {
      const entry = getOrCreate(data.tool_call_id, data.function_name);
      entry.args = data.arguments;
      entry.status = 'pending';
    },
    finish(data) {
      // 找不到對應的 start(例如事件順序異常)也照樣記下結果
      const entry = getOrCreate(data.tool_call_id, data.function_name);
      entry.result = data.result;
      entry.status = statusOf(data);
    },
    abortPending() {
      for (const entry of calls.values()) {
        if (entry.status === 'pending') entry.status = 'aborted';
      }
    },
    clear() {
      calls.clear();
    },
    entries() {
      return [...calls.values()];
    },
  };
}
