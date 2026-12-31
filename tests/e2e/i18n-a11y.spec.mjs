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

async function openRoom(page, roomName) {
  const app = page.locator("scenic-zha-app");
  const roomTile = app.locator(".left scenic-zha-room-tile", { hasText: roomName });
  await expect(roomTile).toBeVisible();
  await roomTile.locator("button.open").click();
  const room = app.locator(".right scenic-zha-room");
  await expect(room.locator("scenic-zha-light-bar .name")).toHaveText(roomName);
  return room;
}

async function openLightPicker(page, room, lampName) {
  const lampTile = room.locator("scenic-zha-light-tile").filter({
    has: page.locator(".name", { hasText: new RegExp(`^${lampName}$`) }),
  });
  await expect(lampTile).toBeVisible();
  await lampTile.locator("button.meta").click();
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("dialog[open]")).toBeVisible();
  await expect(sheet.locator(".lp-name")).toHaveText(lampName);
  return sheet;
}

test.describe("i18n and accessibility", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/favicon.ico", (route) => route.fulfill({ status: 204, body: "" }));
  });

  test("Dutch localization (?lang=nl) translates headings, states, offline banner, picker tabs, add-scene, and confirm dialogs", async ({
    page,
    pageErrors,
  }) => {
    await openHarness(page, "?lang=nl");
    const app = page.locator("scenic-zha-app");

    // Rooms heading
    await expect(app.locator(".left .head h2")).toHaveText("Kamers");

    // Bedroom light starts off -> "Uit"
    const bedroom = await openRoom(page, "Bedroom");
    const bedroomTile = bedroom.locator("scenic-zha-light-tile").filter({
      has: page.locator(".name", { hasText: /^Bedroom$/ }),
    });
    await expect(bedroomTile.locator(".state")).toHaveText("Uit");

    // Living Room -> set lamps unavailable -> "Niet beschikbaar" + Dutch offline banner (singular & plural)
    const room = await openRoom(page, "Living Room");
    const floorTile = room.locator("scenic-zha-light-tile", { hasText: "Floor Lamp" });
    await floorTile.locator("button.badge.light").click();
    await expect(floorTile.locator(".state")).toHaveText("Uit");

    await setHassState(page, "light.living_room_floor", { state: "unavailable" });
    await expect(floorTile.locator(".state")).toHaveText("Niet beschikbaar");
    await expect(room.locator("scenic-zha-light-bar .sub")).toHaveText("1 lamp offline");

    await setHassState(page, "light.living_room_ceiling", { state: "unavailable" });
    await expect(room.locator("scenic-zha-light-bar .sub")).toHaveText("2 lampen offline");

    // Restore Floor Lamp and check LightPicker tabs in Dutch
    await setHassState(page, "light.living_room_floor", { state: "on" });
    const pickerSheet = await openLightPicker(page, room, "Floor Lamp");
    const tabs = pickerSheet.locator('[role="tab"]');
    await expect(tabs).toHaveCount(4);
    await expect(tabs.nth(0)).toContainText("Kleur");
    await expect(tabs.nth(1)).toContainText("Temp");
    await expect(tabs.nth(2)).toContainText("Effecten");
    await expect(tabs.nth(3)).toContainText("Scènes");
    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Add-scene view shows "Scène toevoegen"
    await room.locator(".sc-add").click();
    const addSheet = await getActiveSheet(page);
    await expect(addSheet.locator(".view-hub .hero-title")).toHaveText("Scène toevoegen");
    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Confirmation dialog shows "Annuleren"
    await room.locator('button[aria-label="Kamer beheren"]').click();
    await room.locator('button[aria-label="Change Neon glow"]').click();
    const editorSheet = await getActiveSheet(page);
    await editorSheet.getByRole("button", { name: "Verwijderen", exact: true }).click();
    const confirmSheet = await getActiveSheet(page);
    await expect(confirmSheet.getByRole("button", { name: "Annuleren" })).toBeVisible();
    await confirmSheet.getByRole("button", { name: "Annuleren" }).click();
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(1);
    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("scenic-zha-sheet enforces aria-modal, accessible name (h2 and confirmAction), focus return on Escape, and Tab trapping", async ({
    page,
    pageErrors,
  }) => {
    await openHarness(page);
    const room = await openRoom(page, "Living Room");

    // 1. Normal sheet with <h2> title
    const dimmerOpener = room.locator("button.sw", { hasText: "Living Room Dimmer" });
    await dimmerOpener.focus();
    await dimmerOpener.click();

    const sheet = await getActiveSheet(page);
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAttribute("aria-modal", "true");
    await expect(dialog.locator("h2#title")).toHaveText("Living Room Dimmer");
    await expect(sheet.getByRole("dialog", { name: "Living Room Dimmer" })).toBeVisible();

    // Verify Tab stays trapped inside <dialog> (never focuses background app elements and wraps back into dialog)
    const visitedInDialog = [];
    for (let i = 0; i < 6; i++) {
      const focusState = await page.evaluate(() => {
        const s = document.querySelector("scenic-zha-sheet");
        const d = s?.shadowRoot?.querySelector("dialog[open]");
        const activeInSheet = s?.shadowRoot?.activeElement;
        const inDialog = Boolean(d && activeInSheet && d.contains(activeInSheet));
        return {
          inDialog,
          docTag: document.activeElement?.tagName ?? null,
          label: activeInSheet
            ? activeInSheet.getAttribute("aria-label") || activeInSheet.textContent?.trim() || activeInSheet.tagName
            : null,
        };
      });
      // Focus is either inside <dialog> or briefly on document.body when native modal <dialog> wraps past browser chrome
      expect(focusState.inDialog || focusState.docTag === "BODY").toBe(true);
      expect(focusState.docTag).not.toBe("SCENIC-ZHA-APP");
      if (focusState.inDialog) visitedInDialog.push(focusState.label);
      await page.keyboard.press("Tab");
    }
    expect(visitedInDialog.length).toBeGreaterThanOrEqual(4);
    expect(visitedInDialog).toContain("Edit in Home Assistant");
    expect(visitedInDialog).toContain("Close");

    // Escape closes and returns focus to exact opener inside Shadow DOM
    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);
    await expect(dimmerOpener).toBeFocused();

    // 2. confirmAction dialog with empty <h2> has aria-modal="true" and non-empty aria-label
    await room.locator('button[aria-label="Manage room"]').click();
    await room.locator('button[aria-label="Change Neon glow"]').click();
    const editorSheet = await getActiveSheet(page);
    const deleteOpener = editorSheet.getByRole("button", { name: "Delete" });
    await deleteOpener.focus();
    await deleteOpener.click();

    const confirmSheet = await getActiveSheet(page);
    const confirmDialog = confirmSheet.locator("dialog[open]");
    await expect(confirmDialog).toBeVisible();
    await expect(confirmDialog).toHaveAttribute("aria-modal", "true");
    await expect(confirmDialog.locator("h2#title")).toHaveText("");
    await expect(confirmDialog).toHaveAttribute("aria-label", "Delete Neon glow from all rooms?");
    await expect(confirmSheet.getByRole("dialog", { name: "Delete Neon glow from all rooms?" })).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(1);
    await expect(deleteOpener).toBeFocused();

    expectNoErrors(pageErrors);
  });

  test("light tile .sr-dim supports keyboard dimming with aria-valuetext without opening LightPicker", async ({
    page,
    pageErrors,
  }) => {
    await openHarness(page);
    const room = await openRoom(page, "Living Room");

    const floorTile = room.locator("scenic-zha-light-tile", { hasText: "Floor Lamp" });
    const srDim = floorTile.locator("input.sr-dim");
    await expect(srDim).toBeAttached();
    await expect(srDim).toHaveAttribute("aria-valuetext", "65%");

    await srDim.focus();
    await expect(srDim).toBeFocused();

    // First keyboard interaction steps cleanly from 65% to 66% without opening LightPicker
    await clearCalls(page);
    await page.keyboard.press("ArrowUp");
    await expect(srDim).toHaveAttribute("aria-valuetext", "66%");
    let calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { brightness: Math.round((66 * 255) / 100) },
      target: { entity_id: "light.living_room_floor" },
    });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // Home: min 1% (signify min brightness 2)
    await clearCalls(page);
    await page.keyboard.press("Home");
    await expect(srDim).toHaveAttribute("aria-valuetext", "1%");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { brightness: 2 },
      target: { entity_id: "light.living_room_floor" },
    });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // ArrowUp: 1% -> 2% (brightness 5)
    await clearCalls(page);
    await page.keyboard.press("ArrowUp");
    await expect(srDim).toHaveAttribute("aria-valuetext", "2%");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { brightness: 5 },
      target: { entity_id: "light.living_room_floor" },
    });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // PageUp: 2% -> 12% (brightness 31)
    await clearCalls(page);
    await page.keyboard.press("PageUp");
    await expect(srDim).toHaveAttribute("aria-valuetext", "12%");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { brightness: 31 },
      target: { entity_id: "light.living_room_floor" },
    });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    // End: max 100% (brightness 255)
    await clearCalls(page);
    await page.keyboard.press("End");
    await expect(srDim).toHaveAttribute("aria-valuetext", "100%");
    calls = await getCalls(page);
    expect(calls).toContainEqual({
      domain: "light",
      service: "turn_on",
      data: { brightness: 255 },
      target: { entity_id: "light.living_room_floor" },
    });
    await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("LightPicker supports keyboard tabs, colour wheel slider, CT disc PageUp/PageDown, and aria-valuetext on sliders", async ({
    page,
    pageErrors,
  }) => {
    await openHarness(page);
    const room = await openRoom(page, "Living Room");
    const sheet = await openLightPicker(page, room, "Floor Lamp");

    // Brightness slider has aria-valuetext
    const briSlider = sheet.locator("input.lp-bri");
    await expect(briSlider).toHaveAttribute("aria-valuetext", "65%");

    // Roving tabindex on [role="tab"] and ArrowRight / Home / End navigation
    const colorTab = sheet.locator('#lp-tab-color[role="tab"]');
    const tempTab = sheet.locator('#lp-tab-temp[role="tab"]');
    const effectsTab = sheet.locator('#lp-tab-effects[role="tab"]');
    const scenesTab = sheet.locator('#lp-tab-scenes[role="tab"]');

    await expect(tempTab).toHaveAttribute("aria-selected", "true");
    await expect(tempTab).toHaveAttribute("tabindex", "0");
    await expect(colorTab).toHaveAttribute("tabindex", "-1");
    await expect(effectsTab).toHaveAttribute("tabindex", "-1");
    await expect(scenesTab).toHaveAttribute("tabindex", "-1");
    const tempPanel = sheet.locator('[role="tabpanel"]#lp-panel-temp');
    await expect(tempPanel).toBeVisible();
    await expect(tempPanel).toHaveAttribute("aria-labelledby", "lp-tab-temp");

    await tempTab.focus();
    await page.keyboard.press("ArrowRight");
    await expect(effectsTab).toHaveAttribute("aria-selected", "true");
    await expect(effectsTab).toHaveAttribute("tabindex", "0");
    await expect(tempTab).toHaveAttribute("tabindex", "-1");
    await expect(effectsTab).toBeFocused();
    const effectsPanel = sheet.locator('[role="tabpanel"]#lp-panel-effects');
    await expect(effectsPanel).toBeVisible();
    await expect(effectsPanel).toHaveAttribute("aria-labelledby", "lp-tab-effects");

    // Select an effect to check effect speed slider aria-valuetext
    await sheet.locator(".lp-fx-grid button.lp-fx-btn", { hasText: "Cosmos" }).click();
    const speedSlider = sheet.locator('.lp-fx-ctl input[type="range"][aria-label="Effect speed"]');
    await expect(speedSlider).toBeVisible();
    await expect(speedSlider).toHaveAttribute("aria-valuetext", /^\d+ \/ 12$/);

    await effectsTab.focus();
    await page.keyboard.press("End");
    await expect(scenesTab).toHaveAttribute("aria-selected", "true");
    await expect(scenesTab).toHaveAttribute("tabindex", "0");
    await expect(scenesTab).toBeFocused();
    const scenesPanel = sheet.locator('[role="tabpanel"]#lp-panel-scenes');
    await expect(scenesPanel).toBeVisible();
    await expect(scenesPanel).toHaveAttribute("aria-labelledby", "lp-tab-scenes");

    await page.keyboard.press("Home");
    await expect(colorTab).toHaveAttribute("aria-selected", "true");
    await expect(colorTab).toHaveAttribute("tabindex", "0");
    await expect(colorTab).toBeFocused();
    const colorPanel = sheet.locator('[role="tabpanel"]#lp-panel-color');
    await expect(colorPanel).toBeVisible();
    await expect(colorPanel).toHaveAttribute("aria-labelledby", "lp-tab-color");

    // .lp-wheel slider keyboard control
    const wheel = sheet.locator(".lp-wheel");
    await expect(wheel).toHaveAttribute("role", "slider");
    await expect(wheel).toHaveAttribute("aria-valuetext", /^Hue \d+°, saturation \d+%$/);
    const initialHue = Number(await wheel.getAttribute("aria-valuenow"));
    await wheel.focus();

    await clearCalls(page);
    await page.keyboard.press("ArrowRight");
    await expect(wheel).toHaveAttribute("aria-valuenow", String((initialHue + 10) % 360));
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.some(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          Array.isArray(c.data?.hs_color),
      );
    }).toBe(true);

    await clearCalls(page);
    await page.keyboard.press("Home");
    await expect(wheel).toHaveAttribute("aria-valuetext", /saturation 0%$/);
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.find(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          Array.isArray(c.data?.hs_color),
      )?.data?.hs_color?.[1];
    }).toBe(0);

    await clearCalls(page);
    await page.keyboard.press("ArrowUp");
    await expect(wheel).toHaveAttribute("aria-valuetext", /saturation 10%$/);
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.find(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          Array.isArray(c.data?.hs_color),
      )?.data?.hs_color?.[1];
    }).toBe(10);

    await clearCalls(page);
    await page.keyboard.press("End");
    await expect(wheel).toHaveAttribute("aria-valuetext", /saturation 100%$/);
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.find(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          Array.isArray(c.data?.hs_color),
      )?.data?.hs_color?.[1];
    }).toBe(100);

    // Switch to Temp tab and test .lp-ct-disc PageUp / PageDown coarse Kelvin stepping
    await tempTab.click();
    const ctDisc = sheet.locator(".lp-ct-disc");
    await expect(ctDisc).toHaveAttribute("role", "slider");
    await expect(ctDisc).toHaveAttribute("aria-valuetext", "2700 K");
    await ctDisc.focus();

    await clearCalls(page);
    await page.keyboard.press("PageDown");
    const afterDownK = Number(await ctDisc.getAttribute("aria-valuenow"));
    expect(afterDownK - 2700).toBeGreaterThan(150);
    await expect(ctDisc).toHaveAttribute("aria-valuetext", `${afterDownK} K`);
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.find(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          typeof c.data?.color_temp_kelvin === "number",
      )?.data?.color_temp_kelvin;
    }).toBe(afterDownK);

    await clearCalls(page);
    await page.keyboard.press("PageUp");
    const afterUpK = Number(await ctDisc.getAttribute("aria-valuenow"));
    expect(afterDownK - afterUpK).toBeGreaterThan(150);
    await expect(ctDisc).toHaveAttribute("aria-valuetext", `${afterUpK} K`);
    await expect.poll(async () => {
      const calls = await getCalls(page);
      return calls.find(
        (c) =>
          c.domain === "light" &&
          c.service === "turn_on" &&
          c.target?.entity_id === "light.living_room_floor" &&
          typeof c.data?.color_temp_kelvin === "number",
      )?.data?.color_temp_kelvin;
    }).toBe(afterUpK);

    expectNoErrors(pageErrors);
  });
});
