// Run with Node 22.18+ from v2_frontend using node --test tests/ivlPlayback.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { IvlPlayback } from "../src/ivlPlayback.ts";

test("IVL draws one new sample per frame and drops pending frames on reset", () => {
  const pending = new Map();
  let handle = 0;
  globalThis.requestAnimationFrame = callback => {
    pending.set(++handle, callback);
    return handle;
  };
  globalThis.cancelAnimationFrame = id => pending.delete(id);
  const drawn = [];
  const playback = new IvlPlayback();
  const poll = (id, total) => playback.update(id, total, count => drawn.push(count));
  const frame = now => {
    assert.equal(pending.size, 1);
    const [callback] = pending.values();
    pending.clear();
    callback(now);
  };

  poll("old", 50);
  poll("pixel1", 3);
  frame(100);
  frame(116);
  assert.deepEqual(drawn, [50, 0, 1]);
  frame(134);
  poll("pixel1", 5);
  frame(700);
  frame(750);
  frame(800);
  poll("pixel1", 5);
  assert.deepEqual(drawn, [50, 0, 1, 2, 3, 4, 5]);
  assert.equal(pending.size, 0);

  poll("pixel1", 8);
  poll("pixel2", 3);
  frame(920);
  poll("pixel2", 0);
  assert.deepEqual(drawn.slice(-3), [0, 1, 0]);
  assert.equal(pending.size, 0);
  poll("pixel2", 4);
  playback.cancel();
  assert.equal(pending.size, 0);
});
