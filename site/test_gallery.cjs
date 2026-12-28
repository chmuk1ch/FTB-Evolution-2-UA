// Optional browser regression test. See site/README.md.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function test(page) {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(10000);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const board = /\/board-detail\.webp(?:\?|$)/;
  await page.route(board, async route => {
    await gate;
    await route.continue();
  });
  await page.goto(process.argv[2] || "http://127.0.0.1:8000/");
  const visible = () => page.locator(".frame img").evaluate(img => ({
    src: img.currentSrc,
    box: img.getBoundingClientRect().toJSON(),
    fit: getComputedStyle(img).objectFit,
    caption: document.querySelector("#caption").textContent,
    position: document.querySelector("#position").textContent,
  }));
  const waitForImage = file => page.waitForFunction(name =>
    document.querySelector(".frame img")?.currentSrc.split("?")[0].endsWith("/" + name), file);

  // Hold the next image across multiple paints. The old crop and labels must stay together.
  await page.locator('.strip a[href$="/welcome.webp"]').click();
  await waitForImage("welcome-detail.webp");
  const first = await visible();
  await page.locator(".next").click();
  await page.locator('[role="status"]').waitFor({ state: "visible" });
  assert.deepEqual(await visible(), first);

  // Skip the slow image. Its late response must not overwrite the user's last click.
  await page.keyboard.press("ArrowRight");
  await waitForImage("honey-detail.webp");
  const last = await visible();
  assert.equal(last.position, "4 / 6");
  assert.deepEqual(first.box, last.box);
  const response = page.waitForResponse(board);
  release();
  await (await response).finished();
  await page.waitForLoadState("networkidle");
  assert.deepEqual(await visible(), last);

  // A failed original must leave the readable crop intact and allow a real retry.
  await page.route("**/honey.webp", route => route.abort(), { times: 1 });
  await page.locator(".zoom").click();
  const retry = page.locator(".notice button");
  await retry.waitFor();
  assert.deepEqual(await visible(), last);
  await retry.click();
  await waitForImage("honey.webp");
  await page.keyboard.press("ArrowLeft");
  await waitForImage("board.webp");
  assert.equal((await visible()).fit, "contain");
  await page.keyboard.press("Escape");
  await page.locator('.strip a[href$="/welcome.webp"]').click();
  await waitForImage("welcome-detail.webp");
  assert.deepEqual(await visible(), first);
  assert.deepEqual(errors, []);
  console.log("Passed: stable framing, late response, retry, full view, reopen");
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    await test(await browser.newPage());
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
