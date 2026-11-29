import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { parseJson } from '../src/llm.js';
import { runSkill, checkCode } from '../src/sandbox.js';
import { Skills } from '../src/skills.js';
import { Memory } from '../src/memory.js';
import { nextGoal } from '../src/curriculum.js';
import { parseWriterReply } from '../src/prompts.js';

const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'mcai-'));

test('parseJson tolerates fences and chatter', () => {
  assert.deepEqual(parseJson('네!\n```json\n{"a":1}\n```'), { a: 1 });
  assert.throws(() => parseJson('no json'));
});

test('sandbox runs code with api/args and returns', async () => {
  const out = await runSkill('return api.add(args.x, 2);', { add: (a, b) => a + b }, { x: 3 }, { aborted: false });
  assert.equal(out, 5);
});

test('sandbox blocks escape identifiers', () => {
  for (const bad of ['process.exit()', 'require("fs")', 'api.constructor.constructor("return process")()', 'eval("1")'])
    assert.throws(() => checkCode(bad), /banned/);
});

test('sandbox times out and aborts', async () => {
  const ctx = { aborted: false };
  await assert.rejects(runSkill('await api.sleep(5000);', { sleep: (ms) => new Promise((r) => setTimeout(r, ms)) }, {}, ctx, 50), /exceeded/);
  assert.equal(ctx.aborted, true);
});

test('skills: seeds exist, save/record/describe', () => {
  const s = new Skills(tmp());
  assert.ok(s.has('collect_logs'));
  s.save('make_torch', '횃불 제작', { count: 4 }, 'return 1;');
  assert.equal(s.code('make_torch'), 'return 1;');
  s.record('make_torch', false);
  s.record('make_torch', false);
  assert.match(s.describe(), /연속실패/);
  assert.throws(() => s.save('Bad Name', '', {}, ''));
});

test('curriculum advances and persists achievements', () => {
  const m = new Memory(tmp());
  assert.equal(nextGoal({}, m).id, 'logs');
  assert.equal(nextGoal({ oak_log: 5 }, m).id, 'logs'); // a few logs is not enough any more
  assert.equal(nextGoal({ oak_log: 10 }, m).id, 'table');
  assert.equal(nextGoal({ oak_planks: 2 }, m).id, 'table'); // logs stay achieved after crafting
  assert.equal(nextGoal({ wooden_pickaxe: 1 }, m).id, 'stone_pickaxe');
});

test('parseWriterReply extracts fields', () => {
  const r = parseWriterReply('NAME: make_torch\nDESCRIPTION: 횃불 만들기\nARGS: {"count": 4}\nCODE:\n```js\nreturn 1;\n```');
  assert.equal(r.name, 'make_torch');
  assert.deepEqual(r.args, { count: 4 });
  assert.equal(r.code, 'return 1;');
});

