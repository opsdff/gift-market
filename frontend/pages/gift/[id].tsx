import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/router';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8080';

interface GiftDetail {
  id: number;
  telegram_gift_id: number;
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
  created_at: number;
}

export default function GiftDetailPage() {
  const router = useRouter();
  const { id } = router.query;
  const [gift, setGift] = useState<GiftDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!id) return;

    const token = localStorage.getItem('gift_market_token');
    if (!token) {
      setError('Не авторизован');
      setLoading(false);
      return;
    }

    fetch(`${API_BASE}/api/gifts/${id}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => setGift(data))
      .catch((err) => setError(`Ошибка: ${err.message}`))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return <div style={styles.center}><p>Загрузка...</p></div>;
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
    <div>
      <button style={styles.backBtn} onClick={() => router.push('/')}>
        ← Назад
      </button>

      <div style={styles.card}>
        <div style={styles.emojiLarge}>
          {gift.sticker_emoji || '🎁'}
        </div>

        <h2 style={styles.title}>
          {gift.title || `Подарок #${gift.telegram_gift_id}`}
        </h2>

        <div style={styles.statusBadge}>
          {gift.status === 'active' ? '✅ Активен' : gift.status}
        </div>

        <div style={styles.detailGrid}>
          <div style={styles.detailItem}>
            <span style={styles.label}>ID в Telegram</span>
            <span style={styles.value}>{gift.telegram_gift_id}</span>
          </div>
          <div style={styles.detailItem}>
            <span style={styles.label}>Стоимость</span>
            <span style={styles.value}>⭐ {gift.stars_amount || '?'}</span>
          </div>
          {gift.convert_stars != null && (
            <div style={styles.detailItem}>
              <span style={styles.label}>Конвертация</span>
              <span style={styles.value}>↻ {gift.convert_stars}</span>
            </div>
          )}
          {gift.upgrade_stars != null && (
            <div style={styles.detailItem}>
              <span style={styles.label}>Апгрейд</span>
              <span style={styles.value}>↑ {gift.upgrade_stars}</span>
            </div>
          )}
          <div style={styles.detailItem}>
            <span style={styles.label}>Дата</span>
            <span style={styles.value}>{d.toLocaleString('ru-RU')}</span>
          </div>
          <div style={styles.detailItem}>
            <span style={styles.label}>Limited</span>
            <span style={styles.value}>{gift.is_limited ? '🔒 Да' : '—'}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  center: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: '60vh',
    gap: '12px',
  },
  error: { color: '#ff6b6b', fontSize: '14px' },
  backBtn: {
    background: 'rgba(255,255,255,0.06)',
    border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '8px',
    color: '#ccc',
    padding: '8px 16px',
    fontSize: '13px',
    cursor: 'pointer',
    marginBottom: '16px',
  },
  card: {
    background: 'rgba(255,255,255,0.05)',
    borderRadius: '16px',
    padding: '20px',
    border: '1px solid rgba(255,255,255,0.08)',
  },
  emojiLarge: {
    fontSize: '64px',
    textAlign: 'center' as const,
    marginBottom: '16px',
  },
  title: {
    fontSize: '18px',
    fontWeight: 700,
    color: '#fff',
    textAlign: 'center' as const,
    margin: '0 0 12px',
  },
  statusBadge: {
    textAlign: 'center' as const,
    fontSize: '13px',
    color: '#4caf50',
    marginBottom: '20px',
  },
  detailGrid: {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '10px',
  },
  detailItem: {
    display: 'flex',
    justifyContent: 'space-between',
    padding: '8px 0',
    borderBottom: '1px solid rgba(255,255,255,0.06)',
  },
  label: { fontSize: '13px', color: '#888' },
  value: { fontSize: '14px', color: '#e0e0e0', fontWeight: 600 },
};