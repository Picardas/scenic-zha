const DOMAIN = "scenic_zha";
const STRATEGY = "custom:scenic-zha";
// How long a tap or drag shows optimistically before the lights report it.
const PENDING_MS = 5000;
// How long a finger holds still before picking up a draggable item.
const PICK_UP_MS = 250;
// Retry timing while Home Assistant is starting (three minutes).
const SHARED_RETRY_S = 5;
const SHARED_TRIES = 36;
const CARD_RETRY_S = 5;
const CARD_TRIES = 36;

const mk = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
};
const haIcon = (icon) => {
  const el = document.createElement("ha-icon");
  el.setAttribute("icon", icon);
  return el;
};

export { CARD_RETRY_S, CARD_TRIES, DOMAIN, PENDING_MS, PICK_UP_MS, SHARED_RETRY_S, SHARED_TRIES, STRATEGY, haIcon, mk };
