import { expect, expectNoErrors, getActiveSheet, openHarness, test } from "./fixtures.mjs";

async function openLivingRoomPhone(page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await openHarness(page, "?phone");
  const app = page.locator("scenic-zha-app");
  await app.locator(".left scenic-zha-room-tile", { hasText: "Living Room" }).locator(".open").click();
  const room = app.locator(".right scenic-zha-room");
  await expect(room).toBeVisible();
  return room;
}

async function openDimmerSwitchSheet(page) {
  const room = await openLivingRoomPhone(page);
  await room.locator("button.sw", { hasText: "Living Room Dimmer" }).click();
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("dialog[open] h2#title")).toHaveText("Living Room Dimmer");
  return sheet;
}

async function pointerDrag(page, startX, startY, endX, endY, steps = 8) {
  await page.mouse.move(startX, startY);
  await page.mouse.down();
  await page.mouse.move(endX, endY, { steps });
  await page.mouse.up();
}

test.describe("scenic-zha-sheet", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/favicon.ico", (route) => route.fulfill({ status: 204, body: "" }));
  });

  test("opens real sheet from UI and closes on Escape", async ({ page, pageErrors }) => {
    const room = await openLivingRoomPhone(page);
    await room.locator(".sc-add").click();

    const sheet = page.locator("scenic-zha-sheet");
    await expect(sheet).toHaveCount(1);
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("Add a scene");

    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("backdrop click closes sheet on phone", async ({ page, pageErrors }) => {
    const room = await openLivingRoomPhone(page);
    await room.locator(".sc-add").click();

    const sheet = page.locator("scenic-zha-sheet");
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();

    const box = await dialog.boundingBox();
    expect(box).not.toBeNull();
    // On mobile bottom sheet, the backdrop sits above dialog.top.
    const clickY = Math.max(10, Math.floor(box.y / 2));
    await page.mouse.click(Math.floor(box.x + box.width / 2), clickY);

    await expect(sheet).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("grab handle small drag snaps back and large drag dismisses sheet", async ({ page, pageErrors }) => {
    const room = await openLivingRoomPhone(page);
    await room.locator(".sc-add").click();

    const sheet = page.locator("scenic-zha-sheet");
    const dialog = sheet.locator("dialog[open]");
    const grab = dialog.locator(".grab");
    await expect(grab).toBeVisible();

    const grabBox = await grab.boundingBox();
    expect(grabBox).not.toBeNull();
    const cx = grabBox.x + grabBox.width / 2;
    const cy = grabBox.y + grabBox.height / 2;

    // Small downward drag (< 24px): snaps back and keeps dialog open.
    await pointerDrag(page, cx, cy, cx, cy + 16, 4);
    await expect(dialog).not.toHaveClass(/\bsettling\b/);
    await expect(dialog).toHaveAttribute("open", "");
    await expect(sheet).toHaveCount(1);

    const transformAfterSmallDrag = await dialog.evaluate((el) => el.style.transform);
    expect(transformAfterSmallDrag).toBe("");

    // Large downward drag (>= 120px): dismisses and removes sheet.
    const grabBox2 = await grab.boundingBox();
    const cx2 = grabBox2.x + grabBox2.width / 2;
    const cy2 = grabBox2.y + grabBox2.height / 2;
    await pointerDrag(page, cx2, cy2, cx2, cy2 + 220, 10);

    await expect(sheet).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("h2 pointer drag snaps back on small drag, suppresses stray backdrop click, and dismisses on large drag", async ({ page, pageErrors }) => {
    const sheet = await openDimmerSwitchSheet(page);
    const dialog = sheet.locator("dialog[open]");
    const heading = dialog.locator("h2#title");
    await expect(heading).toBeVisible();

    // Small drag on h2 that starts downward then releases over backdrop, verifying
    // both snap-back and stray backdrop click suppression.
    const hBox = await heading.boundingBox();
    const dBox = await dialog.boundingBox();
    expect(hBox).not.toBeNull();
    expect(dBox).not.toBeNull();
    const hx = hBox.x + hBox.width / 2;
    const hy = hBox.y + hBox.height / 2;

    await page.mouse.move(hx, hy);
    await page.mouse.down();
    await page.mouse.move(hx, hy + 18, { steps: 4 });
    // Move up onto the backdrop above the dialog before releasing to simulate a stray backdrop release.
    await page.mouse.move(hx, Math.max(10, dBox.y - 40), { steps: 4 });
    await page.mouse.up();

    await expect(dialog).not.toHaveClass(/\bsettling\b/);
    await expect(dialog).toHaveAttribute("open", "");
    await expect(sheet).toHaveCount(1);

    // Also verify synchronous stray click on dialog immediately after pointerup on h2 is suppressed.
    const stayedOpenAfterImmediateClick = await sheet.evaluate((el) => {
      const d = el.shadowRoot.querySelector("dialog");
      const h2 = el.shadowRoot.querySelector("h2");
      const r = h2.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      h2.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerId: 99, isPrimary: true, pointerType: "mouse", button: 0, clientX: x, clientY: y }));
      window.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerId: 99, clientX: x, clientY: y + 14 }));
      window.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerId: 99, clientX: x, clientY: y + 14 }));
      d.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      return d.open && el.isConnected;
    });
    expect(stayedOpenAfterImmediateClick).toBe(true);
    await expect(dialog).not.toHaveClass(/\bsettling\b/);

    // Large drag on h2 dismisses the sheet.
    const hBox2 = await heading.boundingBox();
    const hx2 = hBox2.x + hBox2.width / 2;
    const hy2 = hBox2.y + hBox2.height / 2;
    await pointerDrag(page, hx2, hy2, hx2, hy2 + 220, 10);

    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("desktop wide dialog stays centered and is not draggable on handle", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page);

    const app = page.locator("scenic-zha-app");
    await app.locator(".left scenic-zha-room-tile", { hasText: "Living Room" }).locator(".open").click();
    const room = app.locator(".right scenic-zha-room");
    await room.locator(".sc-gal").click();

    const sheet = page.locator("scenic-zha-sheet");
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveClass(/\bwide\b/);
    await expect(dialog.locator(".grab")).toBeHidden();

    const beforeBox = await dialog.boundingBox();
    expect(beforeBox).not.toBeNull();
    expect(beforeBox.width).toBeGreaterThan(500);
    // Centered horizontally and vertically in 1280x800 viewport.
    expect(Math.abs(beforeBox.x + beforeBox.width / 2 - 640)).toBeLessThan(4);
    expect(Math.abs(beforeBox.y + beforeBox.height / 2 - 400)).toBeLessThan(4);

    // Dragging on the top heading area of the wide desktop dialog must not drag or dismiss it.
    const hero = dialog.locator(".view-gallery .hero-title");
    const heroBox = await hero.boundingBox();
    expect(heroBox).not.toBeNull();
    await pointerDrag(
      page,
      heroBox.x + heroBox.width / 2,
      heroBox.y + heroBox.height / 2,
      heroBox.x + heroBox.width / 2,
      heroBox.y + heroBox.height / 2 + 200,
      8,
    );

    await expect(dialog).toHaveAttribute("open", "");
    await expect(dialog).not.toHaveClass(/\bdragging\b/);
    const afterBox = await dialog.boundingBox();
    expect(Math.abs(afterBox.y - beforeBox.y)).toBeLessThan(2);

    expectNoErrors(pageErrors);
  });

  test("dragDismiss: false prevents dragging and hides grab handle on phone", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?phone");

    await page.evaluate(() => {
      const sheet = document.createElement("scenic-zha-sheet");
      sheet.id = "no-drag-sheet";
      const body = document.createElement("div");
      body.style.padding = "16px 24px";
      body.textContent = "Confirm action";
      document.body.appendChild(sheet);
      sheet.open({ title: "Non-draggable", body, dragDismiss: false });
    });

    const sheet = page.locator("scenic-zha-sheet#no-drag-sheet");
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog).not.toHaveClass(/\bdraggable\b/);
    await expect(dialog.locator(".grab")).toBeHidden();

    const heading = dialog.locator("h2#title");
    const hBox = await heading.boundingBox();
    expect(hBox).not.toBeNull();
    await pointerDrag(page, hBox.x + hBox.width / 2, hBox.y + hBox.height / 2, hBox.x + hBox.width / 2, hBox.y + hBox.height / 2 + 220, 8);

    await expect(dialog).toHaveAttribute("open", "");
    await expect(dialog).not.toHaveClass(/\bdragging\b/);
    const transform = await dialog.evaluate((el) => el.style.transform);
    expect(transform).toBe("");
    await expect(sheet).toHaveCount(1);

    await sheet.evaluate((el) => el.close());
    await expect(sheet).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("beforeClose async veto blocks escape, backdrop, and drag until allowed", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?phone");

    await page.evaluate(() => {
      window.__vetoState = { allow: false, reasons: [] };
      const sheet = document.createElement("scenic-zha-sheet");
      sheet.id = "veto-sheet";
      const body = document.createElement("div");
      body.style.padding = "16px 24px";
      body.textContent = "Unsaved changes";
      document.body.appendChild(sheet);
      sheet.open({
        title: "Veto Sheet",
        body,
        beforeClose: async (reason) => {
          window.__vetoState.reasons.push(reason);
          await new Promise((r) => setTimeout(r, 30));
          return window.__vetoState.allow;
        },
      });
    });

    const sheet = page.locator("scenic-zha-sheet#veto-sheet");
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();

    // 1. Escape vetoed
    await page.keyboard.press("Escape");
    await expect.poll(() => page.evaluate(() => window.__vetoState.reasons)).toEqual(["escape"]);
    await page.waitForTimeout(60);
    await expect(dialog).toHaveAttribute("open", "");
    await expect(sheet).toHaveCount(1);

    // 2. Backdrop vetoed
    const box = await dialog.boundingBox();
    expect(box).not.toBeNull();
    await page.mouse.click(Math.floor(box.x + box.width / 2), Math.max(10, Math.floor(box.y / 2)));
    await expect.poll(() => page.evaluate(() => window.__vetoState.reasons)).toEqual(["escape", "backdrop"]);
    await page.waitForTimeout(60);
    await expect(dialog).toHaveAttribute("open", "");
    await expect(sheet).toHaveCount(1);

    // 3. Drag vetoed
    const grab = dialog.locator(".grab");
    const grabBox = await grab.boundingBox();
    expect(grabBox).not.toBeNull();
    const gx = grabBox.x + grabBox.width / 2;
    const gy = grabBox.y + grabBox.height / 2;
    await pointerDrag(page, gx, gy, gx, gy + 220, 10);
    await expect.poll(() => page.evaluate(() => window.__vetoState.reasons)).toEqual(["escape", "backdrop", "drag"]);
    await page.waitForTimeout(60);
    await expect(dialog).toHaveAttribute("open", "");
    await expect(sheet).toHaveCount(1);

    // 4. Allow close and verify Escape now dismisses and removes sheet
    await page.evaluate(() => {
      window.__vetoState.allow = true;
    });
    await page.keyboard.press("Escape");
    await expect.poll(() => page.evaluate(() => window.__vetoState.reasons)).toEqual(["escape", "backdrop", "drag", "escape"]);
    await expect(sheet).toHaveCount(0);

    expectNoErrors(pageErrors);
  });
});
