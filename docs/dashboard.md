# Lights dashboard & configuration

Scenic-ZHA adds a **Lights** dashboard to the sidebar for all users (`/lights`, or `/scenic-zha-lights` if taken). Phones show one page at a time (back arrow or swipe right, and drag sheets down to dismiss); wider screens split overview and room.

Deleted dashboards stay deleted until restored via **Configure > Add Lights Dashboard**.

## Pages

- **Overview:** Lists **Whole House** first, then **Rooms** in one shared order. Tap a room icon to toggle, or drag its slider to dim.
- **Room page:** Tap the header icon to toggle the room, or drag the brightness slider to scale lit dimmable lights proportionally between 1% and 100% (skips off lights, on/off lights, and plugs). Sections below:
  - **Scenes:** Tap a scene to run it; 24hr scenes show their current step, and active dynamic scenes show a pause/play button (using the room's **Dynamic playback** switch). Umbrella-room scenes also mark matching inner rooms running.
  - **Lights:** Shown for all rooms, including single-light rooms. Tap a light's icon to toggle, drag vertically to dim, or tap the card to open the **Light Picker**.
  - **Accessories:** Dimmer Switch, Tap Dial, Detached Switch, and Bound Switch Sync automations (tap to view their scenes and/or state sync; Bound Switch Sync merges automatically into a switch sharing the same trigger device) and smart plugs (tap the icon to toggle, or tap the card for Home Assistant's entity dialog). Group plugs turn on with any room scene; single-light rooms also include plugs from 1-light ZHA groups (never multi-light or umbrella groups). Standalone smart plugs (`switch.*`) with the configured **Dashboard label** in a room's Home Assistant area also appear in that room and **Whole House** without toggling with room scenes or group switches.
  - **Automations:** Enabled, labelled automations (switch) and scripts (play button) with a live summary (schedule, nightlight scene, targets, Away window, or `Running · ...`). Sorted by daily order by default (Wake Up, Evening Lights, Bedtime, schedules, Coming Home, Leaving Home, Away, others, scripts); drag to share a custom order across rooms. Tap a row for its summary, last run, and auto-detected editable helpers.
- **Light Picker:** Opens power toggle, brightness slider (dimmable lights), and four tabs: **Colour** (colour wheel), **Temp** (`1000–20000 K` white temperature wheel), **Effects** (native `0xFC03` effects), and **Scenes** (sets the light's own scene with its own pause button until the next room scene press, clearing the room's active scene; single-light rooms show the room's scenes). The gear icon opens `more-info` (custom bulb icons sync automatically).

## Showing automations, scripts & plugs

No automations, scripts, or standalone plugs appear by default. Pick a label under **Configure > Home Assistant > Dashboard label** and assign it to each enabled automation, script, or standalone smart plug you want shown (leave empty to hide all).

Standalone `switch.*` plugs match rooms by Home Assistant area (preferring ZHA room groups over single lights sharing an area) and also appear under **Whole House**, without being added to ZHA groups or toggled by room scenes or header switches. Labelling a plug device includes only primary switches (ignoring config/diagnostic switches); unlabelled switches such as detached wall-switch relays stay hidden.

Routines match rooms via referenced entities, lamps, plugs, devices, target `area_id`, or their own area:
- Targeting **Whole House** also shows the routine in every inner room.
- Targeting two or more inner rooms also shows it in **Whole House**.
- Targeting one room, lamp, or plug keeps it in that room only.
- Unlinked routines are omitted. **Dimmer Switch**, **Tap Dial**, **Detached Switch**, and **Bound Switch Sync** automations always appear under **Accessories** without the label and are excluded from **Automations**.

## Admin editing

Only administrators see the edit pencils.

- **Manage room (room pencil):** Toggle the **SCENES** pencil to drag **Scenes**, **Accessories**, and **Automations** into a new order (press and hold on touch screens). Tap a scene's pencil to edit it or its cross to remove/delete it.
  - Built-in scenes offer an **Applies to: This room / All rooms** toggle (global edits keep canonical names for blueprints) and **Reset** / **Reset to built-in** when overridden.
  - Multi-light rooms show **Lights** chips when editing a scene for that room; unchecked lights are left untouched when the scene runs (at least one light stays checked).
  - Saved scenes include **Update to current lights**. Scenes used by a switch or routine cannot be removed, deleted, or renamed.
- **Browse or add scenes:** **Scene gallery** (categorized carousels, search, type tabs (**All**, **24hr**, **Static**, **Dynamic**) and **Dynamic** sub-category pills) or **+** (**Add a scene**: **Scene gallery**, **Effects**, **New dynamic**, **New static**, **New effect**, **New 24hr**, **Save current lights**). Selecting a scene opens live preview, a 12-step speed slider, and a bulb-clamped **White** slider (`1000–20000 K`). Custom scenes can also be deleted from **Scene gallery** or **Effects**.
- **Reorder rooms (overview pencil):** Toggle the **ROOMS** pencil to drag rooms into a shared order.

## Light card for any dashboard

Add **Scenic-ZHA Light** (`custom:scenic-zha-light-card`) from the Lovelace card picker to embed one room on any view. **Scene gallery** and **+** stay hidden until an admin toggles the card's **SCENES** pencil.

## Configure options

Open **Configure** on Scenic-ZHA for integration-wide settings:

- **Default Scenes:** Choose initial scenes for new rooms (**Edit Default Scenes**), reset one room to defaults without dropping saved scenes (**Reset a Room**), restore defaults (**Reset to App Defaults**), or clear global built-in overrides (**Reset Built-in Scene Overrides**, shown only when overrides exist).
- **Matched Lights:** Pair lights in a room that should always share the same colour during dynamic scenes.
- **Light Correction:** Set the warmest white a colour-temperature light actually produces if warm white looks too cold.
- **Home Assistant:**
  - **Recolour Home Assistant light cards:** Applies dashboard colours to tile cards and light-dialog sliders (off by default; explicit tile colours are kept, with automatic fallback if Home Assistant changes).
  - **Redirect Overview Lights to Scenic-ZHA:** Routes Home Assistant's Overview **Lights** summary to the Scenic-ZHA dashboard (off by default).
  - **Dashboard label:** Selects which routines and standalone smart plugs appear on the dashboard (see [Showing automations, scripts & plugs](#showing-automations-scripts--plugs)).
  - **Scene images folder:** Relative subfolder under `/config/www` (for example `scenic_zha/scenes`, served at `/local/scenic_zha/scenes/...`) containing `<scene_key>` images (`.webp`, `.avif`, `.jpg`, `.jpeg`, `.png`; `.webp` preferred, `*_original.*` ignored). Images fill each scene's medallion while the active wash stays generated, falling back to generated colours when missing. Effect presets and custom effects fall back to their base effect image (for example `candle.webp`) when no per-key image exists, and effect thumbnails also appear in the per-light Effects picker.
- **Add Lights Dashboard:** Shown only after deleting the dashboard; restores it on the next page load.

## Generating & optimizing scene images (`tools/scene_images.py`)

[`tools/scene_images.py`](../tools/scene_images.py) is a standalone PEP-723 script (`uv run` installs Pillow automatically) that builds optimized, metadata-stripped `.webp` tiles:

```bash
# Download the 68 Hue-attributed free-licensed dynamic palette photos from palettes.json
uv run tools/scene_images.py fetch -o ./scene_tiles --attribution ./attribution.json

# Convert your own folder of photos into <scene_key>.webp tiles
uv run tools/scene_images.py convert ./my_photos -o ./scene_tiles

# Check dynamic palette coverage (68 with image_source, 65 without) and present/missing files
uv run tools/scene_images.py status -d ./scene_tiles
```

Copy the generated `*.webp` files into the folder configured under **Scene images folder** above. `fetch` also accepts `--extra-sources <json>` (`{scene_key: url_or_dict}`) for remaining or custom scenes, and skips existing files unless `--overwrite` is passed.

Built-in static white and 24hr scenes (`natural_light`, `golden_hours`, `natures_colours`) render natively in the dashboard, so `convert` skips them unless `--include-builtin-static` is passed. When upgrading from an older folder containing those `.webp` files, delete them so the native cards render cleanly.
