import { clearCalls, expect, expectNoErrors, getActiveSheet, getCalls, openHarness, test } from "./fixtures.mjs";

test.beforeEach(async ({ page }) => {
  await page.route("**/favicon.ico", (route) => route.fulfill({ status: 204, body: "" }));
});

async function openLivingRoom(page) {
  await openHarness(page);
  const app = page.locator("scenic-zha-app");
  const livingRoomTile = app.locator("scenic-zha-room-tile").filter({ hasText: "Living Room" });
  await livingRoomTile.locator(".tl").click();
  const room = app.locator("scenic-zha-room");
  await expect(room).toBeVisible();
  return room;
}

async function openCreateOrAddHub(page, room) {
  await room.locator(".sc-add").click();
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator(".view-hub")).toBeVisible();
  return sheet;
}

async function openSceneEditorFromRoom(page, room, sceneName) {
  const manageBtn = room.locator('button[aria-label="Manage room"]');
  if (await manageBtn.count()) {
    await manageBtn.click();
  }
  const editBtn = room.locator(`button[aria-label="Change ${sceneName}"]`);
  await expect(editBtn).toBeVisible();
  await editBtn.click();
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("h2")).toHaveText(`Change ${sceneName}`);
  return sheet;
}

test("opens Create or add scene hub from Living Room and navigates all views", async ({ page, pageErrors }) => {
  const room = await openLivingRoom(page);
  let sheet = await openCreateOrAddHub(page, room);

  await expect(sheet.locator(".view-hub .hero-title")).toHaveText("Add a scene");
  await expect(sheet.locator(".view-hub .hero-sub")).toHaveText("Pick or create a scene for Living Room.");

  // Gallery view
  await sheet.getByRole("button", { name: "Scene gallery" }).click();
  await expect(sheet.locator(".view-gallery")).toBeVisible();
  await expect(sheet.locator(".view-hub")).toBeHidden();
  await expect(sheet.locator(".view-gallery .hero-title")).toHaveText("Scene gallery");
  await expect(sheet.locator(".view-gallery .row").first()).toBeVisible();
  await sheet.locator(".back-btn").click();
  await expect(sheet.locator(".view-hub")).toBeVisible();

  // Effects view
  await sheet.getByRole("button", { name: "Effects" }).click();
  await expect(sheet.locator(".view-effects")).toBeVisible();
  await expect(sheet.locator(".view-hub")).toBeHidden();
  await expect(sheet.locator(".view-effects .hero-title")).toHaveText("Effects");
  await expect(sheet.locator(".view-effects .row").first()).toBeVisible();
  await sheet.locator(".back-btn").click();
  await expect(sheet.locator(".view-hub")).toBeVisible();

  // New dynamic, New static, New effect, New 24hr editor views
  for (const label of ["New dynamic", "New static", "New effect", "New 24hr"]) {
    await sheet.getByRole("button", { name: label }).click();
    sheet = await getActiveSheet(page);
    await expect(sheet.locator("h2")).toHaveText(label);
    await sheet.getByRole("button", { name: "Cancel" }).click();
    sheet = await getActiveSheet(page);
    await expect(sheet.locator(".view-hub")).toBeVisible();
  }

  expectNoErrors(pageErrors);
});

