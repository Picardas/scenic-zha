import { LitElement, type PropertyDeclarations } from "lit";
import type { HassState, HomeAssistant } from "./types.ts";
import { statesChanged } from "./ui.ts";

export abstract class ScenicZhaCard extends LitElement {
  static override properties: PropertyDeclarations = {
    _config: { state: true },
  };

  declare _config: Record<string, unknown> | null;
  _hass: HomeAssistant | null;
  _seen: (HassState | undefined)[] | null;
  _watchIds: string[] | null;

  constructor() {
    super();
    this._config = null;
    this._hass = null;
    this._seen = null;
    this._watchIds = null;
  }

  setConfig(config: Record<string, unknown>): void {
    this._validate(config);
    this._config = config;
    this._seen = null;
    this._watchIds = null;
    this.requestUpdate();
  }

  get hass(): HomeAssistant | null {
    return this._hass;
  }

  set hass(hass: HomeAssistant | null) {
    const prev = this._hass;
    this._hass = hass;
    this._onHass(hass, prev);
    if (!this._config || !hass) return;
    const ids = (this._watchIds = this._watchIds ?? this._watching());
    if (
      statesChanged(this, hass, ids) ||
      hass.language !== prev?.language ||
      hass.locale?.language !== prev?.locale?.language
    ) {
      this.requestUpdate("hass", prev);
    }
  }

  protected _validate(_config: Record<string, unknown>): void {}

  protected _watching(): string[] {
    return [];
  }

  protected _onHass(
    _hass: HomeAssistant | null,
    _prev: HomeAssistant | null,
  ): void {}

  getGridOptions(): { columns: string; rows: string } {
    return { columns: "full", rows: "auto" };
  }

  getCardSize(): number {
    return 1;
  }

  refreshShared(): void {
    this.requestUpdate();
  }
}
