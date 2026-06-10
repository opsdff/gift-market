import React, { useState, useEffect, useRef } from 'react';
import { useRouter } from 'next/router';
import WalletConnect from './WalletConnect';

interface LayoutProps {
  children: React.ReactNode;
}

interface UserMeta {
  username?: string;
  first_name?: string;
  balance_ton?: string;
}

export default function Layout({ children }: LayoutProps) {
  const router = useRouter();
  const [user, setUser] = useState<UserMeta | null>(null);
  const [dropOpen, setDropOpen] = useState(false);
  const [walletOpen, setWalletOpen] = useState(false);
  const dropRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try {
      const raw = localStorage.getItem('gift_market_user');
      if (raw) setUser(JSON.parse(raw));
    } catch {}
  }, []);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (dropRef.current && !dropRef.current.contains(e.target as Node)) {
        setDropOpen(false);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const handleLogout = () => {
    localStorage.removeItem('gift_market_token');
    localStorage.removeItem('gift_market_user');
    setUser(null);
    router.push('/');
  };

  const initials = user
    ? (user.first_name?.[0] || user.username?.[0] || '?').toUpperCase()
    : '?';

  const ton = parseFloat(user?.balance_ton || '0').toFixed(2);

  return (
    <div style={s.root}>
      {/* ── Header ── */}
      <header style={s.header}>
        <button style={s.logo} onClick={() => router.push('/')}>
          <span style={s.logoIcon}>🕳️</span>
          <span style={s.logoText}>Holie Market</span>
        </button>

        <div style={s.headerRight}>
          {user && (
            <div style={s.tonPill} ref={dropRef}>
              <button style={s.tonBtn} onClick={() => setDropOpen(!dropOpen)}>
                <TonIcon />
                <span style={s.tonAmt}>{ton}</span>
                <svg
                  width="12" height="12" viewBox="0 0 12 12" fill="none"
                  style={{ ...s.chevron, transform: dropOpen ? 'rotate(180deg)' : 'none' }}
                >
                  <path d="M2 4l4 4 4-4" stroke="currentColor" strokeWidth="1.5"
                    strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
              </button>

              {dropOpen && (
                <div style={s.dropdown}>
                  <div style={s.dropHeader}>
                    <span style={s.dropLabel}>TON Баланс</span>
                    <span style={s.dropVal}>{ton} TON</span>
                  </div>
                  <div style={s.dropDivider} />
                  <button
                    style={s.dropItem}
                    onClick={() => { setDropOpen(false); setWalletOpen(true); }}
                  >
                    <span style={s.dropItemIcon}>+</span>
                    Пополнить
                  </button>
                  <button
                    style={s.dropItem}
                    onClick={() => { setDropOpen(false); setWalletOpen(true); }}
                  >
                    <span style={s.dropItemIcon}>–</span>
                    Вывести
                  </button>
                  <button
                    style={s.dropItem}
                    onClick={() => { setDropOpen(false); setWalletOpen(true); }}
                  >
                    <span style={s.dropItemIcon}>👛</span>
                    Кошелёк
                  </button>
                  <div style={s.dropDivider} />
                  <button
                    style={{ ...s.dropItem, color: '#f05252' }}
                    onClick={handleLogout}
                  >
                    <span style={s.dropItemIcon}>⎋</span>
                    Выйти
                  </button>
                </div>
              )}
            </div>
          )}

          {user ? (
            <div style={s.avatar}>{initials}</div>
          ) : (
            <button style={s.connectBtn}>Connect Wallet</button>
          )}
        </div>
      </header>

      {/* ── Content ── */}
      <main style={s.main}>{children}</main>

      {/* ── Footer ── */}
      <footer style={s.footer}>
        Gift images powered by{' '}
        <a href="https://t.me/GiftChanges" target="_blank" rel="noopener noreferrer" style={s.footerLink}>
          @GiftChanges
        </a>
      </footer>

      {/* ── Wallet modal ── */}
      {walletOpen && (
        <div style={s.modalOverlay} onClick={() => setWalletOpen(false)}>
          <div style={s.modalCard} onClick={(e) => e.stopPropagation()}>
            <div style={s.modalHeader}>
              <span style={s.modalTitle}>Кошельки</span>
              <button style={s.modalClose} onClick={() => setWalletOpen(false)}>✕</button>
            </div>
            <WalletConnect onConnected={() => { setWalletOpen(false); router.push('/?tab=onchain'); }} />
          </div>
        </div>
      )}
    </div>
  );
}

function TonIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" style={{ flexShrink: 0 }}>
      <path
        d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"
        stroke="#0098ea" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
      />
    </svg>
  );
}

