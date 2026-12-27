# Lights dashboard & configuration

Scenic-ZHA automatically adds a **Lights** dashboard to the Home Assistant sidebar for all users (`/lights`, or `/scenic-zha-lights` if another panel or dashboard already uses `lights`). On phones it shows one page at a time with a back arrow (swipe right on touch screens to go back); on wider screens the overview sits on the left and the open room on the right.

Deleting the sidebar dashboard keeps it deleted; use **Configure > Add Lights Dashboard** to add it back on the next page load.

## Pages

- **Overview:** **Whole House** comes first, then **Rooms** in one order shared by every user (with an admin edit pencil inline on the **ROOMS** heading and an adaptive selected rim on the open row). Each compact two-row room card tints from its running scene, pairing a clickable coloured circular icon badge on the left (tap to toggle) with an aligned full-width brightness slider underneath when the room has a dimmable light.
- **Room page:** The tinted rounded header has a clickable coloured circular icon badge (tap to toggle), the room name, and a brightness slider that scales lit dimmable lights proportionally (keeping differences between lamps, pinned between 1% and 100%, and leaving off lights, on/off lights and plugs alone). Below it:
  - **Scenes:** Horizontal strip capped at 2 rows of Hue-style cards with circular medallions (lighting up the full tile when active; a 24hr scene shows its current step under its name). Starting a scene on Whole House (or any room containing other rooms) shows it as running in the rooms inside it that offer it. A running dynamic scene shows a pause/play button (backed by the room's **Dynamic playback** switch).
  - **Lights:** Shown for all rooms (including single-light rooms) as centered lamp cards with a centered circular light-bubble toggle matching Scene and Accessory cards. Tap the bubble to toggle on/off, drag a tile up or down to dim, or tap the card outside the bubble to open the **Light Picker**.
  - **Accessories:** The room's Dimmer Switch and Tap Dial automations (matching Scene cards' circular-medallion styling; tap one to see its scenes) and plugs (tap to toggle). A plug in the room's ZHA group follows the room and comes on with any room scene; a single-light room also picks up plugs from any ZHA group whose sole light member is that light (never from multi-light or umbrella groups).
  - **Automations:** Full-width rows for the room's enabled, labelled automations and scripts (with native Home Assistant switches for automations and play buttons for scripts). Each automation row shows a single-line Hue-style summary (clock time/solar offset + recurrence, nightlight scene on Bedtime nightlight rooms, Leaving Home target rooms/lights, Away window, or `Running · ...` while active) that updates live when its helper changes. By default, rows are sorted by daily usefulness (Wake Up, Evening Lights, Bedtime, simple schedules, Coming Home, Leaving Home, Away, other automations, scripts), and dragging in any room merges into one shared order across rooms. Tap any row to open its modal sheet showing its summary, helpers (found automatically in the automation or script's own order, including helpers read in templates), and when it last ran; anyone can adjust the helpers with their normal Home Assistant controls.
- **Light Picker:** Tapping a light card opens a sheet for that light with a clickable coloured circular header icon toggle, a brightness slider (shown for dimmable lights), a **Colour** wheel, a perceptually scaled wide-Kelvin **Temperature** slider (`1000–20000 K`), native **Hue Effects** for `0xFC03` bulbs, an **Own Scenes** tab (or the room's scenes on single-light rooms; picking a scene sets the light's Own Scene with its own pause button until the next room scene press and clears the room's running scene), and an **Entity settings** gear that opens Home Assistant's `more-info` dialog (where you can also set a custom bulb icon that Scenic-ZHA picks up automatically).

## Showing automations & scripts

By default, no automations or scripts appear in rooms. To show them, select a Home Assistant label under **Configure > Home Assistant > Automations label** and assign that label to each enabled automation or script you want included (leave it empty to hide them all).

Labelled automations and scripts are matched automatically to rooms by their referenced room entities (group/single light, scene select, dynamic playback switch, zone scenes), member lamps, room smart plugs (including plugs in 1-light ZHA groups), referenced devices, target `area_id`, or (when none of those match) the routine's own area. Matching follows Hue-style umbrella propagation:
- A routine targeting **Whole House** directly also appears in every inner room.
- A routine targeting two or more inner rooms also appears in **Whole House**.
- A routine targeting a single room, single lamp, or single smart plug stays in that room only.
- Unlinked routines (matching no room) are omitted, and **Dimmer Switch** and **Tap Dial** blueprint automations always appear under their room's **Accessories** without needing the label and are excluded from **Automations**.

## Admin editing

Only administrators see the edit pencils; everyone else can use the dashboard normally.

- **Manage room (room pencil):** The **SCENES** heading stays clean with desktop `< >` scroll arrows and the admin pencil, while an offset **Scene gallery** pill and **+** button sit below the strip:
  - **Reorder:** Toggle the **SCENES** pencil to drag **Scenes**, **Accessories** (switches and plugs), and room **Automations** rows into a new order (press and hold on touch screens; status text hides so titles sit above the drag grip).
  - **Edit or remove:** In Manage mode, use a scene tile's bottom-right pencil to edit it directly (no `"Copy Of ..."` duplicates) or its top-right cross to remove/delete. For built-in scenes (24hr, standard, effect, and dynamic), an **Applies to: This room / All rooms** toggle lets you apply changes globally across every room without per-room overrides (keeping each built-in scene's canonical name so routine blueprints keep working) or customize one room as an exception, with a **Reset** / **Reset to built-in** button whenever an override exists. Saved scenes include **Update to current lights**. Scenes used by a switch or routine cannot be removed, deleted, or renamed.
  - **Browse or add a scene:** Tap **Scene gallery** below the strip to jump straight into categorized 1-or-2-row horizontal `16:10` carousels (with centered icons, native 4-strip slanted 24hr schedule cards, search, type tabs including an **Effects** chip, and scrollable **Dynamic** sub-category pills), or tap **+** to open the **Add a scene** hub (**Scene gallery**, **Effects** grouped by category with preset colour dots and **New effect**, and quick-create cards for **New dynamic**, **New static**, **New effect**, **New 24hr**, and **Save current lights**).
  - **Pre-add setup & custom deletion:** Tapping any library scene opens configuration for **Dynamic**, **Static**, **24hr**, or **Effects** with live preview, a 12-step Hue dynamic speed slider, and a **White** Kelvin slider clamped to the room's bulb capabilities (supporting wide-Kelvin `1000–20000 K` bulbs). Custom scenes can also be deleted directly when opened from **Scene gallery** or **Effects**.
