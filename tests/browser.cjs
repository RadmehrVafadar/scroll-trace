// Optional UI checks. The viewer itself runs without Playwright or Node.
const assert = require("node:assert/strict");
const { resolve } = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function run() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined,
  });
  try {
    const context = await browser.newContext({ offline: true, viewport: { width: 1366, height: 820 } });
    const page = await context.newPage();
    const errors = [];
    const remote = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (/^https?:/.test(request.url())) remote.push(request.url());
    });
    await page.goto(pathToFileURL(resolve(__dirname, "../replay.html")).href);
    const value = id => page.locator("#" + id).textContent();
    const state = () => page.locator("#verdict").getAttribute("data-state");
    const screenshots = process.env.REPLAY_SCREENSHOTS;
    const snap = async name => {
      if (screenshots) await page.screenshot({ path: resolve(screenshots, name + ".png"), fullPage: true });
    };
    const setRange = async (id, number) => {
      await page.locator("#" + id).evaluate((input, supplied) => {
        input.value = String(supplied);
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }, number);
    };
    const jump = page.getByRole("button", { name: "Go to event" });
    const mode = (name) => page.getByLabel("Detector", { exact: true }).selectOption(name);
    const choose = name => page.getByLabel("Trace example").selectOption({ label: name });

    assert.equal(await page.getByLabel("Trace example").locator("option:checked").textContent(), "Test B · 1 px");
    assert.equal(await value("step-value"), "1 px");
    assert.equal(await value("gap-value"), "82.93/100");
    assert.equal(await state(), "caught");
    const markerFill = id => page.locator(id).evaluate(el => getComputedStyle(el).fill);
    assert.equal(await markerFill("#point"), await markerFill("#chart-point"));
    await snap("desktop");
    await mode("gap");
    assert.equal(await state(), "missed");
    await mode("combined");
    await setRange("cutoff", 83);
    assert.equal(await state(), "missed");
    await setRange("cutoff", 63);
    await choose("Test B · 0 px");
    assert.equal(await value("label-change"), "37 → 38");
    assert.equal(await value("step-value"), "0 px");
    assert.equal(await state(), "caught");
    await choose("Test C · 0 px miss");
    assert.equal(await value("step-value"), "0 px");
    assert.equal(await state(), "missed");
    await choose("Test C · false alarm");
    assert.equal(await state(), "false_alarm");
    assert.equal(await value("label-change"), "368 → 368");
    await mode("gap");
    assert.equal(await state(), "same_sheet");
    await mode("combined");
    await choose("Test D · 1 px catch");
    assert.equal(await state(), "caught");
    assert.equal(await value("label-change"), "57 → 55");
    assert.equal(await value("gap-value"), "68.93/100");
    await choose("Abrupt crossing");
    await mode("gap");
    assert.equal(await state(), "caught");
    assert.equal(await value("label-change"), "242 → 241");
    assert.equal(await value("step-value"), "10 px");
    assert.equal(await value("column-value"), "129");
    await page.getByRole("button", { name: "Previous column" }).click();
    assert.equal(await state(), "same_sheet");
    await page.getByRole("button", { name: "Next column" }).click();
    assert.equal(await state(), "caught");
    await page.locator("#column").focus();
    await page.keyboard.press("Home");
    assert.equal(await state(), "seed");
    assert.equal(await page.locator("#previous").isDisabled(), true);
    await page.keyboard.press("End");
    assert.equal(await page.locator("#next").isDisabled(), true);
    await jump.click();
    await page.getByRole("button", { name: "Replay", exact: true }).click();
    await page.waitForFunction(() => Number(document.querySelector("#column").value) > 67);
    await page.getByRole("button", { name: "Pause", exact: true }).click();
    assert.equal(await value("play-text"), "Play");
    await setRange("column", 128);
    await page.getByRole("button", { name: "Play", exact: true }).click();
    await page.waitForFunction(() => document.querySelector("#play-text").textContent === "Play");
    assert.equal(await value("column-value"), "129");
    assert.equal(await state(), "caught");

    await choose("Close layers");
    assert.equal(await state(), "caught");
    assert.equal(await value("label-change"), "246 → 247");
    assert.equal(await value("step-value"), "4 px");
    assert.equal(await value("gap-value"), "17.14%");
    await setRange("cutoff", 18);
    assert.equal(await state(), "missed");
    await setRange("cutoff", 10);
    await mode("step");
    assert.equal(await state(), "missed");
    assert.equal(await value("cutoff-value"), "6 px");
    await setRange("cutoff", 4);
    assert.equal(await state(), "caught");
    await setRange("cutoff", 5);
    assert.equal(await state(), "missed");
    await page.getByLabel("Show sheet labels").uncheck();
    assert.equal(await page.locator("#mask-image").getAttribute("visibility"), "hidden");
    await page.getByLabel("Show sheet labels").check();
    await setRange("cutoff", 6);

    await choose("Same sheet");
    assert.equal(await state(), "false_alarm");
    assert.equal(await value("label-change"), "248 → 248");
    assert.equal(await value("step-value"), "8 px");
    assert.equal(await page.locator("#other-key").isVisible(), false);
    await setRange("cutoff", 9);
    assert.equal(await state(), "same_sheet");
    await mode("gap");
    assert.equal(await value("cutoff-value"), "10%");
    assert.equal(await value("gap-value"), "5.71%");
    assert.equal(await state(), "same_sheet");
    await setRange("column", 218);
    await page.getByRole("button", { name: "Play", exact: true }).click();
    await page.waitForFunction(() => document.querySelector("#play-text").textContent === "Replay");
    assert.equal(await value("column-value"), "219");

    await page.locator("#scan").click({ position: { x: 1, y: 20 } });
    assert.equal(await value("column-value"), "99");
    await page.locator("#chart").click({ position: { x: 1, y: 15 } });
    assert.equal(await value("column-value"), "99");
    await jump.click();
    assert.equal(await value("column-value"), "164");
    await page.getByRole("link", { name: "Data & method" }).click();
    assert.equal(await page.locator("#method").evaluate(el => el.open), true);
    await page.locator("#method > summary").click();
    await choose("Test A crossing");
    assert.equal(await state(), "caught");
    assert.equal(await value("gap-value"), "13.00%");
    await mode("step");
    assert.equal(await value("cutoff-value"), "9 px");
    await setRange("cutoff", 6);
    assert.equal(await state(), "missed");
    await mode("gap");
    await choose("Test B · 1 px");
    assert.equal(await state(), "missed");
    assert.equal(await value("gap-value"), "0.00%");
    assert.ok((await page.locator("#source-files").getAttribute("href")).includes("10192_03792_03792"));
    assert.deepEqual(await page.locator("#test-results th[scope=rowgroup]").allTextContents(), ["Test C", "Test D", "C + D"]);
    assert.deepEqual(await page.locator("#test-results tbody:last-of-type tr:last-child td").allTextContents(), ["0/67", "1/52", "328/564", "836"]);
    await page.locator(".dev-results > summary").click();
    assert.deepEqual(await page.locator("#development-results th[scope=rowgroup]").allTextContents(), ["Test A", "Test B"]);
    assert.deepEqual(await page.locator("#development-results tbody:last-of-type tr:last-child td").allTextContents(), ["22/68", "13/21", "37/119", "308"]);
    await page.locator(".dev-results > summary").click();
    await mode("combined");
    await choose("Test C · 0 px miss");
    await page.evaluate(() => window.scrollTo(0, 0));
    await snap("heldout-miss");
    await choose("Test B · 1 px");
    for (const width of [768, 390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert.ok(await page.locator(".results-scroll").first().evaluate(el => el.scrollWidth <= el.clientWidth));
      const numericCellsFit = await page.locator("#test-results td").evaluateAll(cells =>
        cells.every(cell => cell.scrollWidth <= cell.clientWidth && cell.getClientRects().length > 0)
      );
      assert.ok(numericCellsFit, `A result count overflows at ${width}px`);
      assert.ok(await page.getByLabel("Trace example").isVisible());
      await page.evaluate(() => window.scrollTo(0, 0));
      if (width === 390) await snap("mobile");
    }
    assert.deepEqual(remote, []);
    assert.deepEqual(errors, []);
    console.log("Offline replay passed nine cases, all three detectors, both result tables, playback, keyboard, overlays and responsive checks.");
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
