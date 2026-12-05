// يصيّر ملفّات SVG الشعار إلى PNG شفّاف (Chromium من Playwright)
//   node tools/brand/render.cjs [المقاس=1024]
const { chromium } = require('playwright');
const fs = require('fs'); const path = require('path');
(async () => {
  const dir = path.join(__dirname, 'build');
  const size = Number(process.argv[2] || 1024);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: size, height: size } });
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.svg'))) {
    const svg = fs.readFileSync(path.join(dir, f), 'utf8').replace('width="1024" height="1024"', `width="${size}" height="${size}"`);
    await p.setContent(`<html><body style="margin:0;background:transparent">${svg}</body></html>`);
    await p.screenshot({ path: path.join(dir, f.replace('.svg', '.png')), omitBackground: true, clip: { x: 0, y: 0, width: size, height: size } });
    console.log('  ✔', f.replace('.svg', '.png'));
  }
  await b.close();
})();
