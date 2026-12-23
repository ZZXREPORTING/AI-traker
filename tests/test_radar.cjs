const {
  chromium
} = require('playwright'), {
  pathToFileURL
} = require('url'), assert = require('node:assert/strict'), path = require('path');
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.BROWSER_PATH || undefined,
    headless: true
  })
  try {
    const p = await b.newPage({
        viewport: {
          width: 1366,
          height: 900
        }
      }),
      errors = []
    p.setDefaultTimeout(4000)
    p.on('pageerror', e => errors.push(String(e)))
    await p.goto(pathToFileURL(path.resolve(__dirname, '../demo/radar.html')).href)
    await p.screenshot({
      path: 'docs/radar.png'
    })
    console.log(await p.innerText('#metrics'), await p.innerText('#summary'))
    await p.selectOption('#filter', '全部公告')
    const docCount = async () => Number((await p.innerText('#summary')).split(' ')[0])
    const total = await docCount()
    const checkTotals = async () => {
      const displayed = await docCount()
      const values = await p.locator('#metrics strong').allTextContents()
      const pending = Number((await p.innerText('#metrics')).match(/未完成 (\d+)/)[1])
      assert.match(values[0], /^\d+\/\d+$/)
      assert.equal(Number(values[1]), displayed)
      assert.equal(Number(values[2]) + pending, displayed)
      await p.selectOption('#filter', '未完成')
      assert.equal(await docCount(), pending)
      await p.selectOption('#filter', '全部公告')
    }
    await checkTotals()
    let marketsTotal = 0
    for (const [id, label] of [
        ['sh', '沪市'],
        ['sz', '深市'],
        ['bj', '北交所']
      ]) {
      await p.selectOption('#basket', id)
      await checkTotals()
      assert((await docCount()) > 0)
      assert.match(await p.innerText('#list'), new RegExp(label))
      marketsTotal += await docCount()
    }
    assert.equal(marketsTotal, total)
    await p.selectOption('#basket', 'zz')
    await checkTotals()
    const extra = await docCount()
    assert(extra > 0)
    assert.match(await p.innerText('#list'), /中证 1000/)
    assert.doesNotMatch(await p.innerText('#list'), /·　沪深 300　·/)
    await p.fill('#query', '大华股份')
    assert.equal(await docCount(), 0)
    await p.fill('#query', '')
    await p.selectOption('#basket', 'hs')
    await checkTotals()
    assert((await docCount()) + extra < total)
    assert.match(await p.innerText('#list'), /沪深 300/)
    await p.click('#next')
    assert.match(await p.innerText('#num'), /^2 /)
    await p.click('#reset')
    assert.equal(await p.inputValue('#basket'), 'both')
    await p.fill('#query', '大华股份')
    assert.match(await p.innerText('#list'), /中标/)
    assert.match(await p.locator('section a').first().getAttribute('href'), /cninfo.com.cn.*pdf#page=\d+$/i)
    await p.click('#reset')
    await p.selectOption('#day', {
      index: 1
    })
    await p.setViewportSize({
      width: 390,
      height: 844
    })
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await p.click('nav a')
    assert.match(await p.innerText('#detail'), /昆仑万维/)
    assert.deepEqual(errors, [])
    console.log('OK')
  } finally {
    await b.close()
  }
})().catch(e => {
  console.error(e);
  process.exitCode = 1
})
