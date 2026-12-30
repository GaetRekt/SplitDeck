/** Artwork for our own Steam shortcut, generated locally from the plugin's palette. */
import { language } from './i18n';
import { shortcutName } from './shortcut';

// 6 (22/12/2026): the shortcut's name in Steam's language drawn on it, no product name (console style).
const ART_VERSION = 6;
const COLORS = ['#8cda6a', '#59b8e8', '#edb85b', '#b49aef'];
const SIZES = [[600, 900], [1920, 620], [800, 220], [920, 430]];
const pending = new Set<number>();

export function shortcutArtwork(kind: number): string {
  const size = SIZES[kind];
  if (!size) throw new Error('Unknown shortcut artwork');
  const [width, height] = size;
  const canvas = document.createElement('canvas');
  canvas.width = width; canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas unavailable');
  if (kind !== 2) {
    // 0.3.189 (console review, 7/12/2026): a gradient rather than a flat dark field.
    const back = ctx.createLinearGradient(0, 0, width, height);
    back.addColorStop(0, '#16263a'); back.addColorStop(1, '#0a1018');
    ctx.fillStyle = back; ctx.fillRect(0, 0, width, height);
  }
  // Steam overlays the transparent logo on its hero; keep this background text-free. 0.3.172 (console pass, 6/12/2026: the
  // hero was a dark field with two faint squares, an empty tile on NovaHome's home): a television split in four, each
  // quarter its own little scene in one of the four colours, on a night backdrop.
  if (kind === 1) { heroScene(ctx, width, height); return canvas.toDataURL('image/png').split(',')[1]; }
  const portrait = kind === 0;
  const icon = portrait ? 280 : kind === 2 ? 144 : Math.min(height * .48, 250);
  const x = portrait ? (width - icon) / 2 : width * .09;
  const y = portrait ? 180 : (height - icon) / 2;
  ctx.fillStyle = '#233340';
  ctx.beginPath(); ctx.roundRect(x, y, icon, icon, icon / 8); ctx.fill();
  for (let n = 0; n < 4; n++) {
    ctx.fillStyle = COLORS[n];
    ctx.fillRect(x + icon * (.0833 + (n % 2) * .4583), y + icon * (.0833 + Math.floor(n / 2) * .4583), icon * .375, icon * .375);
  }
  const tx = portrait ? width / 2 : x + icon + width * .045;
  const ty = portrait ? 560 : height / 2 + 8;
  ctx.textAlign = portrait ? 'center' : 'left';
  ctx.fillStyle = '#f1f6fa';
  // No subtitle any more: on a home-screen tile it came out at about 6 px, unreadable on a television. A larger name.
  // 22/12/2026: the name is longer than the plugin's (« Two-player game »): smaller until it fits beside the icon.
  const name = shortcutName(language());
  const room = portrait ? width * .9 : width * .96 - tx;
  let font = portrait ? 92 : kind === 2 ? 76 : Math.round(height * .2);
  ctx.font = `700 ${font}px sans-serif`;
  while (font > 24 && ctx.measureText(name).width > room) { font -= 4; ctx.font = `700 ${font}px sans-serif`; }
  ctx.fillText(name, tx, ty + (portrait ? 20 : kind === 2 ? 0 : height * .05));
  return canvas.toDataURL('image/png').split(',')[1];
}

export async function ensureShortcutArtwork(apps: any, appid: number): Promise<void> {
  if (!Number.isInteger(appid) || appid < 0x80000000 || appid > 0xffffffff || !apps?.SetCustomArtworkForApp || pending.has(appid)) return;
  pending.add(appid);
  try {
    for (let kind = 0; kind < SIZES.length; kind++) {
      const key = `splitdeck.artwork.${ART_VERSION}.${language()}.${appid}.${kind}`;
      if (localStorage.getItem(key) === 'done') continue;
      await Promise.resolve(apps.SetCustomArtworkForApp(appid, shortcutArtwork(kind), 'png', kind));
      localStorage.setItem(key, 'done');
      apps.ReportLibraryAssetCacheMiss?.(appid, kind);
    }
  } catch {
    // Artwork is optional: leave unsuccessful roles retryable on the next launch.
  } finally { pending.delete(appid); }
}

function heroScene(ctx: CanvasRenderingContext2D, width: number, height: number) {
  const sky = ctx.createLinearGradient(0, 0, width, height);
  sky.addColorStop(0, '#070b12'); sky.addColorStop(.55, '#0e1824'); sky.addColorStop(1, '#13202e');
  ctx.fillStyle = sky; ctx.fillRect(0, 0, width, height);
  for (let n = 0; n < 4; n++) {           // a soft glow of each colour behind the screen
    const glow = ctx.createRadialGradient(width * (.6 + (n % 2) * .22), height * (.3 + Math.floor(n / 2) * .4), 10, width * (.6 + (n % 2) * .22), height * (.3 + Math.floor(n / 2) * .4), height * .75);
    glow.addColorStop(0, COLORS[n] + '33'); glow.addColorStop(1, '#00000000');
    ctx.fillStyle = glow; ctx.fillRect(0, 0, width, height);
  }
  // 0.3.173: drawn nearer the middle, so the wide card of a home screen (cropped to its centre) shows the four quarters.
  const sx = width * .38, sy = height * .1, sw = width * .44, sh = height * .8, gap = 10, r = 22;
  ctx.fillStyle = '#05080c'; ctx.beginPath(); ctx.roundRect(sx - 14, sy - 14, sw + 28, sh + 28, r + 8); ctx.fill();
  ctx.strokeStyle = '#2c3e50'; ctx.lineWidth = 3; ctx.stroke();
  const pw = (sw - gap) / 2, ph = (sh - gap) / 2;
  for (let n = 0; n < 4; n++) {
    const x = sx + (n % 2) * (pw + gap), y = sy + Math.floor(n / 2) * (ph + gap);
    ctx.save(); ctx.beginPath(); ctx.roundRect(x, y, pw, ph, n === 0 ? [r, 6, 6, 6] : n === 1 ? [6, r, 6, 6] : n === 2 ? [6, 6, 6, r] : [6, 6, r, 6]); ctx.clip();
    const fill = ctx.createLinearGradient(x, y, x, y + ph);
    fill.addColorStop(0, COLORS[n]); fill.addColorStop(1, '#0c141d');
    ctx.fillStyle = fill; ctx.fillRect(x, y, pw, ph);
    ctx.fillStyle = '#ffffff40';            // a sun or a moon
    ctx.beginPath(); ctx.arc(x + pw * (.25 + n * .15), y + ph * .32, ph * .12, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#0b1219d0';            // hills, a different line in each quarter
    ctx.beginPath(); ctx.moveTo(x, y + ph);
    for (let k = 0; k <= 8; k++) ctx.lineTo(x + pw * k / 8, y + ph * (.62 + .12 * Math.sin(k * (1.1 + n * .45) + n)));
    ctx.lineTo(x + pw, y + ph); ctx.closePath(); ctx.fill();
    ctx.fillStyle = '#f1f6fa';              // the player's marker
    ctx.beginPath(); ctx.roundRect(x + 18, y + ph - 52, 64, 34, 17); ctx.fill();
    ctx.fillStyle = '#0b1219'; ctx.font = '700 20px sans-serif'; ctx.textAlign = 'center'; ctx.fillText(`P${n + 1}`, x + 50, y + ph - 28);
    ctx.restore();
  }
  ctx.textAlign = 'left';
}
