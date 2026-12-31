import type { SceneEntry } from "./types.ts";

export function sceneImageUrl(scene: Pick<SceneEntry, "image"> | null | undefined): string | null {
  const s = scene?.image;
  return typeof s === "string" && s.startsWith("/") && !/^\/[\/\\]/.test(s) && !/[\x00-\x1f\x7f\\]/.test(s)
    ? s
    : null;
}

const SCENE_IMAGE_CACHE_MAX = 200;
const sceneImageCache = new Map<string, HTMLImageElement>();
export const decodedSceneImages = new Set<string>();

export function preloadSceneImages(
  scenesIterable: Iterable<Pick<SceneEntry, "image"> | null | undefined> | null | undefined,
): void {
  if (typeof Image !== "function" || !scenesIterable) return;
  for (const s of scenesIterable) {
    const url = sceneImageUrl(s);
    if (!url || sceneImageCache.has(url)) continue;
    if (sceneImageCache.size >= SCENE_IMAGE_CACHE_MAX) {
      const oldest = sceneImageCache.keys().next().value;
      if (oldest !== undefined) {
        sceneImageCache.delete(oldest);
        decodedSceneImages.delete(oldest);
      }
    }
    const img = new Image();
    img.decoding = "async";
    sceneImageCache.set(url, img);
    const markDecoded = (): void => {
      if (sceneImageCache.get(url) === img) decodedSceneImages.add(url);
    };
    img.addEventListener?.("load", markDecoded, { once: true });
    img.addEventListener?.(
      "error",
      () => {
        if (sceneImageCache.get(url) === img) sceneImageCache.delete(url);
      },
      { once: true },
    );
    img.src = url;
    if (img.complete && img.naturalWidth > 0) decodedSceneImages.add(url);
    img.decode?.()?.then(markDecoded, () => {});
  }
}
