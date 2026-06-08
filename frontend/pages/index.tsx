import React, { useEffect, useState, useCallback } from 'react';
import { useRouter } from 'next/router';
import GiftCard from '../components/GiftCard';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8080';

export interface Gift {
  id: number;
  telegram_gift_id: number;
  owner_id: number;
  sender_id: number | null;
  sticker_file_id: string | null;
  sticker_emoji: string | null;
  stars_amount: number | null;
  convert_stars: number | null;
  upgrade_stars: number | null;
  is_limited: boolean;
  title: string | null;
  status: string;
  created_at: number;
}

interface User {
  id: number;
  telegram_id: number;
  username: string;
  first_name: string;
  balance_ton: string;
  is_admin: boolean;
}

type FilterStatus = 'all' | 'active' | 'sent' | 'converted';
type SortKey = 'newest' | 'oldest' | 'stars_desc' | 'stars_asc';

const GIFT_COLORS = [
  'linear-gradient(135deg,#2d1b69,#5c2d91)',
  'linear-gradient(135deg,#0d4f7a,#0076b8)',
  'linear-gradient(135deg,#1a4731,#1e6e47)',
  'linear-gradient(135deg,#6b1f1f,#a83232)',
  'linear-gradient(135deg,#4a2a00,#8a5200)',
  'linear-gradient(135deg,#1a1a4e,#2d2d8a)',
  'linear-gradient(135deg,#4a0d5e,#7b1fa2)',
];

export function cardColor(id: number) {
  return GIFT_COLORS[id % GIFT_COLORS.length];
}