test('ollama adapter sends ctx/json format and reads reply', async () => {
  const { LLM } = await import('../src/llm.js');
  let body;
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    body = JSON.parse(init.body);
    return { ok: true, json: async () => ({ message: { content: '{"wait":true}' } }) };
  };
  try {
    const llm = new LLM({ fast: { provider: 'ollama', model: 'm' }, smart: { provider: 'ollama', model: 'm' }, ollamaUrl: 'http://x', ollamaCtx: 8192, dailyBudgetUsd: 1 });
    assert.equal(await llm.ask('fast', 'sys', 'hi'), '{"wait":true}');
    assert.equal(body.format, 'json');
    assert.equal(body.options.num_ctx, 8192);
    assert.equal(body.messages[0].role, 'system');
    assert.equal(body.keep_alive, '60m');
    assert.equal(body.options.num_predict, 1500); // default: min(maxTokens, 2048)
    await llm.ask('fast', 'sys', 'hi', { maxTokens: 1500, localMaxTokens: 350 });
    assert.equal(body.options.num_predict, 350);
    await llm.ask('smart', 'sys', 'hi');
    assert.equal(body.format, undefined);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test('journal records, summarizes deaths, reloads from disk', async () => {
  const { Journal } = await import('../src/journal.js');
  const dir = tmp();
  const j = new Journal(dir);
  j.add('death', { cause: 'was slain by Zombie', where: '1,64,2', night: true, lastAction: 'collect_logs' });
  j.add('death', { cause: 'was slain by Zombie', where: '3,64,4', night: false, lastAction: 'explore_area' });
  j.add('skill_fail', { name: 'x', error: 'boom' });
  assert.match(j.deathSummary(), /죽음 2회: was slain by Zombie 2 \/ 밤에 1회/);
  assert.match(j.recentText(), /boom/);
  assert.equal(new Journal(dir).entries.length, 3);
  assert.match(j.report(), /\[죽음\]/);
});

test('journal failureDigest groups failures since an index', async () => {
  const { Journal } = await import('../src/journal.js');
  const j = new Journal(tmp());
  j.add('skill_fail', { name: 'a', error: 'e0' });
  const since = j.entries.length;
  j.add('skill_fail', { name: 'a', error: 'e1' });
  j.add('skill_fail', { name: 'a', error: 'e1' });
  j.add('skill_fail', { name: 'b', error: 'x' });
  j.add('death', { cause: 'lava' });
  const d = j.failureDigest(since);
  assert.equal(d.bySkill.a.n, 2);
  assert.deepEqual(d.bySkill.a.errors, ['e1']);
  assert.equal(d.bySkill.b.n, 1);
  assert.deepEqual(d.deaths, ['lava']);
});

test('sandbox rejects un-awaited async api calls', () => {
  assert.throws(() => checkCode('api.gather("log", 3);\nreturn 1;'), /missing await/);
  assert.doesNotThrow(() => checkCode('await api.gather("log", 3);\nreturn api.inventory();'));
  assert.doesNotThrow(() => checkCode('const n = api.countBlocks("log");\nreturn n;'));
});

test('createApi: floating rejected promise does not crash the process', async () => {
  const { createApi } = await import('../src/actions.js');
  const bot = { registry: {}, entity: { position: { floored: () => ({}) } }, pathfinder: { goto: async () => { throw new Error('PathStopped'); } } };
  const api = createApi(bot, { aborted: false });
  api.goTo(1, 2, 3); // not awaited on purpose
  await new Promise((r) => setTimeout(r, 20)); // would crash the test runner if unhandled
});

test('sandbox: unknown api name gives helpful error', () => {
  assert.throws(() => checkCode('await api.collect_logs(3);', ['gather', 'useSkill']), /useSkill/);
  assert.doesNotThrow(() => checkCode('await api.gather("log", 2);', ['gather', 'useSkill']));
});

test('sandbox: Korean outside strings/comments rejected, inside allowed', () => {
  assert.throws(() => checkCode('const 위치 = api.position();'), /Korean/);
  assert.doesNotThrow(() => checkCode('// 위치 확인\nconst p = api.position();\napi.log("위치로 이동");'));
});

test('useSkill runs a saved skill from inside another skill', async () => {
  const { createApi } = await import('../src/actions.js');
  const bot = { registry: {}, entity: {}, pathfinder: {} };
  let api;
  api = createApi(bot, { aborted: false }, () => {}, {
    useSkill: (name, args) => runSkill('return args.x * 2;', api, args, { aborted: false }),
  });
  const out = await runSkill('return await api.useSkill("double", {x: 4});', api, {}, { aborted: false });
  assert.equal(out, 8);
});

test('diffState: outcome-based success', async () => {
  const { diffState } = await import('../src/observe.js');
  const { Vec3 } = await import('vec3');
  const base = { inv: { oak_log: 1 }, pos: new Vec3(0, 64, 0), food: 20, hostiles: 1 };
  assert.equal(diffState(base, { ...base }).effect, false);
  const got = diffState(base, { ...base, inv: { oak_log: 4 } });
  assert.equal(got.effect, true);
  assert.match(got.text, /oak_log \+3/);
  assert.equal(diffState(base, { ...base, pos: new Vec3(5, 64, 0) }).effect, true);
  assert.equal(diffState(base, { ...base, hostiles: 0 }).effect, true);
  assert.equal(diffState(base, { ...base, pos: new Vec3(1, 64, 0) }).effect, false); // tiny wiggle is not progress
});

test('brains: snapshot, rotate, restore', async () => {
  const { Brains } = await import('../src/brain.js');
  const root = tmp();
  const data = path.join(root, 'data');
  fs.mkdirSync(data);
  fs.writeFileSync(path.join(data, 'memory.json'), '{"v":1}');
  const b = new Brains(data, path.join(root, 'brains'), 2);
  const ms = b.snapshot('ms-logs');
  for (let i = 0; i < 4; i++) b.snapshot('auto');
  assert.equal(b.list().filter((n) => n.endsWith('-auto')).length, 2); // rotated
  assert.ok(b.list().includes(ms)); // milestone kept
  fs.writeFileSync(path.join(data, 'memory.json'), '{"v":2}');
  const backup = b.restore(ms);
  assert.equal(fs.readFileSync(path.join(data, 'memory.json'), 'utf8'), '{"v":1}');
  assert.ok(backup.endsWith('-before-restore'));
  assert.throws(() => b.restore('nope'));
});

test('skills.consolidate archives useless/failing skills, never builtins', () => {
  const dir = tmp();
  const s = new Skills(dir);
  s.save('never_works', 'x', {}, 'return 1;');
  s.record('never_works', false);
  s.record('never_works', false);
  s.save('good_one', 'y', {}, 'return 1;');
  s.record('good_one', true);
  for (let i = 0; i < 3; i++) s.record('collect_logs', false); // builtin
  const archived = s.consolidate(25);
  assert.deepEqual(archived, ['never_works']);
  assert.ok(!s.has('never_works') && s.has('good_one') && s.has('collect_logs'));
  assert.ok(fs.existsSync(path.join(dir, 'skills', 'archive', 'never_works.js')));
  // over capacity: lowest score goes first
  s.save('meh', 'z', {}, 'return 1;');
  s.record('meh', true);
  s.record('meh', false);
  assert.deepEqual(s.consolidate(1), ['meh']);
});

test('builtin skills cannot be overwritten and are repaired on load', () => {
  const dir = tmp();
  const s = new Skills(dir);
  assert.throws(() => s.save('collect_logs', 'bad', {}, 'return 0;'), /builtin/);
  // simulate an older version that overwrote a builtin
  const idx = JSON.parse(fs.readFileSync(path.join(dir, 'skills', 'index.json'), 'utf8'));
  idx.collect_logs.builtin = false;
  fs.writeFileSync(path.join(dir, 'skills', 'index.json'), JSON.stringify(idx));
  fs.writeFileSync(path.join(dir, 'skills', 'collect_logs.js'), 'return 0;');
  const s2 = new Skills(dir);
  assert.ok(s2.index.collect_logs.builtin);
  assert.match(s2.code('collect_logs'), /api\.gather\('log'/);
});

test('primitive actions run one at a time even if called in parallel', async () => {
  const { createApi } = await import('../src/actions.js');
  let active = 0;
  let maxActive = 0;
  const bot = {
    registry: {},
    entity: { position: { floored: () => ({}) } },
    pathfinder: {
      goto: async () => {
        active++;
        maxActive = Math.max(maxActive, active);
        await new Promise((r) => setTimeout(r, 10));
        active--;
      },
    },
  };
  const api = createApi(bot, { aborted: false });
  await Promise.all([api.goTo(1, 2, 3), api.goTo(4, 5, 6), api.goTo(7, 8, 9)]);
  assert.equal(maxActive, 1);
});

test('saved skill names pass the API check and must be awaited', () => {
  const names = ['gather', 'useSkill', 'collect_logs'];
  assert.doesNotThrow(() => checkCode('await api.collect_logs({count: 3});', names));
  assert.throws(() => checkCode('api.collect_logs({count: 3});', names), /missing await/);
  assert.throws(() => checkCode('await api.made_up_skill();', names), /does not exist/);
});

test('events: long lines cut on console, repeats collapsed, full text in bot.log', async () => {
  const { Events } = await import('../src/events.js');
  const dir = tmp();
  const ev = new Events({ dataDir: dir, maxChars: 30, clearEvery: 0 });
  const out = [];
  const orig = console.log;
  console.log = (x) => out.push(x);
  try {
    ev.log('x'.repeat(100));
    ev.log('same');
    ev.log('same');
    ev.log('same');
    ev.log('next');
  } finally {
    console.log = orig;
  }
  assert.ok(out[0].endsWith('…') && out[0].length <= 31);
  assert.equal(out.filter((l) => l.includes('same')).length, 1);
  assert.ok(out.some((l) => l.includes('2번 더 반복')));
  const file = fs.readFileSync(path.join(dir, 'bot.log'), 'utf8');
  assert.ok(file.includes('x'.repeat(100)));
  assert.equal(file.split('same').length - 1, 3);
});

test('new body tools: nearbyMobs, placeAt, digAt, equip, block', async () => {
  const { createApi } = await import('../src/actions.js');
  const { Vec3 } = await import('vec3');
  const placed = [];
  const dug = [];
  const equipped = [];
  let shieldUp = 0;
  const blocks = new Map(); // "x,y,z" -> block; default air above y=63, stone at/below
  const blockAt = (p) => blocks.get(`${p.x},${p.y},${p.z}`) ?? (p.y <= 63 ? { name: 'stone', boundingBox: 'block', position: p, diggable: true } : { name: 'air', boundingBox: 'empty', position: p });
  const me = { position: new Vec3(0.5, 64, 0.5) };
  const zombie = { name: 'zombie', type: 'mob', position: new Vec3(5, 64, 0) };
  const cow = { name: 'cow', type: 'mob', position: new Vec3(2, 64, 0) };
  const bot = {
    registry: { items: {} },
    entity: me,
    entities: { 1: me, 2: zombie, 3: cow },
    blockAt,
    inventory: { items: () => [{ name: 'dirt', type: 1 }, { name: 'shield', type: 2 }], slots: {} },
    equip: async (item, dest) => {
      equipped.push([item.name, dest]);
      if (dest === 'off-hand') bot.inventory.slots[45] = item;
    },
    placeBlock: async (ref, face) => placed.push([ref.position.toString(), face.toString()]),
    dig: async (b) => dug.push(b.name),
    activateItem: () => shieldUp++,
    deactivateItem: () => shieldUp--,
    pathfinder: { goto: async () => {} },
  };
  const api = createApi(bot, { aborted: false });

  const mobs = api.nearbyMobs();
  assert.deepEqual(mobs.map((m) => m.name), ['cow', 'zombie']);
  assert.equal(mobs[1].hostile, true);
  assert.equal(mobs[1].x, 5);

  await api.placeAt(1, 64, 0, 'dirt'); // ground below is stone -> attach on top face
  assert.deepEqual(placed[0], [new Vec3(1, 63, 0).toString(), new Vec3(0, 1, 0).toString()]);
  await assert.rejects(api.placeAt(0, 64, 0, 'dirt'), /inside yourself/);
  await assert.rejects(api.placeAt(1, 64, 0, 'diamond_block'), /no diamond_block/);

  assert.equal(await api.digAt(0, 63, 0), 'stone');
  await assert.rejects(api.digAt(0, 70, 0), /nothing to dig/);

  await assert.rejects(api.block(10), /no shield in off-hand/);
  await api.equip('shield', 'off-hand');
  assert.deepEqual(equipped.at(-1), ['shield', 'off-hand']);
  await api.block(10);
  assert.equal(shieldUp, 0); // raised and lowered again
  await assert.rejects(api.equip('dirt', 'hat'), /unknown slot/);
});

test('skills.closest maps made-up names to existing skills', () => {
  const s = new Skills(tmp());
  assert.equal(s.closest('collect_logs_v2_fixed'), 'collect_logs');
  assert.equal(s.closest('collect_logs_v2'), 'collect_logs');
  assert.equal(s.closest('explore_area_safely'), 'explore_area');
  assert.equal(s.closest('eat_some_food'), 'eat_food');
  assert.equal(s.closest('tame_a_wolf'), null);
});

test('goto retries once when a stale stop cancels the first move', async () => {
  const { createApi } = await import('../src/actions.js');
  let calls = 0;
  const bot = {
    registry: {},
    entity: { position: { floored: () => ({}) } },
    pathfinder: {
      goto: async () => {
        calls++;
        if (calls === 1) {
          const e = new Error('Path was stopped');
          e.name = 'PathStopped';
          throw e;
        }
      },
    },
  };
  const api = createApi(bot, { aborted: false });
  await api.goTo(1, 2, 3);
  assert.equal(calls, 2);
  // a real failure (NoPath) is not retried
  calls = 0;
  bot.pathfinder.goto = async () => {
    calls++;
    const e = new Error('No path');
    e.name = 'NoPath';
    throw e;
  };
  await assert.rejects(api.goTo(1, 2, 3), /No path/);
  assert.equal(calls, 1);
});

test('craft error explains the missing ingredients with real 26.1 recipes', async () => {
  const { createApi } = await import('../src/actions.js');
  const { createRequire } = await import('node:module');
  const require = createRequire(import.meta.url);
  const reg = require('prismarine-registry')('26.1');
  const Recipe = require('prismarine-recipe')(reg).Recipe;
  const inv = [{ name: 'birch_log', count: 3, type: reg.itemsByName.birch_log.id }];
  const bot = {
    registry: reg,
    entity: { position: { floored: () => ({}) } },
    inventory: { items: () => inv },
    recipesFor: () => [],
    recipesAll: (id, meta, table) => Recipe.find(id, meta).filter((r) => !r.requiresTable || table),
    findBlock: () => null,
    pathfinder: { goto: async () => {} },
  };
  const ctx = { aborted: false };
  const api = createApi(bot, ctx);
  await assert.rejects(api.craft('crafting_table'), (e) => {
    assert.match(e.message, /birch_planks x4 \(have 0\)/);
    assert.match(e.message, /api\.craft\('birch_planks'\)/);
    return true;
  });
  await assert.rejects(api.craft('wooden_pickaxe'), /needs a crafting_table PLACED/);
  assert.equal(ctx.errors.length, 2); // swallowed-or-not, every api error is recorded
});

test('knowledge: plans from real 26.1 game data', async () => {
  const { plan, minTool, recipeInfo, stepToAction, knowledgeText } = await import('../src/knowledge.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');

  // tools: easiest tool of the needed level
  assert.equal(minTool(reg, 'stone'), 'wooden_pickaxe');
  assert.equal(minTool(reg, 'iron_ore'), 'stone_pickaxe'); // not copper (needs smelting)
  assert.equal(minTool(reg, 'diamond_ore'), 'iron_pickaxe');
  assert.equal(minTool(reg, 'oak_log'), null);

  // recipes prefer the wood we hold
  assert.deepEqual(recipeInfo(reg, 'crafting_table', { birch_log: 2 }).ingredients, { birch_planks: 4 });

  // empty hands -> wooden pickaxe: logs first, table placed before the pickaxe
  const wp = plan(reg, {}, 'wooden_pickaxe', 1);
  assert.equal(wp[0].do, 'gather');
  assert.deepEqual(stepToAction(wp[0]), { skill: 'collect_logs', args: { count: 10 } }); // a stack, not the bare minimum (3)
  const placeIdx = wp.findIndex((s) => s.do === 'place' && s.block === 'crafting_table');
  const pickIdx = wp.findIndex((s) => s.do === 'craft' && s.item === 'wooden_pickaxe');
  assert.ok(placeIdx >= 0 && placeIdx < pickIdx);

  // stone pickaxe uses cobblestone from stone, not cobbled_deepslate
  const sp = plan(reg, { wooden_pickaxe: 1, oak_planks: 2 }, 'stone_pickaxe', 1);
  assert.ok(sp.some((s) => s.do === 'gather' && s.block === 'stone'));
  assert.ok(!sp.some((s) => s.do === 'unknown'));

  // iron ingot: mine iron_ore, build+place furnace, smelt
  const ii = plan(reg, { stone_pickaxe: 1, cobblestone: 8, crafting_table: 1 }, 'iron_ingot', 3);
  assert.deepEqual(stepToAction(ii[0]), { skill: 'mine_block', args: { block: 'iron_ore', count: 3 } });
  assert.ok(ii.some((s) => s.do === 'place' && s.block === 'furnace'));
  assert.equal(ii.at(-1).do, 'smelt');

  // diamond from a stone pickaxe: full chain, nothing unknown, ends with mining diamond_ore
  const di = plan(reg, { stone_pickaxe: 1 }, 'diamond', 1);
  assert.ok(!di.some((s) => s.do === 'unknown'));
  assert.equal(di.at(-1).block, 'diamond_ore');

  // already have it -> empty plan
  assert.deepEqual(plan(reg, { furnace: 1 }, 'furnace', 1), []);
  assert.match(knowledgeText(reg), /diamond_ore=iron_pickaxe/);
});

test('ore matcher also accepts the deepslate variant; builtin seeds include mine_block/smelt_item', async () => {
  const s = new Skills(tmp());
  assert.ok(s.has('mine_block') && s.has('smelt_item'));
  assert.ok(Skills.isBuiltin('mine_block'));
});

test('gather matcher: iron_ore also matches deepslate_iron_ore', async () => {
  const { createApi } = await import('../src/actions.js');
  let matching;
  const bot = { registry: {}, entity: {}, findBlocks: (o) => ((matching = o.matching), []) };
  createApi(bot, { aborted: false }).countBlocks('iron_ore');
  assert.ok(matching({ name: 'iron_ore' }) && matching({ name: 'deepslate_iron_ore' }));
  assert.ok(!matching({ name: 'gold_ore' }));
});

// ---- tiny simulated world for movement tools ----
async function fakeWorld({ solidBelow = 64, overrides = {}, start = [0.5, 64, 0.5], items = [] } = {}) {
  const { Vec3 } = await import('vec3');
  const blocks = new Map(Object.entries(overrides));
  const key = (p) => `${p.x},${p.y},${p.z}`;
  const blockAt = (p) => {
    p = new Vec3(Math.floor(p.x), Math.floor(p.y), Math.floor(p.z));
    const name = blocks.get(key(p)) ?? (p.y < solidBelow ? 'stone' : 'air');
    const open = name === 'air' || name === 'cave_air' || name === 'water' || name.includes('lava');
    return { name, position: p, boundingBox: open ? 'empty' : 'block', diggable: name !== 'bedrock', material: 'mineable/pickaxe' };
  };
  const me = { position: new Vec3(...start) };
  const fall = () => {
    while (blockAt(me.position.offset(0, -1, 0)).boundingBox === 'empty' && me.position.y > -64) me.position.y -= 1;
  };
  const bot = {
    registry: { items: {}, blocksByName: { cave_air: { id: 999 } } },
    entity: me,
    entities: {},
    blockAt,
    inventory: { items: () => items, slots: {} },
    equip: async () => {},
    dig: async (b) => {
      blocks.set(key(b.position), 'air');
      fall();
    },
    placeBlock: async (ref, face) => blocks.set(key(ref.position.plus(face)), 'cobblestone'),
    pathfinder: {
      goto: async (g) => {
        me.position = new Vec3(g.x + 0.5, g.y, g.z + 0.5);
        fall();
      },
    },
    findBlocks: () => [],
  };
  return { bot, blocks, Vec3 };
}

test('descend: staircase down to target y, stops at lava', async () => {
  const { createApi } = await import('../src/actions.js');
  const { bot } = await fakeWorld();
  const y = await createApi(bot, { aborted: false }).descend(58);
  assert.ok(y <= 58, `reached y=${y}`);

  // lava all around below -> refuses to walk into it
  const lava = {};
  for (let x = -3; x <= 3; x++) for (let z = -3; z <= 3; z++) lava[`${x},61,${z}`] = 'lava';
  const w2 = await fakeWorld({ overrides: lava });
  await assert.rejects(createApi(w2.bot, { aborted: false }).descend(50), /lava/);
});

test('shelter: digs 3 down, closes the roof, second call is a no-op', async () => {
  const { createApi } = await import('../src/actions.js');
  const { bot, blocks } = await fakeWorld({ items: [{ name: 'cobblestone', type: 1 }] });
  const api = createApi(bot, { aborted: false });
  const pos = await api.shelter();
  assert.equal(pos.y, 61);
  assert.equal(blocks.get('0,63,0'), 'cobblestone'); // roof above the head
  assert.equal(await api.shelter(), 'already sheltered');

  // no ground (standing over a cave) -> refuses
  const w2 = await fakeWorld({ overrides: { '0,62,0': 'cave_air' }, items: [{ name: 'dirt', type: 1 }] });
  await assert.rejects(createApi(w2.bot, { aborted: false }).shelter(), /cannot dig a shelter/);
});

test('exploreCave walks to cave air with a floor; ore hint points to the right depth', async () => {
  const { createApi } = await import('../src/actions.js');
  const { oreHint } = await import('../src/knowledge.js');
  const { bot, Vec3 } = await fakeWorld({ overrides: { '10,40,0': 'cave_air' } });
  bot.findBlocks = () => [new Vec3(10, 40, 0)];
  const at = await createApi(bot, { aborted: false }).exploreCave();
  assert.deepEqual(at, { x: 10, y: 40, z: 0 });
  bot.findBlocks = () => [];
  await assert.rejects(createApi(bot, { aborted: false }).exploreCave(), /no cave nearby/);
  assert.match(oreHint('diamond_ore', 70), /descend_mine \{y: -58\}/);
  assert.match(oreHint('iron_ore', 20), /explore/);
});

test('self-chosen goals: pick, keep, complete, and give up', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Journal } = await import('../src/journal.js');
  const dir = tmp();
  const bot = { registry: { itemsByName: { iron_chestplate: {} } } };
  let asked = 0;
  const llm = { ask: async () => (asked++, '{"goal":"철 갑옷 만들기","item":"iron_chestplate","count":1}') };
  const memory = new Memory(dir);
  const goals = new Goals({ bot, llm, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 2 , netherPrep: false } });
  const base = { iron_pickaxe: 1 }; // fixed tool path done -> free goals
  const obs = { inv: base, text: '상태' };

  const g1 = await goals.current(obs);
  assert.equal(g1.text, '철 갑옷 만들기');
  assert.deepEqual(g1.target, { item: 'iron_chestplate', count: 1 });
  await goals.current(obs); // kept, no new question
  assert.equal(asked, 1);
  await goals.current({ ...obs, inv: { ...base, iron_chestplate: 1 } }); // done -> asks for a new goal
  assert.equal(asked, 2);
  assert.equal(memory.data.goalHistory.at(-1).result, '달성');
  await goals.current(obs);
  await goals.current(obs);
  await goals.current(obs); // over freeGoalMaxSteps -> dropped, new goal
  assert.equal(memory.data.goalHistory.at(-1).result, '포기');
  // unknown item and no candidate known to this tiny registry -> a goal without a target, no crash
  llm.ask = async () => '{"goal":"집 짓기","item":"house","count":1}';
  memory.data.freeGoal = null;
  assert.equal((await goals.current(obs)).target, null);
});

