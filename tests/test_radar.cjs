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
    const radar = pathToFileURL(path.resolve(__dirname, '../demo/radar.html')).href
    await p.goto(radar)
    const roster = require('../data/market-list.json')
    const names = Object.assign({}, ...Object.values(roster.groups))
    const checked = await p.evaluate(names => {
      const counts = new Map()
      for (const d of docs) counts.set(d.code, (counts.get(d.code) || 0) + 1)
      for (const [code, name] of Object.entries(names)) {
        for (const q of [code, name]) {
          const result = lookup(q)
          if (result.length !== 1 || result[0] !== code) throw Error(q)
        }
        company(code)
        if ($('profile').querySelector('h1').textContent !== name + ' ' + code) throw Error(code)
        const links = $('history').querySelectorAll('b a')
        if (links.length !== (counts.get(code) || 0) ||
            [...links].some(a => a.hash !== '#company/' + code)) throw Error(code)
      }
      return directory.length
    }, names)
    assert.equal(checked, Object.keys(names).length)
    console.log('Verified codes, names, profiles and history for', checked, 'companies')
    await p.selectOption('#basket', 'bj')
    await p.fill('#query', '贵州茅台')
    await p.press('#query', 'Enter')
    await p.waitForURL(radar + '#company/600519')
    await p.reload()
    assert.match(await p.innerText('#profile h1'), /贵州茅台 600519/)
    assert.match(await p.innerText('#profile'), /定期报告摘录/)
    assert.match(await p.innerText('#history'), /暂未收录/)
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await p.click('#profile a[href*="desk.html"]')
    assert.match(await p.innerText('#detail'), /贵州茅台/)
    await p.goBack()
    const bj = Object.keys(roster.groups.bj)[0]
    for (const [q, code] of [
      ['五粮液', '000858'], ['万科A', '000002'], ['600519.SH', '600519'],
      ['sz002594', '002594'], [bj, bj], ['002236', '002236']
    ]) {
      await p.fill('#query', q)
      await p.click('#matches a')
      await p.waitForURL(radar + '#company/' + code)
      assert.equal(await p.innerText('#profile .identity'), code)
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    }
    await p.setViewportSize({width: 1366, height: 900})
    await p.screenshot({path: 'docs/company.png'})
    await p.check('#onlyAI')
    assert.equal(await p.locator('#history article').count(),
      await p.evaluate(() => docs.filter(d => d.code === '002236' && ai(d)).length))
    await p.click('.back')
    await p.click('#reset')
    await p.click('#list article:first-child b a')
    await p.waitForSelector('#profile h1')
    assert.deepEqual(errors, [])
    console.log('OK')
  } finally {
    await b.close()
  }
})().catch(e => {
  console.error(e);
  process.exitCode = 1
})