export default function Home() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [gifts, setGifts] = useState<Gift[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [token, setToken] = useState('');

  // filter / sort
  const [filterStatus, setFilterStatus] = useState<FilterStatus>('all');
  const [sortKey, setSortKey] = useState<SortKey>('newest');
  const [search, setSearch] = useState('');

  // cart (selected gift ids)
  const [cart, setCart] = useState<Set<number>>(new Set());

  // ── Auth ──────────────────────────────────────────────────────
  useEffect(() => {
    const savedToken = localStorage.getItem('gift_market_token');
    const savedUser = localStorage.getItem('gift_market_user');

    if (savedToken && savedUser) {
      setToken(savedToken);
      setUser(JSON.parse(savedUser));
      setLoading(false);
      return;
    }

    const tg = (window as any).Telegram?.WebApp;
    let initData = tg?.initData || '';

    if (!initData) {
      const params = new URLSearchParams(window.location.search);
      initData = params.get('dev_init') || '';
    }

    if (!initData) {
      setError('Откройте через Telegram Mini App');
      setLoading(false);
      return;
    }

    fetch(`${API_BASE}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ init_data: initData }),
    })
      .then(r => r.json())
      .then(data => {
        if (data.token) {
          localStorage.setItem('gift_market_token', data.token);
          localStorage.setItem('gift_market_user', JSON.stringify(data.user));
          setToken(data.token);
          setUser(data.user);
        } else {
          setError('Ошибка авторизации');
        }
      })
      .catch(err => setError(`Ошибка: ${err.message}`))
      .finally(() => setLoading(false));
  }, []);

  // ── Load gifts ────────────────────────────────────────────────
  const loadGifts = useCallback(() => {
    if (!token) return;
    fetch(`${API_BASE}/api/gifts`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setGifts(data.gifts || []))
      .catch(console.error);
  }, [token]);

  useEffect(() => { loadGifts(); }, [loadGifts]);

  // ── Actions ───────────────────────────────────────────────────
  const handleConvert = async (giftId: number) => {
    if (!confirm('Конвертировать подарок? Действие необратимо.')) return;
    const res = await fetch(`${API_BASE}/api/gifts/${giftId}/convert`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    });
    const data = await res.json();
    if (data.ok) {
      setGifts(prev => prev.map(g => g.id === giftId ? { ...g, status: 'converted' } : g));
    }
  };

  const handleSend = async (giftId: number) => {
    const to = prompt('Введите @username получателя:');
    if (!to) return;
    const res = await fetch(`${API_BASE}/api/gifts/${giftId}/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ gift_id: giftId, to_username: to }),
    });
    const data = await res.json();
    if (data.ok) {
      setGifts(prev => prev.map(g => g.id === giftId ? { ...g, status: 'sent' } : g));
    }
  };

  const toggleCart = (id: number) => {
    setCart(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  // ── Filter + sort ─────────────────────────────────────────────
  const filtered = gifts
    .filter(g => filterStatus === 'all' || g.status === filterStatus)
    .filter(g => {
      if (!search) return true;
      const q = search.toLowerCase();
      return (g.title || '').toLowerCase().includes(q) ||
        String(g.telegram_gift_id).includes(q) ||
        (g.sticker_emoji || '').includes(q);
    })
    .sort((a, b) => {
      if (sortKey === 'newest') return b.created_at - a.created_at;
      if (sortKey === 'oldest') return a.created_at - b.created_at;
      if (sortKey === 'stars_desc') return (b.stars_amount || 0) - (a.stars_amount || 0);
      return (a.stars_amount || 0) - (b.stars_amount || 0);
    });

  const activeCount = gifts.filter(g => g.status === 'active').length;

  // ── Loading / Error ───────────────────────────────────────────
  if (loading) {
    return (
      <div style={s.center}>
        <div style={s.spinner} />
        <p style={s.loadingText}>Загрузка...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div style={s.center}>
        <div style={s.errorIcon}>⚠️</div>
        <p style={s.errorText}>{error}</p>
      </div>
    );
  }

  return (
    <div style={s.page}>
      {/* ── Balance strip ── */}
      <div style={s.balanceStrip}>
        <div style={s.balItem}>
          <span style={s.balNum}>{activeCount}</span>
          <span style={s.balLabel}>Подарков</span>
        </div>
        <div style={s.balDivider} />
        <div style={s.balItem}>
          <span style={s.balNum}>{parseFloat(user?.balance_ton || '0').toFixed(2)}</span>
          <span style={s.balLabel}>TON</span>
        </div>
        <div style={s.balDivider} />
        <div style={s.balItem}>
          <span style={s.balNum}>{gifts.filter(g => g.is_limited).length}</span>
          <span style={s.balLabel}>Limited</span>
        </div>
      </div>

      {/* ── Filter bar ── */}
      <div style={s.filterBar}>
        <div style={s.filterScroll}>
          {(['all', 'active', 'sent', 'converted'] as FilterStatus[]).map(f => (
            <button
              key={f}
              style={{ ...s.filterChip, ...(filterStatus === f ? s.filterChipActive : {}) }}
              onClick={() => setFilterStatus(f)}
            >
              {f === 'all' ? 'Все' : f === 'active' ? 'Активные' : f === 'sent' ? 'Отправлены' : 'Конвертированы'}
            </button>
          ))}
        </div>

        <select
          style={s.sortSelect}
          value={sortKey}
          onChange={e => setSortKey(e.target.value as SortKey)}
        >
          <option value="newest">Новые</option>
          <option value="oldest">Старые</option>
          <option value="stars_desc">⭐ убыв.</option>
          <option value="stars_asc">⭐ возр.</option>
        </select>
      </div>

      {/* ── Search ── */}
      <div style={s.searchWrap}>
        <span style={s.searchIcon}>🔍</span>
        <input
          style={s.searchInput}
          placeholder="Поиск по подаркам..."
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
        {search && (
          <button style={s.searchClear} onClick={() => setSearch('')}>✕</button>
        )}
      </div>

      {/* ── Gift grid ── */}
      {filtered.length === 0 ? (
        <div style={s.empty}>
          <div style={s.emptyIcon}>🎁</div>
          <p style={s.emptyText}>
            {search ? 'Ничего не найдено' : 'Нет подарков. Отправьте StarGift релееру через Telegram.'}
          </p>
        </div>
      ) : (
        <div style={s.grid}>
          {filtered.map(gift => (
            <GiftCard
              key={gift.id}
              gift={gift}
              selected={cart.has(gift.id)}
              onToggleCart={() => toggleCart(gift.id)}
              onConvert={handleConvert}
              onSend={handleSend}
              onClick={() => router.push(`/gift/${gift.id}`)}
            />
          ))}
        </div>
      )}

      {/* ── Cart progress bar ── */}
      {cart.size > 0 && (
        <div style={s.cartBar}>
          <div style={s.cartInfo}>
            <span style={s.cartCount}>{cart.size} подарк{cart.size === 1 ? '' : cart.size < 5 ? 'а' : 'ов'}</span>
            <span style={s.cartLabel}>в списке</span>
          </div>
          <div style={s.cartActions}>
            <button style={s.cartClear} onClick={() => setCart(new Set())}>
              Очистить
            </button>
            <button style={s.cartSell}>
              Продать
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const s: Record<string, React.CSSProperties> = {
  page: { paddingBottom: '0' },
  center: {
    display: 'flex', flexDirection: 'column', alignItems: 'center',
    justifyContent: 'center', minHeight: '60vh', gap: '12px',
  },
  spinner: {
    width: '32px', height: '32px', borderRadius: '50%',
    border: '3px solid rgba(255,255,255,0.1)',
    borderTopColor: '#0098ea',
    animation: 'spin 0.8s linear infinite',
  },
  loadingText: { color: '#9499b0', fontSize: '14px' },
  errorIcon: { fontSize: '40px' },
  errorText: { color: '#f05252', fontSize: '14px', textAlign: 'center' as const },

  // balance strip
  balanceStrip: {
    display: 'flex', alignItems: 'center', justifyContent: 'space-around',
    padding: '16px', margin: '12px 12px 0',
    background: '#181a22', borderRadius: '16px',
    border: '1px solid rgba(255,255,255,0.07)',
  },
  balItem: { display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '2px' },
  balNum: { fontSize: '22px', fontWeight: 700, color: '#e8eaf0' },
  balLabel: { fontSize: '11px', color: '#5d6178', textTransform: 'uppercase' as const, letterSpacing: '0.5px' },
  balDivider: { width: '1px', height: '32px', background: 'rgba(255,255,255,0.07)' },

  // filter bar
  filterBar: {
    display: 'flex', alignItems: 'center', gap: '8px',
    padding: '12px 12px 0', overflowX: 'auto' as const,
  },
  filterScroll: { display: 'flex', gap: '6px', flex: 1, overflowX: 'auto' as const },
  filterChip: {
    padding: '6px 14px', borderRadius: '20px', fontSize: '13px', fontWeight: 500,
    background: '#1e2030', border: '1px solid rgba(255,255,255,0.1)', color: '#9499b0',
    whiteSpace: 'nowrap' as const, cursor: 'pointer', flexShrink: 0,
  },
  filterChipActive: {
    background: '#3e7bfa', border: '1px solid #3e7bfa', color: '#fff',
  },
  sortSelect: {
    background: '#1e2030', border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '10px', color: '#9499b0', fontSize: '13px',
    padding: '6px 10px', cursor: 'pointer', flexShrink: 0,
  },

  // search
  searchWrap: {
    margin: '10px 12px 0', display: 'flex', alignItems: 'center',
    background: '#1e2030', borderRadius: '12px',
    border: '1px solid rgba(255,255,255,0.08)', padding: '0 12px',
  },
  searchIcon: { fontSize: '14px', marginRight: '8px', opacity: 0.5 },
  searchInput: {
    flex: 1, background: 'none', border: 'none', outline: 'none',
    color: '#e8eaf0', fontSize: '14px', padding: '10px 0',
  },
  searchClear: {
    background: 'none', border: 'none', color: '#5d6178',
    fontSize: '13px', cursor: 'pointer', padding: '0 0 0 8px',
  },

  // grid
  grid: {
    display: 'grid', gridTemplateColumns: '1fr 1fr',
    gap: '10px', padding: '12px',
  },

  // empty
  empty: {
    display: 'flex', flexDirection: 'column', alignItems: 'center',
    justifyContent: 'center', padding: '60px 24px', gap: '12px',
  },
  emptyIcon: { fontSize: '48px' },
  emptyText: { color: '#5d6178', fontSize: '14px', textAlign: 'center' as const, lineHeight: 1.5 },

  // cart bar
  cartBar: {
    position: 'fixed', bottom: 0, left: 0, right: 0,
    background: '#181a22', borderTop: '1px solid rgba(255,255,255,0.1)',
    padding: '12px 16px', display: 'flex', alignItems: 'center',
    justifyContent: 'space-between', zIndex: 90,
    backdropFilter: 'blur(20px)', WebkitBackdropFilter: 'blur(20px)',
  },
  cartInfo: { display: 'flex', flexDirection: 'column' as const, gap: '1px' },
  cartCount: { fontSize: '16px', fontWeight: 700, color: '#e8eaf0' },
  cartLabel: { fontSize: '12px', color: '#5d6178' },
  cartActions: { display: 'flex', gap: '8px' },
  cartClear: {
    background: '#1e2030', border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '12px', color: '#9499b0', fontSize: '14px',
    padding: '9px 16px', cursor: 'pointer',
  },
  cartSell: {
    background: 'linear-gradient(90deg, #3e7bfa, #5b8ef9)',
    border: 'none', borderRadius: '12px', color: '#fff',
    fontSize: '14px', fontWeight: 600, padding: '9px 20px', cursor: 'pointer',
  },
};
