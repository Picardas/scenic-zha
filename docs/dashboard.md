# Lights dashboard & configuration

Scenic-ZHA automatically adds a **Lights** dashboard to the Home Assistant sidebar for all users (`/lights`, or `/scenic-zha-lights` if another panel or dashboard already uses `lights`). On phones it shows one page at a time with a back arrow (swipe right on touch screens to go back); on wider screens the overview sits on the left and the open room or automation on the right.

Deleting the sidebar dashboard keeps it deleted; use **Configure > Add Lights Dashboard** to add it back on the next page load.

## Pages

- **Overview:** **Whole House** comes first, then **Rooms** in one order shared by every user. Each room tile has a brightness slider (when the room has a dimmable light), an icon to switch the room on or off, and tints from its running scene. Below the rooms, **Automations** lists labelled automations and scripts that do not route to a single room or light (tap an icon to enable or disable an automation, or tap the row to open it).
- **Room page:** The tinted rounded header has the room name, a toggle switch, and a brightness slider that scales lit dimmable lights proportionally (keeping differences between lamps, pinned between 1% and 100%, and leaving off lights, on/off lights and plugs alone). Below it:
  - **Scenes:** Horizontal strip capped at 2 rows of Hue-style cards with circular medallions (lighting up the full tile when active; a 24hr scene shows its current step under its name). Starting a scene on Whole House (or any room containing other rooms) shows it as running in the rooms inside it that offer it. A running dynamic scene shows a pause/play button (backed by the room's **Dynamic playback** switch).
  - **Lights:** Shown for rooms with more than one light as centered lamp cards with a bottom toggle switch. Drag a tile up or down to dim, flip the toggle switch to turn on/off, or tap the card to open the light page.
  - **Accessories:** The room's Dimmer Switch and Tap Dial automations (tap one to see its scenes) and plugs (tap to toggle). A plug in the room's ZHA group follows the room and comes on with any room scene.
  - **Automations:** Shown when enabled automations or scripts carrying the configured Home Assistant label match this room (see **Showing automations & scripts** below).
- **Light page:** That light's brightness slider, scene strip, and any labelled automations or scripts referencing only this light. Picking a scene here sets the light's **Own Scene** (dynamic scenes keep moving with their own pause button) until the next room scene press, and clears the room's running scene.
- **Automation page:** Displays the time, number, list and toggle helpers the automation or script uses (found automatically in the automation or script's own order, including helpers read in templates) and when it last ran. Anyone can adjust the helpers with their normal Home Assistant controls.

## Showing automations & scripts

By default, no automations or scripts appear on the **Overview**, **Room**, or **Light** pages. To show them, select a Home Assistant label under **Configure > Home Assistant > Automations label** and assign that label to each enabled automation or script you want included (leave it empty to hide them all).

Labelled, enabled automations and scripts are routed automatically with no duplicates:

- **Room page:** Targets a single non-umbrella room's light group or entities (or multiple bulbs within one room, or that room's group plus a member bulb).
- **Light page:** Targets a single bulb in a multi-lamp room.
- **Room(s) via Area:** Non-light/scene routines (no `light.*` or `scene.*` references) whose entity or device has a matching Home Assistant Area (room groups take precedence over single-light rooms; **Whole House** is excluded).
- **Overview:** Multi-room routines, **Whole House** routines, cross-room bulbs, routines referencing outside `light.*` or `scene.*` entities, or routines with no matching Area.
- **Remote blueprints:** **Dimmer Switch** and **Tap Dial** automations always appear under their room's **Accessories** without needing the label (and never duplicate into **Automations**).

## Admin editing

Only administrators see the edit pencils; everyone else can use the dashboard normally.

- **Manage room (room pencil):** Inline **+** and pencil controls sit beside the **Scenes** heading. When managing, drag **Scenes**, **Accessories** (switches and plugs), and **Automations** tiles to reorder them (press and hold on touch screens; status text hides while managing so titles sit above the drag grip). On **Scenes**, edit with the bottom-right pencil or remove/delete with the top-right cross (all scenes edit directly for the room without creating `"Copy Of ..."` duplicates). Tap **+** to open the **Add a scene** hub with cards for **Scene gallery** (categorized 1-or-2-row horizontal `16:10` carousels with collapsible search, type tabs, and scrollable **Dynamic** sub-category pills), a dedicated **Effects** picker (grouped by category with preset colour dots and **New Effect**), and quick-create cards (**New Dynamic**, **New Static**, **New 24hr**, **Save Current Lights**). Tapping any library scene opens pre-add configuration for all four scene types (**Dynamic**, **Static**, **24hr**, **Effects**) with live preview, a 12-step Hue dynamic speed slider, and a **White** Kelvin slider clamped to the room's bulb capabilities (supporting wide-Kelvin `1000–20000 K` bulbs). Saved scenes also support **Update To Current Lights**. Scenes used by a switch or routine cannot be removed, deleted or renamed.
- **Edit order (overview pencil):** Drag rooms or Overview **Automations** to reorder them for everyone. Which automations and scripts appear on the dashboard is still controlled solely by the Home Assistant label chosen in **Configure > Home Assistant**.

## Light card for any dashboard

Add the **Scenic-ZHA Light** card (`custom:scenic-zha-light-card`) from the Lovelace card picker to place one room's controls and scenes on any view.

## Configure options

Select **Configure** on Scenic-ZHA for integration-level settings (scenes themselves are managed on the dashboard):

- **Default Scenes:** Choose which 24hr, standard, effect and dynamic scenes new rooms start with (**Edit Default Scenes**), reset one room to those defaults (**Reset a Room**), or restore app defaults (**Reset to App Defaults**).
- **Matched Lights:** Pick lights in a room that always share the same colour in dynamic scenes (for example, paired lamps beside a door).
- **Light Correction:** Enter the warmest white a colour-temperature light actually shows if its warm white looks too cold.
- **Home Assistant:** Two live toggles (both off by default), an optional label selector, and an optional scene images folder:
  - **Recolour Home Assistant light cards:** Applies the dashboard's colours to Home Assistant's tile cards and light-dialog brightness sliders (whites tinted by colour temperature, oranges spread apart). Tiles with an explicit colour keep it, and if a Home Assistant update changes how it colours lights, cards fall back to Home Assistant's default colours automatically.
  - **Redirect Overview Lights to Scenic-ZHA:** Opens the Scenic-ZHA **Lights** dashboard when tapping the built-in **Lights** summary on Home Assistant's Overview (keeps the browser back stack clean using `replaceState`).
  - **Automations label:** Show enabled automations and scripts carrying this Home Assistant label across Overview, Room, and Light pages (routed automatically with no duplicates; Dimmer Switch and Tap Dial automations stay under their room's **Accessories**). Leave empty to hide them.
  - **Scene images folder:** Relative subfolder under `/config/www` (for example `scenic_zha/scenes`, served at `/local/scenic_zha/scenes/...`) containing `<scene_key>.webp`, `.avif`, `.jpg`, `.jpeg`, or `.png` images (`.webp` preferred; `*_original.*` ignored). Tiles fall back automatically to generated colours when a file is absent or fails to load. Leave empty to use generated colour tiles only.
- **Add Lights Dashboard:** Shown only after the **Lights** dashboard has been deleted; queues it to be added again on the next page load.
