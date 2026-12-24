# Actions & state tracking

## Why scenes live in the lamps

Scenic-ZHA stores scenes directly in your Zigbee lamps:

- **Single command per recall:** Starting a scene sends one Zigbee group command to the room so every lamp changes together. (First start, edited scenes, and lamps that cannot store scenes take extra commands.)
- **On-lamp animation:** Dynamic scenes animate on Hue colour lamps without ongoing Zigbee traffic from Home Assistant.
- **Regular entities:** Each scene is a standard `scene.*` entity usable in dashboards, automations, and voice assistants.

## Actions

Every scene works with `scene.turn_on` (Hue effects default to speed `0.5` plus any per-room speed saved on the dashboard; built-in colour presets are separate scenes).

### `scenic_zha.activate`

Start a `scene.*` entity with optional overrides:

```yaml
action: scenic_zha.activate
target:
  entity_id: scene.living_room_golden_pond
data:
  brightness: 150 # 1 to 255, for all lights of the zone
  transition: 2 # seconds
  speed: 0.4 # 0 to 1, dynamic scenes and Hue effects only
  dynamic: false # recall start colours statically without changing the zone's switch
  color_preset: 2 # 1 to 4, Hue effects only
```

### `scenic_zha.activate_scene`

Start any library or room scene by name on a room's `select` entity, even if it is not added to that room:

```yaml
action: scenic_zha.activate_scene
target:
  entity_id: select.living_room_scene
data:
  scene: Savanna sunset
  transition: 2
```

### `scenic_zha.rewrite_scenes`

Target a room's `select` entity after factory-resetting or re-pairing a bulb. Each scene is re-stored in the lamps the next time it starts.

### Dynamic playback switch

Turn a room's **Dynamic playback** switch off to pause a running dynamic scene on its start colours, and on to play it again (keeping a uniformly dimmed brightness). Starting a dynamic scene plays it and turns the switch on.

## Which scene a zone shows

A room's **Scene** select shows the last started scene. When the room's light is off with no active scene, it shows `off` (**Off**), and selecting `off` turns the room off (it is skipped when cycling a room with the Dimmer Switch blueprint and does not appear in the Scenic-ZHA dashboard or `scene.*` / `sensor.scenic_zha_*` entities). With **Track manual changes** on, it clears — showing `off` when the lights are off, or `unknown` when lights are on with a manual change or unoffered scene — when:

- all lamps the scene turned on are off (unavailable lamps and lamps saved as off do not count);
- a `light.turn_on` or `light.toggle` call sets a colour, colour temperature, white, profile or effect on a lamp in the zone, its group, its area or all lights (dimming, transitions and on/off do not clear it);
- a lamp reports a colour temperature more than 15 mired away from the scene, a changed colour after its initial gamut-clamped report, or drops from a dynamic scene to a colour temperature;
- another zone starts a scene on shared lamps.

Lamp reports right after a start (and during its transition) are ignored. While a 24hr scene runs, `smart_scene_slot` shows its active step. The previous scene stays in `previous_option`:

```yaml
action: select.select_option
target:
  entity_id: select.living_room_scene
data:
  option: "{{ state_attr('select.living_room_scene', 'previous_option') }}"
```

Remotes bound directly to a lamp or group act without Home Assistant; scenes recalled directly by a remote are not known to Scenic-ZHA. Turn **Track manual changes** off if you want the select to keep the last started scene.

## Good to know

- Lights of other brands switch to a scene without a transition the first time it starts.
- After resetting or re-pairing a bulb, run **Rewrite scenes** on the room's `select` entity.