test('free goals: no repeating what we already own (incl. worn armor) or just did', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Journal } = await import('../src/journal.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const memory = new Memory(dir);
  const slots = {};
  const bot = { registry: reg, inventory: { slots } };
  let reply = '{"goal":"철 도끼 만들기","item":"iron_axe","count":1}';
  const prompts = [];
  const llm = { ask: async (t, sys, user) => (prompts.push(user), reply) };
  const goals = new Goals({ bot, llm, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 80 , netherPrep: false } });
  const inv = { iron_pickaxe: 1, iron_axe: 1 };

  const g = await goals.current({ inv, text: '' });
  assert.equal(g.target.item, 'shield'); // already has an iron axe -> next sensible goal
  assert.match(prompts[0], /추천 후보\(아직 없는 것\): shield x1/);

  // worn armor counts as owned: helmet on the head -> not suggested / not a goal
  slots[5] = { name: 'iron_helmet', count: 1 };
  memory.data.freeGoal = null;
  reply = '{"goal":"투구","item":"iron_helmet","count":1}';
  const g2 = await goals.current({ inv: { ...inv, shield: 1 }, text: '' });
  assert.notEqual(g2.target.item, 'iron_helmet');
  assert.doesNotMatch(prompts.at(-1), /iron_helmet x1/);

  // a goal that was just dropped is not picked again right away
  memory.data.freeGoal = null;
  memory.data.goalHistory = [{ goal: '흉갑', item: 'iron_chestplate', result: '포기' }];
  reply = '{"goal":"흉갑","item":"iron_chestplate","count":1}';
  const g3 = await goals.current({ inv, text: '' });
  assert.notEqual(g3.target.item, 'iron_chestplate');

  // a fresh, sensible pick by the model is kept as is
  memory.data.freeGoal = null;
  reply = '{"goal":"다이아 찾기","item":"diamond","count":3}';
  const g4 = await goals.current({ inv, text: '' });
  assert.deepEqual(g4.target, { item: 'diamond', count: 3 });
});

test('reading the goal (advance:false) neither spends a turn nor asks the model', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Journal } = await import('../src/journal.js');
  const dir = tmp();
  let asked = 0;
  const llm = { ask: async () => (asked++, '{"goal":"침대 만들기","item":"white_bed","count":1}') };
  const memory = new Memory(dir);
  const goals = new Goals({ bot: { registry: { itemsByName: { white_bed: {} } } }, llm, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 80 , netherPrep: false } });
  const obs = { inv: { iron_pickaxe: 1 }, text: '' };
  const g0 = await goals.current(obs, { advance: false }); // no goal yet: no LLM call
  assert.equal(asked, 0);
  assert.equal(g0.id, 'free');
  await goals.current(obs); // a real turn picks one
  const steps = memory.data.freeGoal.steps;
  for (let i = 0; i < 5; i++) await goals.current(obs, { advance: false });
  assert.equal(memory.data.freeGoal.steps, steps);
  assert.equal(asked, 1);
});

test('writeSkill: a reply that fails before running never reuses an older run\'s logs', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const dir = tmp();
  const bot = Object.assign(new EventEmitter(), { registry: {}, inventory: { items: () => [] } });
  const sent = [];
  const llm = { ask: async (tier, sys, msgs) => (sent.push(msgs.map((m) => m.content)), 'no NAME here') };
  const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b') } });
  const out = await agent.writeSkill('나무 캐기', { text: '' }, { text: '' }, 2);
  assert.match(out, /2번 실패/);
  const feedback = sent[1].at(-1);
  assert.match(feedback, /실행하기 전에 실패/);
  assert.doesNotMatch(feedback, /api\.log 출력/);
});

test('bed: planner hunts sheep for wool instead of looping through dye recipes', async () => {
  const { plan, stepToAction } = await import('../src/knowledge.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const p = plan(reg, { stone_pickaxe: 1 }, 'white_bed', 1);
  assert.ok(p.length <= 8, `plan has ${p.length} steps`);
  assert.ok(!p.some((s) => s.do === 'unknown'));
  assert.deepEqual(stepToAction(p[0]), { skill: 'hunt_animal', args: { mob: 'sheep', count: 3 } });
  assert.equal(p.at(-1).item, 'white_bed');
  // cooked food chain: cow -> furnace
  const food = plan(reg, {}, 'cooked_beef', 1);
  assert.ok(food.some((s) => s.do === 'hunt' && s.mob === 'cow') && food.at(-1).do === 'smelt');
});

test('sleepInBed: places the bed from inventory, refuses in daytime, sleeps at night', async () => {
  const { createApi } = await import('../src/actions.js');
  const { bot, blocks, Vec3 } = await fakeWorld({ items: [{ name: 'white_bed', type: 5 }] });
  bot.placeBlock = async (ref, face) => blocks.set(`${ref.position.x + face.x},${ref.position.y + face.y},${ref.position.z + face.z}`, 'white_bed');
  bot.lookAt = async () => {};
  bot.findBlock = ({ matching }) => {
    for (const [k, name] of blocks) if (matching({ name })) return { name, position: new Vec3(...k.split(',').map(Number)) };
    return null;
  };
  bot.time = { timeOfDay: 6000 };
  const api = createApi(bot, { aborted: false });
  await assert.rejects(api.sleepInBed(), /only sleep at night/);
  assert.ok([...blocks.values()].includes('white_bed')); // bed got placed anyway, ready for tonight

  bot.time = { timeOfDay: 18000 };
  let slept = false;
  bot.sleep = async () => {
    slept = true;
    bot.isSleeping = true;
    setTimeout(() => (bot.isSleeping = false), 30); // morning
  };
  const r = await api.sleepInBed();
  assert.ok(slept && r.slept && !r.stillSleeping);
});

test('attack: errors when the mob is not around, walks onto the kill spot for drops', async () => {
  const { createApi } = await import('../src/actions.js');
  const { bot, Vec3 } = await fakeWorld();
  bot.nearestEntity = () => null;
  await assert.rejects(createApi(bot, { aborted: false }).attack('sheep'), /no sheep within 32/);

  const sheep = { name: 'sheep', height: 1.3, position: new Vec3(2, 64, 0) };
  let alive = true;
  bot.nearestEntity = (f) => (alive && f(sheep) ? sheep : null);
  bot.lookAt = async () => {};
  bot.attack = () => (alive = false);
  const gotos = [];
  const orig = bot.pathfinder.goto;
  bot.pathfinder.goto = async (g) => (gotos.push([g.x, g.y, g.z]), orig(g));
  assert.equal(await createApi(bot, { aborted: false }).attack('sheep'), true);
  assert.deepEqual(gotos.at(-1), [2, 64, 0]);
});

test('one full decision turn: observe -> plan -> model picks a skill -> run -> journal', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const pos = new Vec3(0.5, 64, 0.5);
  const bot = Object.assign(new EventEmitter(), {
    registry: reg,
    entity: { position: pos },
    entities: {},
    health: 20,
    food: 20,
    time: { timeOfDay: 1000 },
    inventory: { items: () => [] },
    findBlocks: () => [],
    findBlock: () => null,
    blockAt: () => null,
    nearestEntity: () => null,
    pathfinder: { setGoal() {}, goto: async () => {} },
    clearControlStates() {},
  });
  const prompts = [];
  const llm = {
    budgetLeft: () => true,
    spentUsd: 0,
    ask: async (tier, sys, user) => (prompts.push(user), '{"thought":"원목부터","skill":"collect_logs","args":{"count":1}}'),
  };
  const journal = new Journal(dir);
  const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal, config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 5000, freeGoalMaxSteps: 80, autopilot: false } });
  await agent.step();
  assert.match(prompts[0], /추천 다음 행동: \{"skill":"collect_logs"/); // planner reached the prompt
  assert.equal(agent.lastAction, 'collect_logs({"count":1})');
  assert.match(agent.lastResult, /^실패: no log within 48 blocks/); // ran for real, nothing around
  assert.equal(journal.entries.at(-1).type, 'skill_fail');
});

test('craft only asks mineflayer for as many crafts as the ingredients allow', async () => {
  const { createApi } = await import('../src/actions.js');
  const inv = [{ name: 'oak_log', type: 10, count: 2 }];
  let asked = null;
  const logs = [];
  const bot = {
    registry: { itemsByName: { oak_planks: { id: 20 } }, items: {} },
    entity: { position: { floored: () => ({}) } },
    inventory: { items: () => inv },
    recipesFor: () => [{ delta: [{ id: 10, count: -1 }, { id: 20, count: 4 }], requiresTable: false }],
    craft: async (r, n) => {
      asked = n;
      inv[0].count -= n;
      inv.push({ name: 'oak_planks', type: 20, count: 4 * n });
    },
  };
  const api = createApi(bot, { aborted: false }, (m) => logs.push(m));
  assert.equal(await api.craft('oak_planks', 4), 8); // 2 logs -> only 2 crafts
  assert.equal(asked, 2);
  assert.match(logs[0], /asked for 4 crafts, ingredients only allow 2/);

  bot.craft = async () => {
    throw new Error('Error: Event updateSlot:0 did not fire within timeout of 20000ms');
  };
  inv[0].count = 1;
  await assert.rejects(api.craft('oak_planks', 1), /got stuck \(server did not answer\)/);
});

test('place clears leaf litter / grass in the target cell before placing', async () => {
  const { createApi } = await import('../src/actions.js');
  const { Vec3 } = await import('vec3');
  const cells = new Map([['1,64,0', 'leaf_litter']]);
  const order = [];
  const blockAt = (p) => {
    const name = cells.get(`${p.x},${p.y},${p.z}`) ?? (p.y < 64 ? 'grass_block' : 'air');
    const open = name !== 'grass_block';
    return { name, position: p, boundingBox: open ? 'empty' : 'block' };
  };
  const bot = {
    registry: {},
    entity: { position: new Vec3(0.5, 64, 0.5) },
    blockAt,
    inventory: { items: () => [{ name: 'furnace', type: 1 }] },
    equip: async () => {},
    dig: async (b) => {
      order.push(`dig ${b.name}`);
      cells.delete(`${b.position.x},${b.position.y},${b.position.z}`);
    },
    placeBlock: async (ref, face) => {
      const t = ref.position.plus(face);
      order.push(`place at ${t.x},${t.y},${t.z} (was ${blockAt(t).name})`);
    },
  };
  await createApi(bot, { aborted: false }).place('furnace');
  assert.deepEqual(order, ['dig leaf_litter', 'place at 1,64,0 (was air)']);
});

test('place in a tight spot: dig a spot into the wall; if walls cannot be dug, walk a few blocks', async () => {
  const { createApi } = await import('../src/actions.js');
  const wall = async (name) => {
    const w = await fakeWorld({ items: [{ name: 'crafting_table', type: 1 }] });
    for (const [x, z] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]]) w.blocks.set(`${x},64,${z}`, name);
    let placedAt = null;
    w.bot.placeBlock = async (ref, face) => (placedAt = ref.position.plus(face));
    const t = await createApi(w.bot, { aborted: false }).place('crafting_table');
    return { t, placedAt, w };
  };
  // tunnel walls (stone): dig the cell next to us and place there - no wandering
  const a = await wall('stone');
  assert.ok(a.placedAt.equals(a.t));
  assert.equal(Math.abs(a.t.x) + Math.abs(a.t.z), 1);
  // walls that cannot be dug: walk to an open spot nearby
  const b = await wall('bedrock');
  assert.ok(b.placedAt.equals(b.t));
  assert.ok(Math.abs(b.t.x) + Math.abs(b.t.z) >= 2);
});

test('craft error for furnace items points to smelting', async () => {
  const { createApi } = await import('../src/actions.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const bot = { registry: reg, entity: {}, inventory: { items: () => [] }, recipesFor: () => [], findBlock: () => null };
  await assert.rejects(createApi(bot, { aborted: false }).craft('iron_ingot'), /SMELTED from raw_iron .*smelt_item/);
});

test('skill list shows builtins first, then learned skills with their record', () => {
  const s = new Skills(tmp());
  s.save('go_to_logs_v2', '원목으로 가기', {}, 'return 1;');
  const text = s.describe();
  const builtinAt = text.indexOf('[기본 스킬');
  const learnedAt = text.indexOf('[직접 배운 스킬]');
  assert.ok(builtinAt === 0 && learnedAt > text.indexOf('- collect_logs'));
  assert.ok(text.indexOf('- go_to_logs_v2') > learnedAt);
  assert.match(text, /go_to_logs_v2.*\[성공 0\/실패 0\]/);
  assert.doesNotMatch(text.split('[직접 배운 스킬]')[0], /\[성공/); // builtins show no stats
});

test('a learned skill that fails 5 times in a row is archived on the spot', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { Vec3 } = await import('vec3');
  const dir = tmp();
  const bot = Object.assign(new EventEmitter(), {
    registry: {},
    entity: { position: new Vec3(0, 64, 0) },
    entities: {},
    food: 20,
    inventory: { items: () => [] },
    pathfinder: { setGoal() {} },
    clearControlStates() {},
  });
  const skills = new Skills(dir);
  skills.save('craft_item_with_table', 'x', {}, 'return 1;'); // never does anything
  skills.record('craft_item_with_table', true); // old loose "success" from before
  const agent = new Agent({ bot, llm: {}, skills, memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 1000 } });
  for (let i = 0; i < 4; i++) await agent.useSkill('craft_item_with_table', {});
  assert.ok(skills.has('craft_item_with_table'));
  await agent.useSkill('craft_item_with_table', {});
  assert.ok(!skills.has('craft_item_with_table'));
  assert.ok(fs.existsSync(path.join(dir, 'skills', 'archive', 'craft_item_with_table.js')));
  // builtins are never archived, however often they fail
  for (let i = 0; i < 6; i++) await agent.useSkill('eat_food', {});
  assert.ok(skills.has('eat_food'));
});

