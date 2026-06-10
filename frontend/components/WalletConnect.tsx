import React, { useEffect, useRef, useState } from 'react';
import { useTonConnectUI, useTonWallet, useTonAddress } from '@tonconnect/ui-react';
import { API_BASE, apiFetch } from '../lib/api';

interface ProjectWalletInfo {
  address: string;
  memo: string;
}

interface WalletConnection {
  address: string;
  network?: string;
  connected_at: number;
}

function shortAddr(addr: string) {
  if (!addr) return '';
  return addr.length > 14 ? `${addr.slice(0, 6)}…${addr.slice(-6)}` : addr;
}

interface WalletConnectProps {
  onConnected?: () => void;
}

export default function WalletConnect({ onConnected }: WalletConnectProps) {
  const [tonConnectUI] = useTonConnectUI();
  const wallet = useTonWallet();
  const friendlyAddress = useTonAddress();

  const [token, setToken] = useState<string | null>(null);
  const [connection, setConnection] = useState<WalletConnection | null>(null);
  const [projectWallet, setProjectWallet] = useState<ProjectWalletInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const sentProofRef = useRef<string | null>(null);

  useEffect(() => {
    setToken(localStorage.getItem('gift_market_token'));
  }, []);

  // Fetch our linked wallet + project wallet deposit info from the backend
  useEffect(() => {
    if (!token) return;
    const headers = { Authorization: `Bearer ${token}` };
    apiFetch(`${API_BASE}/api/wallet/connection`, { headers })
      .then((r) => r.json())
      .then((d) => setConnection(d.connection || null))
      .catch(() => {});
    apiFetch(`${API_BASE}/api/wallet/project-info`, { headers })
      .then((r) => r.json())
      .then((d) => setProjectWallet(d))
      .catch(() => {});
  }, [token]);

  // Notify the parent once we know the wallet is linked (e.g. to redirect to on-chain items)
  useEffect(() => {
    if (connection) onConnected?.();
  }, [connection, onConnected]);

  // Issue a fresh ton_proof challenge before the wallet picker opens
  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    apiFetch(`${API_BASE}/api/wallet/proof-payload`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((d) => {
        if (cancelled || !d.payload) return;
        tonConnectUI.setConnectRequestParameters({
          state: 'ready',
          value: { tonProof: d.payload },
        });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [token, tonConnectUI]);

  // When the wallet connects with a ton_proof, send it to the backend for verification
  useEffect(() => {
    if (!token) return;
    const w: any = wallet;
    const proof = w?.connectItems?.tonProof;
    if (!w || !proof || !('proof' in proof)) return;

    const dedupeKey = `${w.account.address}:${proof.proof.payload}`;
    if (sentProofRef.current === dedupeKey) return;
    sentProofRef.current = dedupeKey;

    setBusy(true);
    setNotice(null);
    apiFetch(`${API_BASE}/api/wallet/connect`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        address: w.account.address,
        network: w.account.chain,
        publicKey: w.account.publicKey,
        proof: proof.proof,
      }),
    })
      .then(async (r) => {
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || 'Не удалось подтвердить подпись кошелька');
        setConnection(d);
        setNotice('Кошелёк подключён и подтверждён ✅');
      })
      .catch((e) => {
        setNotice(e.message || 'Ошибка подключения кошелька');
        tonConnectUI.disconnect();
      })
      .finally(() => setBusy(false));
  }, [wallet, token, tonConnectUI]);

  const handleDisconnect = async () => {
    if (!token) return;
    setBusy(true);
    try {
      await tonConnectUI.disconnect();
      await apiFetch(`${API_BASE}/api/wallet/connection`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      setConnection(null);
      setNotice('Кошелёк отключён');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={s.root}>
      <div style={s.section}>
        <div style={s.sectionTitle}>Кошелёк проекта</div>
        {projectWallet ? (
          <div style={s.kvBox}>
            <div style={s.kvRow}>
              <span style={s.kvLabel}>Адрес</span>
              <span style={s.kvVal}>{shortAddr(projectWallet.address)}</span>
            </div>
            <div style={s.kvRow}>
              <span style={s.kvLabel}>Memo</span>
              <span style={{ ...s.kvVal, color: '#3e7bfa' }}>{projectWallet.memo}</span>
            </div>
          </div>
        ) : (
          <div style={s.sectionHint}>Загрузка…</div>
        )}
      </div>

      <div style={s.divider} />

      <div style={s.section}>
        <div style={s.sectionTitle}>Личный кошелёк (TonConnect)</div>

        {connection ? (
          <div style={s.kvBox}>
            <div style={s.kvRow}>
              <span style={s.kvLabel}>Подключён</span>
              <span style={{ ...s.kvVal, color: '#36c98f' }}>{shortAddr(friendlyAddress || connection.address)}</span>
            </div>
            <button style={s.dangerBtn} onClick={handleDisconnect} disabled={busy}>
              Отключить кошелёк
            </button>
          </div>
        ) : (
          <button
            style={s.connectBtn}
            disabled={busy}
            onClick={() => tonConnectUI.openModal()}
          >
            {busy ? 'Подключение…' : 'Подключить кошелёк'}
          </button>
        )}

        {notice && <div style={s.notice}>{notice}</div>}
      </div>
    </div>
  );
}

const s: Record<string, React.CSSProperties> = {
  root: { display: 'flex', flexDirection: 'column', gap: '4px' },
  section: { display: 'flex', flexDirection: 'column', gap: '8px', padding: '4px 0' },
  sectionTitle: { fontSize: '15px', fontWeight: 700, color: '#e8eaf0' },
  sectionHint: { fontSize: '12.5px', color: '#9499b0', lineHeight: 1.5 },
  divider: { height: '1px', background: 'rgba(255,255,255,0.07)', margin: '8px 0' },
  kvBox: {
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    background: '#1e2030',
    border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '12px',
    padding: '12px 14px',
  },
  kvRow: { display: 'flex', alignItems: 'center', justifyContent: 'space-between' },
  kvLabel: { fontSize: '12px', color: '#5d6178', textTransform: 'uppercase', letterSpacing: '0.5px' },
  kvVal: { fontSize: '14px', fontWeight: 600, color: '#e8eaf0', fontFamily: 'monospace' },
  connectBtn: {
    background: 'linear-gradient(90deg, #0098ea, #00b4f4)',
    border: 'none',
    borderRadius: '12px',
    color: '#fff',
    fontSize: '14px',
    fontWeight: 700,
    padding: '12px',
    cursor: 'pointer',
  },
  dangerBtn: {
    background: 'rgba(240,82,82,0.12)',
    border: '1px solid rgba(240,82,82,0.3)',
    borderRadius: '10px',
    color: '#f05252',
    fontSize: '13px',
    fontWeight: 600,
    padding: '9px',
    cursor: 'pointer',
  },
  notice: { fontSize: '12.5px', color: '#9499b0', marginTop: '2px' },
};
