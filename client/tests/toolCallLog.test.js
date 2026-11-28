import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createToolCallLog, STATUS_LABELS } from '../src/toolCallLog.js';

test('start then finish', () => {
  const log = createToolCallLog();
  log.start({
    tool_call_id: 'a',
    function_name: 'check_availability',
    arguments: { date: '2026-11-29', time: '18:00', party_size: 4 },
  });
  assert.equal(log.entries()[0].status, 'pending');
  log.finish({ tool_call_id: 'a', cancelled: false, result: { available: true } });
  const entries = log.entries();
  assert.equal(entries.length, 1);
  assert.equal(entries[0].name, 'check_availability');
  assert.equal(entries[0].status, 'done');
  assert.equal(entries[0].args.party_size, 4);
  assert.equal(entries[0].result.available, true);
});

test('finish on unknown id', () => {
  const log = createToolCallLog();
  log.finish({
    tool_call_id: 'z',
    function_name: 'find_bookings',
    cancelled: false,
    result: { bookings: [] },
  });
  const entries = log.entries();
  assert.equal(entries.length, 1);
  assert.equal(entries[0].name, 'find_bookings');
  assert.equal(entries[0].status, 'done');
});

test('cancelled', () => {
  const log = createToolCallLog();
  log.start({ tool_call_id: 'c', function_name: 'cancel_booking', arguments: { booking_id: 3 } });
  log.finish({ tool_call_id: 'c', cancelled: true });
  assert.equal(log.entries()[0].status, 'cancelled');
});

test('failure result', () => {
  const log = createToolCallLog();
  log.start({ tool_call_id: 'f', function_name: 'create_booking', arguments: {} });
  log.finish({ tool_call_id: 'f', cancelled: false, result: { ok: false, error: '客滿' } });
  log.start({ tool_call_id: 's', function_name: 'find_bookings', arguments: {} });
  log.finish({ tool_call_id: 's', cancelled: false, result: 'ok' });
  const [failed, text] = log.entries();
  assert.equal(failed.status, 'failed');
  assert.equal(text.status, 'done');
  assert.equal(text.result, 'ok');
});

test('finish without result', () => {
  // 工具逾時時 Pipecat 會回 None,前端收到的 result 是 undefined
  const log = createToolCallLog();
  log.start({ tool_call_id: 't', function_name: 'create_booking', arguments: {} });
  log.finish({ tool_call_id: 't', cancelled: false });
  const [entry] = log.entries();
  assert.equal(entry.status, 'no-result');
  assert.equal(STATUS_LABELS[entry.status], '無回傳');
});

test('abortPending', () => {
  const log = createToolCallLog();
  log.start({ tool_call_id: '1', function_name: 'check_availability', arguments: {} });
  log.start({ tool_call_id: '2', function_name: 'create_booking', arguments: {} });
  log.finish({ tool_call_id: '1', cancelled: false, result: { available: true } });
  log.abortPending();
  const [first, second] = log.entries();
  assert.equal(first.status, 'done');
  assert.equal(second.status, 'aborted');
  assert.equal(STATUS_LABELS[second.status], '已中斷');
});

test('clear', () => {
  const log = createToolCallLog();
  log.start({ tool_call_id: '1', function_name: 'check_availability', arguments: {} });
  log.clear();
  assert.equal(log.entries().length, 0);
});
