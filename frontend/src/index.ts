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

import { ScenicZhaAddScene } from "./add-scene.ts";
import { ScenicZhaApp, ScenicZhaLightCard, ScenicZhaLightCardEditor } from "./app.ts";
import { startHaIntegration } from "./ha-integration.ts";
import { ScenicZhaLightBar } from "./light-bar.ts";
import { ScenicZhaLightPicker } from "./light-picker.ts";
import { ScenicZhaLightTile } from "./light-tile.ts";
import { ScenicZhaRoom } from "./room.ts";
import { ScenicZhaRoomTile } from "./room-tile.ts";
import { ScenicZhaRoutine } from "./routines.ts";
import { ScenicZhaSceneEditor } from "./scene-editor.ts";
import { ScenicZhaSceneTile } from "./scene-tile.ts";
import { ScenicZhaSheet } from "./sheet.ts";
import { ScenicZhaStrategy } from "./store.ts";

interface CustomCardEntry {
  type: string;
  name: string;
  description: string;
  preview: boolean;
}

interface ScenicWindow extends Window {
  __scenicZhaStrategy?: typeof ScenicZhaStrategy;
  customCards?: CustomCardEntry[];
}

// ---- Custom elements & card picker registration --------------------------

const win = window as ScenicWindow;
win.__scenicZhaStrategy = ScenicZhaStrategy;

const elements: ReadonlyArray<readonly [string, CustomElementConstructor]> = [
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
  ["scenic-zha-light-picker", ScenicZhaLightPicker],
  ["scenic-zha-scene-editor", ScenicZhaSceneEditor],
  ["scenic-zha-add-scene", ScenicZhaAddScene],
];

for (const [tag, cls] of elements) {
  if (!customElements.get(tag)) customElements.define(tag, cls);
}

win.customCards = win.customCards || [];
if (!win.customCards.some((c) => c.type === "scenic-zha-light-card")) {
  win.customCards.push({
    type: "scenic-zha-light-card",
    name: "Scenic-ZHA Light",
    description: "One room: on/off, brightness and scenes.",
    preview: true,
  });
}

startHaIntegration();