test("dynamic scene editor places Brightness above Speed, supports 12-step speed and colour stop add/edit, and saves palette", async ({ page, pageErrors }) => {
  await openHarness(page, "?editor");
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("h2")).toHaveText("New dynamic");

  const briSlider = sheet.locator('input[type="range"][aria-label^="Brightness"]');
  const speedSlider = sheet.locator('input[type="range"][aria-label="Speed"]');
  await expect(briSlider).toBeVisible();
  await expect(speedSlider).toBeVisible();

  const briBox = await briSlider.boundingBox();
  const speedBox = await speedSlider.boundingBox();
  expect(briBox).not.toBeNull();
  expect(speedBox).not.toBeNull();
  expect(briBox.y).toBeLessThan(speedBox.y);

  // 12-step speed slider behavior
  await expect(speedSlider).toHaveAttribute("min", "1");
  await expect(speedSlider).toHaveAttribute("max", "12");
  await expect(speedSlider).toHaveAttribute("step", "1");
  await expect(speedSlider).toHaveValue("8");

  const speedRow = sheet.locator(".r", { hasText: "Speed" });
  await expect(speedRow.locator(".rng-tick")).toHaveCount(12);
  await expect(speedRow.locator(".val-lbl")).toHaveText("8 / 12");

  await expect.poll(async () => (await getCalls(page)).some((c) => c.ws?.type === "scenic_zha/preview_palette")).toBe(true);
  await clearCalls(page);
  await speedSlider.fill("12");
  await expect(speedRow.locator(".val-lbl")).toHaveText("12 / 12");
  await page.waitForTimeout(400);

  const callsAfterSpeed = await getCalls(page);
  expect(callsAfterSpeed.some((c) => c.ws?.type === "scenic_zha/preview_palette")).toBe(false);

  // Name enables Save; adding and editing colour stops keeps Save enabled
  const saveBtn = sheet.getByRole("button", { name: "Save" });
  await expect(saveBtn).toBeDisabled();

  const nameInput = sheet.locator(".r", { hasText: "Name" }).locator("input");
  await nameInput.fill("Sunset Pulse");
  await expect(saveBtn).toBeEnabled();

  const colorInputs = sheet.locator('input[type="color"]');
  await expect(colorInputs).toHaveCount(3);
  await sheet.getByRole("button", { name: "Add colour stop" }).click();
  await expect(colorInputs).toHaveCount(4);
  await expect(sheet.locator(".stop-wrap").nth(3)).toHaveAttribute("data-active", "true");
  await expect(sheet.locator('input[type="range"][aria-label="Brightness of colour 4"]')).toBeVisible();
  await expect(saveBtn).toBeEnabled();

  await colorInputs.nth(3).fill("#12ab34");
  await expect(colorInputs.nth(3)).toHaveValue("#12ab34");
  await expect(saveBtn).toBeEnabled();

  await clearCalls(page);
  await saveBtn.click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  const calls = await getCalls(page);
  const saveCall = calls.find((c) => c.ws?.type === "scenic_zha/save_palette")?.ws;
  expect(saveCall).toBeTruthy();
  expect(saveCall.zone_id).toBe("1001");
  expect(saveCall.name).toBe("Sunset Pulse");
  expect(saveCall.colors).toHaveLength(4);
  expect(saveCall.colors[3].rgb).toEqual([18, 171, 52]);
  expect(saveCall.speed).toBeCloseTo(0.8809523, 6);

  expectNoErrors(pageErrors);
});

test("closing dynamic scene editor after live preview emits end_preview", async ({ page, pageErrors }) => {
  await openHarness(page, "?editor");
  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("h2")).toHaveText("New dynamic");

  await expect.poll(async () => {
    const calls = await getCalls(page);
    return calls.some((c) => c.ws?.type === "scenic_zha/preview_palette");
  }).toBe(true);

  await clearCalls(page);
  await sheet.getByRole("button", { name: "Cancel" }).click();
  const nextSheet = await getActiveSheet(page);
  await expect(nextSheet.locator(".view-hub")).toBeVisible();

  await expect.poll(async () => {
    const calls = await getCalls(page);
    return calls.find((c) => c.ws?.type === "scenic_zha/end_preview")?.ws ?? null;
  }).toEqual({ type: "scenic_zha/end_preview", zone_id: "1001", restore: true });

  expectNoErrors(pageErrors);
});

