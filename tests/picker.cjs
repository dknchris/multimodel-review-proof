// Optional browser regression tests. Run with "node tests/picker.cjs" and Playwright available.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { chromium } = require('playwright');

const python = (...args) => execFileSync('python3', ['-B', ...args], {
  cwd: path.resolve(__dirname, '..'), encoding: 'utf8'
});
const pageTemplate = python('-c', 'from scripts.widget_page import PAGE; print(PAGE)');
const helper = (...args) => python('scripts/mmr.py', ...args);

async function openPicker(browser, fast) {
  const widget = helper('picker', '--offline', ...(fast ? ['--fast'] : [])).split('Widget code:\n')[1];
  const page = await browser.newPage({ offline: true });
  page.setDefaultTimeout(3000);
  await page.setContent(pageTemplate.replace('WIDGET', () => widget));
  await page.evaluate(() => { window.sendPrompt = text => { window.sent = text; }; });
  return page;
}

async function checkLayout(page, width) {
  await page.setViewportSize({ width, height: 1100 });
  const view = await page.evaluate(() => {
    const wrap = document.querySelector('#wrap');
    wrap.style.width = 'auto';
    const section = getComputedStyle(document.querySelector('#mm .rs'));
    const heading = getComputedStyle(document.querySelector('#mm .rh'));
    const controls = wrap.querySelectorAll('.b, .pb span, .rw, .n, .cd, .sg');
    return {
      divider: parseFloat(section.borderTopWidth),
      gap: parseFloat(section.paddingTop),
      weight: parseFloat(heading.fontWeight),
      overflow: Array.from(controls).filter(el => el.scrollWidth > el.clientWidth + 1)
        .map(el => el.textContent.trim())
    };
  });
  assert.ok(view.divider > 0 && view.gap >= 10 && view.weight >= 500, 'Rounds needs a divider, padding and heading');
  assert.deepEqual(view.overflow, [], 'Clipped controls at width ' + width);
}

async function submit(page, expected) {
  await page.locator('#go').click();
  const sent = await page.evaluate(() => window.sent);
  assert.equal(sent, 'Start the review with ' + expected + '.');
  const parsed = helper('options', sent.slice('Start the review with '.length));
  assert.ok(parsed.includes('Init: --spec "' + expected + '"'), parsed);
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
  try {
    const plain = await openPicker(browser, false);
    assert.equal(await plain.locator('.fz[aria-pressed="true"]').count(), 0);
    await checkLayout(plain, 712);
    await submit(plain, 'terra:max astra:xhigh spare:2');

    const page = await openPicker(browser, true);
    const click = name => page.getByRole('button', { name, exact: true }).click();
    assert.equal(await page.locator('.fz[aria-pressed="true"]').count(), 2);
    await click('Terra fast mode');
    await click('Add Opus');
    await click('More Spare rounds');
    assert.equal(await page.locator('#roundCount').innerText(), 'Up to 11 rounds');
    assert.equal(await page.locator('.fz[aria-pressed]').count(), 2);
    assert.equal(await page.locator('.fz[aria-pressed="true"]').count(), 1);
    for (const width of [320, 390, 500, 600, 712]) await checkLayout(page, width);
    await submit(page, 'terra:max astra:xhigh:fast opus:xhigh spare:3');
    console.log('Picker layout, individual speed switches and typed options passed.');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
