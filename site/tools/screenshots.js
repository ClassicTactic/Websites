// Regenerates the example thumbnails in assets/previews/ and an OG image.
// Usage: python3 -m http.server 8765 &  then  node tools/screenshots.js
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://localhost:8765";
const SLUGS = ["plumber", "salon", "landscaping", "auto-repair", "bakery", "cleaning"];
(async () => {
  const browser = await chromium.launch();
  const hideBar = () => document.querySelectorAll(".yb-demo,.yb-spacer").forEach((e) => e.remove());
  for (const slug of SLUGS) {
    for (const [suffix, vp] of [["", { width: 1280, height: 880 }], ["-mobile", { width: 390, height: 800 }]]) {
      const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
      await page.goto(`${BASE}/examples/${slug}/`, { waitUntil: "networkidle" });
      await page.evaluate(hideBar);
      await page.screenshot({ path: `assets/previews/${slug}${suffix}.jpg`, type: "jpeg", quality: 82 });
      await page.close();
    }
  }
  const og = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  await og.goto(`${BASE}/`, { waitUntil: "networkidle" });
  await og.screenshot({ path: "assets/previews/og.jpg", type: "jpeg", quality: 82 });
  await browser.close();
})();