const s: Record<string, React.CSSProperties> = {
  root: {
    display: 'flex',
    flexDirection: 'column',
    minHeight: '100vh',
    background: '#0f1117',
  },
  header: {
    position: 'sticky',
    top: 0,
    zIndex: 100,
    height: '56px',
    background: 'rgba(15,17,23,0.88)',
    backdropFilter: 'blur(20px)',
    WebkitBackdropFilter: 'blur(20px)',
    borderBottom: '1px solid rgba(255,255,255,0.07)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '0 16px',
  },
  logo: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    background: 'none',
    border: 'none',
    cursor: 'pointer',
    padding: '4px 0',
  },
  logoIcon: { fontSize: '20px' },
  logoText: {
    fontSize: '16px',
    fontWeight: 700,
    color: '#e8eaf0',
    letterSpacing: '-0.3px',
  },
  headerRight: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
  },
  tonPill: { position: 'relative' },
  tonBtn: {
    display: 'flex',
    alignItems: 'center',
    gap: '6px',
    background: '#1e2030',
    border: '1px solid rgba(255,255,255,0.12)',
    borderRadius: '20px',
    padding: '6px 12px 6px 10px',
    color: '#e8eaf0',
    fontSize: '14px',
    fontWeight: 600,
    cursor: 'pointer',
  },
  tonAmt: { color: '#e8eaf0' },
  chevron: {
    color: '#9499b0',
    transition: 'transform 0.18s',
    flexShrink: 0,
  },
  dropdown: {
    position: 'absolute',
    top: 'calc(100% + 8px)',
    right: 0,
    background: '#181a22',
    border: '1px solid rgba(255,255,255,0.12)',
    borderRadius: '14px',
    minWidth: '185px',
    padding: '8px',
    boxShadow: '0 8px 40px rgba(0,0,0,0.6)',
    zIndex: 200,
  },
  dropHeader: {
    padding: '8px 10px',
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
  },
  dropLabel: {
    fontSize: '11px',
    color: '#5d6178',
    textTransform: 'uppercase',
    letterSpacing: '0.6px',
  },
  dropVal: { fontSize: '17px', fontWeight: 700, color: '#e8eaf0' },
  dropDivider: { height: '1px', background: 'rgba(255,255,255,0.07)', margin: '4px 0' },
  dropItem: {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
    width: '100%',
    padding: '9px 10px',
    borderRadius: '10px',
    fontSize: '14px',
    color: '#e8eaf0',
    background: 'none',
    border: 'none',
    cursor: 'pointer',
    textAlign: 'left' as const,
  },
  dropItemIcon: {
    width: '22px',
    height: '22px',
    borderRadius: '7px',
    background: '#252838',
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '14px',
    fontWeight: 700,
    flexShrink: 0,
  },
  avatar: {
    width: '34px',
    height: '34px',
    borderRadius: '50%',
    background: 'linear-gradient(135deg, #3e7bfa, #7c3aed)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '13px',
    fontWeight: 700,
    color: '#fff',
    flexShrink: 0,
    userSelect: 'none',
  },
  connectBtn: {
    background: 'linear-gradient(90deg, #0098ea, #00b4f4)',
    border: 'none',
    borderRadius: '20px',
    color: '#fff',
    fontSize: '13px',
    fontWeight: 600,
    padding: '7px 14px',
    cursor: 'pointer',
  },
  main: {
    flex: 1,
    padding: '0 0 80px',
    maxWidth: '600px',
    margin: '0 auto',
    width: '100%',
  },
  footer: {
    textAlign: 'center' as const,
    padding: '12px 0 20px',
    fontSize: '11px',
    color: '#3a3e50',
  },
  footerLink: {
    color: '#4a5068',
    textDecoration: 'none',
  },
  modalOverlay: {
    position: 'fixed',
    inset: 0,
    background: 'rgba(0,0,0,0.6)',
    backdropFilter: 'blur(4px)',
    WebkitBackdropFilter: 'blur(4px)',
    display: 'flex',
    alignItems: 'flex-end',
    justifyContent: 'center',
    zIndex: 1000,
  },
  modalCard: {
    width: '100%',
    maxWidth: '600px',
    maxHeight: '85vh',
    overflowY: 'auto',
    background: '#181a22',
    border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '20px 20px 0 0',
    padding: '16px 18px 28px',
  },
  modalHeader: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: '12px',
  },
  modalTitle: { fontSize: '17px', fontWeight: 700, color: '#e8eaf0' },
  modalClose: {
    background: '#252838',
    border: 'none',
    borderRadius: '50%',
    width: '30px',
    height: '30px',
    color: '#9499b0',
    fontSize: '14px',
    cursor: 'pointer',
  },
};