test('builtin skill updates (description/code) reach an existing install, stats are kept', () => {
  const dir = tmp();
  const s = new Skills(dir);
  s.record('night_shelter', true);
  const idxFile = path.join(dir, 'skills', 'index.json');
  const idx = JSON.parse(fs.readFileSync(idxFile, 'utf8'));
  idx.night_shelter.description = '옛날 설명';
  fs.writeFileSync(idxFile, JSON.stringify(idx));
  fs.writeFileSync(path.join(dir, 'skills', 'night_shelter.js'), 'return "old";');
  const s2 = new Skills(dir);
  assert.match(s2.index.night_shelter.description, /위급할 때/);
  assert.match(s2.code('night_shelter'), /api\.shelter/);
  assert.equal(s2.index.night_shelter.uses, 1);
});

test('decision prompt lets the bot work at night', async () => {
  const { DECISION_SYSTEM, REFLECT_SYSTEM } = await import('../src/prompts.js');
  assert.match(DECISION_SYSTEM, /밤에도 낮과 똑같이 지금 목표를 계속/);
  assert.doesNotMatch(DECISION_SYSTEM, /아침까지 쉰다/);
  assert.doesNotMatch(REFLECT_SYSTEM, /밤에는 .*대기/);
});

test('pointless skill names: builtin copies and check-only skills are refused without trying', async () => {
  assert.match(Skills.pointlessName('smelt_item_v2'), /copy of the builtin skill "smelt_item"/);
  assert.match(Skills.pointlessName('collect_logs_fixed'), /"collect_logs"/);
  assert.match(Skills.pointlessName('check_furnace_and_materials'), /only checks something/);
  assert.equal(Skills.pointlessName('build_iron_armor'), null);
  assert.equal(Skills.pointlessName('collect_logs'), null); // the builtin itself is handled elsewhere

  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const dir = tmp();
  let calls = 0;
  const llm = { ask: async () => (calls++, 'NAME: smelt_item_v2\nDESCRIPTION: x\nARGS: {}\nCODE:\n```js\nreturn 1;\n```') };
  const bot = Object.assign(new EventEmitter(), { registry: {}, inventory: { items: () => [] } });
  const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b') } });
  const out = await agent.writeSkill('굽기 고치기', { text: '' }, { text: '' });
  assert.match(out, /^스킬 작성 안 함: .*smelt_item/);
  assert.equal(calls, 1); // stopped after the first reply instead of 3 attempts
});

test('unknown item names get real suggestions', async () => {
  const { similarItems } = await import('../src/knowledge.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  assert.ok(similarItems(reg, 'iron_chest_plate').includes('iron_chestplate'));
  assert.ok(similarItems(reg, 'iron_gardener').some((n) => n.startsWith('iron_')));
  const { createApi } = await import('../src/actions.js');
  const api = createApi({ registry: reg, entity: {}, inventory: { items: () => [] } }, { aborted: false });
  await assert.rejects(api.craft('iron_chest_plate'), /did you mean: .*iron_chestplate/);
});

test('smelt: clears leftovers, stops with a reason when the furnace stalls', async () => {
  const { createApi } = await import('../src/actions.js');
  const slots = { input: { type: 99 }, fuel: null, output: { type: 7, count: 2 } };
  const taken = [];
  const furnace = {
    inputItem: () => slots.input,
    fuelItem: () => slots.fuel,
    outputItem: () => slots.output,
    takeOutput: async () => (taken.push('output'), (slots.output = null), { count: 0 }),
    takeInput: async () => (taken.push('input'), (slots.input = null)),
    takeFuel: async () => (slots.fuel = null),
    putFuel: async () => {},
    putInput: async () => {},
    close() {},
  };
  const bot = {
    registry: { blocksByName: { furnace: { id: 1 } } },
    entity: { position: { floored: () => ({}) } },
    findBlock: () => ({ position: { x: 0, y: 64, z: 0 } }),
    inventory: { items: () => [{ name: 'raw_iron', type: 5, count: 1 }, { name: 'coal', type: 6, count: 1 }] },
    pathfinder: { goto: async () => {} },
    openFurnace: async () => furnace,
  };
  const realNow = Date.now;
  let t = realNow();
  Date.now = () => (t += 4000); // time flies: each poll looks like 4s later
  try {
    await assert.rejects(createApi(bot, { aborted: false }).smelt('raw_iron', 1, 'coal'), /furnace stopped smelting after 0\/1/);
  } finally {
    Date.now = realNow;
  }
  assert.deepEqual(taken, ['output', 'input']); // leftovers cleared before putting ours in
  await assert.rejects(createApi(bot, { aborted: false }).smelt('raw_iron', 3, 'coal'), /need 3 raw_iron to smelt \(have 1\)/);
});

test('smelt: a furnace that never opens fails fast with a reason (not the 120s skill timeout)', async () => {
  const { createApi } = await import('../src/actions.js');
  const bot = {
    registry: { blocksByName: { furnace: { id: 1 } } },
    entity: { position: { floored: () => ({}) } },
    findBlock: () => ({ position: { x: 0, y: 64, z: 0 } }),
    inventory: { items: () => [{ name: 'raw_iron', type: 5, count: 1 }, { name: 'coal', type: 6, count: 1 }] },
    pathfinder: { goto: async () => {} },
    openFurnace: () => new Promise(() => {}), // never opens
  };
  const realSetTimeout = globalThis.setTimeout;
  globalThis.setTimeout = (fn, ms, ...a) => realSetTimeout(fn, Math.min(ms, 5), ...a); // speed up timers
  try {
    await assert.rejects(createApi(bot, { aborted: false }).smelt('raw_iron', 1, 'coal'), /the furnace did not open/);
  } finally {
    globalThis.setTimeout = realSetTimeout;
  }
});

test('wiki notes: only the ones relevant to the situation, size-limited', async () => {
  const { wikiFor, WIKI_TOPICS } = await import('../src/wiki.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  assert.ok(WIKI_TOPICS.length >= 15);
  const creeper = wikiFor('주변 생물: creeper(적대)@4', reg);
  assert.match(creeper, /크리퍼/);
  assert.doesNotMatch(creeper, /엔더맨/);
  const armor = wikiFor('현재 목표: 철 갑옷 만들기\niron_chestplate', reg);
  assert.match(armor, /iron_chestplate\) 철 8/);
  // words that are in every observation must not pull notes in by themselves
  assert.equal(wikiFor('위치: (0, 64, 0) / 체력 20/20 / 허기 20/20\n인벤토리: {"iron_pickaxe":1,"crafting_table":1}', reg), '');
  const food = wikiFor('허기 4/20\n배고픔', reg);
  assert.match(food, /회복량 좋은 음식\(게임 데이터/);
  assert.match(food, /cooked_beef|cooked_porkchop/);
  assert.equal(wikiFor('아무 관련 없는 말', reg), '');
  const many = wikiFor('creeper skeleton zombie spider enderman lava diamond armor shield bed chest nether enchant food', reg);
  assert.ok(many.split('\n- ').length - 1 <= 3 && many.length < 1100);
});

test('mine_block: asks for a block name, maps drop names to blocks, suggests real blocks', async () => {
  const { createApi } = await import('../src/actions.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  let searched = null;
  const logs = [];
  const bot = { registry: reg, entity: { position: { y: 20 } }, findBlocks: ({ matching }) => ((searched = matching), []) };
  const api = createApi(bot, { aborted: false }, (m) => logs.push(m));
  await assert.rejects(api.gather(undefined, 1), /which block\?/);
  await assert.rejects(api.gather('raw_iron', 1), /no iron_ore within 48/);
  assert.ok(searched({ name: 'deepslate_iron_ore' }));
  assert.match(logs[0], /raw_iron comes from iron_ore/);
  await assert.rejects(api.gather('cobblestone', 1), /no stone within/); // drop name -> mine stone
  await assert.rejects(api.gather('iron', 1), /no iron_ore within/);
  await assert.rejects(api.gather('shiny_rock', 1), /is not a block - did you mean/);
});

test('smelt picks a fuel we actually have when coal is missing', async () => {
  const { createApi } = await import('../src/actions.js');
  let fuelPut = null;
  const furnace = {
    inputItem: () => null,
    fuelItem: () => null,
    outputItem: () => (fuelPut ? { count: 1 } : null),
    takeOutput: async () => ({ count: 1 }),
    putFuel: async (type, m, n) => (fuelPut = [type, n]),
    putInput: async () => {},
    close() {},
  };
  const items = [{ name: 'raw_iron', type: 5, count: 1 }, { name: 'oak_log', type: 7, count: 3 }, { name: 'oak_planks', type: 8, count: 4 }];
  const logs = [];
  const bot = {
    registry: { blocksByName: { furnace: { id: 1 } } },
    entity: { position: { floored: () => ({}) } },
    findBlock: () => ({ position: { x: 0, y: 64, z: 0 } }),
    inventory: { items: () => items },
    pathfinder: { goto: async () => {} },
    openFurnace: async () => furnace,
  };
  const api = createApi(bot, { aborted: false }, (m) => logs.push(m));
  assert.equal(await api.smelt('raw_iron', 1, 'coal'), 1);
  assert.deepEqual(fuelPut, [8, 1]); // planks preferred over logs
  assert.match(logs[0], /using oak_planks as fuel/);
  items.splice(1, 2);
  await assert.rejects(api.smelt('raw_iron', 1), /not enough fuel to smelt 1 .*you have: none/);
});

test('followPlan runs plan steps back to back and stops on done / failure / no progress', async () => {
  const { createApi } = await import('../src/actions.js');
  const inv = [];
  const bot = { registry: {}, entity: {}, inventory: { items: () => inv } };
  const queue = [
    { skill: 'collect_logs', args: { count: 3 } },
    { skill: 'craft_item', args: { item: 'oak_planks', count: 2 } },
    { skill: 'craft_item', args: { item: 'stick', count: 1 } },
  ];
  const ran = [];
  const hooks = {
    planNext: () => queue[0] ?? null,
    useSkill: async (name, args) => {
      ran.push(name);
      queue.shift();
      inv.push({ name: `x${ran.length}`, count: 1, type: ran.length }); // progress
    },
  };
  const logs = [];
  const api = createApi(bot, { aborted: false }, (m) => logs.push(m), hooks);
  const r = await api.followPlan(5);
  assert.deepEqual(ran, ['collect_logs', 'craft_item', 'craft_item']);
  assert.equal(r.done.length, 3); // plan finished before 5 steps
  assert.equal(r.stopped, undefined);

  // a failing later step: keep what was done, report where it stopped
  queue.push({ skill: 'mine_block', args: { block: 'stone' } }, { skill: 'craft_item', args: { item: 'stone_pickaxe' } });
  hooks.useSkill = async (name) => {
    queue.shift();
    if (name === 'craft_item') throw new Error('needs a crafting_table');
    inv.push({ name: 'cobblestone', count: 3, type: 99 });
  };
  const r2 = await api.followPlan(5);
  assert.equal(r2.done.length, 1);
  assert.match(r2.stopped, /step 2 craft_item.*needs a crafting_table/);

  // first step fails -> the whole call fails (so it counts as a failed skill)
  queue.push({ skill: 'craft_item', args: {} });
  await assert.rejects(api.followPlan(3), /step 1 craft_item/);

  // a step that changes nothing stops the loop instead of repeating forever
  queue.push({ skill: 'place_block', args: {} });
  hooks.planNext = () => ({ skill: 'place_block', args: {} });
  hooks.useSkill = async () => {};
  const r3 = await api.followPlan(5);
  assert.equal(r3.done.length, 1);
  assert.match(r3.stopped, /changed nothing/);
});

test('plan text offers follow_plan; nextAction gives the first step', async () => {
  const { Goals } = await import('../src/goals.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const goals = new Goals({ bot: { registry: reg, findBlock: () => null }, llm: {}, memory: {}, journal: {}, events: {}, config: {} });
  const goal = { id: 'wooden_pickaxe', target: { item: 'wooden_pickaxe', count: 1 } };
  assert.match(goals.planText(goal, {}), /"skill":"follow_plan","args":\{"steps":5\}/);
  assert.deepEqual(goals.nextAction(goal, {}), { skill: 'collect_logs', args: { count: 10 } });
  assert.equal(goals.nextAction({ id: 'free', target: null }, {}), null);
  assert.equal(goals.planText({ id: 'logs', target: { item: 'log', count: 4 } }, { oak_log: 5 }), '');
});

test('advancements: join packet gives past progress, later updates and chat lines announce new ones', async () => {
  const { Advancements, ADVANCEMENT_GOALS } = await import('../src/advancements.js');
  const a = new Advancements();
  const announced = [];
  a.onDone((id, title) => announced.push(title));
  const req = (...groups) => ({ requirements: groups });
  a.onPacket({
    reset: true,
    advancementMapping: [
      { key: 'minecraft:adventure/kill_a_mob', value: req(['zombie', 'skeleton', 'creeper']) }, // any one
      { key: 'minecraft:story/obtain_armor', value: req(['iron_helmet', 'iron_chestplate']) },
      { key: 'minecraft:test/and', value: req(['a'], ['b']) }, // both needed
    ],
    progressMapping: [
      { key: 'minecraft:adventure/kill_a_mob', value: [{ criterionIdentifier: 'zombie', criterionProgress: 1700000000000n }] },
      { key: 'minecraft:story/obtain_armor', value: [{ criterionIdentifier: 'iron_helmet' }] }, // not obtained
      { key: 'minecraft:test/and', value: [{ criterionIdentifier: 'a', criterionProgress: 1n }] },
    ],
  });
  assert.ok(a.isDone('minecraft:adventure/kill_a_mob')); // earned before the bot knew about it
  assert.ok(!a.isDone('minecraft:story/obtain_armor'));
  assert.ok(!a.isDone('minecraft:test/and'));
  assert.deepEqual(announced, []); // the join sync is not "new"
  assert.equal(a.next().title, 'Suit Up');

  a.onPacket({ reset: false, progressMapping: [{ key: 'minecraft:story/obtain_armor', value: [{ criterionIdentifier: 'iron_helmet', criterionProgress: 5n }] }] });
  assert.deepEqual(announced, ['Suit Up']);
  assert.equal(a.next().title, 'Husbandry');

  // chat backup (no packet data for it), only for our own bot
  assert.equal(a.onChat('OtherGuy has made the advancement [Husbandry]', 'FreeBot2'), null);
  assert.equal(a.onChat('FreeBot2 has made the advancement [Husbandry]', 'FreeBot2'), 'minecraft:husbandry/root');
  assert.ok(a.isDone('minecraft:husbandry/root'));
  assert.deepEqual(announced, ['Suit Up', 'Husbandry']);
  assert.ok(ADVANCEMENT_GOALS.every((g) => g.id.startsWith('minecraft:')));
});

test('advancement goals: make the item, then do the finishing action, done when the server confirms', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Advancements } = await import('../src/advancements.js');
  const { Journal } = await import('../src/journal.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const memory = new Memory(dir);
  let asked = 0;
  const adv = new Advancements();
  const goals = new Goals({
    bot: { registry: reg, findBlock: () => null, inventory: { slots: {} } },
    llm: { ask: async () => (asked++, '{}') },
    memory,
    journal: new Journal(dir),
    events: { log() {} },
    config: { freeGoalMaxSteps: 80 },
    advancements: adv,
  });
  const inv = { iron_pickaxe: 1, iron_ingot: 5, oak_planks: 4 };
  const g = await goals.current({ inv, text: '' });
  assert.equal(asked, 0); // no model call needed
  assert.match(g.text, /Suit Up/);
  assert.deepEqual(goals.nextAction(g, inv).skill, 'craft_item'); // first make the helmet

  const withHelmet = { ...inv, iron_helmet: 1 };
  const g2 = await goals.current({ inv: withHelmet, text: '' });
  assert.match(g2.text, /Suit Up/); // having it is not enough, must wear it
  assert.deepEqual(goals.nextAction(g2, withHelmet), { skill: 'equip_item', args: { item: 'iron_helmet', slot: 'head' } });

  adv.onChat('Bot has made the advancement [Suit Up]', 'Bot');
  const g3 = await goals.current({ inv: withHelmet, text: '' });
  assert.equal(memory.data.goalHistory.at(-1).result, '달성');
  assert.match(g3.text, /Husbandry/); // on to the next one

  // turned off -> back to the model/candidates
  const g4goals = new Goals({ bot: { registry: reg, inventory: { slots: {} } }, llm: { ask: async () => '{"goal":"x","item":"shield","count":1}' }, memory: new Memory(tmp()), journal: new Journal(tmp()), events: { log() {} }, config: { freeGoalMaxSteps: 80, advancementGoals: false, netherPrep: false }, advancements: new Advancements() });
  assert.equal((await g4goals.current({ inv: { iron_pickaxe: 1 }, text: '' })).target.item, 'shield');
});

test('agent: the bot\'s advancement chat line goes to the journal', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const dir = tmp();
  const bot = Object.assign(new EventEmitter(), { username: 'FreeBot2', registry: {}, _client: new EventEmitter() });
  const journal = new Journal(dir);
  const memory = new Memory(dir);
  new Agent({ bot, llm: {}, skills: new Skills(dir), memory, events: { log() {}, update() {} }, journal, config: { dataDir: dir, brainsDir: path.join(dir, 'b') } });
  bot.emit('messagestr', 'FreeBot2 has made the advancement [Diamonds!]');
  assert.equal(journal.entries.at(-1).type, 'advancement');
  assert.equal(journal.entries.at(-1).title, 'Diamonds!');
  assert.deepEqual(memory.data.advancementsFromChat, ['minecraft:story/mine_diamond']);
  bot._client.emit('advancements', { reset: true, advancementMapping: [], progressMapping: [] }); // no crash
});

test('stuck underground: wood hint says go up, ascend climbs, craft says only the table is missing', async () => {
  const { createApi } = await import('../src/actions.js');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const require = createRequire(import.meta.url);
  const reg = require('prismarine-registry')('26.1');
  const Recipe = require('prismarine-recipe')(reg).Recipe;
  const pos = new Vec3(0, -40, 0);
  const inv = [
    { name: 'cobbled_deepslate', type: reg.itemsByName.cobbled_deepslate.id, count: 64 },
    { name: 'stick', type: reg.itemsByName.stick.id, count: 8 },
  ];
  let goal = null;
  const bot = {
    registry: reg,
    entity: { position: pos },
    inventory: { items: () => inv },
    findBlocks: () => [],
    findBlock: () => null,
    recipesFor: () => [],
    recipesAll: (id, meta, table) => Recipe.find(id, meta).filter((r) => !r.requiresTable || table),
    pathfinder: { goto: async (g) => ((goal = g), (pos.y = g.y)) },
  };
  const api = createApi(bot, { aborted: false });
  await assert.rejects(api.gather('log', 2), /underground \(y=-40\).*go_to_surface/);
  await assert.rejects(api.craft('stone_pickaxe'), /you HAVE all ingredients .*only a crafting_table is missing/);
  assert.equal(await api.ascend(70), 70);
  assert.equal(goal.y, 70);
  assert.equal(await api.ascend(60), 70); // already above
});

test('observation shows tool durability and warns before a tool breaks', async () => {
  const { observe } = await import('../src/observe.js');
  const { Vec3 } = await import('vec3');
  const bot = {
    entity: { position: new Vec3(0, 64, 0) },
    entities: {},
    health: 20,
    food: 20,
    time: { timeOfDay: 1000 },
    findBlocks: () => [],
    inventory: { items: () => [
      { name: 'iron_pickaxe', count: 1, maxDurability: 250, durabilityUsed: 230 },
      { name: 'iron_helmet', count: 1, maxDurability: 165, durabilityUsed: 0 },
      { name: 'cobblestone', count: 5 },
    ] },
  };
  const text = observe(bot).text;
  assert.match(text, /iron_pickaxe 8%\(곧 부서짐/);
  assert.match(text, /iron_helmet 100%/);
  assert.doesNotMatch(text, /cobblestone \d+%/);
});

test('new world: progress is reset, skills and general lessons are kept', async () => {
  const { resetForNewWorld } = await import('../src/new-world.js');
  const dir = tmp();
  const m = new Memory(dir);
  m.data.achieved = ['logs', 'table', 'iron_pickaxe'];
  m.data.freeGoal = { text: 'x' };
  m.data.goalHistory = [{ goal: 'y' }];
  m.data.deaths = 4;
  m.data.lessons = ['죽음 #3: lava (밤, 120,-40,-30)', '용암이 보이면 방향을 바꾼다'];
  const skills = new Skills(dir);
  skills.save('my_skill', 'x', {}, 'return 1;');
  const r = resetForNewWorld(m);
  const m2 = new Memory(dir);
  assert.deepEqual(m2.data.achieved, []);
  assert.equal(m2.data.freeGoal, null);
  assert.equal(m2.data.deaths, 0);
  assert.deepEqual(m2.data.lessons, ['용암이 보이면 방향을 바꾼다']);
  assert.deepEqual(r, { clearedMilestones: 3, droppedLessons: 1, keptLessons: 1 });
  assert.ok(new Skills(dir).has('my_skill'));
});

test('gather prefers a block you can see over a closer one buried in the ground', async () => {
  const { createApi } = await import('../src/actions.js');
  const { Vec3 } = await import('vec3');
  const { bot } = await fakeWorld();
  bot.registry.blocksByName.stone = { id: 1 };
  const buried = new Vec3(0, 60, 0); // 4 blocks below, surrounded by stone
  const visible = new Vec3(6, 63, 0); // top of the ground, air above
  bot.findBlocks = () => [buried, visible];
  const dug = [];
  const dig = bot.dig;
  bot.dig = async (b) => (dug.push(b.position.toString()), dig(b));
  await createApi(bot, { aborted: false }).gather('stone', 1);
  assert.equal(dug[0], visible.toString());
});

test('autopilot: runs the plan without the model while things go fine, asks the model otherwise', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const pos = new Vec3(0.5, 64, 0.5);
  const bot = Object.assign(new EventEmitter(), {
    registry: reg, entity: { position: pos }, entities: {}, health: 20, food: 20, time: { timeOfDay: 1000 },
    inventory: { items: () => [] }, findBlocks: () => [], findBlock: () => null, blockAt: () => null,
    nearestEntity: () => null, pathfinder: { setGoal() {}, goto: async () => {} }, clearControlStates() {},
  });
  let asked = 0;
  const llm = { budgetLeft: () => true, spentUsd: 0, ask: async () => (asked++, '{"thought":"생각","skill":"explore_area","args":{}}') };
  const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 5000, freeGoalMaxSteps: 80, autopilotMaxStreak: 3 } });

  await agent.step(); // fresh start + plan exists -> no model call
  assert.equal(asked, 0);
  assert.match(agent.lastAction, /^collect_logs/);
  assert.match(agent.lastResult, /^실패/); // nothing to chop in this empty world

  await agent.step(); // last step failed -> the model thinks
  assert.equal(asked, 1);

  agent.lastResult = '성공: oak_log +3';
  bot.entities = { 9: { name: 'creeper', position: new Vec3(3, 64, 0) } }; // danger nearby
  await agent.step();
  assert.equal(asked, 2);

  bot.entities = {};
  agent.lastResult = '성공: oak_log +3';
  for (let i = 0; i < 3; i++) {
    agent.lastResult = '성공: oak_log +3';
    await agent.step(); // autopilot streak
  }
  assert.equal(asked, 2);
  agent.lastResult = '성공: oak_log +3';
  await agent.step(); // streak limit reached -> model checks in
  assert.equal(asked, 3);
});

