import { test as base, expect } from "@playwright/test";

export const test = base.extend({
  pageErrors: async ({ page }, use) => {
    const errors = [];
    const onPageError = (err) => errors.push(`pageerror: ${err.message}`);
    const onConsole = (msg) => {
      const text = msg.text();
      if (msg.type() === "error") {
        errors.push(`console.error: ${text}`);
      } else if (
        msg.type() === "warning" &&
        (text.includes("class-field-shadowing") || text.includes("Lit is in dev mode"))
      ) {
        errors.push(`console.warn: ${text}`);
      }
    };
    page.on("pageerror", onPageError);
    page.on("console", onConsole);
    await use(errors);
    page.off("pageerror", onPageError);
    page.off("console", onConsole);
  },
});

export { expect };

export function expectNoErrors(pageErrors) {
  expect(pageErrors, pageErrors.join("\n")).toEqual([]);
}

export async function openHarness(page, query = "") {
  const qs = query ? (query.startsWith("?") ? query : `?${query}`) : "";
  await page.goto(`/tests/harness/index.html${qs}`);
  await page.waitForFunction(() => {
    const app = document.querySelector("scenic-zha-app");
    return Boolean(app && app.shadowRoot && window.dash);
  });
}

export async function getCalls(page) {
  return page.evaluate(() => (window.calls || []).map((c) => JSON.parse(JSON.stringify(c))));
}

export async function clearCalls(page) {
  await page.evaluate(() => {
    if (Array.isArray(window.calls)) window.calls.length = 0;
  });
}

export async function setHassState(page, entityId, patch) {
  await page.evaluate(
    ([id, next]) => {
      const app = document.querySelector("scenic-zha-app");
      const hass = app?.hass;
      if (!hass) throw new Error("No hass on scenic-zha-app");
      const prev = hass.states[id] || { entity_id: id, state: "off", attributes: {} };
      const merged = {
        ...prev,
        ...next,
        attributes: { ...(prev.attributes || {}), ...(next.attributes || {}) },
        last_changed: new Date().toISOString(),
        last_updated: new Date().toISOString(),
      };
      const updated = { ...hass, states: { ...hass.states, [id]: merged } };
      for (const el of document.querySelectorAll("scenic-zha-app, scenic-zha-light-card, home-assistant")) {
        el.hass = updated;
      }
      if (window.hass) window.hass = updated;
    },
    [entityId, patch],
  );
}

export async function getActiveSheet(page) {
  return page.locator("scenic-zha-sheet").last();
}
