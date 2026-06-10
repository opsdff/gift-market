import React from 'react';
import { Gift, cardColor } from '../pages/index';
// telegram_gift_id is a string to preserve 64-bit integer precision

interface GiftCardProps {
  gift: Gift;
  selected?: boolean;
  onToggleCart?: () => void;
  onSend?: (id: number) => void;
  onClick?: () => void;
}

const TON_PER_STAR = 0.013;

// For unique gifts (title has "#NUMBER"), use Fragment's per-instance image
// which shows the exact model/backdrop/pattern combo of that specific gift.
// For non-unique gifts, fall back to api.changes.tg's generic sticker.
function giftImageUrl(title: string | null, modelName?: string | null, size = 128): string {
  if (!title) return '';
  const match = title.match(/^(.*?)\s*#(\d+)$/);
  if (match) {
    const giftSlug = match[1].replace(/\s+/g, '');
    const num = match[2];
    return `https://nft.fragment.com/gift/${encodeURIComponent(giftSlug)}-${num}.medium.jpg`;
  }
  const giftSlug = title.trim().replace(/\s+/g, '');
  return `https://api.changes.tg/original/${encodeURIComponent(giftSlug)}.png?size=${size}`;
}

function starsToTon(stars: number | null): string {
  if (!stars) return '0.00';
  return (stars * TON_PER_STAR).toFixed(2);
}

export default function GiftCard({
  gift,
  selected = false,
  onToggleCart,
  onSend,
  onClick,
}: GiftCardProps) {
  const bg = cardColor(gift.id);
  const emoji = gift.sticker_emoji || '🎁';
  const title = gift.title || `Gift #${gift.telegram_gift_id}`;
  const isActive = gift.status === 'active';

  const handleCardClick = (e: React.MouseEvent) => {
    const t = e.target as HTMLElement;
    if (t.closest('[data-noclick]')) return;
    onClick?.();
  };

  return (
    <div
      style={{
        ...s.card,
        border: selected ? '1px solid #0098ea' : '1px solid rgba(255,255,255,0.06)',
      }}
      onClick={handleCardClick}
    >
      {/* ── Image container with icons ── */}
      <div style={{ ...s.imageContainer, background: bg, border: selected ? '1.5px solid #0098ea' : '1px solid rgba(255,255,255,0.08)' }}>

        {/* Top Right: Transfer/Send Icon */}
        {isActive && (
          <button
            style={s.topRightAction}
            data-noclick="1"
            onClick={e => { e.stopPropagation(); onSend?.(gift.id); }}
            title="Отправить другу"
          >
            <TransferIcon />
          </button>
        )}

        {/* Bottom Right: Shopping Cart Selection Toggle */}
        <button
          style={{ ...s.bottomRightAction, background: selected ? '#0098ea' : 'rgba(0,0,0,0.4)' }}
          data-noclick="1"
          onClick={e => { e.stopPropagation(); onToggleCart?.(); }}
          title="Выбрать"
        >
          <CartIcon />
        </button>

        {/* The Emoji Image itself */}
        <div style={s.emojiWrap}>
          {gift.title ? (
            <img
              src={giftImageUrl(gift.title, gift.model_name, 128)}
              alt={emoji}
              style={s.stickerImg}
              onError={(e) => {
                (e.target as HTMLElement).style.display = 'none';
                const sibling = (e.target as HTMLElement).nextElementSibling as HTMLElement;
                if (sibling) sibling.style.display = 'block';
              }}
            />
          ) : null}
          <span style={{ ...s.emoji, display: gift.title ? 'none' : 'block' }}>{emoji}</span>
        </div>
      </div>

      {/* ── Text Details ── */}
      <div style={s.detailsRow}>
        <span style={s.titleText}>{title.length > 14 ? title.slice(0, 13) + '…' : title}</span>
        <span style={s.numberText}>#{gift.telegram_gift_id}</span>
      </div>

      {/* ── Wide Price Button ── */}
      <button style={s.priceButton} data-noclick="1" onClick={handleCardClick}>
        <span style={s.priceText}>{starsToTon(gift.stars_amount)}</span>
        <TonIcon />
      </button>
    </div>
  );
}

// ── SVG Icons ──

function TonIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" style={{ flexShrink: 0 }}>
      <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"
        stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function TransferIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M17 3L21 7L17 11" />
      <path d="M3 11V9a4 4 0 0 1 4-4h14" />
      <path d="M7 21L3 17L7 13" />
      <path d="M21 13v2a4 4 0 0 1-4 4H3" />
    </svg>
  );
}

function GiftIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="8" width="18" height="12" rx="2" />
      <rect x="2" y="4" width="20" height="4" rx="1" />
      <path d="M12 22V4" />
      <path d="M12 7c-2-2.5-4-1-4 1s1.5 2 4 2 4 0 4-2-2-3.5-4-1z" />
    </svg>
  );
}

// Custom shopping cart icon to match screenshot
function CartIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="9" cy="21" r="1" />
      <circle cx="20" cy="21" r="1" />
      <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
    </svg>
  );
}

// ── Styles ──

const s: Record<string, React.CSSProperties> = {
  card: {
    background: '#151c27',
    borderRadius: '16px',
    padding: '8px',
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    cursor: 'pointer',
    userSelect: 'none',
    boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
    transition: 'all 0.2s ease',
  },
  imageContainer: {
    position: 'relative',
    height: '140px',
    borderRadius: '12px',
    overflow: 'hidden',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  topRightAction: {
    position: 'absolute',
    top: '8px',
    right: '8px',
    width: '28px',
    height: '28px',
    borderRadius: '50%',
    background: 'rgba(0,152,234,0.85)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
    border: 'none',
    boxShadow: '0 2px 6px rgba(0,0,0,0.3)',
    zIndex: 2,
  },
  bottomLeftAction: {
    position: 'absolute',
    bottom: '8px',
    left: '8px',
    width: '28px',
    height: '28px',
    borderRadius: '50%',
    background: 'rgba(0,152,234,0.85)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
    border: 'none',
    boxShadow: '0 2px 6px rgba(0,0,0,0.3)',
    zIndex: 2,
  },
  bottomRightAction: {
    position: 'absolute',
    bottom: '8px',
    right: '8px',
    width: '28px',
    height: '28px',
    borderRadius: '50%',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
    border: 'none',
    boxShadow: '0 2px 6px rgba(0,0,0,0.3)',
    zIndex: 2,
  },
  emojiWrap: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  emoji: {
    fontSize: '56px',
    filter: 'drop-shadow(0 4px 12px rgba(0,0,0,0.3))',
  },
  detailsRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: '0 4px',
  },
  titleText: {
    fontSize: '13px',
    fontWeight: '700',
    color: '#fff',
  },
  numberText: {
    fontSize: '11px',
    color: '#7e8b9b',
    fontWeight: '600',
  },
  priceButton: {
    width: '100%',
    background: '#0098ea',
    color: '#fff',
    border: 'none',
    borderRadius: '10px',
    padding: '8px 0',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: '6px',
    fontWeight: '700',
    fontSize: '13px',
    cursor: 'pointer',
    boxShadow: '0 2px 8px rgba(0,152,234,0.3)',
  },
  priceText: {
    letterSpacing: '0.3px',
  },
  stickerImg: {
    width: '80px',
    height: '80px',
    objectFit: 'contain' as const,
  },
};