test('torches: dark tunnel gets a torch every ~8 blocks (crafted from coal if needed); not under open sky', async () => {
  const { createApi } = await import('../src/actions.js');
  // deep underground staircase: rock everywhere below y=64, bot starts at y=50 (dark, covered)
  const w = await fakeWorld({ start: [0.5, 50, 0.5], items: [] });
  const torches = [];
  const inv = [{ name: 'coal', type: 1, count: 2 }, { name: 'stick', type: 2, count: 2 }];
  w.bot.inventory.items = () => inv;
  w.bot.registry.itemsByName = { torch: { id: 3 } };
  w.bot.recipesFor = (id) => (id === 3 && inv.some((i) => i.name === 'coal' && i.count > 0) ? [{ id: 'torch-recipe' }] : []);
  w.bot.craft = async () => {
    inv.find((i) => i.name === 'coal').count--;
    inv.push({ name: 'torch', type: 3, count: 4 });
  };
  const place = w.bot.placeBlock;
  w.bot.placeBlock = async (ref, face) => {
    torches.push(ref.position.plus(face));
    inv.find((i) => i.name === 'torch').count--;
    return place(ref, face);
  };
  const logs = [];
  const y = await createApi(w.bot, { aborted: false, }, (m) => logs.push(m), { torches: true }).descend(30);
  assert.ok(y <= 30);
  assert.ok(torches.length >= 2 && torches.length <= 4, `placed ${torches.length} torches over ~20 steps`);
  assert.ok(logs.includes('crafted 4 torches'));
  for (let i = 1; i < torches.length; i++) assert.ok(torches[i].distanceTo(torches[i - 1]) >= 7);

  // surface (open sky above): no torches
  const w2 = await fakeWorld({ items: [{ name: 'torch', type: 3, count: 10 }] });
  let placed = 0;
  w2.bot.placeBlock = async () => placed++;
  w2.bot.findBlocks = () => [];
  w2.bot.registry.blocksByName.stone = { id: 1 };
  await createApi(w2.bot, { aborted: false }, () => {}, { torches: true }).descend(62); // first steps, sky still open above
  assert.equal(placed, 0);
});

test('several bots: lessons and journal are shared, progress is per bot', async () => {
  const { Journal } = await import('../src/journal.js');
  const dir = tmp();
  const main = new Memory(dir);
  const second = new Memory(path.join(dir, 'bots', 'Bot_2'), { sharedLessons: main });
  second.addLesson('용암이 보이면 방향을 바꾼다'); // learned by bot 2...
  assert.deepEqual(main.data.lessons, ['용암이 보이면 방향을 바꾼다']); // ...known to bot 1
  second.data.lessons = ['교훈 정리됨']; // reflection replaces the list
  assert.deepEqual(main.data.lessons, ['교훈 정리됨']);
  second.achieve('logs');
  assert.deepEqual(main.data.achieved, []); // progress is per bot
  // files: lessons only in the shared memory, progress in each bot's own file
  const mainFile = JSON.parse(fs.readFileSync(path.join(dir, 'memory.json'), 'utf8'));
  const botFile = JSON.parse(fs.readFileSync(path.join(dir, 'bots', 'Bot_2', 'memory.json'), 'utf8'));
  assert.deepEqual(mainFile.lessons, ['교훈 정리됨']);
  assert.equal(botFile.lessons, undefined);
  assert.deepEqual(botFile.achieved, ['logs']);
  // reloading bot 2 still sees the shared lessons
  assert.deepEqual(new Memory(path.join(dir, 'bots', 'Bot_2'), { sharedLessons: new Memory(dir) }).data.lessons, ['교훈 정리됨']);

  const journal = new Journal(dir);
  const j2 = journal.forBot('Bot_2');
  j2.add('death', { cause: 'lava', where: '0,0,0', night: false, lastAction: 'x' });
  journal.forBot('Bot').add('skill_ok', { name: 'collect_logs' });
  assert.equal(journal.entries.length, 2); // one shared journal
  assert.equal(journal.entries[0].bot, 'Bot_2');
  assert.match(j2.recentText(), /\[Bot_2\] .*lava/);
  assert.match(journal.deathSummary(), /죽음 1회: lava/); // everyone's deaths teach everyone
});

