import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/router';
import { API_BASE, apiFetch } from '../../lib/api';

function giftImageUrl(title: string | null, modelName?: string | null, size = 256): string {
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

interface GiftDetail {
  id: number;
  telegram_gift_id: string;
  owner_id: number;
  sender_id: number | null;
  sender_name_hidden: boolean;
  sticker_file_id: string | null;
  sticker_emoji: string | null;
  stars_amount: number | null;
  convert_stars: number | null;
  upgrade_stars: number | null;
  is_limited: boolean;
  limited_per_user: boolean;
  title: string | null;
  status: string;
  model_name?: string | null;
  backdrop_name?: string | null;
  pattern_name?: string | null;
  created_at: number;
}

export default function GiftDetailPage() {
  const router = useRouter();
  const { id } = router.query;
  const [gift, setGift] = useState<GiftDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadGiftDetail = () => {
    if (!id) return;
    const token = localStorage.getItem('gift_market_token');
    if (!token) {
      setError('Не авторизован');
      setLoading(false);
      return;
    }

    apiFetch(`${API_BASE}/api/gifts/${id}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => setGift(data))
      .catch((err) => setError(`Ошибка: ${err.message}`))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadGiftDetail();
  }, [id]);

  const handleListForSale = async () => {
    if (!gift) return;
    const price = prompt('Введите цену продажи подарка в TON:');
    if (!price || isNaN(parseFloat(price)) || parseFloat(price) <= 0) {
      alert('Некорректная цена');
      return;
    }

    const token = localStorage.getItem('gift_market_token');
    const res = await apiFetch(`${API_BASE}/api/marketplace/list`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ gift_id: gift.id, price_ton: price }),
    });

    const data = await res.json();
    if (res.ok) {
      alert(data.message);
      loadGiftDetail();
    } else {
      alert(data.detail || 'Ошибка выставления на продажу');
    }
  };

  const handleCreateAuction = async () => {
    if (!gift) return;
    const minBid = prompt('Введите начальную ставку в TON:');
    if (!minBid || isNaN(parseFloat(minBid)) || parseFloat(minBid) <= 0) {
      alert('Некорректная ставка');
      return;
    }
    const hours = prompt('Введите длительность аукциона в часах:');
    if (!hours || isNaN(parseInt(hours)) || parseInt(hours) <= 0) {
      alert('Некорректная длительность');
      return;
    }

    const durationSeconds = parseInt(hours) * 3600;
    const token = localStorage.getItem('gift_market_token');
    const res = await apiFetch(`${API_BASE}/api/auctions/create`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        gift_id: gift.id,
        min_bid_ton: minBid,
        duration_seconds: durationSeconds,
      }),
    });

    const data = await res.json();
    if (res.ok) {
      alert(data.message);
      loadGiftDetail();
    } else {
      alert(data.detail || 'Ошибка запуска аукциона');
    }
  };

  if (loading) {
    return (
      <div style={styles.center}>
        <div style={styles.spinner} />
        <p style={{ color: '#7e8b9b' }}>Загрузка...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div style={styles.center}>
        <p style={styles.error}>{error}</p>
        <button style={styles.backBtn} onClick={() => router.push('/')}>
          ← На главную
        </button>
      </div>
    );
  }

  if (!gift) return null;

  const d = new Date(gift.created_at * 1000);

  return (
    <div style={styles.page}>
      <button style={styles.backBtn} onClick={() => router.push('/')}>
        ← Назад
      </button>

      <div style={styles.card}>
        <div style={styles.emojiLarge}>
          {gift.title ? (
            <img
              src={giftImageUrl(gift.title, gift.model_name, 256)}
              alt={gift.sticker_emoji || '🎁'}
              style={styles.stickerImgLarge}
              onError={(e) => {
                (e.target as HTMLElement).style.display = 'none';
                const sibling = (e.target as HTMLElement).nextElementSibling as HTMLElement;
                if (sibling) sibling.style.display = 'block';
              }}
            />
          ) : null}
          <span style={{ display: gift.title ? 'none' : 'block' }}>{gift.sticker_emoji || '🎁'}</span>
        </div>

        <h2 style={styles.title}>
          {gift.title || `Подарок #${gift.telegram_gift_id}`}
        </h2>

        <div style={{
          ...styles.statusBadge,
          color: gift.status === 'active' ? '#3ec97a' : gift.status === 'on_sale' ? '#0098ea' : '#f5a623'
        }}>
          {gift.status === 'active' ? '✅ Активен (В инвентаре)' : gift.status === 'on_sale' ? '🛒 Продается на маркете' : gift.status === 'on_auction' ? '⏳ На аукционе' : gift.status.toUpperCase()}
        </div>

        <div style={styles.detailGrid}>
          <div style={styles.detailItem}>
            <span style={styles.label}>Ценность в TG</span>
            <span style={styles.value}>⭐ {gift.stars_amount != null ? `${gift.stars_amount} Stars` : 'Unique'}</span>
          </div>
          <div style={styles.detailItem}>
            <span style={styles.label}>Дата получения</span>
            <span style={styles.value}>{d.toLocaleString('ru-RU')}</span>
          </div>
          <div style={styles.detailItem}>
            <span style={styles.label}>Limited Edition</span>
            <span style={styles.value}>{gift.is_limited ? '🔒 Да' : '—'}</span>
          </div>
          <div style={styles.detailItem}>
            <span style={styles.label}>ID</span>
            <span style={{ ...styles.value, fontSize: '11px', fontFamily: 'monospace', color: '#5d6178' }}>{gift.telegram_gift_id}</span>
          </div>
        </div>

        {/* ── Actions (always shown when active) ── */}
        {gift.status === 'active' && (
          <div style={styles.actionsContainer}>
            <button style={{ ...styles.actionBtn, background: '#0098ea' }} onClick={handleListForSale}>
              🛒 Продать на маркете
            </button>
            <button style={{ ...styles.actionBtn, background: '#f5a623' }} onClick={handleCreateAuction}>
              ⏳ Выставить на аукцион
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    padding: '16px',
    background: '#0b0e14',
    minHeight: '100vh',
  },
  center: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: '100vh',
    gap: '12px',
    background: '#0b0e14',
  },
  spinner: {
    width: '32px',
    height: '32px',
    borderRadius: '50%',
    border: '3px solid rgba(255,255,255,0.05)',
    borderTopColor: '#0098ea',
    animation: 'spin 0.8s linear infinite',
  },
  error: { color: '#ff6b6b', fontSize: '14px', marginBottom: '12px' },
  backBtn: {
    background: '#10141d',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '10px',
    color: '#7e8b9b',
    padding: '8px 16px',
    fontSize: '13px',
    cursor: 'pointer',
    marginBottom: '16px',
  },
  card: {
    background: '#10141d',
    borderRadius: '16px',
    padding: '24px',
    border: '1px solid rgba(255,255,255,0.04)',
    boxShadow: '0 4px 20px rgba(0,0,0,0.3)',
  },
  emojiLarge: {
    fontSize: '72px',
    textAlign: 'center' as const,
    marginBottom: '16px',
    filter: 'drop-shadow(0 4px 12px rgba(0,0,0,0.3))',
  },
  title: {
    fontSize: '20px',
    fontWeight: 700,
    color: '#fff',
    textAlign: 'center' as const,
    margin: '0 0 8px',
  },
  statusBadge: {
    textAlign: 'center' as const,
    fontSize: '13px',
    fontWeight: 600,
    marginBottom: '24px',
  },
  detailGrid: {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '10px',
    background: '#151b26',
    padding: '16px',
    borderRadius: '12px',
    border: '1px solid rgba(255,255,255,0.04)',
  },
  detailItem: {
    display: 'flex',
    justifyContent: 'space-between',
    padding: '8px 0',
    borderBottom: '1px solid rgba(255,255,255,0.04)',
  },
  label: { fontSize: '13px', color: '#7e8b9b' },
  value: { fontSize: '14px', color: '#fff', fontWeight: 600 },
  actionsContainer: {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '10px',
    marginTop: '24px',
  },
  actionBtn: {
    width: '100%',
    color: '#fff',
    border: 'none',
    borderRadius: '12px',
    padding: '12px 0',
    fontSize: '14px',
    fontWeight: '700',
    cursor: 'pointer',
    boxShadow: '0 4px 10px rgba(0,0,0,0.2)',
  },
  nonUpgradedWarning: {
    background: '#1c1f26',
    border: '1px solid rgba(245, 166, 35, 0.15)',
    borderRadius: '12px',
    color: '#f5a623',
    padding: '12px',
    fontSize: '13px',
    lineHeight: '1.4',
    textAlign: 'center',
    marginTop: '8px',
  },
  stickerImgLarge: {
    width: '140px',
    height: '140px',
    objectFit: 'contain' as const,
    margin: '0 auto',
    display: 'block',
  },
};