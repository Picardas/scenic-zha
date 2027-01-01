export type RgbTuple = [number, number, number];
export type XyTuple = [number, number];
export type HsTuple = [number, number];

export interface ColorTemperature {
  kelvin: number;
  brightness: number;
}

export interface ColourStop {
  rgb: RgbTuple;
  brightness: number;
  xy?: XyTuple;
}

export type LampKind = "dynamic" | "color" | "color_temp" | "plain" | "on_off";

export interface LampEntry {
  entity_id: string;
  name: string;
  kind: LampKind;
  signify: boolean;
  hue_effects: boolean;
}

export interface PlugEntry {
  entity_id: string;
  name: string;
}

export type SceneKind = "smart" | "standard" | "saved" | "effect" | "palette";
export type SceneSource = "builtin" | "custom";

export type EffectBaseKey =
  | "candle"
  | "fire"
  | "glisten"
  | "sparkle"
  | "underwater"
  | "cosmos"
  | "sunbeam"
  | "enchant"
  | "prism"
  | "opal";

export interface SmartTimeSlot {
  kind: "time";
  scene_key: string;
  hour: number;
  minute: number;
}

export interface SmartSolarSlot {
  kind: "sunrise" | "sunset";
  scene_key: string;
  offset_minutes: number;
}

export type SmartSceneSlot = SmartTimeSlot | SmartSolarSlot;

export interface WsSmartSlot {
  kind: "time" | "sunrise" | "sunset";
  scene_key: string;
  hour?: number;
  minute?: number;
  offset_minutes?: number;
}

export interface RawSlotSwatch {
  xy_colors?: XyTuple[];
  color_temperature?: ColorTemperature;
  brightness: number[];
}

export interface SavedLampSwatch {
  brightness: number;
  xy?: XyTuple;
  mireds?: number;
}

export interface BaseSceneEntry {
  key: string;
  kind: SceneKind;
  name: string;
  source?: SceneSource;
  customized?: boolean;
  global_customized?: boolean;
  default_name?: string;
  excluded_lights?: string[];
  image?: string;
  scene_entity_id?: string | null;
}

export interface SmartSceneEntry extends BaseSceneEntry {
  kind: "smart";
  slot_key: string | null;
  slot_label: string | null;
  transition?: number;
  slots?: SmartSceneSlot[];
  categories?: string[];
  slot_swatch?: RawSlotSwatch;
}

export interface StandardSceneEntry extends BaseSceneEntry {
  kind: "standard";
  source?: "builtin";
  brightness: number[];
  xy_colors?: XyTuple[];
  color_temperature?: ColorTemperature;
  categories?: string[];
}

export interface SavedSceneEntry extends BaseSceneEntry {
  kind: "saved";
  lamps: SavedLampSwatch[];
}

export interface EffectSceneEntry extends BaseSceneEntry {
  kind: "effect";
  base: EffectBaseKey;
  speed: number;
  default_speed: number;
  min_speed: number;
  max_speed: number;
  brightness: number[];
  preset?: number;
  chip_name?: string;
  xy_colors?: XyTuple[];
  color_temperature?: ColorTemperature;
  presets?: EffectSceneEntry[];
}

export interface PaletteSceneEntry extends BaseSceneEntry {
  kind: "palette";
  speed: number;
  brightness: number[];
  xy_colors?: XyTuple[];
  color_temperature?: ColorTemperature;
  categories?: string[];
}

export type SceneEntry =
  | SmartSceneEntry
  | StandardSceneEntry
  | SavedSceneEntry
  | EffectSceneEntry
  | PaletteSceneEntry;

export interface ZoneEntry {
  zone_id: string;
  is_group: boolean;
  umbrella: boolean;
  name: string;
  icon: string;
  light_entity_id: string;
  select_entity_id: string | null;
  dynamic_switch_entity_id: string | null;
  area_id: string | null;
  area_name: string | null;
  area_icon: string | null;
  floor_level: number | null;
  has_color: boolean;
  has_signify: boolean;
  ct_min_kelvin: number | null;
  ct_max_kelvin: number | null;
  lamps: LampEntry[];
  plugs: PlugEntry[];
  scenes: SceneEntry[];
}

export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

export interface SummaryValueDescriptor<T> {
  value: T;
  helper?: string;
}

export interface NightlightSceneRef {
  label: string;
  by_zone?: Record<string, string>;
}

export type ScheduleTrigger =
  | { kind: "time"; value?: string; helper?: string }
  | { kind: "sun"; event: "sunrise" | "sunset"; offset_sec: number };

