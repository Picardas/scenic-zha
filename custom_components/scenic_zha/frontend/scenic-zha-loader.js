// Loads Scenic-ZHA's dashboard script (scenic-zha.js) on every page while
// Scenic-ZHA is set up. Home Assistant loads this file, not the script itself.
//
// Home Assistant waits 5 seconds for a dashboard's strategy element to be
// defined, then shows "Timeout waiting for strategy element" until reloaded.
// Defining the strategy proxy here synchronously avoids that timeout completely:
// its generate() waits for scenic-zha.js (retrying across flaky connections) and
// hands off to ScenicZhaStrategy.generate with the latest hass.

const STRATEGY_TAG = "ll-strategy-dashboard-scenic-zha";
// Waits between tries, in seconds: about five minutes in all.
const WAITS = [1, 2, 4, 8, 15, 30, 30, 30, 30, 30, 30, 30, 30];

// scenic-zha.js beside this file, with this file's version.
const script = new URL("scenic-zha.js", import.meta.url);
script.search = new URL(import.meta.url).search;

let tries = 0;
let loading = false;
let loaded = false;
let waiting = null;
let markReady;
const ready = new Promise((resolve) => {
  markReady = resolve;
});

function done() {
  loaded = true;
  window.removeEventListener("online", tryNow);
  document.removeEventListener("visibilitychange", tryNow);
  markReady();
}

async function load() {
  clearTimeout(waiting);
  waiting = null;
  if (loading || loaded) return;
  if (customElements.get("scenic-zha-app")) {
    done();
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
    done();
  } catch (err) {
    console.warn(`Scenic-ZHA: couldn't load its dashboard script (try ${tries})`, err);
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
      // generate() always returns the same static panel view and scenic-zha-app
      // handles live updates itself, so registry/entity changes must not reset it.
      static registryDependencies = [];

      static async generate(config, hass) {
        // Waits on ready if all retries failed until online/visibilitychange succeeds.
        if (!window.__scenicZhaStrategy) {
          if (!loaded) load();
          await ready;
        }
        const latest = document.querySelector("home-assistant")?.hass || hass;
        return window.__scenicZhaStrategy.generate(config, latest);
      }
    },
  );
}

window.addEventListener("online", tryNow);
document.addEventListener("visibilitychange", tryNow);
load();