- **Edit order (overview pencil):** Tap the inline pencil on the **ROOMS** heading to drag rooms into an order shared by everyone.

## Light card for any dashboard

Add the **Scenic-ZHA Light** card (`custom:scenic-zha-light-card`) from the Lovelace card picker to place one room's controls and scenes on any view. On an embedded card, the **Scene gallery** pill and **+** button stay tucked away until an admin toggles the card's **SCENES** edit pencil.

## Configure options

Select **Configure** on Scenic-ZHA for integration-level settings (scenes themselves are managed on the dashboard):

- **Default Scenes:** Choose which 24hr, standard, effect and dynamic scenes new rooms start with (**Edit Default Scenes**), reset one room strictly to **Default Scenes** without re-attaching other shared custom scenes (**Reset a Room**, clearing per-room overrides and tile order while keeping saved scenes), restore **Default Scenes** itself to the built-in defaults (**Reset to App Defaults**), or restore selected global built-in scene overrides back to their built-in defaults (**Reset Built-in Scene Overrides**, shown only when at least one global override exists).
- **Matched Lights:** Pick lights in a room that always share the same colour in dynamic scenes (for example, paired lamps beside a door).
- **Light Correction:** Enter the warmest white a colour-temperature light actually shows if its warm white looks too cold.
- **Home Assistant:** Two live toggles (both off by default), an optional label selector, and an optional scene images folder:
  - **Recolour Home Assistant light cards:** Applies the dashboard's colours to Home Assistant's tile cards and light-dialog brightness sliders (whites tinted by colour temperature, oranges spread apart). Tiles with an explicit colour keep it, and if a Home Assistant update changes how it colours lights, cards fall back to Home Assistant's default colours automatically.
  - **Redirect Overview Lights to Scenic-ZHA:** Opens the Scenic-ZHA **Lights** dashboard when tapping the built-in **Lights** summary on Home Assistant's Overview (keeps the browser back stack clean).
  - **Automations label:** Show enabled automations and scripts carrying this label inside their matched room's **Automations** section (see [Showing automations & scripts](#showing-automations--scripts)). Leave empty to hide them.
  - **Scene images folder:** Relative subfolder under `/config/www` (for example `scenic_zha/scenes`, served at `/local/scenic_zha/scenes/...`) containing `<scene_key>.webp`, `.avif`, `.jpg`, `.jpeg`, or `.png` images (`.webp` preferred; `*_original.*` ignored). Images fill the circular scene medallions while the active wash stays generated, falling back to generated colours when a file is absent or fails to load. Leave empty to use generated colour tiles only.
- **Add Lights Dashboard:** Shown only after the **Lights** dashboard has been deleted; queues it to be added again on the next page load.

## Generating & optimizing scene images (`tools/scene_images.py`)

[`tools/scene_images.py`](../tools/scene_images.py) is a standalone PEP-723 script (Pillow is installed automatically by `uv run`) for building `512×320` (`16:10`) metadata-stripped `.webp` scene tiles:

```bash
# Download the 68 Hue-attributed free-licensed dynamic palette photos from palettes.json
uv run tools/scene_images.py fetch -o ./scene_tiles --attribution ./attribution.json

# Convert your own folder of .jpg/.jpeg/.png/.webp/.avif photos into <scene_key>.webp tiles
uv run tools/scene_images.py convert ./my_photos -o ./scene_tiles

# Check dynamic palette coverage (68 with image_source, 65 without) and present/missing files
uv run tools/scene_images.py status -d ./scene_tiles
```

Copy the generated `*.webp` files to `/config/www/scenic_zha/scenes/` on Home Assistant and set **Configure > Home Assistant > Scene images folder** to `scenic_zha/scenes`. `fetch` also accepts `--extra-sources <json>` (`{scene_key: url_or_dict}`) for the remaining dynamic palettes or custom scenes, and skips existing `.webp` files unless `--overwrite` is passed.

Built-in static white scenes and built-in 24hr schedules (`natural_light`, `golden_hours`, `natures_colours`) render crisp centered icons and native 4-strip slanted cards directly in the dashboard, so they do not need `.webp` files (`convert` skips them unless `--include-builtin-static` is passed). If upgrading from an earlier scene-images folder that included static or `natural_light` `.webp` files, delete those files from `/config/www/scenic_zha/scenes/` so the native cards render cleanly.
