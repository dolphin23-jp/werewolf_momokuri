// Exercise the packaged game in an offline origin with browser storage enabled.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function run(browser) {
  const page = await browser.newPage({offline:true, viewport:{width:1360,height:820}});
  const errors = [];
  page.setDefaultTimeout(120000);
  const url = 'http://127.0.0.1:37991/';
  await page.route('**/*', route => {
    if (route.request().url() === url) {
      return route.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync('dist/index.html')});
    }
    errors.push(route.request().url());
    return route.abort();
  });
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type()==='error') errors.push(m.text()); });
  const read = () => page.evaluate(() => game);
  const click = a => page.locator('[data-act="'+a+'"]').click();
  const shot = async (name, width=1360, height=820) => {
    if(!process.env.MOMOKURI_SHOTS)return;
    await page.setViewportSize({width,height});
    await page.waitForTimeout(850);
    await page.screenshot({path:path.join(process.env.MOMOKURI_SHOTS,name+'.png'),fullPage:true});
  };
  async function settled() {
    await page.waitForFunction(() => !pending);
    assert.deepEqual(errors,[]);
    assert.equal(await page.locator('#notice:visible').count(),0,
      await page.locator('#notice').textContent());
    return read();
  }
  async function advance(a) {
    await click(a);
    return settled();
  }
  async function submit(form) {
    await page.locator('#'+form+' button:not([type=button])').click();
    return settled();
  }
  async function download(action) {
    const result=page.waitForEvent('download');
    await click(action);
    const file=await result;
    return JSON.parse(fs.readFileSync(await file.path(),'utf8'));
  }
  async function open(data) {
    await click('archive');
    await page.setInputFiles('#record-file',{name:'test.json',mimeType:'application/json',
      buffer:Buffer.from(JSON.stringify(data))});
    await page.waitForFunction(()=>game || pending || !document.querySelector('#notice').hidden);
  }
  async function play() {
    let s=await read();
    for (let step=0;step<140&&!s.outcome;step++) {
      if (s.need) {
        await click('seat:'+s.targets[0]);
        s=await submit('choose');
      } else if (s.phase==='day' && s.alive.includes(s.human)) {
        s=await advance('end_day');
      } else s=await advance('step');
    }
    assert.ok(s.outcome);
    return s;
  }
  await page.goto(url);
  await page.evaluate(n=>{
    crypto.getRandomValues = x=>{x[0]=2;return x};
    const post=worker.postMessage.bind(worker);
    worker.postMessage=c=>post(c.type==='start'?{...c,samples:n}:c);
  },Number(process.env.MOMOKURI_SAMPLES||1));
  await page.selectOption('#requested','seer');
  await advance('start');
  await click('seat:3');
  const dawn=await submit('choose');
  await click('claim');
  await submit('claim-form');
  const to=dawn.targets.find(i=>i!==3);
  await page.fill('#text','席'+to+'、リリィをどう思う？');
  const question=await submit('say');
  assert.equal(question.events.at(-1).dialogue.kind,'opinion');
  const reply=await advance('step');
  assert.equal(reply.events.at(-1).actor,to);
  assert.ok(reply.events.at(-1).dialogue.reply_to);
  await page.locator('.reference').last().click();
  assert.match(await page.locator('#modal').textContent(),/リリィをどう思う/);
  await click('close');
  await click('ask');
  await page.selectOption('#topic','suspect');
  await page.selectOption('#object','3');
  const suspicion=await submit('request');
  assert.equal(suspicion.events.at(-1).dialogue.kind,'suspect');
  await page.fill('#text','席3に投票したい');
  const promised=await submit('say');
  assert.ok(promised.commitments.votes.some(([i,t])=>i===promised.human&&t===3));
  await click('ask');
  await click('pledges');
  await advance('reply:投票宣言を撤回します');
  assert.ok(!(await read()).commitments.votes.some(([i])=>i===promised.human));
  await shot('conversation');
  await click('seat:3');await click('early:3');
  await submit('choose');
  const checkpoint=await read();
  assert.equal(checkpoint.own_vote,3);
  await click('archive');
  const save=await download('export');
  assert.ok(save.record);
  assert.equal(save.record.roles,undefined);
  await page.reload();
  assert.ok(await page.locator('[data-act="load:running"]').isVisible());
  await shot('resume',390,844);
  assert.deepEqual(await advance('load:running'),checkpoint);
  await click('leave');await click('exit');
  await click('start');
  assert.equal(await page.locator('[data-act=replace-match]').count(),1);
  await page.getByRole('button',{name:'戻る'}).click();
  await click('archive');
  await shot('archive');
  await click('forget:running');await click('delete:running');await click('close');
  const broken=structuredClone(save);
  broken.record.actions[0].target=2;
  await open(broken);
  await page.waitForSelector('#notice:visible');
  assert.equal(await read(),null);
  await page.reload();
  await open(save);
  assert.deepEqual(await settled(),checkpoint);
  const result=await play();
  await click('tab:thoughts');
  await page.getByText('宣言と実行を照合',{exact:true}).click();
  assert.ok(await page.getByText('変更・撤回の履歴',{exact:true}).first().isVisible());
  await click('tab:result');
  const endFile=await download('download');
  assert.equal(endFile.record.position[1],'ended');
  assert.ok(endFile.review.decisions.length);
  if(process.env.MOMOKURI_SHOTS){
    fs.writeFileSync(path.join(process.env.MOMOKURI_SHOTS,'example-A.json'),JSON.stringify(endFile,null,2));
  }
  assert.ok(await page.evaluate(()=>!localStorage.getItem('momokuri-11:running')));
  let s=await advance('replay');
  assert.equal(s.replay.index,0);
  assert.equal(s.review,null);
  assert.equal(s.roles.filter(Boolean).length,0);
  assert.equal(s.events.length,0);
  const chapters=s.replay.chapters;
  await page.selectOption('#pov','1');
  s=await settled();
  assert.equal(s.roles[1],'seer');
  assert.equal(s.private.length,0);
  await page.selectOption('#chapter',String(chapters.find(c=>c.phase==='day').index));
  s=await settled();
  assert.deepEqual(s.private,dawn.private);
  assert.equal(s.claims[1],null);
  s=await advance('next');
  assert.equal(s.claims[1],'seer');
  await advance('prev');
  s=await advance('reveal');
  assert.deepEqual(s.roles,result.roles);
  await click('tab:log');
  for(let i=0;i<3;i++)s=await advance('next');
  await shot('replay');
  await shot('replay-mobile',375,800);
  const start=s.replay.index;
  await click('auto');
  await page.waitForFunction(i=>game.replay.index>i,start);
  await advance('auto');
  await page.locator('#seek').press('End');
  s=await settled();
  assert.equal(s.replay.index,s.replay.last);
  assert.deepEqual(s.outcome,result.outcome);
  await page.locator('#seek').press('Home');
  s=await settled();
  assert.equal(s.replay.index,0);
  assert.equal(s.private.length,0);
  assert.deepEqual(await advance('result'),result);
  await click('again');
  // The engine must reconstruct from inputs, not trust any imported HTML, roles or result.
  endFile.events=[{text:'edited'}];endFile.roles=[];
  await open(endFile);
  await page.waitForFunction(()=>game?.replay?.index===0);
  assert.deepEqual(await advance('result'),result);
  const forecast=result.review.calibration;
  assert.ok(forecast.active && forecast.rows.length);
  assert.ok(forecast.rows.every(row=>row.actor!==result.human));
  await click('tab:thoughts');
  assert.ok(result.review.neural.days.length);
  assert.ok(result.review.neural.days.every(d=>d.votes.every(v=>v.actor!==result.human)));
  await page.locator('.neural > summary').click();
  await page.locator('.neural details summary').first().click();
  assert.match(await page.locator('.neural').innerText(),/各席が人狼である確率/);
  assert.match(await page.locator('.neural').innerText(),/実際の初票に付けた確率/);
  await page.locator('.forecast > summary').click();
  await page.locator('.forecast details summary').first().click();
  assert.match(await page.locator('.forecast').innerText(),/この村の予測誤差/);
  assert.match(await page.locator('.forecast').innerText(),/実際の投票先/);
  assert.deepEqual(errors,[]);
  console.log('PASS 途中保存・再読込・破損検出・早期投票・発言参照・リプレイ・視点・終局記録',result.outcome.side);
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true});
  try {await run(browser);}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
