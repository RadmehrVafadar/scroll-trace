// Run against the offline review produced by surface_review.py, with or without --details.
const assert = require("node:assert/strict");
const { resolve, join } = require("node:path");
const { readFile, mkdir } = require("node:fs/promises");
const { chromium } = require("playwright");

async function run() {
  const file = resolve(process.argv[2] || "outputs/surface-review/review.html");
  const screenshots = process.argv[3];
  if (screenshots) await mkdir(screenshots, {recursive:true});
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined,
  });
  try {
    const page = await browser.newPage({offline: true, viewport: {width: 1366, height: 850}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => { if (/^https?:/.test(request.url())) errors.push(request.url()); });
    await page.setContent(await readFile(file, "utf8"));
    const take = async name => {
      if (screenshots) await page.screenshot({path: join(screenshots,name + ".png"), fullPage:true});
    };
    const checkWidth = async () => assert.ok(await page.evaluate(() =>
      document.documentElement.scrollWidth <= innerWidth));
    const hash = id => page.locator("#"+id).evaluate(canvas => {
      const data = canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
      let checksum = 0;
      for (let i=0; i<data.length; i+=28) checksum = (31 * checksum + data[i]) | 0;
      return checksum;
    });
    assert.deepEqual(errors, []);
    assert.match(await page.locator("#summary").innerText(), /5,775 of 5,775/);
    await checkWidth();
    await take("desktop");
    const initial = await hash("mesh"), section = await hash("raw");
    assert.notEqual(section, await hash("traced"));
    await page.locator("#next").click();
    assert.notEqual(await hash("raw"), section);
    assert.notEqual(await hash("mesh"), initial);
    await page.locator("#prev").click();
    assert.equal(await hash("raw"), section);
    await page.locator("#depth").press("ArrowLeft");
    assert.notEqual(await hash("mesh"), initial);
    assert.equal(await hash("raw"), section);
    await page.locator("#flat").click();
    assert.equal(await page.locator("#flat").getAttribute("aria-pressed"), "true");
    await page.locator("#reset").click();
    assert.equal(await hash("mesh"), initial);
    await page.locator("#inspect").click();
    assert.ok(await page.locator("#flags").isChecked());
    assert.match(await page.locator("#context").innerText(), /flagged in orange/);
    assert.notEqual(await hash("mesh"), initial);
    await take("flags");
    await page.locator("#reset").click();
    await page.locator("#mesh").press("ArrowLeft");
    await page.waitForFunction(() => document.getElementById("mesh").matches(":focus"));
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.notEqual(await hash("mesh"), initial);
    await page.locator("#grid").check();
    await page.locator("#compare").check();
    const download = page.waitForEvent("download");
    await page.locator("#export").click();
    const obj = await readFile(await (await download).path(), "utf8");
    assert.equal(obj.match(/^v /gm).length, 5775);
    assert.equal(obj.match(/^f /gm).length, 11248);
    assert.doesNotMatch(obj, /NaN|Infinity/);
    const vertices = obj.split("\n").filter(s => s.startsWith("v ")).map(s => s.split(" ").slice(1).map(Number));
    for (const [x,y] of [[70,80],[116,93],[162,108],[208,125]]) {
      assert.ok(vertices.some(p => Math.hypot(p[0]-11776-x,p[1]-14848-y,p[2]-12032-128) < .001));
    }
    await page.locator("#method").selectOption("cautious");
    assert.doesNotMatch(await page.locator("#summary").innerText(), /5,775 of 5,775/);
    await page.locator("#case").selectOption("1");
    assert.match(await page.locator("#summary").innerText(), /2,401 of 2,401/);
    const count = await page.locator("#case option").count();
    if (count === 5) {
      for (const index of ["2","3","4"]) {
        await page.locator("#case").selectOption(index);
        assert.ok(await page.locator("#labels").isVisible());
        const before = await hash("traced");
        await page.locator("#labels").uncheck();
        assert.notEqual(before, await hash("traced"));
        await page.locator("#labels").check();
        await page.locator("#compare").check();
      }
      await take("failure");
    } else assert.equal(count, 2);
    for (const width of [390,320,768,1024]) {
      await page.setViewportSize({width,height:844});
      await checkWidth();
      if (width === 390) await take("mobile");
    }
    assert.deepEqual(errors, []);
    console.log("Passed offline rendering, navigation, overlays, OBJ geometry and responsive layout.");
  } finally {
    await browser.close();
  }
}
run().catch(error => {console.error(error);process.exitCode=1;});
