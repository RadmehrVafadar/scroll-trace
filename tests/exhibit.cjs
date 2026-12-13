// Offline end-to-end coverage for the four linked views in surface_spatial_demo.py.
const assert = require("node:assert/strict");
const { readFile } = require("node:fs/promises");
const { resolve } = require("node:path");
const { chromium } = require("playwright");

async function check() {
  const file = resolve(process.argv[2] || "private-preview/review.html");
  const html = await readFile(file, "utf8");
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage({offline: true, viewport: {width: 1440, height: 900}});
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", req => { if (/^https?:/.test(req.url())) errors.push(req.url()); });
    await page.setContent(html);
    await page.evaluate(() => document.fonts.ready);
    const get = id => page.locator("#" + id);
    const click = id => get(id).click();
    const text = id => get(id).textContent();
    const frame = () => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const widthCheck = async () => {
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), await page.title());
    };
    assert.ok(await get("cover").isVisible());
    assert.equal(await text("cover-hits"), "95.073%");
    assert.equal(await text("cover-contacts"), "0.321%");
    await frame();
    const lens = get("cover-plane");
    const image = () => lens.evaluate(el => el.toDataURL());
    const first = await image();
    assert.ok(first.length > 20000);
    await lens.press("ArrowRight");
    await frame();
    assert.equal((await text("cover-lens")).trim(), "Reset lens");
    assert.notEqual(await image(), first);
    await lens.press("Home");
    await frame();
    assert.equal((await text("cover-lens")).trim(), "Drag the lens");
    // Edge may round a color channel differently when redrawing the same plane.
    const resetError = await page.evaluate(async urls => {
      const pixels = await Promise.all(urls.map(async url => {
        const img = new Image();
        img.src = url;
        await img.decode();
        const ctx = new OffscreenCanvas(img.width, img.height).getContext("2d");
        ctx.drawImage(img, 0, 0);
        return ctx.getImageData(0, 0, img.width, img.height).data;
      }));
      const [before, after] = pixels;
      if (before.length !== after.length) return Infinity;
      let sum = 0;
      for (let i = 0; i < before.length; i++) sum += Math.abs(before[i] - after[i]);
      return sum / before.length;
    }, [first, await image()]);
    assert.ok(resetError < 0.1, `Lens reset mean pixel error: ${resetError}`);

    // First visit used to ask the player to pause a patch before a patch existed.
    await click("nav-film");
    assert.deepEqual(errors, []);
    assert.equal(await get("film-scrub").inputValue(), "1");
    await click("nav-cover");
    await click("cover-play");
    assert.equal(await get("film-play").getAttribute("data-mode"), "pause");
    await page.waitForFunction(() => +document.querySelector("#film-scrub").value > 1);
    await click("film-play");
    const seek = n => get("film-scrub").evaluate((el, value) => {
      el.value = String(value);
      el.dispatchEvent(new Event("input"));
    }, n);
    await seek(15);
    assert.equal(await text("film-spatial-wrong"), "1");
    assert.equal(await get("film-overlay").getAttribute("aria-pressed"), "true");
    await click("film-overlay");
    assert.ok(await get("film-key").isHidden());
    await click("film-overlay");
    assert.ok(await get("film-key").isVisible());
    await page.keyboard.press("ArrowLeft");
    assert.equal(await get("film-scrub").inputValue(), "14");
    await page.keyboard.press("ArrowRight");
    assert.equal(await get("film-scrub").inputValue(), "15");
    await click("film-lab");
    assert.equal(await get("case").inputValue(), "1");
    assert.equal(await get("slice").inputValue(), "14");
    await click("nav-film");
    assert.equal(await get("film-scrub").inputValue(), "15");
    for (const [choice, count, center, spatial] of [["gain",28,[576,66],[605,1]],["loss",29,[674,1],[648,0]]]) {
      await click("film-" + choice);
      await seek(count);
      for (const [method, measured] of [["center",center], ["spatial",spatial]]) {
        assert.equal(await text("film-" + method + "-hits"), String(measured[0]));
        assert.equal(await text("film-" + method + "-wrong"), String(measured[1]));
      }
    }
    await click("film-results");
    assert.equal(await get("ev-rows").locator("button").count(), 14);
    assert.match(await text("ev-delta"), /62\.7/);
    await click("ev-accuracy");
    assert.match(await text("ev-delta"), /11,286/);
    const panel = JSON.parse(await text("panel"));
    for (const [name, region] of Object.entries(panel.regions)) {
      await page.locator('#ev-rows [data-region="' + name + '"]').click();
      const table = await text("ev-table");
      for (const method of ["center","context","spatial"]) {
        const hit = (100 * region.methods[method].target / region.eligible).toFixed(3);
        assert.ok(table.includes(hit), name + " " + method + " " + hit);
      }
    }
    await click("ev-contacts");
    await click("home");
    await click("cover-pin");
    assert.equal(await get("case").inputValue(), "0");
    await click("inspect");
    assert.equal(await get("slice").inputValue(), "26");
    for (const width of [320, 390, 768, 820, 1024, 1366]) {
      await page.setViewportSize({width, height: 844});
      for (const id of ["cover","film","evidence","lab"]) {
        await click("nav-" + id);
        await frame();
        await widthCheck();
      }
    }
    assert.deepEqual(errors, []);
    console.log("Passed offline exhibit, registered lens, replay scores, linked 3D section, 13 result rows and six widths.");
  } finally {
    await browser.close();
  }
}

check().catch(error => { console.error(error); process.exitCode = 1; });
