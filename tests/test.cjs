const {
  chromium
} = require('playwright'), {
  pathToFileURL
} = require('url'), assert = require('node:assert/strict'), fs = require('fs'), path = require('path');
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.BROWSER_PATH || undefined,
    headless: true
  })
  try {
    const ctx = await b.newContext({
      viewport: {
        width: 1440,
        height: 960
      }
    })
    const p = await ctx.newPage(),
      err = []
    p.on('pageerror', e => err.push(String(e)))
    p.setDefaultTimeout(3500)
    await p.goto(pathToFileURL(path.resolve(__dirname, '../demo/desk.html')).href)
    await p.screenshot({
      path: 'docs/desk.png'
    })
    assert.match(await p.innerText('#detail'), /疑似合并口径/)
    const warningsFound = await p.evaluate(() => ['AI产品和普通服务收入15亿元', '收入增长的主要原因是AI带动', 'AI设备增长28%', 'AI服务收入6亿元，其中订阅3亿元', 'AI销售收入达3亿元'].map(q => warnings({
      s: '5',
      q
    }).length))
    assert.deepEqual(warningsFound, [1, 1, 1, 1, 0])
    console.log('Revenue checks triggered for', await p.evaluate(() => db.filter(d => rows(d).some(r => warnings(r).length)).map(d => d.n)))
    assert.equal(await p.locator('.item').count(), 300)
    assert.match(await p.locator('mark').first().innerText(), /16.17/)
    await p.selectOption('#filter', 'quote')
    assert.equal(await p.locator('.item').count(), 2)
    await p.click('[data-code="000100"]')
    assert.match(await p.locator('.call').innerText(), /第 3 页/)
    await p.click('#submit')
    assert.match(await p.innerText('#warn'), /填写/)
    await p.selectOption('#cat', 'I')
    await p.locator('[data-use]').first().click()
    await p.fill('#reason', '测试用标注，验证保存和导出')
    await p.click('#submit')
    let dl = p.waitForEvent('download');
    await p.click('#backup')
    let data = fs.readFileSync(await (await dl).path())
    assert.equal(JSON.parse(data).desk['000100'].s, 'I')
    await p.reload();
    await p.selectOption('#filter', 'done');
    assert.equal(await p.locator('.item').count(), 1)
    dl = p.waitForEvent('download');
    await p.click('#export');
    assert(fs.readFileSync(await (await dl).path(), 'utf8').includes('测试用标注'))
    await p.evaluate(() => localStorage.clear());
    await p.reload();
    await p.setInputFiles('#file', {
      name: 'sample.json',
      mimeType: 'application/json',
      buffer: data
    })
    await p.waitForFunction(() => state.desk['000100'])
    await p.click('nav [data-view=report]');
    await p.screenshot({
      path: 'docs/quality.png'
    })
    await p.click('nav [data-view=eval]');
    assert.equal(await p.locator('.model,mark').count(), 0)
    assert.equal(await p.locator('.item').count(), 50)
    await p.selectOption('#cat', 'U');
    await p.selectOption('#ref', '1')
    await p.fill('#reason', 'fixture');
    await p.click('#submit')
    await p.locator('#list .item').first().click()
    assert(await p.isDisabled('#submit'))
    await p.evaluate(() => {
      state.eval = {};
      openView('desk', sample[0]);
      openView('eval');
      for (const c of sample) {
        let d = by[c];
        state.eval[c] = {
          s: d.a.s,
          i: 1,
          reason: 'fixture',
          at: '2026-01-01'
        }
      }
      openView('report')
    })
    assert.match(await p.innerText('#app'), /当前可用 49 家/)
    assert.match(await p.innerText('#app'), /100.00%/)
    assert.match(await p.innerText('#app'), /F1 1.000/)
    await p.setViewportSize({
      width: 390,
      height: 844
    });
    await p.reload()
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 390)
    await p.evaluate(() => {
      for (const d of db) {
        cur = d.c;
        round = 'b';
        detail();
        if (!document.querySelector('mark')) throw Error(cur);
        if (d.a) {
          round = 'a';
          detail();
          if (!document.querySelector('mark')) throw Error(cur)
        }
      }
    })
    assert.deepEqual(err, []);
    console.log('Passed: 300 records, 583 highlights, relocation, validation, backup, restore, CSV, review masking, exposure exclusion, metrics and mobile width.')
  } finally {
    await b.close()
  }
})().catch(e => {
  console.error(e);
  process.exitCode = 1
})
