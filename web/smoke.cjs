// npm run build && node web/smoke.cjs  (optional case names: A B C F watch-A ...)
'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const html = fs.readFileSync('dist/index.html', 'utf8');
const roles = { A: 'seer', B: 'wolf', C: 'magician', F: 'spy' };
const powers = { A: 'divine', B: 'attack', C: 'revive', F: 'depart' };
const cases = Object.keys(roles).flatMap(v => [v, 'watch-' + v]).concat('early-C');

async function run(browser, name) {
  const watch = name.startsWith('watch-'), variant = name.at(-1);
  // C2 loses its magician before night three. Keep that handoff as well
  // as a separate draw where the actual revival picker can be submitted.
  const early = name === 'early-C';
  const seed = early ? 2 : watch || variant === 'C' ? 0 : 1;
  const page = await browser.newPage({ offline: true, viewport: { width: 1366, height: 900 } });
  const errors = [];
  page.setDefaultTimeout(90000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()); });
  page.on('request', req => { if (/^https?:/.test(req.url())) errors.push(req.url()); });
  const click = action => page.locator('[data-act="' + action + '"]').click();
  const read = () => page.evaluate(() => game);
  async function settled() {
    await page.waitForFunction(() => !pending);
    assert.deepEqual(errors, []);
    assert.equal(await page.locator('#notice:visible').textContent({ timeout: 100 }).catch(() => ''), '');
    return read();
  }
  async function submit(form) {
    await page.locator('#' + form + ' button:not([type=button])').click();
    return settled();
  }
  async function advance(action) {
    await click(action);
    return settled();
  }
  async function autoplay() {
    while (await page.evaluate(() => speed < 8)) await click('speed');
    await click('auto');
    await page.waitForFunction(() => !auto && !pending, null, {timeout: 300000});
    return settled();
  }
  try {
    await page.setContent(html);
    // Keep the actual lobby, embedded engine and controller. Only fix the initial draw
    // and sample budget, so these paths are deterministic and practical in CI.
    await page.evaluate(seed => {
      const post = worker.postMessage.bind(worker);
      worker.postMessage = cmd => post(cmd.type === 'start' ? {...cmd, seed, samples: 1} : cmd);
    }, seed);
    await click(watch ? 'watch' : 'join');
    await click('variant:' + variant);
    if (!watch) await page.selectOption('#requested', roles[variant]);
    let s = await advance('start');
    assert.equal(s.variant, variant);
    assert.equal(s.human, watch ? null : 1);
    assert.equal(s.review, null);
    assert.equal(await page.locator('#seats .seat').count(), 10);
    if (watch) {
      assert.ok(s.roles.every(r => r === null));
      await advance('auto'); // Pause, inspect one private view, then return to public.
      await page.selectOption('#pov', '1');
      assert.ok((await settled()).roles[1]);
      await page.selectOption('#pov', '');
      assert.ok((await settled()).roles.every(r => r === null));
      s = await autoplay();
    } else {
      assert.equal(s.roles[1], roles[variant]);
      const used = new Set();
      let watchedAfterDeath = false;
      if (variant === 'B') {
        await click('whisper');
        await page.selectOption('#play', 'feud');
        await page.fill('#whisper-text', '明日の作戦を決めよう。');
        s = await submit('whisper-form');
        assert.equal(s.private.at(-1).play, 'feud');
        assert.ok(!JSON.stringify(s.events).includes('明日の作戦'));
      }
      for (let i = 0; i < 100 && !s.outcome; i++) {
        if (!s.alive.includes(1)) {
          watchedAfterDeath = true;
          s = await autoplay();
        } else if (s.need) {
          used.add(s.need);
          if (s.need === 'depart') await click('action');
          else await click('seat:' + s.targets[0]);
          s = await submit('choose');
        } else if (s.phase === 'day') {
          if (variant === 'A' && s.day === 2) {
            const target = s.targets[0];
            await click('claim');
            s = await submit('claim-form');
            assert.equal(s.claims[1], 'seer');
            assert.equal(s.events.at(-1).claim.is_wolf, s.private.at(-1).is_wolf);
            const beforePreview = await page.evaluate(() => journal.checksum);
            // A second seer can curse either of the usual examples on night one.
            const [listener, subject] = await page.evaluate(() =>
              game.targets.filter(i => i > 0).slice(0, 2).map(i => names[i]));
            assert.ok(listener && subject);
            await page.fill('#text', listener + '、' + subject + 'ってどう見てる？');
            await page.getByText('印象を質問　' + listener + 'へ　' + subject).waitFor();
            await page.fill('#text', '発言と票を見比べたいです。');
            await page.locator('#interpret').filter({hasText:'自由文'}).waitFor();
            assert.equal(await page.evaluate(() => journal.checksum), beforePreview);
            s = await submit('say');
            assert.equal(s.events.at(-1).text, '発言と票を見比べたいです。');
            await click('ask');
            await page.selectOption('#to', String(target));
            s = await submit('request');
            assert.equal(s.events.at(-1).dialogue.kind, 'ask');
            const before = s.events.length;
            s = await advance('step');
            assert.equal(s.events.length, before + 1);
            assert.equal(s.events.at(-1).actor, target);
            assert.ok(s.events.at(-1).dialogue.reply_to);
            await click('ask');
            await page.selectOption('#topic', 'nominate');
            await page.selectOption('#object', String(target));
            s = await submit('request');
            assert.equal(s.events.at(-1).nomination, target);
            await click('seat:' + target);
            await click('early:' + target);
            s = await submit('choose');
            assert.equal(s.own_vote, target);
            assert.equal(s.phase, 'day');
          }
          s = await advance('end_day');
        } else {
          s = await advance('step');
        }
      }
      if (early) {
        assert.ok(watchedAfterDeath);
        assert.ok(!used.has('revive'));
      } else assert.ok(used.has(powers[variant]), 'missing role action ' + powers[variant]);
    }
    assert.equal(s.phase, 'ended');
    assert.ok(s.roles.every(Boolean));
    assert.ok(s.review.reports.length > 0 && s.review.decisions.length > 0);
    assert.equal(await page.locator('.result-row').count(), 10);
    await click('tab:votes');
    assert.ok(await page.locator('#scroll .history').count());
    await click('tab:thoughts');
    const ai = s.review.decisions.find(d => d.kind === 'vote');
    await page.selectOption('#review-seat', String(ai.actor));
    assert.ok(ai.memory.account && ai.memory.private_reason);
    assert.match(await page.locator('#scroll').innerText(), /説明案/);
    await page.locator('#scroll details summary').first().click();
    assert.match(await page.locator('#scroll details[open]').first().innerText(), /\d+勝 \/ \d+回（\d+%）/);
    await click('again');
    await page.locator('#start').waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS', name, 'seed', seed, s.day + '日目', s.outcome.side, s.events.length + ' events');
  } catch (e) {
    const state = await page.evaluate(() => [game?.day, game?.phase, game?.need,
      document.querySelector('#notice')?.textContent, document.querySelector('#modal-title')?.textContent])
      .catch(() => []);
    console.error('FAIL', name, state, errors, e.message);
    throw e;
  } finally {
    await page.close();
  }
}

(async () => {
  const selected = process.argv.length > 2 ? process.argv.slice(2) : cases;
  assert.ok(selected.every(n => cases.includes(n)), 'Choose cases from ' + cases.join(', '));
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true,
  });
  try {
    const results = await Promise.allSettled(selected.map(name => run(browser, name)));
    if (results.some(r => r.status === 'rejected')) process.exitCode = 1;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
