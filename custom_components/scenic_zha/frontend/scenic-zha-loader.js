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
const loaderUrl = new URL(import.meta.url);
const script = new URL("scenic-zha.js", import.meta.url);
script.search = loaderUrl.search;
const version = loaderUrl.searchParams.get("v") || null;

let tries = 0;
let loading = false;
let loaded = false;
let waiting = null;
let markReady;
let settled = false;
let ready;
function resetReady() {
  settled = false;
  ready = new Promise((resolve) => {
    markReady = () => {
      if (settled) return;
      settled = true;
      resolve();
    };
  });
}
resetReady();

function notifyReloadNeeded() {
  document.querySelector("home-assistant")?.dispatchEvent(
    new CustomEvent("hass-notification", {
      detail: { message: "Scenic-ZHA was updated. Reload the page to use the new version." },
      bubbles: true,
      composed: true,
    }),
  );
}

function done() {
  loaded = true;
  if (version) {
    if (window.__scenicZhaVersion && window.__scenicZhaVersion !== version) {
      notifyReloadNeeded();
    } else {
      window.__scenicZhaVersion = version;
    }
  }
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
  if (settled && !loaded) resetReady();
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
    if (tries <= WAITS.length) {
      waiting = setTimeout(load, WAITS[tries - 1] * 1000);
    } else {
      // Stop hanging on an infinite spinner; online/visibilitychange can still retry later.
      markReady();
    }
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
        if (!window.__scenicZhaStrategy) {
          if (!loaded) load();
          await ready;
        }
        if (!window.__scenicZhaStrategy) {
          return {
            views: [{
              title: "Lights",
              path: "lights",
              icon: "mdi:lamps",
              cards: [{
                type: "markdown",
                title: "Scenic-ZHA couldn't load",
                content: "The dashboard script could not be loaded after multiple attempts. Check your connection and reload the page.",
              }],
            }],
          };
        }
        if (version && window.__scenicZhaVersion && window.__scenicZhaVersion !== version) {
          notifyReloadNeeded();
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
