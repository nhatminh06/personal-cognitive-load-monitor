import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { test } from 'node:test';
import { transform } from 'esbuild';
import { Miniflare, convertV4MiniflareOptions } from 'miniflare';

const source = await readFile(new URL('../src/worker.ts', import.meta.url), 'utf8');
const compiled = await transform(`${source}\nexport {mutate};`, { loader: 'ts', format: 'esm' });
const { mutate } = await import(`data:text/javascript;base64,${Buffer.from(compiled.code).toString('base64')}`);
const statements = async (name, db) => (await readFile(new URL(`../migrations/${name}`, import.meta.url), 'utf8'))
  .split(';').filter(sql => sql.trim()).map(sql => db.prepare(sql));
const id = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const event = n => ({ schema_version: '1.0', event_id: id(n), idempotency_key: id(n + 1000),
  session_id: `historical-${n}`, subject_id: null, event_time: '2026-11-26T00:00:00+00:00',
  ingested_at: '2026-11-26T00:00:00+00:00', source: 'synthetic', producer_version: 'migration-rehearsal',
  event_type: 'session.started', sequence: 1, session_kind: 'study', privacy_mode: 'behavioral',
  planned_duration_seconds: null });
const count = async (db, table) => (await db.prepare(`SELECT count(*) AS n FROM ${table}`).first()).n;

test('failed forward migration rolls back; corrected migration preserves a larger historical fixture', async () => {
  const runtime = new Miniflare(convertV4MiniflareOptions({ workers: [{ name: 'migration-rehearsal',
    modules: true, script: 'export default {fetch() {return new Response("test")}}',
    compatibilityDate: '2026-11-26', d1Databases: ['DB'] }] }));
  try {
    const db = await runtime.getD1Database('DB', 'migration-rehearsal');
    await db.batch(await statements('0001_focus.sql', db));
    for (let n = 1; n <= 40; n++) await mutate(db, 'create', event(n), 'owner');
    assert.equal(await count(db, 'sessions'), 40);
    assert.equal(await count(db, 'events'), 40);

    const forward = await statements('0002_outbox.sql', db);
    await assert.rejects(db.batch([...forward, db.prepare('CREATE INDEX invalid ON missing_table(id)')]));
    assert.equal((await db.prepare("SELECT count(*) AS n FROM sqlite_master WHERE name='outbox'").first()).n, 0);
    assert.equal(await count(db, 'events'), 40);
    await assert.rejects(mutate(db, 'create', event(41), 'owner', true), /no such table: outbox/i);
    assert.equal(await count(db, 'sessions'), 40, 'premature enablement must not persist an incomplete session');
    assert.equal(await count(db, 'events'), 40);

    await db.batch(await statements('0002_outbox.sql', db));
    assert.equal(await count(db, 'outbox'), 0);
    for (let n = 1; n <= 40; n++) {
      const row = await db.prepare('SELECT event_json FROM events WHERE event_id=?').bind(id(n)).first();
      assert.equal(JSON.parse(row.event_json).session_id, `historical-${n}`);
      assert.deepEqual(await mutate(db, 'create', event(n), 'owner', true), [event(n), false]);
    }
    assert.equal(await count(db, 'outbox'), 0, 'enabling writes does not silently backfill old events');

    const fresh = event(41);
    assert.deepEqual(await mutate(db, 'create', fresh, 'owner', true), [fresh, true]);
    assert.equal(await count(db, 'events'), 41);
    assert.equal(await count(db, 'outbox'), 1);
    const outbox = await db.prepare('SELECT event_id,session_id,owner_id,payload FROM outbox').first();
    assert.equal(outbox.event_id, fresh.event_id);
    assert.equal(outbox.session_id, fresh.session_id);
    assert.equal(outbox.owner_id, 'owner');
    assert.equal(outbox.payload, JSON.stringify(fresh));
  } finally { await runtime.dispose(); }
  if (process.env.COGNIFLOW_MIGRATION_EVIDENCE) {
    const digest = value => createHash('sha256').update(value).digest('hex');
    await writeFile(process.env.COGNIFLOW_MIGRATION_EVIDENCE, JSON.stringify({
      scope: 'disposable Miniflare/workerd D1 migration rehearsal',
      test_sha256: digest(await readFile(new URL(import.meta.url))),
      worker_sha256: digest(source),
      migration_sha256: digest(await readFile(new URL('../migrations/0002_outbox.sql', import.meta.url))),
      historical_rows_preserved: 40,
      failed_migration_rolled_back: true,
      premature_flag_failed_closed: true,
      historical_replays_created_outbox_rows: 0,
      new_event_outbox_rows: 1,
      disposable_runtime_removed: true,
    }, null, 2) + '\n');
  }
});
