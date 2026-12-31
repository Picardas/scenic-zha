import {
  clearCalls,
  expect,
  expectNoErrors,
  getActiveSheet,
  getCalls,
  openHarness,
  setHassState,
  test,
} from "./fixtures.mjs";

async function setupPage(page) {
  await page.route("**/favicon.ico", (route) => route.fulfill({ status: 204, body: "" }));
  await openHarness(page);
  await page.evaluate(() => {
    const app = document.querySelector("scenic-zha-app");
    if (app && !app.hass && app._hass) {
      const proto = Object.getPrototypeOf(app);
      const desc =
        Object.getOwnPropertyDescriptor(proto, "hass") ||
        Object.getOwnPropertyDescriptor(Object.getPrototypeOf(proto), "hass");
      if (desc?.set && !desc.get) {
        Object.defineProperty(app, "hass", {
          configurable: true,
          get() {
            return this._hass;
          },
          set(v) {
            desc.set.call(this, v);
          },
        });
      }
    }
  });
}

async function openRoomAndLight(page, roomName, lampName) {
  const app = page.locator("scenic-zha-app");
  const roomTile = app.locator("scenic-zha-room-tile", { hasText: roomName });
  await expect(roomTile).toBeVisible();
  await roomTile.locator("button.open").click();
  const room = app.locator("scenic-zha-room");
  await expect(room.locator("scenic-zha-light-bar .name")).toHaveText(roomName);
  const lampTile = room.locator("scenic-zha-light-tile").filter({
    has: page.locator(".name", { hasText: new RegExp(`^${lampName}$`) }),
  });
  await expect(lampTile).toBeVisible();
  await lampTile.locator("button.meta").click();
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("dialog")).toBeVisible();
  await expect(sheet.locator(".lp-name")).toHaveText(lampName);
  return sheet;
}

