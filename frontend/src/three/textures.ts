/** Small textures drawn on a canvas, so nothing has to be downloaded. */
import { CanvasTexture, RepeatWrapping, SRGBColorSpace } from 'three';

function canvas(width: number, height: number) {
  const element = document.createElement('canvas');
  element.width = width;
  element.height = height;
  const context = element.getContext('2d');
  if (!context) throw new Error('No 2D canvas is available');
  return { element, context };
}

/** A white facade with two dark windows per floor; tinted by the vertex colour. */
export function windowTexture(): CanvasTexture {
  const { element, context } = canvas(64, 64);
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, 64, 64);
  context.fillStyle = '#4a5a6c';
  for (let x = 10; x < 64; x += 30) context.fillRect(x, 18, 15, 26);
  context.fillStyle = 'rgba(0,0,0,0.10)';
  context.fillRect(0, 58, 64, 4);
  const texture = new CanvasTexture(element);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

/** A dark rounded label with one line of text. */
export function textTexture(text: string, colour = '#F2A93B', background = '#0E1116d0') {
  const { element, context } = canvas(512, 96);
  context.fillStyle = background;
  context.beginPath();
  context.roundRect(4, 4, 504, 88, 20);
  context.fill();
  context.fillStyle = colour;
  context.font = '600 44px Inter, sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(text, 256, 50, 480);
  const texture = new CanvasTexture(element);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

/** A label as wide as its text (never squeezed), and its width divided by its height. */
export function labelTexture(text: string, colour: string, background: string) {
  const font = '600 44px Inter, sans-serif';
  const probe = canvas(1, 1).context;
  probe.font = font;
  const width = Math.ceil(probe.measureText(text).width) + 56;
  const { element, context } = canvas(width, 96);
  context.fillStyle = background;
  context.beginPath();
  context.roundRect(4, 4, width - 8, 88, 20);
  context.fill();
  context.fillStyle = colour;
  context.font = font;
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(text, width / 2, 50);
  const texture = new CanvasTexture(element);
  texture.colorSpace = SRGBColorSpace;
  return {
    texture,
    aspect: width / 96,
    dispose: () => {
      texture.dispose();
    },
  };
}

/** A soft round glow for lamps and beacons. */
export function glowTexture(): CanvasTexture {
  const { element, context } = canvas(64, 64);
  const gradient = context.createRadialGradient(32, 32, 2, 32, 32, 32);
  gradient.addColorStop(0, 'rgba(255,255,255,1)');
  gradient.addColorStop(0.35, 'rgba(255,255,255,0.45)');
  gradient.addColorStop(1, 'rgba(255,255,255,0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, 64, 64);
  return new CanvasTexture(element);
}

/** A round speed-limit sign. */
export function speedSignTexture(kmh: number): CanvasTexture {
  const { element, context } = canvas(128, 128);
  context.fillStyle = '#ffffff';
  context.beginPath();
  context.arc(64, 64, 62, 0, 2 * Math.PI);
  context.fill();
  context.lineWidth = 14;
  context.strokeStyle = '#d62828';
  context.beginPath();
  context.arc(64, 64, 54, 0, 2 * Math.PI);
  context.stroke();
  context.fillStyle = '#111111';
  context.font = '700 56px Inter, sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(String(Math.round(kmh)), 64, 68);
  const texture = new CanvasTexture(element);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}