test('recoverDrops: walks back to the death spot and onto each dropped item', async () => {
  const { createApi } = await import('../src/actions.js');
  const { bot, Vec3 } = await fakeWorld();
  const drops = [
    { name: 'item', position: new Vec3(20, 64, 0) },
    { name: 'item', position: new Vec3(22, 64, 1) },
    { name: 'zombie', position: new Vec3(21, 64, 0) },
    { name: 'item', position: new Vec3(80, 64, 0) }, // too far from the death spot
  ];
  const visited = [];
  const goto = bot.pathfinder.goto;
  bot.pathfinder.goto = async (g) => {
    visited.push([g.x, g.y, g.z]);
    await goto(g);
    // standing on an item picks it up
    for (let i = drops.length - 1; i >= 0; i--) if (drops[i].name === 'item' && drops[i].position.distanceTo(bot.entity.position) < 1.5) drops.splice(i, 1);
  };
  bot.nearestEntity = (f) => drops.filter(f).sort((a, b) => a.position.distanceTo(bot.entity.position) - b.position.distanceTo(bot.entity.position))[0] ?? null;
  const r = await createApi(bot, { aborted: false }).recoverDrops(20, 64, 0);
  assert.deepEqual(visited[0], [20, 64, 0]); // death spot first
  assert.equal(r.visits, 1); // the item on the death spot itself is picked up on arrival
  assert.deepEqual(drops.map((d) => d.name), ['zombie', 'item']); // the far item was left alone
  await assert.rejects(createApi(bot, { aborted: false }).recoverDrops(undefined, 64, 0), /needs the death position/);
});

test('after dying the agent goes back for its items (not after lava, not when empty-handed)', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { Vec3 } = await import('vec3');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const make = async () => {
    const dir = tmp();
    const bot = Object.assign(new EventEmitter(), {
      username: 'Bot', registry: reg, entity: { position: new Vec3(5, -40, 5) }, entities: {}, health: 20, food: 20,
      time: { timeOfDay: 1000 }, inventory: { items: () => [] }, findBlocks: () => [], findBlock: () => null,
      blockAt: () => null, nearestEntity: () => null, pathfinder: { setGoal() {}, goto: async () => {} }, clearControlStates() {},
    });
    let asked = 0;
    const llm = { budgetLeft: () => true, spentUsd: 0, ask: async () => (asked++, '{"thought":"x","wait":true}') };
    const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 3000, freeGoalMaxSteps: 80, autopilot: false } });
    const ran = [];
    agent.useSkill = async (name, args) => (ran.push([name, args]), '성공');
    return { agent, bot, ran, asked: () => asked };
  };

  const a = await make();
  a.agent.lastInv = { iron_pickaxe: 1, raw_iron: 4 };
  a.bot.emit('death');
  await a.agent.step();
  assert.equal(a.ran[0][0], 'recover_items');
  assert.deepEqual(a.ran[0][1], { x: 5, y: -40, z: 5 });
  assert.equal(a.asked(), 0); // no model call for this
  assert.equal(a.agent.pendingRecovery, null); // only once per death

  const b = await make();
  b.agent.lastInv = { iron_pickaxe: 1 };
  b.bot.emit('death');
  b.agent.pendingRecovery.cause = 'tried to swim in lava';
  await b.agent.step();
  assert.equal(b.ran.length, 0); // items burned, don't go back into the lava

  const c = await make();
  c.agent.lastInv = {};
  c.bot.emit('death');
  await c.agent.step();
  assert.equal(c.ran.length, 0); // nothing to recover
});

test('death patterns: classify causes and turn repeated ones into behaviour changes', async () => {
  const { classifyDeath, analyzeDeaths, DEFAULT_POLICY } = await import('../src/deaths.js');
  assert.equal(classifyDeath('was shot by Skeleton'), 'skeleton');
  assert.equal(classifyDeath('was slain by Zombie'), 'zombie');
  assert.equal(classifyDeath('was slain by Drowned'), 'zombie'); // the mob, not drowning
  assert.equal(classifyDeath('drowned'), 'drown');
  assert.equal(classifyDeath('tried to swim in lava'), 'lava');
  assert.equal(classifyDeath('was blown up by Creeper'), 'creeper');
  assert.equal(classifyDeath('fell from a high place'), 'fall');
  assert.equal(classifyDeath('hit the ground too hard'), 'fall');
  assert.equal(classifyDeath('starved to death'), 'starve');

  assert.deepEqual(analyzeDeaths([]).policy, DEFAULT_POLICY);
  const night = (cause) => ({ cause, night: true, underground: false, armor: 0 });
  const a = analyzeDeaths([night('was shot by Skeleton'), night('was slain by Zombie'), { cause: 'was slain by Zombie', night: false, underground: true, armor: 0 }]);
  assert.equal(a.policy.hostileRadius, 14); // night surface deaths: be ready, don't hide
  assert.equal(a.policy.gearFirst, true);
  assert.equal(a.policy.hostileRadius, 14);
  assert.deepEqual(a.patterns.map((p) => p.key).sort(), ['mobs', 'night_surface', 'no_armor']);

  const b = analyzeDeaths([{ cause: 'tried to swim in lava' }, { cause: 'fell from a high place' }, { cause: 'hit the ground too hard' }, { cause: 'starved to death' }, { cause: 'was blown up by Creeper' }, { cause: 'was blown up by Creeper' }]);
  assert.equal(b.policy.descendScan, 2);
  assert.equal(b.policy.maxDropDown, 2);
  assert.equal(b.policy.foodMin, 12);
  assert.equal(b.policy.creeperRadius, 16);
  // one zombie death is not a pattern yet
  assert.equal(analyzeDeaths([night('was slain by Zombie')]).patterns.length, 0);
});

test('agent: deaths are recorded with context, new patterns change behaviour right away', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const movements = { maxDropDown: 4 };
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: reg, entity: { position: new Vec3(0.5, 70, 0.5) }, entities: {}, health: 20, food: 20,
    time: { timeOfDay: 18000 }, inventory: { items: () => [], slots: {} }, findBlocks: () => [], findBlock: () => null,
    blockAt: () => ({ name: 'air', boundingBox: 'empty' }), nearestEntity: () => null,
    pathfinder: { setGoal() {}, goto: async () => {} }, clearControlStates() {}, __movements: movements,
  });
  const journal = new Journal(dir);
  const agent = new Agent({ bot, llm: { budgetLeft: () => true, spentUsd: 0, ask: async () => '{"thought":"x","wait":true}' }, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal, config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 3000, freeGoalMaxSteps: 80 } });
  assert.equal(agent.policy.gearFirst, false);

  const die = async (cause) => {
    bot.emit('messagestr', `Bot ${cause}`);
    bot.emit('death');
    await new Promise((r) => setTimeout(r, 1100)); // cause is read 1s after the death event
  };
  await die('fell from a high place');
  const d = journal.of('death')[0];
  assert.equal(d.kind, 'fall');
  assert.equal(d.underground, false);
  assert.equal(d.night, true);
  assert.equal(d.armor, 0);
  assert.equal(movements.maxDropDown, 4);
  await die('hit the ground too hard');
  assert.equal(movements.maxDropDown, 2); // applied to the pathfinder
  assert.equal(journal.of('death_pattern')[0].key, 'fall');
  assert.ok(agent.memory.data.lessons.some((l) => /낙사 2번/.test(l)));

  await die('was shot by Skeleton');
  await die('was slain by Zombie');
  assert.equal(agent.policy.hostileRadius, 14);
  assert.equal(agent.goals.preferGear, true);
});

test('under the sea: never dig a block that touches water; skip ores next to water', async () => {
  const { createApi } = await import('../src/actions.js');
  // ocean: water from y=57 up to 63, sea floor below. The bot is inside the rock at y=52.
  const water = {};
  for (let x = -6; x <= 6; x++) for (let z = -6; z <= 6; z++) for (let y = 57; y <= 63; y++) water[`${x},${y},${z}`] = 'water';
  // The bot stands right under the sea floor (feet y=55): the first step's ceiling (y=56) touches the sea.
  const w = await fakeWorld({ start: [0.5, 55, 0.5], overrides: water });
  const dug = [];
  const dig = w.bot.dig;
  w.bot.dig = async (b) => (dug.push(b.position.y), dig(b));
  await assert.rejects(createApi(w.bot, { aborted: false }).descend(30), /water/);
  assert.ok(!dug.some((y) => y >= 56), 'nothing touching the water was dug');
  // the digHazard check itself (not just the look-ahead): water only directly above one cell
  const w3 = await fakeWorld({ start: [0.5, 50, 0.5], overrides: { '1,52,0': 'water', '-1,52,0': 'water', '0,52,1': 'water', '0,52,-1': 'water' } });
  await assert.rejects(createApi(w3.bot, { aborted: false }).descend(30), /water/);

  // gather: two iron ores, the closer one touches water -> the safe one is mined
  const w2 = await fakeWorld({ overrides: { '2,62,0': 'iron_ore', '2,62,1': 'water', '-5,62,0': 'iron_ore' } });
  w2.bot.registry.blocksByName.iron_ore = { id: 9 };
  const { Vec3 } = await import('vec3');
  w2.bot.findBlocks = () => [new Vec3(2, 62, 0), new Vec3(-5, 62, 0)];
  const logs = [];
  const mined = [];
  const dig2 = w2.bot.dig;
  w2.bot.dig = async (b) => (b.name === 'iron_ore' && mined.push(b.position.x), dig2(b));
  await createApi(w2.bot, { aborted: false }, (m) => logs.push(m)).gather('iron_ore', 1);
  assert.deepEqual(mined, [-5]);
  assert.ok(logs.some((l) => /skipping iron_ore at \(2,62,0\): water touches it/.test(l)));
  // only unsafe ones left -> clear error instead of digging into the sea
  w2.bot.findBlocks = () => [new Vec3(2, 62, 0)];
  await assert.rejects(createApi(w2.bot, { aborted: false }).gather('iron_ore', 1), /next to water\/lava/);
});

test('drowning watch: trusts the world (head in water for a while), not the air number', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { Vec3 } = await import('vec3');
  const dir = tmp();
  const controls = [];
  let goal = null;
  let water = false;
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: {}, entity: { position: new Vec3(0.5, 40, 0.5) }, oxygenLevel: -1, // bogus value like 26.1 sends
    blockAt: () => ({ name: water ? 'water' : 'air', boundingBox: 'empty' }),
    pathfinder: { setGoal() {}, goto: async (g) => (goal = g) },
    setControlState: (k, v) => controls.push([k, v]),
  });
  const journal = new Journal(dir);
  const agent = new Agent({ bot, llm: {}, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal, config: { dataDir: dir, brainsDir: path.join(dir, 'b'), drownAfterMs: 300 } });
  const ctx = { aborted: false };
  agent.currentCtx = ctx;
  await new Promise((r) => setTimeout(r, 500));
  assert.equal(ctx.aborted, false); // dry land: a bogus -1 air value is ignored
  assert.equal(controls.length, 0);

  water = true; // head goes under water
  await new Promise((r) => setTimeout(r, 150));
  assert.equal(ctx.aborted, false); // not yet: only after being under for a while
  await new Promise((r) => setTimeout(r, 400));
  assert.equal(ctx.aborted, true); // skill stopped
  assert.deepEqual(controls[0], ['jump', true]);
  await new Promise((r) => setTimeout(r, 1700));
  assert.equal(goal.y, 63); // heading for the surface
  assert.equal(journal.of('danger')[0].what, 'drowning');
  water = false;
  agent.stop();
});

test('drowning watch: swimming at the surface is fine; a flooded tunnel is not; no escape spam', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { Vec3 } = await import('vec3');
  const make = (aboveEye) => {
    const dir = tmp();
    const escapes = [];
    const bot = Object.assign(new EventEmitter(), {
      username: 'Bot', registry: {}, entity: { position: new Vec3(0.5, 60, 0.5) }, oxygenLevel: -1,
      // eye cell (y=61) is water; what is above it decides surface vs. submerged
      blockAt: (q) => (q.y === 61 ? { name: 'water', boundingBox: 'empty' } : q.y === 62 ? aboveEye : { name: 'stone', boundingBox: 'block' }),
      pathfinder: { setGoal() {}, goto: async () => {} },
      setControlState: (k, v) => k === 'jump' && v && escapes.push(Date.now()),
    });
    const agent = new Agent({ bot, llm: {}, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), drownAfterMs: 200 } });
    return { agent, escapes };
  };
  const surface = make({ name: 'air', boundingBox: 'empty' });
  const tunnel = make({ name: 'stone', boundingBox: 'block' });
  await new Promise((r) => setTimeout(r, 1200));
  assert.equal(surface.escapes.length, 0); // eyes above the water line: breathing
  assert.equal(tunnel.escapes.length, 1); // really under: one escape, not one per second
  surface.agent.stop();
  tunnel.agent.stop();
});

