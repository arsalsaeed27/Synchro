/** Full screen state of one element, following the browser (Esc included). */
import { useEffect, useState, type RefObject } from 'react';

export function useFullscreen(target: RefObject<HTMLElement>) {
  const [full, setFull] = useState(false);
  useEffect(() => {
    // fired for our button and for Esc alike, so the label always follows the browser
    const sync = () => {
      setFull(target.current !== null && document.fullscreenElement === target.current);
    };
    document.addEventListener('fullscreenchange', sync);
    return () => {
      document.removeEventListener('fullscreenchange', sync);
    };
  }, [target]);

  const toggle = () => {
    const ignore = () => undefined; // a refusal changes nothing and is not an error
    try {
      const done = full ? document.exitFullscreen() : target.current?.requestFullscreen();
      void Promise.resolve(done).catch(ignore);
    } catch {
      ignore();
    }
  };
  return { full, toggle };
}
