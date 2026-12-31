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

async function openRoom(page, roomName) {
  const app = page.locator("scenic-zha-app");
  const roomTile = app.locator("scenic-zha-room-tile", { hasText: roomName });
  await expect(roomTile).toBeVisible();
  await roomTile.locator("button.open").click();
  const room = app.locator("scenic-zha-room");
  await expect(room.locator("scenic-zha-light-bar .name")).toHaveText(roomName);
  return room;
}

test.describe("Room and tiles", () => {
  test("room tile toggles power and opens Living Room", async ({ page, pageErrors }) => {
    await setupPage(page);
    const app = page.locator("scenic-zha-app");
    const livingTile = app.locator("scenic-zha-room-tile", { hasText: "Living Room" });
    const toggleBtn = livingTile.locator("button.badge.light");

    await expect(livingTile.locator(".tl")).toHaveClass(/\bon\b/);
    await expect(toggleBtn).toHaveAttribute("aria-pressed", "true");

    await clearCalls(page);
    await toggleBtn.click();
    await expect(toggleBtn).toHaveAttribute("aria-pressed", "false");
    await expect(livingTile.locator(".tl")).not.toHaveClass(/\bon\b/);

    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_off",
      data: {},
      target: { entity_id: "light.living_room_group" },
    });

    await clearCalls(page);
    await toggleBtn.click();
    await expect(toggleBtn).toHaveAttribute("aria-pressed", "true");
    await expect(livingTile.locator(".tl")).toHaveClass(/\bon\b/);

    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: {},
      target: { entity_id: "light.living_room_group" },
    });

    await livingTile.locator("button.open").click();
    await expect(livingTile).toHaveAttribute("sel", "");
    await expect(app.locator("scenic-zha-room scenic-zha-light-bar .name")).toHaveText("Living Room");

    expectNoErrors(pageErrors);
  });

  test("light bar toggles room power and adjusts brightness via slider", async ({ page, pageErrors }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");
    const lightBar = room.locator("scenic-zha-light-bar");
    const toggleBtn = lightBar.locator("button.badge.light");
    const slider = lightBar.locator('input[type="range"]');

    await expect(lightBar.locator(".hd")).toHaveClass(/\bon\b/);
    await clearCalls(page);
    await toggleBtn.click();
    await expect(toggleBtn).toHaveAttribute("aria-pressed", "false");

    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_off",
      data: {},
      target: { entity_id: "light.living_room_group" },
    });

    await clearCalls(page);
    await toggleBtn.click();
    await expect(toggleBtn).toHaveAttribute("aria-pressed", "true");

    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: {},
      target: { entity_id: "light.living_room_group" },
    });

    await clearCalls(page);
    await slider.fill("35");
    calls = await getCalls(page);
    const briCalls = calls.filter(
      (c) => c.domain === "light" && c.service === "turn_on" && typeof c.data?.brightness === "number",
    );
    expect(briCalls.length).toBeGreaterThan(0);

    expectNoErrors(pageErrors);
  });

  test("lamp tile toggles power, opens LightPicker, and plug tile triggers switch / hass-more-info", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");

    // Lamp tile: Floor Lamp
    const floorTile = room.locator("scenic-zha-light-tile", { hasText: "Floor Lamp" });
    const floorIconBtn = floorTile.locator("button.badge.light");
    await expect(floorTile.locator(".lt")).toHaveClass(/\bon\b/);

    await clearCalls(page);
    await floorIconBtn.click();
    await expect(floorTile.locator(".state")).toHaveText("Off");
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_off",
      data: {},
      target: { entity_id: "light.living_room_floor" },
    });

    await clearCalls(page);
    await floorIconBtn.click();
    await expect(floorTile.locator(".lt")).toHaveClass(/\bon\b/);
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: {},
      target: { entity_id: "light.living_room_floor" },
    });

    // Clicking lamp card body opens LightPicker sheet
    await floorTile.locator("button.meta").click();
    const sheet = await getActiveSheet(page);
    await expect(sheet.locator("dialog")).toBeVisible();
    await expect(sheet.locator(".lp-name")).toHaveText("Floor Lamp");
    await sheet.locator('button[aria-label="Close"]').click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Plug tile: Accent Plug
    const plugTile = room.locator("scenic-zha-light-tile", { hasText: "Accent Plug" });
    await expect(plugTile).toBeVisible();
    const plugIconBtn = plugTile.locator("button.badge.light");
    await expect(plugTile.locator(".lt")).toHaveClass(/\bon\b/);

    await clearCalls(page);
    await plugIconBtn.click();
    await expect(plugTile.locator(".state")).toHaveText("Off");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "switch",
      service: "turn_off",
      data: {},
      target: { entity_id: "switch.accent_plug" },
    });

    // Clicking plug card dispatches hass-more-info and does not open scenic-zha-sheet
    await page.evaluate(() => {
      window.__moreInfoEvents = [];
      document.addEventListener("hass-more-info", (ev) => {
        window.__moreInfoEvents.push(ev.detail);
      });
    });
    await plugTile.locator("button.meta").click();
    const moreInfo = await page.evaluate(() => window.__moreInfoEvents);
    expect(moreInfo).toContainEqual({ entityId: "switch.accent_plug" });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("offline state marks lamp unavailable and disables scene tiles when all room lights unavailable", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");

    await setHassState(page, "light.living_room_floor", { state: "unavailable" });
    const floorTile = room.locator("scenic-zha-light-tile", { hasText: "Floor Lamp" });
    await expect(floorTile.locator(".lt")).toHaveClass(/\bunavailable\b/);
    await expect(floorTile.locator(".state")).toHaveText("Unavailable");
    await expect(floorTile.locator("button.badge.light")).toBeDisabled();
    await expect(room.locator("scenic-zha-light-bar .sub")).toHaveText("1 light offline");

    // Make all remaining Living Room lamps unavailable
    await setHassState(page, "light.living_room_ceiling", { state: "unavailable" });
    await setHassState(page, "light.living_room_plug", { state: "unavailable" });

    const lightBar = room.locator("scenic-zha-light-bar");
    await expect(lightBar.locator(".hd")).toHaveClass(/\bunavailable\b/);
    await expect(lightBar.locator(".sub")).toHaveText("Unavailable");

    const relaxTile = room
      .locator("scenic-zha-scene-tile")
      .filter({ has: page.locator(".name", { hasText: /^Relax$/ }) });
    await expect(relaxTile.locator(".t")).toHaveClass(/\bunavailable\b/);
    await expect(relaxTile.locator(".t-main")).toBeDisabled();

    await clearCalls(page);
    await relaxTile.locator(".t-main").click({ force: true });
    const calls = await getCalls(page);
    expect(calls.filter((c) => c.domain)).toEqual([]);

    expectNoErrors(pageErrors);
  });

  test("scene tile activation and dynamic palette play/pause without re-activating scene", async ({
    page,
    pageErrors,
  }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");

    // Savanna sunset is initially active and dynamic
    const savannaTile = room
      .locator("scenic-zha-scene-tile")
      .filter({ has: page.locator(".name", { hasText: /^Savanna sunset$/ }) });
    await expect(savannaTile.locator(".t")).toHaveClass(/\brun\b/);
    await expect(savannaTile.locator(".t")).toHaveClass(/\bdyn\b/);
    const ppBtn = savannaTile.locator("button.pp");
    await expect(ppBtn).toBeVisible();
    await expect(ppBtn).toHaveAttribute("aria-label", "Pause");

    // Pause dynamic playback without re-activating the scene
    await clearCalls(page);
    await ppBtn.click();
    await expect(ppBtn).toHaveAttribute("aria-label", "Play");
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "switch",
      service: "turn_off",
      data: {},
      target: { entity_id: "switch.living_room_dynamic_playback" },
    });
    expect(calls.some((c) => c.domain === "scene" || c.domain === "select")).toBe(false);

    // Resume dynamic playback without re-activating the scene
    await clearCalls(page);
    await ppBtn.click();
    await expect(ppBtn).toHaveAttribute("aria-label", "Pause");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "switch",
      service: "turn_on",
      data: {},
      target: { entity_id: "switch.living_room_dynamic_playback" },
    });
    expect(calls.some((c) => c.domain === "scene" || c.domain === "select")).toBe(false);

    // Activate a static scene (Relax)
    const relaxTile = room
      .locator("scenic-zha-scene-tile")
      .filter({ has: page.locator(".name", { hasText: /^Relax$/ }) });
    await clearCalls(page);
    await relaxTile.locator(".t-main").click();
    await expect(relaxTile.locator(".t")).toHaveClass(/\brun\b/);
    await expect(savannaTile.locator(".t")).not.toHaveClass(/\brun\b/);
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "scene",
      service: "turn_on",
      data: {},
      target: { entity_id: "scene.living_room_relax" },
    });

    expectNoErrors(pageErrors);
  });

  test("routine card renders .ha-sw for automations and .run-btn for scripts", async ({ page, pageErrors }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");

    const wakeRow = room.locator(".auto-list .tl", { hasText: "Wake up" });
    await expect(wakeRow).toBeVisible();
    await expect(wakeRow.locator("ha-switch.ha-sw")).toBeVisible();
    await wakeRow.locator("button.open").click();

    let sheet = await getActiveSheet(page);
    let routine = sheet.locator("scenic-zha-routine");
    await expect(routine).toBeVisible();
    await expect(routine.locator(".name")).toHaveText("Wake up");
    await expect(routine.locator("ha-switch.ha-sw")).toBeVisible();
    await expect(routine.locator(".run-btn")).toHaveCount(0);

    await clearCalls(page);
    await routine.locator("ha-switch.ha-sw").click();
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "automation",
      service: "turn_off",
      data: {},
      target: { entity_id: "automation.wake_up" },
    });

    await routine.locator("button.close").click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Script routine: Goodnight
    const goodnightRow = room.locator(".auto-list .tl", { hasText: "Goodnight" });
    await expect(goodnightRow).toBeVisible();
    await expect(goodnightRow.locator("button.run-btn")).toBeVisible();
    await goodnightRow.locator("button.open").click();

    sheet = await getActiveSheet(page);
    routine = sheet.locator("scenic-zha-routine");
    await expect(routine).toBeVisible();
    await expect(routine.locator(".name")).toHaveText("Goodnight");
    await expect(routine.locator("button.run-btn")).toBeVisible();
    await expect(routine.locator("ha-switch.ha-sw")).toHaveCount(0);

    await clearCalls(page);
    await routine.locator("button.run-btn").click();
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "script",
      service: "turn_on",
      data: {},
      target: { entity_id: "script.goodnight" },
    });

    await routine.locator("button.close").click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("room accessories switch tile opens switch detail sheet", async ({ page, pageErrors }) => {
    await setupPage(page);
    const room = await openRoom(page, "Living Room");

    const dimmerTile = room.locator("button.sw", { hasText: "Living Room Dimmer" });
    await expect(dimmerTile).toBeVisible();
    await dimmerTile.click();

    const sheet = await getActiveSheet(page);
    await expect(sheet.locator("dialog")).toBeVisible();
    await expect(sheet.locator("h2")).toHaveText("Living Room Dimmer");
    await expect(sheet.locator(".body")).toContainText("Steps through");
    await expect(sheet.locator(".body")).toContainText("Relax");
    await expect(sheet.locator(".body")).toContainText("Nightlight");

    await sheet.locator(".foot button", { hasText: "Close" }).click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });
});
