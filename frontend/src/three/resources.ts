/**
 * GPU resources created by hand (geometries, materials, textures) are not freed by React. Every
 * one is made through useDisposable, which frees it on unmount and keeps a count that the browser
 * check reads to prove nothing is left behind.
 */
import { useEffect, useMemo, type DependencyList } from 'react';

export interface Disposable {
  dispose: () => void;
}

let live = 0;
export const liveResources = (): number => live;

export function useDisposable<T extends Disposable | readonly Disposable[]>(
  create: () => T,
  deps: DependencyList,
): T {
  // eslint-disable-next-line react-hooks/exhaustive-deps -- the caller states the dependencies
  const value = useMemo(create, deps);
  useEffect(() => {
    const items: readonly Disposable[] = Array.isArray(value) ? value : [value as Disposable];
    live += items.length;
    return () => {
      live -= items.length;
      // a disposed three.js object can be used again (React may re-run the effect): it re-uploads
      for (const item of items) item.dispose();
    };
  }, [value]);
  return value;
}
