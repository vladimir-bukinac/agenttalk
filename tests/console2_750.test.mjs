// #750: the browser check says which phase it was in and what the page reported, and no DevTools call can wait for
// ever. Every call outside start-up is limited by what is left of its phase (at least MIN_CALL_MS); a closed socket or
// a browser that exits fails every waiting call at once. The start-up steps keep #944's own limits, which alone decide
// exit 86, so the protocol puts no limit of its own on them. No real browser is needed: the socket and the browser
// process are stand-ins. Run: node tests/console2_750.test.mjs   (also run by tests/test_console2_web.py)
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { createRunner } from './console2_harness.mjs';
import {
  makeProtocol, makeDeadline, ProtocolStoppedError, MIN_CALL_MS, PHASE_BUDGETS_MS, STARTUP_BUDGET_MS,
  NO_ANSWER_LIMIT_MS, FIRST_DRAW_BUDGET_MS, withNoAnswerLimit, firstDrawNotFoundMessage, phaseReport,
} from './console2_browser_check.mjs';

const { test, run } = createRunner('console2 browser check: phases and bounded DevTools calls (#750)');

function standIns() {
  const socket = new EventEmitter();
  socket.sent = [];
  socket.send = (text) => socket.sent.push(JSON.parse(text));
  socket.answer = (id, reply) => socket.emit('message', { data: JSON.stringify({ id, ...reply }) });
  return { socket, child: new EventEmitter() };
}

test('a call the browser never answers fails within its phase limit, naming the call and the phase', async () => {
  const { socket, child } = standIns();
  const protocol = makeProtocol(socket, child, () => ({ name: 'first-draw', deadline: makeDeadline(1) }));
  const started = Date.now();
  await assert.rejects(protocol.send('Runtime.evaluate'), (e) => e instanceof ProtocolStoppedError
    && /Runtime\.evaluate/.test(e.message) && /phase first-draw/.test(e.message));
  const took = Date.now() - started;
  assert.ok(took >= MIN_CALL_MS - 50 && took < MIN_CALL_MS + 2000, `took ${took} ms`);
});

test('a browser that exits fails every waiting call at once, and every later one', async () => {
  const { socket, child } = standIns();
  const protocol = makeProtocol(socket, child, () => ({ name: 'keys', deadline: makeDeadline(60000) }));
  const a = protocol.send('A');
  const b = protocol.send('B');
  const started = Date.now();
  child.emit('exit', 1, null);
  await Promise.all([assert.rejects(a, /browser exited/), assert.rejects(b, /browser exited/)]);
  assert.ok(Date.now() - started < 1000, 'the waiting calls should fail at once');
  await assert.rejects(protocol.send('C'), /browser exited/);
});

test('a socket that closes fails every waiting call at once', async () => {
  const { socket, child } = standIns();
  const protocol = makeProtocol(socket, child, () => ({ name: 'board-redraw', deadline: makeDeadline(60000) }));
  const d = protocol.send('D');
  const e = protocol.send('E');
  socket.emit('close');
  await Promise.all([assert.rejects(d, /socket closed/), assert.rejects(e, /socket closed/)]);
});

test('an answered call resolves, and a protocol error rejects with its own message', async () => {
  const { socket, child } = standIns();
  const protocol = makeProtocol(socket, child, () => ({ name: 'keys', deadline: makeDeadline(60000) }));
  const ok = protocol.send('ok');
  socket.answer(socket.sent[0].id, { result: { value: 42 } });
  assert.deepEqual(await ok, { value: 42 });
  const bad = protocol.send('bad');
  socket.answer(socket.sent[1].id, { error: { message: 'no such method' } });
  await assert.rejects(bad, /no such method/);
});

test('in start-up the protocol sets no limit of its own: #944\'s limit fires and marks the error for exit 86', async () => {
  const { socket, child } = standIns();
  const protocol = makeProtocol(socket, child, () => ({ name: 'startup', deadline: null }));
  await assert.rejects(withNoAnswerLimit(protocol.send('Runtime.enable'), 50, 'the first DevTools command'),
    (e) => e.noAnswer === true);
});

test('the phase budgets carry #944\'s start-up limits, so the outer time-out is above them', () => {
  // the session start (its own budget plus #944's extra limit), then four 30 s steps: socket and three enables
  assert.equal(PHASE_BUDGETS_MS.startup, STARTUP_BUDGET_MS + NO_ANSWER_LIMIT_MS + 4 * NO_ANSWER_LIMIT_MS);
  assert.equal(PHASE_BUDGETS_MS.firstDraw, FIRST_DRAW_BUDGET_MS);
  assert.equal(FIRST_DRAW_BUDGET_MS, 45000);
  for (const [name, ms] of Object.entries(PHASE_BUDGETS_MS)) assert.ok(Number.isInteger(ms) && ms > 0, name);
});

test('the first-draw message gives the limit that was really used', () => {
  assert.match(firstDrawNotFoundMessage('.x', 500), /within 0\.5s/);
  assert.match(firstDrawNotFoundMessage('.x', 45000), /within 45s/);
});

test('a failure report names the phase, the time in each phase and what the page reported', () => {
  const phases = [{ name: 'startup', start: 0, elapsed: 100 }, { name: 'first-draw', start: 100 }];
  const report = phaseReport(phases, phases[1], ['log: Failed to load resource'], 600);
  assert.match(report, /failed in phase first-draw after 500 ms/);
  assert.match(report, /startup 100 ms, first-draw 500 ms \(unfinished\)/);
  assert.match(report, /Failed to load resource/);
  assert.match(phaseReport(phases, phases[1], [], 600), /the page reported no errors/);
});

run();
