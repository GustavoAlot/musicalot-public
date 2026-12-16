import {spawn} from 'node:child_process';
import {mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const output = fileURLToPath(new URL('../assets/showcase/', import.meta.url));
const server = spawn(process.env.SHOWCASE_PYTHON || 'python', ['scripts/showcase.py', '--port', '0'], {
  cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
});
let browser;
const results = [];
try {
  const origin = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error('The fictional showcase server did not start.')), 15000);
    let stdout = '';
    server.stdout.on('data', chunk => {
      stdout += chunk;
      const match = stdout.match(/Showcase local: (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) { clearTimeout(timeout); resolve(match[1]); }
    });
    server.once('error', error => { clearTimeout(timeout); reject(error); });
    server.once('exit', code => { clearTimeout(timeout); reject(Error(`Showcase server exited: ${code}`)); });
  });
  await mkdir(output, {recursive: true});
  browser = await chromium.launch({headless: true});
  for (const device of ['desktop', 'mobile']) {
    const context = await browser.newContext({
      viewport: device === 'desktop' ? {width: 1440, height: 1100} : {width: 390, height: 844},
      deviceScaleFactor: device === 'desktop' ? 1 : 2,
      isMobile: device === 'mobile', hasTouch: device === 'mobile',
      locale: 'pt-BR', colorScheme: 'dark', reducedMotion: 'reduce',
    });
    // These captures must never contact music providers or any personal account.
    await context.route('**/*', route => {
      if (new URL(route.request().url()).origin === origin) return route.continue();
      return route.abort();
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    for (const scene of ['landing', 'workspace', 'review']) {
      await page.goto(`${origin}/?scene=${scene}`, {waitUntil: 'networkidle'});
      await page.evaluate(() => document.fonts.ready);
      if (scene === 'landing') {
        await page.locator('#public-welcome').waitFor({state: 'visible'});
      } else {
        await page.locator('[data-task="showcase-transfer"]').waitFor({state: 'visible'});
      }
      if (scene === 'review') {
        await page.locator('#detail').waitFor({state: 'visible'});
        if (device === 'desktop') await page.locator('.candidate-picker summary').first().click();
        else await page.locator('.review-tabs [data-filter="not_found"]').click();
      }
      if (await page.locator('#notice').isVisible()) throw Error(await page.locator('#notice-text').innerText());
      if (errors.length) throw Error(errors.join('\n'));
      const dimensions = await page.evaluate(() => ({
        viewport: window.innerWidth, content: document.documentElement.scrollWidth,
      }));
      if (dimensions.content > dimensions.viewport) throw Error(`Horizontal overflow: ${device}/${scene}`);
      const filename = `${scene}-${device}.png`;
      const settings = {path: output + filename, animations: 'disabled'};
      if (scene === 'review') {
        await page.locator('.task.selected').screenshot(settings);
      } else {
        await page.screenshot({...settings, fullPage: true});
      }
      results.push({file: filename, scene, device, viewport: dimensions.viewport, fictionalData: true});
      console.log(`Captured ${filename}`);
    }
    await context.close();
  }
  await writeFile(output + 'manifest.json', JSON.stringify({
    generator: 'Playwright with isolated Chromium', fictionalData: true, captures: results,
  }, null, 2) + '\n');
} finally {
  await browser?.close();
  server.kill();
}