test.describe("LightPicker", () => {
  test("opens for Floor Lamp and switches between Colour, Temp, Effects, and Scenes tabs", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const sheet = await openRoomAndLight(page, "Living Room", "Floor Lamp");

    const colorTab = sheet.locator('[role="tab"]', { hasText: "Colour" });
    const tempTab = sheet.locator('[role="tab"]', { hasText: "Temp" });
    const effectsTab = sheet.locator('[role="tab"]', { hasText: "Effects" });
    const scenesTab = sheet.locator('[role="tab"]', { hasText: "Scenes" });

    await expect(colorTab).toBeVisible();
    await expect(tempTab).toBeVisible();
    await expect(effectsTab).toBeVisible();
    await expect(scenesTab).toBeVisible();

    // Floor Lamp starts in color_temp mode -> Temp tab active initially
    await expect(tempTab).toHaveAttribute("aria-selected", "true");
    await expect(sheet.locator(".lp-ct-disc")).toBeVisible();

    await colorTab.click();
    await expect(colorTab).toHaveAttribute("aria-selected", "true");
    await expect(sheet.locator(".lp-wheel")).toBeVisible();

    await effectsTab.click();
    await expect(effectsTab).toHaveAttribute("aria-selected", "true");
    await expect(sheet.locator(".lp-fx-grid")).toBeVisible();

    await scenesTab.click();
    await expect(scenesTab).toHaveAttribute("aria-selected", "true");
    await expect(sheet.locator(".lp-scenes scenic-zha-scene-tile").first()).toBeVisible();

    expectNoErrors(pageErrors);
  });

  test("colour quick swatch and wheel interaction dispatch light.turn_on", async ({ page, pageErrors }) => {
    await setupPage(page);
    const sheet = await openRoomAndLight(page, "Living Room", "Floor Lamp");

    await sheet.locator('[role="tab"]', { hasText: "Colour" }).click();
    await expect(sheet.locator(".lp-wheel")).toBeVisible();

    await clearCalls(page);
    await sheet.locator('button.lp-sw[aria-label="Cyan"]').click();
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { hs_color: [188, 86] },
      target: { entity_id: "light.living_room_floor" },
    });

    // Pointer interaction on the colour wheel
    const wheel = sheet.locator(".lp-wheel");
    const box = await wheel.boundingBox();
    expect(box).not.toBeNull();
    await clearCalls(page);
    await page.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.5);
    await page.mouse.down();
    await page.mouse.up();

    calls = await getCalls(page);
    const wheelCall = calls.find(
      (c) =>
        c.domain === "light" &&
        c.service === "turn_on" &&
        c.target?.entity_id === "light.living_room_floor" &&
        Array.isArray(c.data?.hs_color),
    );
    expect(wheelCall).toBeDefined();

    expectNoErrors(pageErrors);
  });

  test("temp quick chip and disc interaction dispatch light.turn_on with color_temp_kelvin", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const sheet = await openRoomAndLight(page, "Living Room", "Floor Lamp");

    await expect(sheet.locator('[role="tab"]', { hasText: "Temp" })).toHaveAttribute("aria-selected", "true");

    await clearCalls(page);
    await sheet.locator("button.lp-k-chip", { hasText: "Daylight" }).click();
    await expect(sheet.locator(".lp-k-val")).toHaveText("6500 K");
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { color_temp_kelvin: 6500 },
      target: { entity_id: "light.living_room_floor" },
    });

    // Pointer interaction on the CT disc
    const disc = sheet.locator(".lp-ct-disc");
    const box = await disc.boundingBox();
    expect(box).not.toBeNull();
    await clearCalls(page);
    await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.2);
    await page.mouse.down();
    await page.mouse.up();

    calls = await getCalls(page);
    const ctCall = calls.find(
      (c) =>
        c.domain === "light" &&
        c.service === "turn_on" &&
        c.target?.entity_id === "light.living_room_floor" &&
        typeof c.data?.color_temp_kelvin === "number",
    );
    expect(ctCall).toBeDefined();

    expectNoErrors(pageErrors);
  });

  test("effects tab renders grid, selects effect via WS, and updates 12-step speed slider", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const sheet = await openRoomAndLight(page, "Living Room", "Floor Lamp");

    await sheet.locator('[role="tab"]', { hasText: "Effects" }).click();
    const fxBtns = sheet.locator(".lp-fx-grid button.lp-fx-btn");
    await expect(fxBtns).toHaveCount(10);

    await clearCalls(page);
    const cosmosBtn = sheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Cosmos" });
    await cosmosBtn.click();
    await expect(cosmosBtn).toHaveAttribute("aria-pressed", "true");
    await expect(sheet.locator(".lp-fx-ctl")).toBeVisible();

    let calls = await getCalls(page);
    const fxCall = calls.find((c) => c.ws?.type === "scenic_zha/set_lamp_effect" && c.ws?.base === "cosmos");
    expect(fxCall).toBeDefined();
    expect(fxCall.ws.entity_id).toBe("light.living_room_floor");

    const speedSlider = sheet.locator('.lp-fx-ctl input[type="range"][aria-label="Effect speed"]');
    await expect(speedSlider).toBeVisible();
    await expect(speedSlider).toHaveAttribute("min", "1");
    await expect(speedSlider).toHaveAttribute("max", "12");
    await expect(sheet.locator(".lp-fx-ctl .rng-tick")).toHaveCount(12);

    await clearCalls(page);
    await speedSlider.fill("10");
    await expect(sheet.locator(".lp-fx-ctl .lp-pct")).toHaveText("10 / 12");

    calls = await getCalls(page);
    const speedCall = calls.find((c) => c.ws?.type === "scenic_zha/set_lamp_effect" && c.ws?.base === "cosmos");
    expect(speedCall).toBeDefined();
    expect(speedCall.ws.speed).not.toBe(fxCall.ws.speed);

    expectNoErrors(pageErrors);
  });

  test("hides unsupported tabs and controls for on/off and CT-only lamps", async ({ page, pageErrors }) => {
    await setupPage(page);

    // On/off relay lamp in Living Room hides brightness bar and colour/temp/effects tabs
    const relaySheet = await openRoomAndLight(page, "Living Room", "Lamp Relay");
    await expect(relaySheet.locator(".lp-bar")).toBeHidden();
    await expect(relaySheet.locator(".lp-tabs")).toBeHidden();
    await expect(relaySheet.locator('[role="tab"]', { hasText: "Colour" })).toBeHidden();
    await expect(relaySheet.locator('[role="tab"]', { hasText: "Temp" })).toBeHidden();
    await expect(relaySheet.locator('[role="tab"]', { hasText: "Effects" })).toBeHidden();
    await expect(relaySheet.locator(".lp-scenes")).toBeVisible();
    await relaySheet.locator('button[aria-label="Close"]').click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // CT-only lamp with effects in Bedroom hides Colour tab and filters effects to CT-only
    const bedroomSheet = await openRoomAndLight(page, "Bedroom", "Bedroom");
    await expect(bedroomSheet.locator(".lp-bar")).toBeVisible();
    await expect(bedroomSheet.locator('[role="tab"]', { hasText: "Colour" })).toBeHidden();
    await expect(bedroomSheet.locator('[role="tab"]', { hasText: "Temp" })).toBeVisible();
    const effectsTab = bedroomSheet.locator('[role="tab"]', { hasText: "Effects" });
    await expect(effectsTab).toBeVisible();
    await effectsTab.click();

    await expect(bedroomSheet.locator(".lp-fx-grid button.lp-fx-btn")).toHaveCount(3);
    await expect(bedroomSheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Candle" })).toBeVisible();
    await expect(bedroomSheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Glisten" })).toBeVisible();
    await expect(bedroomSheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Sparkle" })).toBeVisible();
    await expect(bedroomSheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Cosmos" })).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("shows offline banner when lamp becomes unavailable and Retry calls ping_lamp", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const sheet = await openRoomAndLight(page, "Living Room", "Floor Lamp");

    const offlineBar = sheet.locator(".lp-offline");
    await expect(offlineBar).toBeHidden();

    await setHassState(page, "light.living_room_floor", { state: "unavailable" });
    await expect(sheet.locator(".lp")).toHaveClass(/\bunavailable\b/);
    await expect(offlineBar).toBeVisible();
    await expect(offlineBar.locator(".lp-offline-msg")).toHaveText("Light is offline or unavailable");
    await expect(sheet.locator(".lp-bri")).toBeDisabled();

    await clearCalls(page);
    await offlineBar.locator("button.lp-retry").click();
    const calls = await getCalls(page);
    expect(calls).toContainEqual({
      ws: { type: "scenic_zha/ping_lamp", entity_id: "light.living_room_floor" },
    });

    expectNoErrors(pageErrors);
  });

  test("closes cleanly via Escape and backdrop click", async ({ page, pageErrors }) => {
    await setupPage(page);

    // Close via Escape
    await openRoomAndLight(page, "Living Room", "Floor Lamp");
    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Reopen and close via backdrop click
    const lampTile = page.locator("scenic-zha-app scenic-zha-room scenic-zha-light-tile").filter({
      has: page.locator(".name", { hasText: /^Floor Lamp$/ }),
    });
    await lampTile.locator("button.meta").click();
    const sheet = await getActiveSheet(page);
    await expect(sheet.locator("dialog")).toBeVisible();

    await page.mouse.click(5, 5);
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });
});
