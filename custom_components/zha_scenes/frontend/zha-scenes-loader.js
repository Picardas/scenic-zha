// Loads ZHA Scenes's dashboard script (zha-scenes.js) on every page while ZHA
// Scenes is set up. Home Assistant loads this file, not the script itself.
//
// Home Assistant waits 5 seconds for a dashboard's strategy element to be
// defined, then shows "Timeout waiting for strategy element" until reloaded.
// Defining the strategy proxy here synchronously avoids that timeout completely:
// its generate() waits for zha-scenes.js (retrying across flaky connections) and
// hands off to ZhaScenesStrategy.generate with the latest hass.

const STRATEGY_TAG = "ll-strategy-dashboard-zha-scenes";
// Waits between tries, in seconds: about five minutes in all.
const WAITS = [1, 2, 4, 8, 15, 30, 30, 30, 30, 30, 30, 30, 30];

// zha-scenes.js beside this file, with this file's version.
const script = new URL("zha-scenes.js", import.meta.url);
script.search = new URL(import.meta.url).search;

let tries = 0;
let loading = false;
let loaded = false;
let waiting = null;
let markReady;
const ready = new Promise((resolve) => {
  markReady = resolve;
});

async function load() {
  clearTimeout(waiting);
  waiting = null;
  if (loading || loaded) return;
  if (customElements.get("zha-scenes-rooms")) {
    loaded = true;
    window.removeEventListener("online", tryNow);
    document.removeEventListener("visibilitychange", tryNow);
    markReady();
    return;
  }
  loading = true;
  // A page remembers a script that failed and won't ask for it again, so
  // each try after the first asks for it at its own address.
  const url = new URL(script);
  if (tries) url.searchParams.set("try", tries);
  tries += 1;
  try {
    await import(url.href);
    loaded = true;
    window.removeEventListener("online", tryNow);
    document.removeEventListener("visibilitychange", tryNow);
    markReady();
  } catch (err) {
    console.warn(`ZHA Scenes: couldn't load its dashboard script (try ${tries})`, err);
    if (tries <= WAITS.length) waiting = setTimeout(load, WAITS[tries - 1] * 1000);
  } finally {
    loading = false;
  }
}

// Back online, or the app's opened again: try now rather than wait (even
// after the tries above have run out).
function tryNow() {
  if (document.visibilityState !== "hidden" && tries) load();
}

if (!customElements.get(STRATEGY_TAG)) {
  customElements.define(
    STRATEGY_TAG,
    class extends HTMLElement {
      static async generate(config, hass) {
        // Waits on ready if all retries failed until online/visibilitychange succeeds.
        if (!window.__zhaScenesStrategy) {
          if (!loaded) load();
          await ready;
        }
        const latest = document.querySelector("home-assistant")?.hass || hass;
        return window.__zhaScenesStrategy.generate(config, latest);
      }
    },
  );
}

window.addEventListener("online", tryNow);
document.addEventListener("visibilitychange", tryNow);
load();