test('stuck: a walk that goes nowhere is cut off fast, then unstuck runs (digging is not stuck)', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  let moving = false;
  let rejectWalk = null;
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: reg, entity: { position: new Vec3(0.5, 64, 0.5) }, entities: {}, health: 20, food: 20,
    time: { timeOfDay: 1000 }, inventory: { items: () => [] }, findBlocks: () => [], findBlock: () => null,
    blockAt: () => null, nearestEntity: () => null, clearControlStates() {},
    pathfinder: {
      isMoving: () => moving,
      // a walk that never arrives (wedged); setGoal(null) makes it give up like the real pathfinder
      goto: () => new Promise((_, rej) => ((moving = true), (rejectWalk = rej))),
      setGoal: (g) => {
        if (g === null && rejectWalk) {
          moving = false;
          const e = new Error('goal changed');
          e.name = 'GoalChanged';
          rejectWalk(e);
          rejectWalk = null;
        }
      },
    },
  });
  const skills = new Skills(dir);
  skills.save('walk_far', 'x', {}, 'await api.goTo(100, 64, 0); return 1;');
  const agent = new Agent({ bot, llm: { budgetLeft: () => true, spentUsd: 0, ask: async () => '{"thought":"x","wait":true}' }, skills, memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), skillTimeoutMs: 60000, stuckMs: 300, autopilot: false } });
  const t0 = Date.now();
  const res = await agent.useSkill('walk_far', {});
  assert.ok(Date.now() - t0 < 3000, 'cut off long before the 60s skill timeout');
  assert.match(res, /stuck: walking but not moving/);
  assert.ok(agent.stuck);

  const ran = [];
  const realUse = agent.useSkill.bind(agent);
  agent.useSkill = async (name, args) => (ran.push(name), name === 'unstuck' ? '성공: 이동 2칸' : realUse(name, args));
  await agent.step();
  assert.deepEqual(ran, ['unstuck']);
  assert.equal(agent.stuck, null);

  // digging in place for a while is NOT stuck
  bot.targetDigBlock = { name: 'stone' };
  skills.save('long_dig', 'x', {}, 'await api.sleep(800); return 1;');
  moving = true;
  agent.stuck = null;
  await realUse('long_dig', {});
  assert.equal(agent.stuck, null);
});

test('unstuck: walled in on all sides -> breaks a way out and steps away', async () => {
  const { createApi } = await import('../src/actions.js');
  const w = await fakeWorld();
  for (const [x, z] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) for (const y of [64, 65]) w.blocks.set(`${x},${y},${z}`, 'stone');
  const r = await createApi(w.bot, { aborted: false }).unstuck();
  assert.equal(r.moved, true);
  assert.ok(w.bot.entity.position.distanceTo(new (await import('vec3')).Vec3(0.5, 64, 0.5)) >= 1.5);
});

test('craft: ingredients stranded in the 2x2 grid are handed back before and after crafting', async () => {
  const { createApi } = await import('../src/actions.js');
  const slots = [];
  slots[1] = { name: 'oak_log', type: 10, count: 16 }; // left over from a broken craft
  const inv = [];
  const bot = {
    registry: { itemsByName: { oak_planks: { id: 20 } }, items: {} },
    entity: { position: { floored: () => ({}) } },
    inventory: { slots, items: () => inv, selectedItem: null },
    closeWindow: () => {
      // server returns the grid to the inventory
      for (const i of [1, 2, 3, 4]) if (slots[i]) (inv.push({ ...slots[i] }), (slots[i] = null));
    },
    clickWindow: async () => {},
    recipesFor: () => (inv.some((i) => i.name === 'oak_log') ? [{ delta: [{ id: 10, count: -1 }, { id: 20, count: 4 }] }] : []),
    craft: async () => {
      inv.find((i) => i.name === 'oak_log').count--;
      inv.push({ name: 'oak_planks', type: 20, count: 4 });
    },
  };
  const logs = [];
  const api = createApi(bot, { aborted: false }, (m) => logs.push(m));
  assert.equal(await api.craft('oak_planks', 1), 4); // works because the stuck logs came back first
  assert.match(logs[0], /returned 1 item stack\(s\) stuck in the crafting grid/);
  assert.equal(inv.find((i) => i.name === 'oak_log').count, 15);

  // a craft that breaks off and leaves logs in the grid: they are handed back after the failure
  bot.craft = async () => {
    inv.find((i) => i.name === 'oak_log').count -= 2;
    slots[2] = { name: 'oak_log', type: 10, count: 2 };
    throw new Error('Event updateSlot:0 did not fire within timeout of 20000ms');
  };
  await assert.rejects(api.craft('oak_planks', 1), /got stuck/);
  assert.equal(slots[2], null);
  assert.equal(inv.filter((i) => i.name === 'oak_log').reduce((n, i) => n + i.count, 0), 15);
});

test('water: idle bot stays afloat; escaping heads for the nearest dry land', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { Vec3 } = await import('vec3');
  const dir = tmp();
  // a lake: water from y=55..62 for x<8, land (stone up to y=62, air above) for x>=8
  const blockAt = (q) => {
    if (q.x >= 8) return q.y <= 62 ? { name: 'stone', boundingBox: 'block' } : { name: 'air', boundingBox: 'empty' };
    if (q.y >= 55 && q.y <= 62) return { name: 'water', boundingBox: 'empty' };
    return q.y < 55 ? { name: 'stone', boundingBox: 'block' } : { name: 'air', boundingBox: 'empty' };
  };
  const controls = [];
  let goal = null;
  let moving = false;
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: {}, entity: { position: new Vec3(0.5, 56, 0.5), isInWater: true }, oxygenLevel: -1, blockAt,
    pathfinder: { isMoving: () => moving, setGoal() {}, goto: async (g) => (goal = g) },
    setControlState: (k, v) => controls.push([k, v]),
  });
  const agent = new Agent({ bot, llm: {}, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), drownAfterMs: 200 } });
  await new Promise((r) => setTimeout(r, 120));
  assert.deepEqual(controls[0], ['jump', true]); // idle in water -> float up
  await new Promise((r) => setTimeout(r, 2200)); // under water (eye cell water, water above) -> escape
  assert.ok(goal && goal.x >= 8, `escape goal should be on land, got ${goal && goal.x}`);
  agent.stop();
});

test('no pickaxe: pathfinder may not break stone/ores (dirt/wood still fine); lifted once a pickaxe exists', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { observe } = await import('../src/observe.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const movements = { blocksCantBreak: new Set([reg.blocksByName.chest.id]) };
  const inv = [];
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: reg, entity: { position: new Vec3(0.5, 64, 0.5) }, entities: {}, health: 20, food: 20,
    time: { timeOfDay: 1000 }, inventory: { items: () => inv, slots: {} }, findBlocks: () => [], findBlock: () => null,
    blockAt: () => null, nearestEntity: () => null, pathfinder: { setGoal() {}, goto: async () => {} }, clearControlStates() {},
    __movements: movements,
  });
  const agent = new Agent({ bot, llm: { budgetLeft: () => true, spentUsd: 0, ask: async () => '{"thought":"x","wait":true}' }, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), autopilot: false } });
  await agent.step();
  const id = (n) => reg.blocksByName[n].id;
  assert.ok(movements.blocksCantBreak.has(id('stone')) && movements.blocksCantBreak.has(id('iron_ore')) && movements.blocksCantBreak.has(id('deepslate')));
  assert.ok(!movements.blocksCantBreak.has(id('dirt')) && !movements.blocksCantBreak.has(id('oak_log')));
  assert.match(observe(bot).text, /곡괭이 없음/);

  inv.push({ name: 'wooden_pickaxe', count: 1, maxDurability: 59, durabilityUsed: 0 });
  await agent.step();
  assert.ok(!movements.blocksCantBreak.has(id('stone')));
  assert.ok(movements.blocksCantBreak.has(id('chest'))); // the pathfinder's own defaults are untouched
  assert.doesNotMatch(observe(bot).text, /곡괭이 없음/);
});

// fake world helpers for the nether tools: liquids are source blocks, findBlocks scans the overrides
async function liquidWorld(opts) {
  const w = await fakeWorld(opts);
  const base = w.bot.blockAt;
  w.bot.blockAt = (p) => ({ ...base(p), metadata: 0, getProperties: () => ({ level: '0' }) });
  const scan = (matching, maxDistance = 32) => {
    const out = [];
    for (const k of w.blocks.keys()) {
      const p = new w.Vec3(...k.split(',').map(Number));
      const b = w.bot.blockAt(p);
      const ok = typeof matching === 'function' ? matching(b) : b && matching === b.name;
      if (ok && p.distanceTo(w.bot.entity.position) <= maxDistance) out.push(p);
    }
    return out.sort((a, c) => a.distanceTo(w.bot.entity.position) - c.distanceTo(w.bot.entity.position));
  };
  w.bot.findBlocks = ({ matching, maxDistance }) => scan(matching, maxDistance);
  w.bot.findBlock = ({ matching, maxDistance }) => {
    const [p] = scan(matching, maxDistance);
    return p ? w.bot.blockAt(p) : null;
  };
  w.bot.lookAt = async () => {};
  w.bot.registry.blocksByName.obsidian = { id: 50 };
  w.bot.registry.blocksByName.gravel = { id: 51 };
  return w;
}

test('flint: mine gravel until enough flint has dropped', async () => {
  const { createApi } = await import('../src/actions.js');
  const gravel = {};
  for (let x = 2; x <= 9; x++) gravel[`${x},64,0`] = 'gravel';
  const w = await liquidWorld({ overrides: gravel });
  const inv = [];
  w.bot.inventory.items = () => inv;
  let digs = 0;
  const dig = w.bot.dig;
  w.bot.dig = async (b) => {
    digs++;
    if (digs === 3) inv.push({ name: 'flint', count: 1 }); // flint only sometimes
    return dig(b);
  };
  await createApi(w.bot, { aborted: false }).gather('gravel', 1, 48, 'flint');
  assert.equal(digs, 3); // stopped as soon as the flint came out
});

test('nether portal: frame of 10 obsidian + 4 corners on flat ground, lit with flint and steel', async () => {
  const { createApi } = await import('../src/actions.js');
  const w = await liquidWorld();
  const inv = [
    { name: 'obsidian', type: 1, count: 10 },
    { name: 'flint_and_steel', type: 2, count: 1 },
    { name: 'dirt', type: 3, count: 6 },
  ];
  w.bot.inventory.items = () => inv;
  const placed = [];
  w.bot.equip = async (item) => (w.bot.held = item.name);
  w.bot.placeBlock = async (ref, face) => {
    const p = ref.position.plus(face);
    w.blocks.set(`${p.x},${p.y},${p.z}`, w.bot.held);
    placed.push(w.bot.held);
  };
  w.bot.activateBlock = async (block, face) => {
    // flint and steel on the bottom obsidian: the inside fills with portal blocks
    assert.equal(w.bot.held, 'flint_and_steel');
    assert.equal(block.name, 'obsidian');
    const p = block.position.plus(face);
    w.blocks.set(`${p.x},${p.y},${p.z}`, 'nether_portal');
  };
  let built = null;
  const r = await createApi(w.bot, { aborted: false }, () => {}, { onPortal: (pos) => (built = pos) }).buildPortal();
  assert.equal(placed.filter((n) => n === 'obsidian').length, 10);
  assert.equal(placed.filter((n) => n === 'dirt').length, 4); // corners
  assert.deepEqual(built, r.portal);

  // missing pieces are named
  inv[0].count = 7;
  w.blocks.clear();
  await assert.rejects(createApi(w.bot, { aborted: false }).buildPortal(), /need 10 obsidian \(have 7\)/);
});

test('obsidian: natural first; otherwise pour water on lava, scoop it back, mine the new obsidian', async () => {
  const { createApi } = await import('../src/actions.js');
  // a 1-block lava pool in the ground at (3,63,0), water source at (-4,63,0) to fill the bucket from
  const w = await liquidWorld({ overrides: { '3,63,0': 'lava', '-4,63,0': 'water' } });
  const inv = [
    { name: 'diamond_pickaxe', type: 1, count: 1 },
    { name: 'bucket', type: 2, count: 1 },
  ];
  w.bot.inventory.items = () => inv;
  const swap = (from, to) => {
    const i = inv.findIndex((it) => it.name === from);
    if (i >= 0) inv[i] = { ...inv[i], name: to };
  };
  w.bot.equip = async (item) => (w.bot.held = item?.name);
  w.bot.activateItem = () => {
    if (w.bot.held === 'bucket') swap('bucket', 'water_bucket'); // scooping water
  };
  w.bot.activateBlock = async (ref, face) => {
    // a pool in flat ground: nothing to click above the lava, so the water goes on the ground
    // right beside it and flows over -> the lava source turns into obsidian
    assert.equal(w.bot.held, 'water_bucket');
    const p = ref.position.plus(face);
    assert.equal(p.y, 64);
    assert.equal(Math.abs(p.x - 3) + Math.abs(p.z), 1);
    w.blocks.set('3,63,0', 'obsidian');
    swap('water_bucket', 'bucket');
  };
  const dig = w.bot.dig;
  w.bot.dig = async (b) => {
    if (b.name === 'obsidian') inv.push({ name: 'obsidian', type: 9, count: 1 });
    return dig(b);
  };
  const logs = [];
  const r = await createApi(w.bot, { aborted: false }, (m) => logs.push(m)).makeObsidian(1);
  assert.equal(r.made, 1);
  assert.ok(logs.some((l) => /pouring water onto lava at \(3,63,0\)/.test(l)));

  // without a diamond pickaxe it refuses up front
  inv.splice(0, 1);
  await assert.rejects(createApi(w.bot, { aborted: false }).makeObsidian(1), /diamond pickaxe/);
});