export interface WakeUpSummary {
  kind: "wake_up";
  time: SummaryValueDescriptor<string>;
  weekdays: Weekday[];
}

export interface BedtimeSummary {
  kind: "bedtime";
  time: SummaryValueDescriptor<string>;
  weekdays: Weekday[];
}

export interface NightlightSummary {
  kind: "nightlight";
  scene: NightlightSceneRef;
  auto_off: SummaryValueDescriptor<boolean>;
  auto_off_minutes: SummaryValueDescriptor<number>;
}

export interface EveningLightsSummary {
  kind: "evening_lights";
  offset_sec: SummaryValueDescriptor<number>;
}

export interface ComingHomeSummary {
  kind: "coming_home";
  offset_sec: SummaryValueDescriptor<number>;
}

export interface LeavingHomeSummary {
  kind: "leaving_home";
  target_label?: string;
}

export interface AwaySummary {
  kind: "away";
  offset_sec: number;
  stop_time: SummaryValueDescriptor<string>;
}

export interface GenericScheduleSummary {
  kind: "schedule";
  triggers: ScheduleTrigger[];
  weekdays?: Weekday[];
  workday?: "on" | "off";
}

export type RoutineSummary =
  | WakeUpSummary
  | BedtimeSummary
  | NightlightSummary
  | EveningLightsSummary
  | ComingHomeSummary
  | LeavingHomeSummary
  | AwaySummary
  | GenericScheduleSummary;

export interface RoomAutomation {
  entity_id: string;
  zone_ids: string[];
  helpers: string[];
  summary?: RoutineSummary;
  config_id?: string | null;
}

export type SwitchKind = "hue_dimmer" | "tap_dial" | "detached_switch" | "bound_switch_sync";

export interface SwitchSyncEntry {
  entity_id: string;
  name: string;
  lights: string[];
  delay: number;
  config_id?: string;
}

export type SwitchSceneEntry =
  | {
      zone_id: string;
      key: string;
      name: string;
      off?: string;
    }
  | {
      zone_id: null;
      key: null;
      kind: "off";
      name: string;
    };

export interface SwitchEntry {
  entity_id: string;
  name: string;
  kind: SwitchKind;
  zone_ids: string[];
  scenes: (SwitchSceneEntry | null)[];
  lights?: string[];
  sync?: SwitchSyncEntry[];
  config_id?: string | null;
}

export interface LampSceneState {
  zone_id: string;
  key: string;
  paused: boolean;
  can_pause: boolean;
}

export interface SceneLayout {
  order: string[];
}

export interface SubscribePayload {
  config_revision: number;
  layouts: Record<string, SceneLayout>;
  room_order: string[];
  zone_scenes: Record<string, SceneEntry[]>;
  lamp_scenes: Record<string, LampSceneState>;
  lamp_effects: Record<string, EffectBaseKey | string>;
  unresponsive_lamps: string[];
  room_automations: RoomAutomation[];
  switches: SwitchEntry[];
  labelled_plugs: Record<string, PlugEntry[]>;
  automation_order: string[];
  zone_accessory_orders: Record<string, string[]>;
}

export interface UiOptionsPayload {
  recolour_light_cards: boolean;
  redirect_overview_lights: boolean;
  dashboard_path: string | null;
}

export interface EffectCategory {
  key: string;
  name: string;
  effects: EffectBaseKey[];
}

export interface LibraryPayload {
  palette_categories: string[];
  effect_categories: EffectCategory[];
  scenes: SceneEntry[];
}

export interface ConfigPayload {
  add_dashboard: boolean;
  zones: ZoneEntry[];
}