test("built-in scene editor toggles scope, enforces at least 1 light included, and shows Reset when customized", async ({ page, pageErrors }) => {
  const room = await openLivingRoom(page);
  let sheet = await openSceneEditorFromRoom(page, room, "Relax");

  const roomRadio = sheet.getByRole("radio", { name: "This room" });
  const globalRadio = sheet.getByRole("radio", { name: "All rooms" });
  await expect(roomRadio).toHaveAttribute("aria-checked", "true");
  await expect(globalRadio).toHaveAttribute("aria-checked", "false");
  await expect(sheet.getByRole("button", { name: /^Reset/ })).toHaveCount(0);

  const lightsRow = sheet.locator(".r", { hasText: "Lights" });
  await expect(lightsRow).toBeVisible();
  const ceilingChip = lightsRow.getByRole("button", { name: "Ceiling Lamp" });
  const floorChip = lightsRow.getByRole("button", { name: "Floor Lamp" });
  const relayChip = lightsRow.getByRole("button", { name: "Lamp Relay" });
  await expect(ceilingChip).toHaveAttribute("aria-pressed", "true");
  await expect(floorChip).toHaveAttribute("aria-pressed", "true");
  await expect(relayChip).toHaveAttribute("aria-pressed", "true");

  // Switching to All rooms hides Lights exclusion chips and locks the name
  await globalRadio.click();
  await expect(globalRadio).toHaveAttribute("aria-checked", "true");
  await expect(roomRadio).toHaveAttribute("aria-checked", "false");
  await expect(lightsRow).toHaveCount(0);
  await expect(sheet.locator(".r", { hasText: "Name" }).locator("input")).toBeDisabled();

  // Switching back to This room restores Lights chips
  await roomRadio.click();
  await expect(roomRadio).toHaveAttribute("aria-checked", "true");
  await expect(lightsRow).toBeVisible();
  await expect(sheet.locator(".r", { hasText: "Name" }).locator("input")).toBeEnabled();

  // Exclude 2 of 3 lights -> last included light becomes disabled and stays included
  await ceilingChip.click();
  await expect(ceilingChip).toHaveAttribute("aria-pressed", "false");
  await floorChip.click();
  await expect(floorChip).toHaveAttribute("aria-pressed", "false");
  await expect(relayChip).toHaveAttribute("aria-pressed", "true");
  await expect(relayChip).toBeDisabled();

  // Re-enable Floor Lamp so only Ceiling Lamp is excluded, then save
  await floorChip.click();
  await expect(floorChip).toHaveAttribute("aria-pressed", "true");
  await expect(relayChip).toBeEnabled();

  await clearCalls(page);
  await sheet.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  const saveCalls = await getCalls(page);
  const saveZone = saveCalls.find((c) => c.ws?.type === "scenic_zha/save_zone_scene")?.ws;
  expect(saveZone).toBeTruthy();
  expect(saveZone.scene_key).toBe("relax");
  expect(saveZone.scope).toBe("zone");
  expect(saveZone.excluded_lights).toEqual(["light.living_room_ceiling"]);

  // Wait for setTimeout(window.publishShared, 0) to sync customized flag to the tile
  await page.evaluate(() => new Promise((r) => setTimeout(r, 20)));

  sheet = await openSceneEditorFromRoom(page, room, "Relax");
  const resetBtn = sheet.getByRole("button", { name: "Reset", exact: true });
  await expect(resetBtn).toBeVisible();

  // Global scope is not customized, so Reset hides until back on room scope
  await sheet.getByRole("radio", { name: "All rooms" }).click();
  await expect(resetBtn).toBeHidden();
  await sheet.getByRole("radio", { name: "This room" }).click();
  await expect(resetBtn).toBeVisible();

  await clearCalls(page);
  await resetBtn.click();
  const confirmSheet = await getActiveSheet(page);
  await confirmSheet.getByRole("button", { name: "Reset", exact: true }).click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  const resetCalls = await getCalls(page);
  const resetWs = resetCalls.find((c) => c.ws?.type === "scenic_zha/save_zone_scene")?.ws;
  expect(resetWs).toMatchObject({
    type: "scenic_zha/save_zone_scene",
    zone_id: "1001",
    scene_key: "relax",
    scope: "zone",
    reset: true,
  });

  expectNoErrors(pageErrors);
});

