// Exercise the real private review built by surface_spatial_demo.py.
const assert = require("node:assert/strict");
const { readFile } = require("node:fs/promises");
const { dirname, join, resolve } = require("node:path");
const { chromium } = require("playwright");

async function run() {
  const file = resolve(process.argv[2] || "private-preview/review.html");
  const screenshots = process.argv[3];
  const proof = JSON.parse(await readFile(join(dirname(file), "example.json"), "utf8"));
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined,
    downloadsPath: dirname(file),
  });
  try {
    const page = await browser.newPage({offline: true, viewport: {width: 1366, height: 900}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => { if (/^https?:/.test(request.url())) errors.push(request.url()); });
    await page.setContent(await readFile(file, "utf8"));
    const $ = id => page.locator("#" + id);
    const pixels = id => $(id).evaluate(node => {
      const data = node.getContext("2d").getImageData(0, 0, node.width, node.height).data;
      let checksum = 0;
      for (let index = 0; index < data.length; index += 19) checksum = (31 * checksum + data[index]) | 0;
      return checksum;
    });
    const screenshot = async name => {
      if (screenshots) await page.screenshot({path: join(screenshots, name + ".png"), fullPage: true});
    };
    await $("nav-lab").click();
    assert.equal(await $("method").inputValue(), "spatial");
    assert.equal(await $("method").locator("option").count(), 2);
    assert.ok(await $("compare").isChecked());
    assert.ok(await $("flag-control").isHidden());
    assert.ok(await $("ids").isHidden());
    assert.ok(await $("comparison").isHidden());
    assert.match(await $("summary").innerText(), /1,225 of 1,225/);
    assert.match(await $("jump").innerText(), /35\.51 voxels/);
    assert.match(await $("description").innerText(), /Unlabeled native CT/);
    const section = await pixels("raw"), paired = await pixels("traced"), mesh = await pixels("mesh");
    await $("compare").uncheck();
    assert.notEqual(await pixels("traced"), paired);
    assert.equal(await pixels("raw"), section);
    await $("compare").check();
    assert.equal(await pixels("traced"), paired);
    await $("depth").press("ArrowLeft");
    assert.equal(await $("distance").innerText(), "-1 vx");
    assert.notEqual(await pixels("mesh"), mesh);
    assert.equal(await pixels("traced"), paired);
    await $("depth").press("ArrowRight");
    await $("method").selectOption("center");
    assert.ok(await $("compare").isDisabled());
    assert.notEqual(await pixels("traced"), paired);
    await $("inspect").click();
    const [[u], [v]] = proof.native.largest_jump.vertices;
    assert.equal(await $("slice").inputValue(), String(u));
    assert.equal(await $("method").inputValue(), "spatial");
    assert.notEqual(await pixels("raw"), section);
    await screenshot("desktop");
    await $("inspect").click();
    assert.equal(await $("slice").inputValue(), String(v));

    const download = page.waitForEvent("download");
    await $("export").click();
    const obj = await readFile(await (await download).path(), "utf8");
    assert.equal(obj.match(/^v /gm).length, 1225);
    assert.equal(obj.match(/^f /gm).length, 2304);
    assert.doesNotMatch(obj, /NaN|Infinity/);
    const vertices = obj.split("\n").filter(line => line.startsWith("v ")).map(line => line.split(" ").slice(1).map(Number));
    for (const mark of proof.native.control_points_xyz) {
      assert.ok(vertices.some(vertex => Math.hypot(...vertex.map((value, i) => value - mark[i])) < .002));
    }

    for (const [i, example] of proof.development.examples.entries()) {
      await $("case").selectOption(String(i + 1));
      assert.match(await $("description").innerText(), /Four simulated marks/);
      assert.ok(await $("jump").isHidden());
      assert.ok(await $("ids").isVisible());
      assert.ok(await $("inspect").isHidden());
      assert.equal(await $("slice").inputValue(), String(example.section - 1));
      assert.match(await $("denominator").innerText(), new RegExp(String(example.eligible)));
      const rows = $("measurements").locator("tr");
      for (const [index, key] of ["hits", "wrong", "unlabeled", "blank", "outside"].entries()) {
        assert.deepEqual(await rows.nth(index).locator("td").allTextContents(),
          ["center", "spatial"].map(name => String(example.methods[name][key])));
      }
      const labeled = await pixels("traced"), raw = await pixels("raw");
      await $("labels").uncheck();
      assert.notEqual(await pixels("traced"), labeled);
      assert.equal(await pixels("raw"), raw);
      await $("labels").check();
      await screenshot(example.kind);
    }

    await $("case").selectOption("0");
    await $("inspect").click();
    for (const width of [390, 320, 768, 1024]) {
      await page.setViewportSize({width, height: 844});
      await page.waitForFunction(() => document.querySelector("#mesh").height > 0);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (width === 390) await screenshot("mobile");
    }
    assert.deepEqual(errors, []);
    console.log("Passed real offline v5 demo, paired CT, offset, jump, development labels and counts, OBJ and responsive checks.");
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
