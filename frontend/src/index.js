// Scenic-ZHA's Lights dashboard, loaded on every page while Scenic-ZHA is set
// up (which is also how the dashboard gets added: see the end).
//
// A dashboard strategy (`strategy: {type: custom:scenic-zha}`) that shows one
// panel view holding the app, which loads the zones (`scenic_zha/config`) every
// time, so new zones, rooms, and scenes appear without editing anything.
// Also defines its cards:
//   custom:scenic-zha-app         the dashboard: the overview of rooms beside the open room
//                                 (one pane at a time on a phone), with an admin Edit
//   custom:scenic-zha-room-tile   a room's tile in the overview
//   custom:scenic-zha-room        one room's page: header, scenes, lights, accessories, and
//                                 room automations
//   custom:scenic-zha-light-bar   a zone or lamp bar (slide to dim): the header
//                                 of a room
//   custom:scenic-zha-light-tile  a light or plug tile in a room's rows
//   custom:scenic-zha-scene-tile  a scene tile (smart, standard, saved, effect,
//                                 or palette) that lights up while active
//   custom:scenic-zha-routine     one labelled automation or script: its helpers
//                                 (timers, numbers, selects) and last run
//   custom:scenic-zha-light-card  one room for any dashboard, in the card picker
//
// Each zone's scene order, live smart-scene slots, and the room
// order are shared across dashboards via websocket (`scenic_zha/subscribe`).


import { ScenicZhaApp, ScenicZhaLightCard, ScenicZhaLightCardEditor } from "./app.js";
import { startHaIntegration } from "./ha-integration.js";
import { ScenicZhaLightBar, ScenicZhaLightTile, ScenicZhaRoomTile } from "./light-bar.js";
import { ScenicZhaRoom } from "./room.js";
import { ScenicZhaRoutine } from "./routines.js";
import { ScenicZhaSceneTile } from "./scene-tile.js";
import { ScenicZhaSheet } from "./sheet.js";
import { ScenicZhaStrategy } from "./store.js";

// ---- Custom elements & card picker registration --------------------------

window.__scenicZhaStrategy = ScenicZhaStrategy;
for (const [tag, cls] of [
  ["ll-strategy-dashboard-scenic-zha", ScenicZhaStrategy],
  ["scenic-zha-light-card", ScenicZhaLightCard],
  ["scenic-zha-light-card-editor", ScenicZhaLightCardEditor],
  ["scenic-zha-light-bar", ScenicZhaLightBar],
  ["scenic-zha-light-tile", ScenicZhaLightTile],
  ["scenic-zha-room", ScenicZhaRoom],
  ["scenic-zha-scene-tile", ScenicZhaSceneTile],
  ["scenic-zha-app", ScenicZhaApp],
  ["scenic-zha-room-tile", ScenicZhaRoomTile],
  ["scenic-zha-routine", ScenicZhaRoutine],
  ["scenic-zha-sheet", ScenicZhaSheet],
]) {
  if (!customElements.get(tag)) customElements.define(tag, cls);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "scenic-zha-light-card")) {
  window.customCards.push({
    type: "scenic-zha-light-card",
    name: "Scenic-ZHA Light",
    description: "One room: on/off, brightness and scenes.",
    preview: true,
  });
}

startHaIntegration();
