import { expect, expectNoErrors, openHarness, test } from "./fixtures.mjs";

test.describe("harness modes", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/favicon.ico", (route) => route.fulfill({ status: 204, body: "" }));
  });

  test("default desktop view shows two-pane layout with room tiles and room pane", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page);

    const app = page.locator("scenic-zha-app");
    const layout = app.locator(".app");
    await expect(layout).toHaveClass(/\btwo\b/);

    const left = app.locator(".left");
    const right = app.locator(".right");
    await expect(left).toBeVisible();
    await expect(right).toBeVisible();

    const tiles = left.locator("scenic-zha-room-tile");
    await expect(tiles).toHaveCount(5);
    await expect(left).toContainText("Whole House");
    await expect(left).toContainText("Living Room");
    await expect(left).toContainText("Upstairs");
    await expect(left).toContainText("Bedroom");
    await expect(left).toContainText("Office");

    const roomPane = right.locator("scenic-zha-room");
    await expect(roomPane).toBeVisible();
    await expect(roomPane.locator("scenic-zha-light-bar")).toContainText("Whole House");
    await expect(tiles.first()).toHaveAttribute("sel", "");

    expectNoErrors(pageErrors);
  });

  test("?dark applies dark body class and dark primary text color", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page, "?dark");

    const theme = await page.evaluate(() => ({
      hasDarkClass: document.body.classList.contains("dark"),
      primaryText: getComputedStyle(document.body).getPropertyValue("--primary-text-color").trim().toLowerCase(),
    }));

    expect(theme.hasDarkClass).toBe(true);
    expect(theme.primaryText).toBe("#e1e1e1");

    expectNoErrors(pageErrors);
  });

  test("?phone renders single-pane at 390px and navigates into Living Room and back", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?phone");

    const app = page.locator("scenic-zha-app");
    const layout = app.locator(".app");
    const left = app.locator(".left");
    const right = app.locator(".right");

    await expect(layout).not.toHaveClass(/\btwo\b/);
    await expect(left).toBeVisible();
    await expect(right).toBeHidden();

    const livingRoomTile = left.locator("scenic-zha-room-tile", { hasText: "Living Room" });
    await expect(livingRoomTile).toBeVisible();
    await livingRoomTile.locator(".open").click();

    const roomPane = right.locator("scenic-zha-room");
    await expect(right).toBeVisible();
    await expect(left).toBeHidden();
    await expect(roomPane).toBeVisible();
    await expect(roomPane.locator("scenic-zha-light-bar")).toContainText("Living Room");

    const backBtn = roomPane.locator("scenic-zha-light-bar .back");
    await expect(backBtn).toBeVisible();
    await backBtn.click();

    await expect(left).toBeVisible();
    await expect(right).toBeHidden();
    await expect(right.locator("scenic-zha-room")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("?readonly hides admin Edit, Add, and Manage controls", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page, "?readonly");

    const isAdmin = await page.evaluate(() => Boolean(window.hass?.user?.is_admin));
    expect(isAdmin).toBe(false);

    const app = page.locator("scenic-zha-app");
    await expect(app.locator(".left .head .pen")).toHaveCount(0);

    const livingRoomTile = app.locator(".left scenic-zha-room-tile", { hasText: "Living Room" });
    await livingRoomTile.locator(".open").click();

    const room = app.locator(".right scenic-zha-room");
    await expect(room).toBeVisible();
    await expect(room.locator("scenic-zha-light-bar")).toContainText("Living Room");
    await expect(room.locator(".head .pen")).toHaveCount(0);
    await expect(room.locator(".sc-gal")).toHaveCount(0);
    await expect(room.locator(".sc-add")).toHaveCount(0);
    await expect(room.locator(".scene-actions")).toHaveCount(0);

    expectNoErrors(pageErrors);
  });

  test("?empty renders empty state note", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page, "?empty");

    const app = page.locator("scenic-zha-app");
    const note = app.locator(".note");
    await expect(note).toBeVisible();
    await expect(note).toContainText("No rooms yet. Create a ZHA group or configure Scenic-ZHA to add rooms.");
    await expect(app.locator(".app")).toBeHidden();

    expectNoErrors(pageErrors);
  });

  test("?editor auto-opens the New dynamic scene editor sheet", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await openHarness(page, "?editor");

    const sheet = page.locator("scenic-zha-sheet");
    await expect(sheet).toHaveCount(1);
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog.locator("h2#title")).toHaveText("New dynamic");
    await expect(dialog.locator(".foot button", { hasText: "Save" })).toBeVisible();
    await expect(dialog.locator(".foot button", { hasText: "Cancel" })).toBeVisible();

    expectNoErrors(pageErrors);
  });

  test("?shot=overview shows shot-bar, hides cards/config, and renders room overview", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?shot=overview");

    await expect(page.locator("#shot-bar")).toBeVisible();
    await expect(page.locator("#shot-bar")).toContainText("Lights");
    await expect(page.locator("#cards")).toBeHidden();
    await expect(page.locator("#config")).toBeHidden();

    const app = page.locator("scenic-zha-app");
    await expect(app.locator(".left")).toBeVisible();
    await expect(app.locator(".right")).toBeHidden();
    await expect(app.locator(".left scenic-zha-room-tile", { hasText: "Living Room" })).toBeVisible();

    expectNoErrors(pageErrors);
  });

  test("?shot=room shows shot-bar, hides cards/config, and opens Living Room", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?shot=room");

    await expect(page.locator("#shot-bar")).toBeVisible();
    await expect(page.locator("#cards")).toBeHidden();
    await expect(page.locator("#config")).toBeHidden();

    const room = page.locator("scenic-zha-app .right scenic-zha-room");
    await expect(room).toBeVisible();
    await expect(room.locator("scenic-zha-light-bar")).toContainText("Living Room");
    await expect(room.locator("scenic-zha-light-tile", { hasText: "Floor Lamp" })).toBeVisible();

    expectNoErrors(pageErrors);
  });

  test("?shot=light shows shot-bar, hides cards/config, and opens Floor Lamp picker sheet", async ({ page, pageErrors }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openHarness(page, "?shot=light");

    await expect(page.locator("#shot-bar")).toBeVisible();
    await expect(page.locator("#cards")).toBeHidden();
    await expect(page.locator("#config")).toBeHidden();

    const sheet = page.locator("scenic-zha-sheet");
    await expect(sheet).toHaveCount(1);
    const dialog = sheet.locator("dialog[open]");
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("Floor Lamp");

    expectNoErrors(pageErrors);
  });
});
