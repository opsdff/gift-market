import React, { useState } from 'react';
import { Gift, cardColor } from '../pages/index';

interface GiftCardProps {
  gift: Gift;
  selected?: boolean;
  onToggleCart?: () => void;
  onConvert?: (id: number) => void;
  onSend?: (id: number) => void;
  onClick?: () => void;
}

const TON_PER_STAR = 0.013;

function starsToTon(stars: number | null): string {
  if (!stars) return '—';
  return (stars * TON_PER_STAR).toFixed(2);
}

export default function GiftCard({
  gift,
  selected = false,
  onToggleCart,
  onConvert,
  onSend,
  onClick,
}: GiftCardProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  const bg = cardColor(gift.id);
  const emoji = gift.sticker_emoji || '🎁';
  const title = gift.title || `Gift #${gift.telegram_gift_id}`;
  const isActive = gift.status === 'active';

  const statusColor: Record<string, string> = {
    active: '#3ec97a',
    sent: '#9499b0',
    converted: '#f5a623',
    withdrawn: '#0098ea',
  };

  const handleCardClick = (e: React.MouseEvent) => {
    const t = e.target as HTMLElement;
    if (t.closest('[data-noclick]')) return;
    onClick?.();
  };

  return (
    <div
      style={{
        ...s.card,
        background: bg,
        outline: selected ? '2px solid #3e7bfa' : 'none',
        outlineOffset: '-2px',
      }}
      onClick={handleCardClick}
    >
      {/* status dot */}
      <div style={{ ...s.statusDot, background: statusColor[gift.status] || '#5d6178' }} />

      {/* top row */}
      <div style={s.topRow} data-noclick="1">
        <button
          style={{ ...s.checkbox, ...(selected ? s.checkboxOn : {}) }}
          onClick={e => { e.stopPropagation(); onToggleCart?.(); }}
        >
          {selected && <CheckIcon />}
        </button>

        {isActive && (
          <button
            style={s.menuBtn}
            onClick={e => { e.stopPropagation(); setMenuOpen(o => !o); }}
          >
            •••
          </button>
        )}
      </div>

      {/* emoji */}
      <div style={s.emojiWrap}>
        <span style={s.emoji}>{emoji}</span>
      </div>

      {/* title */}
      <div style={s.title} title={title}>
        {title.length > 18 ? title.slice(0, 17) + '…' : title}
      </div>

      {/* bottom row */}
      <div style={s.bottomRow}>
        <div style={s.tonPill}>
          <TonMini />
          <span style={s.tonAmt}>{starsToTon(gift.stars_amount)}</span>
        </div>
        {gift.is_limited && <span style={s.limitedBadge}>LTD</span>}
      </div>

      {/* dropdown */}
      {menuOpen && (
        <div style={s.menu} data-noclick="1" onClick={e => e.stopPropagation()}>
          <button style={s.menuItem}
            onClick={() => { setMenuOpen(false); onSend?.(gift.id); }}>
            <span>📤</span> Отправить
          </button>
          <button style={s.menuItem}
            onClick={() => { setMenuOpen(false); onConvert?.(gift.id); }}>
            <span>🔄</span> Конвертировать
          </button>
        </div>
      )}
    </div>
  );
}

function TonMini() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" style={{ flexShrink: 0 }}>
      <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"
        stroke="#0098ea" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M2 6l3 3 5-5" stroke="#fff" strokeWidth="1.8"
        strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const s: Record<string, React.CSSProperties> = {
  card: {
    position: 'relative',
    borderRadius: '18px',
    padding: '10px',
    cursor: 'pointer',
    userSelect: 'none',
    display: 'flex',
    flexDirection: 'column',
    gap: '6px',
    minHeight: '158px',
    overflow: 'hidden',
  },
  statusDot: {
    position: 'absolute',
    top: '10px',
    right: '10px',
    width: '7px',
    height: '7px',
    borderRadius: '50%',
    pointerEvents: 'none',
  },
  topRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  checkbox: {
    width: '22px',
    height: '22px',
    borderRadius: '7px',
    background: 'rgba(0,0,0,0.28)',
    border: '1.5px solid rgba(255,255,255,0.28)',
    color: '#fff',
    fontSize: '13px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
    flexShrink: 0,
    padding: 0,
  },
  checkboxOn: {
    background: '#3e7bfa',
    border: '1.5px solid #3e7bfa',
  },
  menuBtn: {
    background: 'rgba(0,0,0,0.28)',
    borderRadius: '9px',
    color: 'rgba(255,255,255,0.8)',
    fontSize: '11px',
    fontWeight: 700,
    padding: '3px 7px',
    letterSpacing: '1px',
    cursor: 'pointer',
    lineHeight: '1',
    marginRight: '14px', // avoid status dot overlap
  },
  emojiWrap: {
    flex: 1,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  emoji: {
    fontSize: '46px',
    lineHeight: 1,
    filter: 'drop-shadow(0 4px 14px rgba(0,0,0,0.45))',
  },
  title: {
    fontSize: '13px',
    fontWeight: 600,
    color: '#fff',
    textAlign: 'center' as const,
    lineHeight: 1.3,
    textShadow: '0 1px 4px rgba(0,0,0,0.4)',
  },
  bottomRow: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  tonPill: {
    display: 'flex',
    alignItems: 'center',
    gap: '4px',
    background: 'rgba(0,0,0,0.35)',
    borderRadius: '9px',
    padding: '4px 8px',
  },
  tonAmt: {
    fontSize: '12px',
    fontWeight: 700,
    color: '#fff',
  },
  limitedBadge: {
    fontSize: '10px',
    fontWeight: 700,
    color: '#f5a623',
    background: 'rgba(245,166,35,0.2)',
    borderRadius: '6px',
    padding: '2px 6px',
    letterSpacing: '0.4px',
  },
  menu: {
    position: 'absolute',
    top: '38px',
    right: '8px',
    background: '#181a22',
    border: '1px solid rgba(255,255,255,0.13)',
    borderRadius: '14px',
    padding: '6px',
    minWidth: '155px',
    boxShadow: '0 8px 32px rgba(0,0,0,0.75)',
    zIndex: 10,
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
  },
  menuItem: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    padding: '9px 11px',
    borderRadius: '10px',
    fontSize: '14px',
    color: '#e8eaf0',
    background: 'none',
    border: 'none',
    cursor: 'pointer',
    textAlign: 'left' as const,
  },
};