test("Delete button is present for custom scenes and absent for built-in or brand-new scenes", async ({ page, pageErrors }) => {
  const room = await openLivingRoom(page);

  // Brand-new scene: Delete absent
  let sheet = await openCreateOrAddHub(page, room);
  await sheet.getByRole("button", { name: "New dynamic" }).click();
  sheet = await getActiveSheet(page);
  await expect(sheet.locator("h2")).toHaveText("New dynamic");
  await expect(sheet.getByRole("button", { name: "Delete" })).toHaveCount(0);
  await sheet.getByRole("button", { name: "Cancel" }).click();
  sheet = await getActiveSheet(page);
  await sheet.locator(".close-btn").click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  // Built-in scene: Delete absent
  sheet = await openSceneEditorFromRoom(page, room, "Savanna sunset");
  await expect(sheet.getByRole("button", { name: "Delete" })).toHaveCount(0);
  await sheet.getByRole("button", { name: "Cancel" }).click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  // Custom scene: Delete present and emits delete_palette
  sheet = await openSceneEditorFromRoom(page, room, "Neon glow");
  const delBtn = sheet.getByRole("button", { name: "Delete" });
  await expect(delBtn).toBeVisible();

  await clearCalls(page);
  await delBtn.click();
  const confirmSheet = await getActiveSheet(page);
  await confirmSheet.getByRole("button", { name: "Delete" }).click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  const calls = await getCalls(page);
  expect(calls.some((c) => c.ws?.type === "scenic_zha/delete_palette" && c.ws?.palette_id === "custom_neon")).toBe(true);

  expectNoErrors(pageErrors);
});

test("24hr smart scene editor auto-orders slots visually while preserving input focus and syncs on focusout", async ({ page, pageErrors }) => {
  const room = await openLivingRoom(page);
  const hub = await openCreateOrAddHub(page, room);
  await hub.getByRole("button", { name: "New 24hr" }).click();

  const sheet = await getActiveSheet(page);
  await expect(sheet.locator("h2")).toHaveText("New 24hr");

  const slots = sheet.locator(".slots .slot");
  await expect(slots).toHaveCount(2);

  const timeRow = slots.nth(0);
  const sunsetRow = slots.nth(1);
  const timeInput = timeRow.locator('input[type="time"]');
  await expect(timeInput).toHaveValue("07:00");
  await expect(sunsetRow.locator('input[type="number"]')).toBeVisible();

  const beforeTimeBox = await timeRow.boundingBox();
  const beforeSunsetBox = await sunsetRow.boundingBox();
  expect(beforeTimeBox.y).toBeLessThan(beforeSunsetBox.y);

  // Focus time input and edit to 21:00 (after Sunset's nominal 18:00)
  await timeInput.click();
  await expect(timeInput).toBeFocused();
  await timeInput.fill("21:00");

  // Input keeps focus while CSS flex order visually re-orders rows
  await expect(timeInput).toBeFocused();
  await expect(timeRow).toHaveCSS("order", "1");
  await expect(sunsetRow).toHaveCSS("order", "0");

  const duringTimeBox = await timeRow.boundingBox();
  const duringSunsetBox = await sunsetRow.boundingBox();
  expect(duringTimeBox.y).toBeGreaterThan(duringSunsetBox.y);

  // Move focus outside the slot row to trigger focusout DOM sync
  const nameInput = sheet.locator(".r", { hasText: "Name" }).locator("input");
  await nameInput.click();
  await expect(nameInput).toBeFocused();

  // DOM order is now synced ([Sunset, 21:00]) and inline flex order is cleared
  await expect(slots.nth(0).locator('input[type="number"]')).toBeVisible();
  await expect(slots.nth(1).locator('input[type="time"]')).toHaveValue("21:00");
  await expect(slots.nth(0)).toHaveCSS("order", "0");
  await expect(slots.nth(1)).toHaveCSS("order", "0");

  const afterSunsetBox = await slots.nth(0).boundingBox();
  const afterTimeBox = await slots.nth(1).boundingBox();
  expect(afterSunsetBox.y).toBeLessThan(afterTimeBox.y);

  // Saving the 24hr scene emits save_smart_scene cleanly
  await nameInput.fill("Evening Flow");
  await clearCalls(page);
  await sheet.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("scenic-zha-sheet")).toHaveCount(0);

  const calls = await getCalls(page);
  const saveSmart = calls.find((c) => c.ws?.type === "scenic_zha/save_smart_scene")?.ws;
  expect(saveSmart).toBeTruthy();
  expect(saveSmart.name).toBe("Evening Flow");
  expect(saveSmart.slots).toEqual([
    { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
    { kind: "time", scene_key: "energize", hour: 21, minute: 0 },
  ]);

  expectNoErrors(pageErrors);
});