export interface WsCommandMap {
  "scenic_zha/config": {
    req: Record<never, never>;
    res: ConfigPayload;
  };
  "scenic_zha/library": {
    req: { zone_id?: string };
    res: LibraryPayload;
  };
  "scenic_zha/subscribe": {
    req: Record<never, never>;
    res: SubscribePayload;
  };
  "scenic_zha/ui_options": {
    req: Record<never, never>;
    res: UiOptionsPayload;
  };
  "scenic_zha/claim_dashboard": {
    req: { release?: boolean };
    res: { claimed: boolean };
  };
  "scenic_zha/set_scenes": {
    req: { zone_id: string; scenes: SceneLayout };
    res: null;
  };
  "scenic_zha/set_room_order": {
    req: { order: string[] };
    res: null;
  };
  "scenic_zha/set_automation_order": {
    req: { order: string[] };
    res: null;
  };
  "scenic_zha/set_zone_accessory_order": {
    req: { zone_id: string; order: string[] };
    res: null;
  };
  "scenic_zha/set_zone_scenes": {
    req: { zone_id: string; scenes: string[] };
    res: null;
  };
  "scenic_zha/start_lamp_scene": {
    req: { zone_id: string; entity_id: string; scene_key: string };
    res: null;
  };
  "scenic_zha/set_playing": {
    req: { zone_id: string; entity_id: string; playing: boolean };
    res: null;
  };
  "scenic_zha/set_lamp_effect": {
    req: {
      zone_id: string;
      entity_id: string;
      base: EffectBaseKey | null;
      speed?: number;
      brightness?: number;
      xy?: XyTuple;
      rgb?: RgbTuple;
      kelvin?: number;
    };
    res: null;
  };
  "scenic_zha/report_lamp_unresponsive": {
    req: { entity_id: string };
    res: null;
  };
  "scenic_zha/ping_lamp": {
    req: { entity_id: string };
    res: { reachable: boolean };
  };
  "scenic_zha/save_palette": {
    req: {
      zone_id: string;
      palette_id?: string;
      name: string;
      colors: ColourStop[];
      speed?: number;
      color_temperature?: ColorTemperature | null;
      excluded_lights?: string[];
      add_to_zone?: boolean;
    };
    res: { palette_id: string };
  };
  "scenic_zha/delete_palette": {
    req: { zone_id: string; palette_id: string };
    res: null;
  };
  "scenic_zha/save_smart_scene": {
    req: {
      zone_id: string;
      scene_key?: string;
      name: string;
      slots: WsSmartSlot[];
      transition?: number;
      excluded_lights?: string[];
      add_to_zone?: boolean;
    };
    res: { scene_key: string };
  };
  "scenic_zha/delete_smart_scene": {
    req: { zone_id: string; scene_key: string };
    res: null;
  };
  "scenic_zha/preview_palette": {
    req: {
      zone_id: string;
      colors: ColourStop[];
      color_temperature?: ColorTemperature | null;
      excluded_lights?: string[];
    };
    res: null;
  };
  "scenic_zha/preview_effect": {
    req: {
      zone_id: string;
      base: EffectBaseKey;
      brightness?: number;
      speed: number;
      xy?: XyTuple;
      rgb?: RgbTuple;
      kelvin?: number;
      excluded_lights?: string[];
    };
    res: null;
  };
  "scenic_zha/end_preview": {
    req: { zone_id: string; restore: boolean };
    res: null;
  };
  "scenic_zha/save_captured_scene": {
    req: {
      zone_id: string;
      scene_key?: string;
      name: string;
      replace?: boolean;
      excluded_lights?: string[];
    };
    res: { key: string };
  };
  "scenic_zha/delete_captured_scene": {
    req: { zone_id: string; scene_key: string };
    res: null;
  };
  "scenic_zha/save_zone_scene": {
    req: {
      zone_id: string;
      scene_key: string;
      scope?: "zone" | "global";
      reset?: boolean;
      name?: string;
      colors?: ColourStop[];
      color_temperature?: ColorTemperature | null;
      speed?: number | null;
      brightness?: number;
      xy?: XyTuple;
      rgb?: RgbTuple;
      kelvin?: number;
      slots?: WsSmartSlot[];
      transition?: number;
      excluded_lights?: string[];
      apply?: boolean;
    };
    res: { scene_key: string };
  };
  "scenic_zha/save_custom_effect": {
    req: {
      zone_id: string;
      effect_key?: string;
      base: EffectBaseKey;
      name: string;
      brightness?: number;
      speed: number;
      xy?: XyTuple;
      rgb?: RgbTuple;
      kelvin?: number;
      excluded_lights?: string[];
      add_to_zone?: boolean;
    };
    res: { effect_key: string };
  };
  "scenic_zha/delete_custom_effect": {
    req: { zone_id: string; effect_key: string };
    res: null;
  };
}

export interface HassEntityAttributes {
  friendly_name?: string;
  icon?: string;
  brightness?: number;
  color_mode?: string;
  supported_color_modes?: string[];
  color_temp_kelvin?: number;
  min_color_temp_kelvin?: number;
  max_color_temp_kelvin?: number;
  hs_color?: HsTuple;
  xy_color?: XyTuple;
  rgb_color?: RgbTuple;
  smart_scene_slot?: string;
  last_triggered?: string;
  current?: number;
  has_date?: boolean;
  has_time?: boolean;
  mode?: string;
  min?: number;
  max?: number;
  step?: number;
  options?: string[];
  unit_of_measurement?: string;
  [key: string]: unknown;
}