test('goals: nether preparation steps follow the advancements, done when the portal is lit', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Advancements } = await import('../src/advancements.js');
  const { Journal } = await import('../src/journal.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const memory = new Memory(dir);
  const adv = new Advancements();
  for (const id of (await import('../src/advancements.js')).ADVANCEMENT_GOALS.map((a) => a.id)) adv.fromChat.add(id); // all done
  const goals = new Goals({ bot: { registry: reg, findBlock: () => null, inventory: { slots: {} } }, llm: { ask: async () => '{}' }, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 80 }, advancements: adv });
  const base = { iron_pickaxe: 1 };
  assert.match((await goals.current({ inv: base, text: '' })).text, /1\/4: 다이아 곡괭이/);
  memory.data.freeGoal = null;
  assert.match((await goals.current({ inv: { ...base, diamond_pickaxe: 1 }, text: '' })).text, /2\/4: 흑요석/);
  memory.data.freeGoal = null;
  const g3 = await goals.current({ inv: { ...base, diamond_pickaxe: 1, obsidian: 10 }, text: '' });
  assert.match(g3.text, /3\/4: 부싯돌/);
  assert.deepEqual(goals.nextAction(g3, { ...base, diamond_pickaxe: 1, obsidian: 10, iron_ingot: 1 }), { skill: 'mine_block', args: { block: 'gravel', count: 1, until: 'flint' } });
  memory.data.freeGoal = null;
  const g4 = await goals.current({ inv: { ...base, diamond_pickaxe: 1, obsidian: 10, flint_and_steel: 1 }, text: '' });
  assert.match(g4.text, /4\/4: .*포탈/);
  assert.deepEqual(goals.nextAction(g4, {}), { skill: 'build_nether_portal', args: {} });
  memory.data.portalAt = { x: 1, y: 64, z: 1 };
  const g5 = await goals.current({ inv: base, text: '' });
  assert.equal(memory.data.goalHistory.at(-1).result, '달성');
  assert.doesNotMatch(g5.text, /네더 준비/); // done: back to self-chosen goals
});

test('shield advancement: after equipping, the plan moves on to blocking arrows; "block" means the shield', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Advancements } = await import('../src/advancements.js');
  const { Journal } = await import('../src/journal.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const memory = new Memory(dir);
  const adv = new Advancements();
  for (const id of ['minecraft:story/obtain_armor', 'minecraft:husbandry/root', 'minecraft:adventure/kill_a_mob']) adv.fromChat.add(id);
  const slots = {};
  const goals = new Goals({ bot: { registry: reg, findBlock: () => null, inventory: { slots } }, llm: { ask: async () => '{}' }, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 80 }, advancements: adv });
  const g = await goals.current({ inv: { iron_pickaxe: 1, shield: 1 }, text: '' });
  assert.match(g.text, /Not Today/);
  assert.deepEqual(goals.nextAction(g, { shield: 1 }), { skill: 'equip_item', args: { item: 'shield', slot: 'off-hand' } });
  slots[45] = { name: 'shield', count: 1 }; // now in the off-hand (gone from the inventory)
  assert.deepEqual(goals.nextAction(g, {}), { skill: 'block_arrows', args: { seconds: 8 } });
  // a goal saved before this change (no `then`) still gets it
  delete memory.data.freeGoal.then;
  const g2 = await goals.current({ inv: { iron_pickaxe: 1 }, text: '' });
  assert.deepEqual(goals.nextAction(g2, {}), { skill: 'block_arrows', args: { seconds: 8 } });

  const s = new Skills(tmp());
  assert.equal(s.closest('block'), 'block_with_shield'); // not place_block any more
});

test('blockArrows: equips the shield, faces the skeleton and holds the shield up', async () => {
  const { createApi } = await import('../src/actions.js');
  const { Vec3 } = await import('vec3');
  const slots = {};
  const events = [];
  const skeleton = { name: 'skeleton', height: 2, position: new Vec3(6, 64, 0) };
  const bot = {
    registry: {}, entity: { position: new Vec3(0, 64, 0) },
    inventory: { items: () => [{ name: 'shield', type: 1, count: 1 }], slots },
    equip: async (item, dest) => (events.push(`equip ${item.name} ${dest}`), (slots[45] = item)),
    nearestEntity: (f) => (f(skeleton) ? skeleton : null),
    lookAt: async () => events.push('look'),
    activateItem: (off) => events.push(`raise ${off}`),
    deactivateItem: () => events.push('lower'),
  };
  const api = createApi(bot, { aborted: false });
  await api.blockArrows(0.6);
  assert.equal(events[0], 'equip shield off-hand');
  assert.equal(events[1], 'raise true');
  assert.ok(events.includes('look'));
  assert.equal(events.at(-1), 'lower');
  skeleton.position = new Vec3(60, 64, 0); // too far
  await assert.rejects(api.blockArrows(1), /no skeleton within 24/);
});

test('night: the bot is told to keep doing its job, not to dig in', async () => {
  const { DECISION_SYSTEM } = await import('../src/prompts.js');
  const { observe } = await import('../src/observe.js');
  const { Vec3 } = await import('vec3');
  assert.match(DECISION_SYSTEM, /밤에도 낮과 똑같이 지금 목표를 계속/);
  assert.doesNotMatch(DECISION_SYSTEM, /지하 작업을 하면 좋다/);
  const bot = { entity: { position: new Vec3(0, 64, 0) }, entities: {}, health: 20, food: 20, time: { timeOfDay: 18000 }, findBlocks: () => [], inventory: { items: () => [] } };
  assert.doesNotMatch(observe(bot).text, /지하 작업 추천/);
  const s = new Skills(tmp());
  assert.match(s.index.night_shelter.description, /밤이라는 이유만으로는 쓰지 않음/);
});

test('night-only advancements: parked by day (item still made by day), picked up again at night', async () => {
  const { Goals } = await import('../src/goals.js');
  const { Advancements } = await import('../src/advancements.js');
  const { Journal } = await import('../src/journal.js');
  const { createRequire } = await import('node:module');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const memory = new Memory(dir);
  const adv = new Advancements();
  for (const id of ['minecraft:story/obtain_armor', 'minecraft:husbandry/root']) adv.fromChat.add(id);
  const bot = { registry: reg, findBlock: () => null, inventory: { slots: {} }, time: { timeOfDay: 6000 } };
  const goals = new Goals({ bot, llm: { ask: async () => '{}' }, memory, journal: new Journal(dir), events: { log() {} }, config: { freeGoalMaxSteps: 80 }, advancements: adv });
  const inv = { iron_pickaxe: 1 };

  // day: Monster Hunter first needs a sword (day work)...
  assert.match((await goals.current({ inv, text: '' })).text, /Monster Hunter/);
  inv.stone_sword = 1; // ...sword made: the kill itself waits for night -> the shield one has day work
  assert.match((await goals.current({ inv, text: '' })).text, /Not Today/);
  // shield made and in the off-hand: only the night step is left -> parked, bed next (made by day)
  bot.inventory.slots[45] = { name: 'shield', count: 1 };
  assert.match((await goals.current({ inv, text: '' })).text, /Sweet Dreams/);
  // bed made too -> parked as well -> Diamonds!
  assert.match((await goals.current({ inv: { ...inv, white_bed: 1 }, text: '' })).text, /Diamonds!/);
  assert.ok(!memory.data.goalHistory.some((g) => g.result === '포기')); // parked, never given up

  // night: leave Diamonds for now, go for a night-only one
  bot.time.timeOfDay = 15000;
  assert.match((await goals.current({ inv: { ...inv, white_bed: 1 }, text: '' })).text, /Monster Hunter|Not Today|Sweet Dreams/);
});

test('death streak: 3 deaths in 5 minutes -> safe mode (no recovery, no night hunting, hide at night)', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const dir = tmp();
  const bot = Object.assign(new EventEmitter(), {
    username: 'Bot', registry: reg, entity: { position: new Vec3(0.5, 64, 0.5) }, entities: {}, health: 20, food: 20,
    time: { timeOfDay: 18000 }, inventory: { items: () => [], slots: {} }, findBlocks: () => [], findBlock: () => null,
    blockAt: () => null, nearestEntity: () => null, pathfinder: { setGoal() {}, goto: async () => {} }, clearControlStates() {},
  });
  let asked = 0;
  const agent = new Agent({ bot, llm: { budgetLeft: () => true, spentUsd: 0, ask: async () => (asked++, '{"thought":"x","wait":true}') }, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b') } });
  const ran = [];
  agent.useSkill = async (name) => (ran.push(name), '성공');
  agent.lastInv = { iron_pickaxe: 1 };
  bot.emit('death');
  bot.emit('death');
  assert.equal(agent.safeMode, false);
  agent.lastAction = 'recover_items(1,64,1)';
  bot.emit('death'); // third, and it happened while recovering
  assert.equal(agent.safeMode, true);
  assert.equal(agent.pendingRecovery?.x, 0.5); // older recovery left from death #2...
  await agent.step(); // ...but safe mode skips it; at night it hides instead
  assert.deepEqual(ran, ['night_shelter']);
  agent.lastAction = 'night_shelter()';
  await agent.step();
  assert.deepEqual(ran, ['night_shelter', 'wait_for_day']);
  assert.equal(asked, 0);
  agent.stop();
});

test('reflexes while the model thinks: hit an adjacent mob, eat when hungry, grab nearby items', async () => {
  const { Agent } = await import('../src/agent.js');
  const { Journal } = await import('../src/journal.js');
  const { EventEmitter } = await import('node:events');
  const { createRequire } = await import('node:module');
  const { Vec3 } = await import('vec3');
  const reg = createRequire(import.meta.url)('prismarine-registry')('26.1');
  const make = (entities, food, items) => {
    const dir = tmp();
    const did = [];
    const bot = Object.assign(new EventEmitter(), {
      username: 'Bot', registry: reg, entity: { position: new Vec3(0.5, 64, 0.5) }, health: 20, food,
      time: { timeOfDay: 1000 }, inventory: { items: () => items, slots: {} }, entities: {},
      findBlocks: () => [], findBlock: () => null, blockAt: () => null,
      nearestEntity: (f) => entities.filter(f)[0] ?? null,
      lookAt: async () => did.push('look'), attack: (e) => did.push(`attack ${e.name}`),
      equip: async (i) => did.push(`equip ${i.name}`), consume: async () => did.push('eat'),
      pathfinder: { isMoving: () => false, setGoal: (g) => g && did.push(`walk ${g.x}`), goto: async () => {} },
      clearControlStates() {},
    });
    // the model takes ~1s to answer
    const llm = { budgetLeft: () => true, spentUsd: 0, ask: () => new Promise((r) => setTimeout(() => r('{"thought":"x","wait":true}'), 1000)) };
    const agent = new Agent({ bot, llm, skills: new Skills(dir), memory: new Memory(dir), events: { log() {}, update() {} }, journal: new Journal(dir), config: { dataDir: dir, brainsDir: path.join(dir, 'b'), autopilot: false } });
    return { agent, did };
  };
  const zombie = { name: 'zombie', height: 1.9, position: new Vec3(2, 64, 0) };
  const a = make([zombie], 20, [{ name: 'stone_sword', count: 1 }]);
  await a.agent.step();
  assert.ok(a.did.includes('equip stone_sword') && a.did.filter((d) => d === 'attack zombie').length >= 2);
  a.agent.stop();

  const b = make([], 8, [{ name: 'cooked_beef', count: 3 }]);
  await b.agent.step();
  assert.ok(b.did.includes('eat'));
  b.agent.stop();

  const c = make([{ name: 'item', position: new Vec3(4, 64, 1) }], 20, []);
  await c.agent.step();
  assert.ok(c.did.includes('walk 4'));
  c.agent.stop();
});

test('ollama retries a dropped connection but not an HTTP error', async () => {
  const { LLM } = await import('../src/llm.js');
  const realFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls++;
    if (calls === 1) throw new TypeError('fetch failed');
    return { ok: true, json: async () => ({ message: { content: 'ok' } }) };
  };
  try {
    const llm = new LLM({ fast: { provider: 'ollama', model: 'm' }, smart: { provider: 'ollama', model: 'm' }, ollamaUrl: 'http://x', ollamaCtx: 8192, dailyBudgetUsd: 1 });
    assert.equal(await llm.ask('smart', 'sys', 'hi'), 'ok');
    assert.equal(calls, 2);
    calls = 0;
    globalThis.fetch = async () => (calls++, { ok: false, status: 404, text: async () => 'model not found' });
    await assert.rejects(llm.ask('smart', 'sys', 'hi'), /ollama 404/);
    assert.equal(calls, 1);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test('find_food eats what it has, else hunts a nearby animal, else explores', async () => {
  const dir = tmp();
  new Skills(dir);
  const code = fs.readFileSync(path.join(dir, 'skills', 'find_food.js'), 'utf8');
  const fake = (inv, mobs, food = 15) => {
    const log = [];
    const api = {
      has: (n) => (inv[n] ?? 0) > 0,
      nearbyMobs: () => mobs.map((name) => ({ name })),
      food: () => food,
      eat: async () => log.push('eat'),
      explore: async () => log.push('explore'),
      attack: async (m) => (log.push(`attack ${m}`), (inv[{ pig: 'porkchop', chicken: 'chicken' }[m] ?? 'beef'] = 1)),
    };
    return { api, log };
  };
  let f = fake({ bread: 2 }, ['cow']);
  await runSkill(code, f.api, {}, { aborted: false });
  assert.deepEqual(f.log, ['eat']);
  f = fake({}, ['zombie', 'chicken', 'pig']);
  await runSkill(code, f.api, {}, { aborted: false });
  assert.deepEqual(f.log, ['attack pig', 'eat']); // pig before chicken, never only cows
  f = fake({}, []);
  await assert.rejects(runSkill(code, f.api, {}, { aborted: false }), /no animals nearby/);
  assert.deepEqual(f.log, ['explore']);
});

test('Husbandry plan finishes with find_food, not a cow hunt', async () => {
  const { ADVANCEMENT_GOALS } = await import('../src/advancements.js');
  const { Goals } = await import('../src/goals.js');
  const adv = ADVANCEMENT_GOALS.find((a) => a.id === 'minecraft:husbandry/root');
  assert.equal(adv.target, null);
  const goals = new Goals({ bot: { inventory: { slots: [] } }, llm: {}, memory: { data: {} }, journal: { add() {} }, events: { log() {} }, config: {} });
  const p = goals.plan({ target: adv.target, finish: adv.finish }, {});
  assert.equal(p.steps[0].action.skill, 'find_food');
});
