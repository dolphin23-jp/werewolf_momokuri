'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true});
 try {
 const html=fs.readFileSync(process.argv[2],'utf8');
 const page=await b.newPage({offline:true,viewport:{width:1280,height:900}});
 const errors=[];
 await page.route('**/*',route=>{
   if(route.request().url()==='http://127.0.0.1:37993/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
   errors.push(route.request().url());return route.abort();
 });
 page.on('pageerror',e=>{console.error(e.message);errors.push(e.message)});
 await page.goto('http://127.0.0.1:37993/');
 assert.equal(await page.locator('#steps button').count(),16);
 assert.equal(await page.locator('#pair').count(),0);
 const shot=async name=>{if(process.env.STUDIO_SCREEN)await page.screenshot({path:process.env.STUDIO_SCREEN+name+'.png'})};
 await shot('start');
 await page.selectOption('[name=target]','3');
 await page.selectOption('[name=mode]','declare');
 await page.fill('[name=note]','<b>HTML</b>');
 await page.fill('[name=idea]','レオン、誰を疑ってる？');
 await page.click('#rate .primary');
 assert.equal(await page.locator('#pair .result').count(),2);
 assert.equal(await page.locator('#left').inputValue(),'5');
 console.log(await page.locator('#pair h3.test').innerText());
 await page.click('#jump');await page.waitForTimeout(700);await shot('compare');
 await page.selectOption('#reaction','reasonable');
 await page.click('#run');
 await page.waitForFunction(()=>!document.querySelector('#run').disabled,null,{timeout:240000});
 console.log(await page.locator('#status').innerText());
 assert.match(await page.locator('#live').innerText(),/質問 ／ 宛先 レオン/);
 await page.setViewportSize({width:375,height:820});
 await page.reload();
 assert.equal(await page.locator('#case').innerText().then(x=>x.includes('02')),true);
 for(let i=1;i<16;i++){
   await page.click('[data-n="'+i+'"]');
   assert.equal(await page.locator('#after .result').count(),0);
   assert.equal(await page.evaluate(()=>document.body.scrollWidth),375);
   if(i===1){
    await page.selectOption('[name=target]','8');
    await page.selectOption('[name=mode]','quiet');
    await page.click('#rate .primary');
   }else await page.click('#skip');
   await page.selectOption('#right','4');
   assert.equal(await page.locator('#pair .result').count(),2);
   assert.equal(await page.evaluate(()=>document.body.scrollWidth),375);
 }
 await page.click('[data-n="0"]');
 await page.fill('#post','検証用の補足');
 const [download]=await Promise.all([page.waitForEvent('download'),page.click('#save')]);
 const data=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
 assert.equal(data.answers.length,16);
 assert.equal(data.answers[0].trials[0].meaning,'質問');
 assert.equal(data.answers[0].reactions['1-5'],'reasonable');
 assert.equal(data.answers[0].post,'検証用の補足');
 const model=await page.evaluate(()=>learn(null));
 assert.equal(model.used,2);assert.equal(model.voiced,2);
 if(process.env.STUDIO_CHECK)fs.writeFileSync(process.env.STUDIO_CHECK,JSON.stringify({data,model}));
 await page.evaluate(()=>localStorage.clear());
 await page.reload();
 await page.setInputFiles('#file',await download.path());
 await page.waitForSelector('#pair');
 assert.equal(await page.inputValue('#reaction'),'reasonable');
 assert.equal(await page.inputValue('#post'),'検証用の補足');
 assert.deepEqual(errors,[]);
 console.log('PASS offline study, matching, custom branch, feedback persistence and roundtrip');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
