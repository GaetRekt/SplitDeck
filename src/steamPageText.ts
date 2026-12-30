// What the « Écran partagé » block of a Steam page says (pure, tested under Node).
import { t } from './i18n';

export type SteamPageInfo = { splitdeck: boolean; id?: string; name?: string; installed?: boolean; min_players?: number; max_players?: number; joinable?: boolean;
  steam_emulator?: boolean; ready?: boolean; reason?: string };

export function steamPageLine(info: SteamPageInfo): string {
  if (!info.installed) return t('Jouable à deux une fois installé');
  if (info.ready === false) return info.reason ? t(info.reason) : t('Préparation requise dans « Jeu à deux »');
  const min = Math.max(2, info.min_players || 1);
  const max = info.max_players || 4;
  const players = min === max ? t('{n} joueurs sur cet écran, une manette chacun', { n: max })
    : t('{min} à {max} joueurs sur cet écran, une manette chacun', { min, max });
  const extras = [info.steam_emulator ? t('émulateur Steam par joueur') : '', info.joinable ? t('un ami à distance peut rejoindre') : ''].filter(Boolean);
  return [players, ...extras].join(' · ');
}