export interface HassEntity {
  entity_id?: string;
  state: string;
  attributes: HassEntityAttributes;
  last_changed?: string;
  last_updated?: string;
}

export type HassState = HassEntity;

export interface HassArea {
  area_id?: string;
  name: string;
  icon?: string | null;
}

export interface HassLocale {
  language?: string;
  time_format?: string;
}

export interface HassUser {
  id?: string;
  name?: string;
  is_admin?: boolean;
  is_owner?: boolean;
}

export interface HassConnection {
  subscribeMessage<T = unknown>(
    callback: (msg: T) => void,
    subscribeMessage: { type: string; [key: string]: unknown },
    options?: { resubscribe?: boolean },
  ): Promise<() => void>;
  addEventListener?(type: string, listener: EventListenerOrEventListenerObject): void;
  removeEventListener?(type: string, listener: EventListenerOrEventListenerObject): void;
}

export interface HomeAssistant {
  states: Record<string, HassEntity | undefined>;
  areas?: Record<string, HassArea | undefined>;
  language?: string;
  locale?: HassLocale;
  user?: HassUser;
  config?: { state?: string; [key: string]: unknown };
  panels?: Record<string, unknown>;
  connection?: HassConnection;
  callService(
    domain: string,
    service: string,
    serviceData?: Record<string, unknown>,
    target?: { entity_id?: string | string[] },
  ): Promise<unknown>;
  callWS<K extends keyof WsCommandMap>(
    msg: { type: K } & WsCommandMap[K]["req"],
  ): Promise<WsCommandMap[K]["res"]>;
  callWS<T = unknown>(msg: { type: string; [key: string]: unknown }): Promise<T>;
}

export interface HaError {
  code?: string;
  message?: string;
  translation_key?: string;
}

export interface MemberMeta {
  signify: boolean;
  dimmable: boolean;
}

export interface LightBarConfig {
  type?: string;
  entity: string;
  name?: string;
  icon?: string;
  back?: boolean;
  plug?: boolean;
  zone_id?: string;
  select_entity_id?: string | null;
  scenes?: SceneEntry[];
  has_signify?: boolean;
  umbrella?: boolean;
  member_entities?: string[];
  member_meta?: Record<string, MemberMeta>;
  plug_entities?: string[];
}

export type SceneTileTarget = { kind: "room" } | { kind: "lamp"; entity_id: string };

export interface SceneTileConfig {
  type?: string;
  zone_id?: string;
  scene: SceneEntry;
  select_entity_id?: string | null;
  room_light?: string | null;
  member_entities?: string[];
  dynamic_switch?: string | null;
  target?: SceneTileTarget;
}

export interface RoomCardConfig {
  type?: string;
  zone_id: string;
  back?: boolean;
  embedded?: boolean;
}

export interface RoutineCardConfig {
  type?: string;
  entity_id: string;
  zone_id?: string;
  sheet?: boolean;
}

export interface LightCardConfig {
  type?: string;
  zone_id?: string;
  entity?: string;
}

export interface Refreshable {
  _config?: { zone_id?: string; entity?: string } | null;
  refreshShared(): void;
}

export interface PickerLike {
  setHass(hass: HomeAssistant): void;
  _sync(): void;
}

export interface SheetLike {
  _dismissedByUser?: boolean;
  _dialog?: HTMLDialogElement | null;
  setWide?(on: boolean): void;
  close(): void;
  addEventListener(
    type: string,
    listener: EventListenerOrEventListenerObject,
    options?: boolean | AddEventListenerOptions,
  ): void;
  removeEventListener(
    type: string,
    listener: EventListenerOrEventListenerObject,
    options?: boolean | EventListenerOptions,
  ): void;
}

export interface SharedCard {
  _sharedChanged(): void;
}

export interface PickedTileEntry {
  scene: SceneEntry;
  _settle(notify?: boolean): void;
  _update(): void;
}

export interface RoutineCardLike {
  hass: HomeAssistant;
}

export interface SharedState {
  data: SubscribePayload | null;
  cards: Set<SharedCard>;
  listeners: Set<(data: SubscribePayload) => void>;
  connection: HassConnection | null;
  onReady: (() => void) | null;
  unsub: (() => void) | null;
  generation: number;
  retry: ReturnType<typeof setTimeout> | null;
  onWake: (() => void) | null;
}
