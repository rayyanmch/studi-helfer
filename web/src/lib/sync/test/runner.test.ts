// Wann abgeglichen wird (Runner): kick → Scan → Push nach 1,5 s, Realtime nur sichtbar, Push beim Verstecken,
// Abfrage ohne Realtime, Wiederholen mit wachsender Pause. Virtuelle Zeit, simulierter Server.
//   node --test "web/src/lib/sync/test/*.test.ts"

import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

register("./resolve.mjs", import.meta.url);
const { Runner } = await import("../engine");
const { Device, FakeServer } = await import("./sim");
import type { RunnerEnv } from "../engine";

class FakeEnv implements RunnerEnv {
  t = 0;
  vis = true;
  private handlers = new Map<string, Set<() => void>>();
  private timers = new Map<number, { at: number; fn: () => void }>();
  private id = 0;
  visible() {
    return this.vis;
  }
  on(ev: string, fn: () => void) {
    if (!this.handlers.has(ev)) this.handlers.set(ev, new Set());
    this.handlers.get(ev)!.add(fn);
    return () => this.handlers.get(ev)!.delete(fn);
  }
  setTimeout(fn: () => void, ms: number) {
    this.timers.set(++this.id, { at: this.t + ms, fn });
    return this.id;
  }
  clearTimeout(h: unknown) {
    this.timers.delete(h as number);
  }
  now() {
    return this.t;
  }
  emit(ev: string) {
    for (const fn of [...(this.handlers.get(ev) ?? [])]) fn();
  }
  /** Zeit vorspulen; fällige Zeitgeber laufen, dazwischen dürfen Promises fertig werden. */
  async advance(ms: number) {
    const end = this.t + ms;
    for (;;) {
      await settleMicro();
      const due = [...this.timers.entries()].filter(([, x]) => x.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      this.timers.delete(due[0]);
      this.t = due[1].at;
      due[1].fn();
    }
    this.t = end;
    await settleMicro();
  }
}

const settleMicro = async () => {
  for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r));
};

async function pair() {
  const server = new FakeServer();
  const a = await new Device(server, "mac").start();
  const b = await new Device(server, "ipad").start();
  const ea = new FakeEnv();
  const eb = new FakeEnv();
  const ra = new Runner(a.engine, ea);
  const rb = new Runner(b.engine, eb);
  ra.start();
  rb.start();
  await ea.advance(10);
  await eb.advance(10);
  return { server, a, b, ea, eb, ra, rb };
}

test("kick → push after 1.5 s → other device pulls on the realtime signal", async () => {
  const { server, a, b, ea, eb, ra } = await pair();
  const pushes = server.metrics.calls.push ?? 0;
  a.fake.toggleDone("crs-1|hw 1|2026-12-07");
  ra.kick();
  await ea.advance(1000);
  assert.equal(server.metrics.calls.push ?? 0, pushes, "not yet (waits 1.5 s after the change)");
  await ea.advance(1000);
  assert.equal(server.metrics.calls.push ?? 0, pushes + 1);
  await eb.advance(400); // Signal → Pull nach 300 ms
  const done = ((await b.backend!.read("deadlines-done.json")) as { data: { done: object } }).data.done;
  assert.ok("crs-1|hw 1|2026-12-07" in done);
});

test("hidden: realtime off, pending changes go out at once; visible again: pull", async () => {
  const { server, a, b, ea, eb, ra } = await pair();
  const listeners = server.listeners.size;
  b.fake.rename("mod-crs-1001", "From iPad");
  eb.vis = false;
  eb.emit("hidden");
  await eb.advance(50); // kein Warten auf 1,5 s
  assert.equal(server.listeners.size, listeners - 1, "iPad left the realtime channel");
  assert.ok(server.value("module", "mod-crs-1001/name") === "From iPad");
  // Mac bekommt es über Realtime
  await ea.advance(400);
  const cfg = ((await a.backend!.read("config.json")) as { data: { modules?: Record<string, { name: string }> } }).data;
  assert.equal(cfg.modules?.["mod-crs-1001"]?.name, "From iPad");
  // iPad versteckt: Mac ändert etwas, iPad holt es beim Sichtbarwerden
  a.fake.color("mod-crs-1001", "rose");
  ra.kick();
  await ea.advance(2000);
  await eb.advance(60_000);
  let ipadCfg = ((await b.backend!.read("config.json")) as { data: { modules?: Record<string, { color?: string }> } }).data;
  assert.equal(ipadCfg.modules?.["mod-crs-1001"]?.color, undefined, "hidden iPad does not pull");
  eb.vis = true;
  eb.emit("visible");
  await eb.advance(10);
  ipadCfg = ((await b.backend!.read("config.json")) as { data: { modules?: Record<string, { color?: string }> } }).data;
  assert.equal(ipadCfg.modules?.["mod-crs-1001"]?.color, "rose");
});

test("offline: retries after 2 s, 4 s, 8 s …, back online resets", async () => {
  const { server, a, ea, ra } = await pair();
  a.net.offline = true;
  const hellos = () => server.metrics.calls.hello ?? 0;
  const before = hellos();
  a.fake.toggleDone("x");
  ra.kick();
  await ea.advance(1800); // kick 250 ms + 1,5 s: Push scheitert (offline) → Versuch in 2 s
  assert.equal(a.engine.status.state, "offline");
  assert.equal(a.engine.status.pending, 1);
  a.net.offline = false;
  await ea.advance(2100);
  assert.equal(a.engine.status.state, "idle");
  assert.equal(a.engine.status.pending, 0);
  assert.ok(hellos() >= before);
  // wachsende Pause: zählen, wie oft in 30 s versucht wird
  a.net.offline = true;
  a.fake.toggleDone("y");
  ra.kick();
  let tries = 0;
  const cycle = a.engine.cycle.bind(a.engine);
  const push = a.engine.push.bind(a.engine);
  a.engine.cycle = () => (tries++, cycle());
  a.engine.push = () => (tries++, push());
  await ea.advance(30_000);
  assert.equal(tries, 4, "push at 1.75 s, then retries at +2, +4, +8 s (next one at +16 s)");
});

test("without realtime: poll every 5 minutes while visible", async () => {
  const server = new FakeServer();
  const a = await new Device(server, "mac").start();
  const b = await new Device(server, "ipad").start();
  b.engine.listen = (_c: unknown, onLive: (l: boolean) => void) => {
    onLive(false); // Realtime nicht erreichbar
    return () => undefined;
  };
  const eb = new FakeEnv();
  const rb = new Runner(b.engine, eb);
  rb.start();
  await eb.advance(10);
  a.fake.toggleDone("z");
  await a.engine.scan("kick");
  await a.engine.push();
  await eb.advance(4 * 60_000);
  const has = async () => "z" in ((await b.backend!.read("deadlines-done.json")) as { data: { done: object } }).data.done;
  assert.equal(await has(), false);
  await eb.advance(90_000);
  assert.equal(await has(), true);
  rb.stop();
});
