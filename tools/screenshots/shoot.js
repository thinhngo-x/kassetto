// The README screenshots, from the seeded demo stack (seed.py): dark theme, one song playing, Autoplay's picks next.
//   docker run --rm --network host -v "$PWD":/w -e NODE_PATH=/usr/src/app/node_modules \
//     zenika/alpine-chrome:with-puppeteer node /w/tools/screenshots/shoot.js
// Writes docs/screenshots/*.webp. KASSETTO_URL: the demo stack (default http://127.0.0.1:18090).
const puppeteer = require('puppeteer')
const URL = process.env.KASSETTO_URL || 'http://127.0.0.1:18090'
const OUT = '/w/docs/screenshots'
const wait = (ms) => new Promise((r) => setTimeout(r, ms))

async function page(b, w, h, scale) {
  const p = await b.newPage()
  await p.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: 'dark' }])
  await p.setViewport({ width: w, height: h, deviceScaleFactor: scale, isMobile: w < 600, hasTouch: w < 600 })
  // the last liked song: the queue ends there, so Autoplay fills Up next with picks, each with its reason
  await p.goto(URL + '/#/library', { waitUntil: 'networkidle2' })
  await wait(2000)
  await p.evaluate(() => {
    const h = [...document.querySelectorAll('h2')].find((e) => e.textContent.startsWith('Liked songs'))
    const rows = h.parentElement.querySelectorAll('.row')
    rows[rows.length - 1].click()
  })
  await wait(12000)                                              // the song downloads, the picks arrive, the cover tints the page
  return p
}

;(async () => {
  const b = await puppeteer.launch({ args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'],
    executablePath: '/usr/bin/chromium-browser' })

  // a phone (both pages share one browser, i.e. one device: no "Continue here" card)
  const m = await page(b, 390, 844, 2)
  await m.click('.mini'); await wait(2000)
  await m.screenshot({ path: `${OUT}/phone-player.webp`, type: 'webp', quality: 85 })
  // a pick's menu says why it was picked: the most telling reason in Up next
  const picked = await m.evaluate(() => {
    const rows = [...document.querySelectorAll('.row:has(.why)')]
    for (const re of [/^Because/, /^New artist/, /^Sounds like/, /./]) {
      const r = rows.find((e) => re.test(e.querySelector('.why').title))
      if (r) { r.querySelector('[aria-label="More options"]').click(); return r.querySelector('.why').title }
    }
    return null
  })
  console.log('reason shown:', picked)
  if (picked) { await wait(1200); await m.screenshot({ path: `${OUT}/phone-why.webp`, type: 'webp', quality: 85 }) }

  const d = await page(b, 1440, 900, 1)
  await d.goto(URL + '/#/', { waitUntil: 'networkidle2' }); await wait(3000)
  await d.evaluate(() => {                                       // YouTube's regional shelf: it follows the server's address
    for (const h of document.querySelectorAll('h2')) if (/New releases/.test(h.textContent)) h.parentElement.style.display = 'none'
  })
  await d.click('[aria-label="Queue"]'); await wait(1500)
  await d.screenshot({ path: `${OUT}/desktop-home.webp`, type: 'webp', quality: 85 })
  await b.close()
})()
