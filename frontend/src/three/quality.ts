/** Low or High: what each costs, and remembering the choice. */

export type Quality = 'low' | 'high';

export interface QualitySettings {
  readonly shadows: boolean;
  readonly detail: boolean;
  /** Share of the possible buildings and trees that are placed (0 to 1). */
  readonly density: number;
  readonly maxPixelRatio: number;
}

export const QUALITY: Readonly<Record<Quality, QualitySettings>> = {
  low: { shadows: false, detail: false, density: 0.35, maxPixelRatio: 1 },
  high: { shadows: true, detail: true, density: 1, maxPixelRatio: 2 },
};

export const QUALITY_KEY = 'synchro.quality';

type Store = Pick<Storage, 'getItem' | 'setItem'>;

// reading `localStorage` itself can throw (blocked site data), hence the getter
const browserStore = (): Store => window.localStorage;

export function loadQuality(store: () => Store = browserStore): Quality {
  try {
    return store().getItem(QUALITY_KEY) === 'low' ? 'low' : 'high';
  } catch {
    return 'high';
  }
}

export function saveQuality(quality: Quality, store: () => Store = browserStore): void {
  try {
    store().setItem(QUALITY_KEY, quality);
  } catch {
    // the choice then lasts until the page is reloaded
  }
}
