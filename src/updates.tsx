import { callable } from '@decky/api';
import { DialogButton, Focusable, TextField } from '@decky/ui';
import { useEffect, useState } from 'react';
import qrcode from 'qrcode-generator';
import { t } from './i18n';
import { Fold, SECONDARY } from './fold';

type Status = { current: string; latest?: string; update_available: boolean; base_url: string; repo: string; confirmation_token: string; asset_sha256: string; release_summary?: string };
const status = callable<[], Status>('update_status');
const configure = callable<[string], Status>('configure_updates');
const check = callable<[], Status>('check_updates');
const requestInstall = callable<[string], { url: string; sha256: string; version: string; name: string }>('update_install_request');
const phoneStart = callable<[], { id: string; url: string; expiresIn: number }>('phone_start');
const phoneStatus = callable<[string], { status: string; value?: string }>('phone_status');
const phoneStop = callable<[string], { stopped: boolean }>('phone_stop');

/** Inside the « Paramètres » fold: the version and the check on top; the repository, its
 *  address and the archive's checksum under « Avancé ». */
export function Settings({ version }: { version: string }) {
  const [state, setState] = useState<Status>();
  const [source, setSource] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [phone, setPhone] = useState<{id: string; url: string; expiresIn: number}>();
  const [confirm, setConfirm] = useState(false);
  const perform = async (action: () => Promise<void>) => {
    setBusy(true); setMessage('');
    try { await action(); } catch (e) { setMessage(String(e)); } finally { setBusy(false); }
  };
  useEffect(() => { if (!state) void status().then(s => { setState(s); setSource(s.base_url + '/' + s.repo); }).catch(e=>setMessage(String(e))); }, []);
  useEffect(() => {
    if (!phone) return;
    let alive = true;
    const timer = setInterval(() => void phoneStatus(phone.id).then(r => {
      if (!alive) return;
      if (r.value) { setSource(r.value); setConfirm(false); setPhone(undefined); setMessage(t('Adresse reçue : enregistrer pour l’utiliser.')); }
      else if (r.status !== 'waiting') { setPhone(undefined); setMessage(t('Lien téléphone terminé ou expiré.')); }
    }).catch(e=>{ if(alive) setMessage(String(e)); }), 1500);
    return () => { alive=false; clearInterval(timer); void phoneStop(phone.id).catch(()=>undefined); };
  }, [phone?.id]);
  let qr = '';
  if (phone) { const code=qrcode(0,'M'); code.addData(phone.url); code.make(); qr=code.createDataURL(4,8); }
  return <Focusable flow-children="column" style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8, fontSize: 18 }}>
    <h3 style={{ fontSize: 20, fontWeight: 600, margin: '6px 0 0' }}>{t('Mises à jour')}</h3>
    <p style={{ margin: 0 }}>{t('Version installée : {version}', { version: state?.current || version })}</p>
    <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void perform(async()=>{const s=await check();setState(s);setConfirm(false);setMessage(s.update_available?t('Mise à jour disponible'):t('Aucune nouvelle version stable.'));})}>{t('Vérifier les mises à jour')}</DialogButton>
    {state?.update_available && <Focusable flow-children="column" style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8 }}>
      <p style={{ margin: 0 }}>{t('Version {version}', { version: state.latest || '' })}</p>{!!state.release_summary && <p style={{ margin: 0 }}>{state.release_summary}</p>}
      <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy || !state.asset_sha256} onClick={()=>setConfirm(true)}>{t('Installer cette version')}</DialogButton>
      {confirm && <Focusable flow-children="column" style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8 }}>
        <p style={{ margin: 0 }}>{t('Installer la version {version} ? Decky vérifie l’archive puis recharge « Jeu à deux ».', { version: state.latest || '' })}</p>
        <Focusable flow-children="row" style={{ display: 'flex', gap: 8 }}>
          <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void perform(async()=>{const r=await requestInstall(state.confirmation_token);await (window as any).DeckyBackend.call('utilities/install_plugin',r.url,r.name,r.version,r.sha256,2);setConfirm(false);setMessage(t('Installation confiée à Decky Loader.'));})}>{t('Confirmer l’installation')}</DialogButton>
          <DialogButton className="splitdeck-secondary" style={SECONDARY} onClick={()=>setConfirm(false)}>{t('Annuler')}</DialogButton>
        </Focusable></Focusable>}
    </Focusable>}
    {!!message && <p role="status" style={{ margin: 0 }}>{message}</p>}
    <Fold className="splitdeck-advanced" label={t('Avancé')} openLabel={t('Masquer les réglages avancés')}>
      {() => <>
        <p style={{ fontSize: 16, margin: 0 }}>{t('GitHub ou Gitea · dépôt HTTPS · versions stables · archive Decky avec SHA-256.')}</p>
        <div style={{ width: '100%', maxWidth: 900 }}><TextField label={t('Adresse du dépôt')} value={source} spellCheck={false} autoCorrect="off" autoCapitalize="off" onChange={e=>{setSource(e.target.value);setConfirm(false);}} /></div>
        <Focusable style={{display:'flex',gap:8,flexWrap:'wrap'}} flow-children="row">
          <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void perform(async()=>{setState(await configure(source));setConfirm(false);setMessage(t('Dépôt enregistré.'));})}>{t('Enregistrer')}</DialogButton>
          <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void perform(async()=>{setPhone(await phoneStart());})}>{t('Saisir depuis le téléphone · QR')}</DialogButton>
        </Focusable>
        {phone && <div><p style={{ fontSize: 16 }}>{t('Téléphone sur le même réseau · lien valable 5 minutes.')}</p><img alt={t('QR de saisie locale du dépôt')} src={qr} width={240}/><p style={{overflowWrap:'anywhere', fontSize: 16}}>{phone.url}</p><DialogButton className="splitdeck-secondary" style={SECONDARY} onClick={()=>setPhone(undefined)}>{t('Fermer le QR')}</DialogButton></div>}
      </>}
    </Fold>
  </Focusable>;
}
