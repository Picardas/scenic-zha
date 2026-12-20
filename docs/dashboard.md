# Lights dashboard & configuration

Scenic-ZHA adds a **Lights** dashboard to the Home Assistant sidebar for **all users** (`require_admin: false`). It is created automatically the first time an administrator opens Home Assistant, because Home Assistant only allows administrators to create new dashboards.

It appears at `/lights`, or `/scenic-zha-lights` if another panel or dashboard already uses `lights`. On phones it shows one page at a time with a back arrow (swipe right on touch screens to go back); on wider screens the overview sits on the left and the open room or automation on the right.

Deleting the sidebar dashboard keeps it deleted; use **Configure > Add Lights Dashboard** to add it back on the next page load.

## Pages

- **Overview:** **Whole House** comes first, then **Rooms** in one order shared by every user. Each room tile has a brightness slider (when the room has a dimmable light), an icon to switch the room on or off, and tints from its running scene. Below the rooms, **Automations** lists linked automations and scripts (tap an icon to enable or disable an automation, or tap the row to open it).
- **Room page:** The header has the room icon (tap to toggle) and a brightness slider that scales lit dimmable lights proportionally (keeping differences between lamps, pinned between 1% and 100%, and leaving off lights, on/off lights and plugs alone). Below it:
  - **Scenes:** Ordered strip of the room's scenes. The running scene is ringed, and a 24hr scene shows its current step under its name. Starting a scene on Whole House (or any room containing other rooms) shows it as running in the rooms inside it that offer it. A running dynamic scene shows a pause/play button (backed by the room's **Dynamic playback** switch).
  - **Lights:** Shown for rooms with more than one light. Drag a tile up or down to dim, tap the icon to toggle, or tap the tile to open the light page.
  - **Accessories:** The room's Dimmer Switch and Tap Dial automations (tap one to see its scenes) and plugs (tap to toggle). A plug in the room's ZHA group follows the room and comes on with any room scene.
- **Light page:** That light's brightness slider and scene strip. Picking a scene here sets the light's **Own Scene** (dynamic scenes keep moving with their own pause button) until the next room scene press, and clears the room's running scene.
- **Automation page:** Displays the time, number, list and toggle helpers the automation uses (found automatically in the automation's own order), any helpers linked manually, and when it last ran. Anyone can adjust the helpers with their normal Home Assistant controls.

## Admin editing

Only administrators see the edit pencils; everyone else can use the dashboard normally.

- **Manage scenes (room pencil):** Drag tiles to reorder, toggle visibility with the eye icon, edit with the pencil, or remove/delete with the cross (a built-in scene opens as a copy replacing the original in that room; a built-in effect opens its per-room speed). Tap **+** to add library scenes or create **New Dynamic**, **New Static**, **New 24hr**, **New Effect**, or **Save Current Lights** with live preview. Saved scenes also support **Update To Current Lights**. Scenes used by a switch or routine cannot be removed, deleted or renamed.
- **Edit overview (overview pencil):** Reorder rooms for everyone, and link automations or scripts (plus extra helpers) into the **Automations** section. Dimmer Switch and Tap Dial automations are excluded here because they appear under their room's **Accessories**.

## Light card for any dashboard

Add the **Scenic-ZHA Light** card (`custom:scenic-zha-light-card`) from the Lovelace card picker to place one room's controls and scenes on any view.

## Recolour Home Assistant light cards

On the Scenic-ZHA integration page under **Configuration**, the optional **Recolour Home Assistant light cards** switch (off by default) applies the dashboard's colours to Home Assistant's tile cards and light-dialog brightness sliders (whites tinted by colour temperature, oranges spread apart). Tiles with an explicit colour keep it, and if a Home Assistant update changes how it colours lights, cards fall back to Home Assistant's default colours automatically.

## Configure options

Select **Configure** on Scenic-ZHA for integration-level settings (scenes themselves are managed on the dashboard):

- **Default Scenes:** Choose which 24hr, standard, effect and dynamic scenes new rooms start with (**Edit Default Scenes**), reset one room to those defaults (**Reset a Room**), or restore app defaults (**Reset to App Defaults**).
- **Matched Lights:** Pick lights in a room that always share the same colour in dynamic scenes (for example, paired lamps beside a door).
- **Light Correction:** Enter the warmest white a colour-temperature light actually shows if its warm white looks too cold.
- **Add Lights Dashboard:** Shown only after the **Lights** dashboard has been deleted; queues it to be added again on the next page load.
