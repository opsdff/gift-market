import React, { useEffect, useState, useCallback } from 'react';
import { useRouter } from 'next/router';
import GiftCard from '../components/GiftCard';
import { API_BASE, apiFetch } from '../lib/api';

export interface Gift {
  id: number;
  telegram_gift_id: string;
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
  model_name?: string | null;
  backdrop_name?: string | null;
  pattern_name?: string | null;
}

interface User {
  id: number;
  telegram_id: number;
  username: string;
  first_name: string;
  balance_ton: string;
  is_admin: boolean;
  onchain_wallet_address?: string;
  onchain_balance_ton?: string;
}

type FilterStatus = 'all' | 'active' | 'sent';
type SortKey = 'newest' | 'oldest' | 'stars_desc' | 'stars_asc';
type ModelFilter = 'all' | 'limited' | 'normal';
type Tab = 'gifts' | 'market' | 'auctions' | 'transactions' | 'profile' | 'onchain';

const GIFT_COLORS = [
  'linear-gradient(135deg,#1e293b,#334155)',
  'linear-gradient(135deg,#0f172a,#1e293b)',
  'linear-gradient(135deg,#111827,#1f2937)',
  'linear-gradient(135deg,#172554,#1e3a8a)',
  'linear-gradient(135deg,#022c22,#064e3b)',
  'linear-gradient(135deg,#1c1917,#2c2523)',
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

  // active tab
  const [activeTab, setActiveTab] = useState<Tab>('gifts');

  // Allow deep-linking to a tab via ?tab=onchain (e.g. after connecting a wallet)
  useEffect(() => {
    const tab = router.query.tab;
    if (typeof tab === 'string' && ['gifts', 'market', 'auctions', 'transactions', 'onchain'].includes(tab)) {
      setActiveTab(tab as Tab);
    }
  }, [router.query.tab]);

  // channel escrow state
  const [escrows, setEscrows] = useState<any[]>([]);
  const [userTrades, setUserTrades] = useState<any[]>([]);
  const [loadingEscrow, setLoadingEscrow] = useState(false);
  const [newChannelUsername, setNewChannelUsername] = useState('');
  const [newChannelPrice, setNewChannelPrice] = useState('');
  const [creatingEscrow, setCreatingEscrow] = useState(false);

  // on-chain gifts state
  const [onchainItems, setOnchainItems] = useState<any[]>([]);
  const [loadingOnchain, setLoadingOnchain] = useState(false);
  const [onchainCollections, setOnchainCollections] = useState<any[]>([]);
  const [selectedCollection, setSelectedCollection] = useState<string | null>(null);
  const [onchainPrices, setOnchainPrices] = useState<Record<string, string>>({});
  const [listingOnchain, setListingOnchain] = useState<Record<string, boolean>>({});
  const [myOnchainInventory, setMyOnchainInventory] = useState<any[]>([]);
  const [loadingInventory, setLoadingInventory] = useState(false);
  const [onchainPricesProfile, setOnchainPricesProfile] = useState<Record<number, string>>({});

  // filters / sorting / search
  const [filterStatus, setFilterStatus] = useState<FilterStatus>('all');
  const [filterModel, setFilterModel] = useState<ModelFilter>('all');
  const [sortKey, setSortKey] = useState<SortKey>('newest');
  const [search, setSearch] = useState('');
  const [showSearch, setShowSearch] = useState(false);

  // cart (selected gift ids)
  const [cart, setCart] = useState<Set<number>>(new Set());

  // marketplace tab state
  const [marketListings, setMarketListings] = useState<any[]>([]);
  const [loadingMarket, setLoadingMarket] = useState(false);

  // auctions tab state
  const [auctions, setAuctions] = useState<any[]>([]);
  const [loadingAuctions, setLoadingAuctions] = useState(false);
  const [bidAmounts, setBidAmounts] = useState<Record<number, string>>({});

  // transactions tab state
  const [transactions, setTransactions] = useState<any[]>([]);
  const [loadingTxs, setLoadingTxs] = useState(false);

  // admin state
  const [emergencyStop, setEmergencyStop] = useState(false);

  // ── Auth ──────────────────────────────────────────────────────
  const loadProfile = useCallback((authToken: string) => {
    apiFetch(`${API_BASE}/api/me`, {
      headers: { Authorization: `Bearer ${authToken}` },
    })
      .then(r => r.json())
      .then(data => setUser(data))
      .catch(console.error);
  }, []);

  useEffect(() => {
    const savedToken = localStorage.getItem('gift_market_token');
    const savedUser = localStorage.getItem('gift_market_user');

    if (savedToken && savedUser) {
      setToken(savedToken);
      setUser(JSON.parse(savedUser));
      setLoading(false);
      loadProfile(savedToken);
      return;
    }

    const tg = (window as any).Telegram?.WebApp;
    if (tg) {
      tg.ready();
      tg.expand();
    }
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

    apiFetch(`${API_BASE}/api/auth/login`, {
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
  }, [loadProfile]);

  // ── Load gifts ────────────────────────────────────────────────
  const loadGifts = useCallback(() => {
    if (!token) return;
    apiFetch(`${API_BASE}/api/gifts`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setGifts(data.gifts || []))
      .catch(console.error);
  }, [token]);

  useEffect(() => { loadGifts(); }, [loadGifts]);

  // ── Load Marketplace ───────────────────────────────────────────
  const loadMarketplace = useCallback(() => {
    if (!token) return;
    setLoadingMarket(true);
    apiFetch(`${API_BASE}/api/marketplace`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setMarketListings(data.listings || []))
      .catch(console.error)
      .finally(() => setLoadingMarket(false));
  }, [token]);

  // ── Load Auctions ──────────────────────────────────────────────
  const loadAuctions = useCallback(() => {
    if (!token) return;
    setLoadingAuctions(true);
    apiFetch(`${API_BASE}/api/auctions`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setAuctions(data.auctions || []))
      .catch(console.error)
      .finally(() => setLoadingAuctions(false));
  }, [token]);

  // ── Load Transactions ──────────────────────────────────────────
  const loadTransactions = useCallback(() => {
    if (!token) return;
    setLoadingTxs(true);
    apiFetch(`${API_BASE}/api/transactions`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setTransactions(data.transactions || []))
      .catch(console.error)
      .finally(() => setLoadingTxs(false));
  }, [token]);

  // ── Load Escrow Trades ──────────────────────────────────────────
  const loadEscrows = useCallback(() => {
    if (!token) return;
    setLoadingEscrow(true);
    apiFetch(`${API_BASE}/api/escrows`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => {
        if (!r.ok) throw new Error('Failed to load escrows');
        return r.json();
      })
      .then(data => {
        setEscrows(data.pending || []);
        setUserTrades(data.user_trades || []);
      })
      .catch(console.error)
      .finally(() => setLoadingEscrow(false));
  }, [token]);

  // ── Load On-chain Items ──────────────────────────────────────────
  const loadOnchainItems = useCallback((collection?: string | null) => {
    if (!token) return;
    setLoadingOnchain(true);
    const qs = collection ? `?collection=${encodeURIComponent(collection)}` : '';
    apiFetch(`${API_BASE}/api/onchain/items${qs}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => {
        if (!r.ok) throw new Error('Failed to load onchain items');
        return r.json();
      })
      .then(data => setOnchainItems(data.items || []))
      .catch(console.error)
      .finally(() => setLoadingOnchain(false));
  }, [token]);

  const loadOnchainCollections = useCallback(() => {
    if (!token) return;
    apiFetch(`${API_BASE}/api/onchain/collections`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => {
        if (!r.ok) throw new Error('Failed to load collections');
        return r.json();
      })
      .then(data => setOnchainCollections(data.collections || []))
      .catch(console.error);
  }, [token]);

  // ── Load My On-chain Inventory ──────────────────────────────────
  const loadMyInventory = useCallback(() => {
    if (!token) return;
    setLoadingInventory(true);
    apiFetch(`${API_BASE}/api/onchain/my-inventory`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => {
        if (!r.ok) throw new Error('Failed to load inventory');
        return r.json();
      })
      .then(data => setMyOnchainInventory(data.inventory || []))
      .catch(console.error)
      .finally(() => setLoadingInventory(false));
  }, [token]);

  useEffect(() => {
    if (activeTab === 'transactions') {
      loadTransactions();
    } else if (activeTab === 'market') {
      loadMarketplace();
    } else if (activeTab === 'auctions') {
      loadAuctions();
    } else if (activeTab === 'gifts') {
      loadGifts();
    } else if (activeTab === 'onchain') {
      loadOnchainCollections();
      loadOnchainItems(selectedCollection);
    } else if (activeTab === 'profile') {
      loadMyInventory();
    } /* else if (activeTab === 'escrow') {
      loadEscrows();
    } */
    if (token) {
      loadProfile(token);
    }
  }, [activeTab, loadTransactions, loadMarketplace, loadAuctions, loadGifts, loadEscrows, loadOnchainItems, loadOnchainCollections, selectedCollection, loadMyInventory, loadProfile, token]);

  // ── Actions ───────────────────────────────────────────────────
  const handleSend = async (giftId: number) => {
    const to = prompt('Введите @username получателя:');
    if (!to) return;
    const res = await apiFetch(`${API_BASE}/api/gifts/${giftId}/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ gift_id: giftId, to_username: to.replace('@', '') }),
    });
    const data = await res.json();
    if (data.ok) {
      setGifts(prev => prev.map(g => g.id === giftId ? { ...g, status: 'sending' } : g));
      loadGifts();
    } else {
      alert(data.detail || 'Ошибка отправки');
    }
  };

  const handleCreateEscrow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newChannelUsername || !newChannelPrice) {
      alert('Заполните все поля');
      return;
    }
    setCreatingEscrow(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/escrows/create`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          channel_username: newChannelUsername,
          price_ton: newChannelPrice,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось создать сделку'}`);
      } else {
        alert(data.message || 'Сделка создана!');
        setNewChannelUsername('');
        setNewChannelPrice('');
        loadEscrows();
        if (token) loadProfile(token);
      }
    } catch (err: any) {
      alert(`Ошибка подключения: ${err.message}`);
    } finally {
      setCreatingEscrow(false);
    }
  };

  const handleBuyEscrow = async (escrowId: number) => {
    if (!confirm('Вы уверены, что хотите купить этот канал? TON будут списаны с вашего баланса.')) {
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/escrows/${escrowId}/buy`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось купить канал'}`);
      } else {
        alert(data.message || 'Покупка оформлена!');
        loadEscrows();
        if (token) loadProfile(token);
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleCancelEscrow = async (escrowId: number) => {
    if (!confirm('Отменить эту сделку?')) {
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/escrows/${escrowId}/cancel`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось отменить сделку'}`);
      } else {
        alert(data.message || 'Сделка отменена!');
        loadEscrows();
        if (token) loadProfile(token);
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleListOnchain = async (item: any) => {
    const price = onchainPrices[item.address];
    if (!price || parseFloat(price) <= 0) {
      alert('Укажите корректную цену в TON');
      return;
    }
    setListingOnchain(prev => ({ ...prev, [item.address]: true }));
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/list`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          address: item.address,
          name: item.name,
          image: item.image,
          description: item.description,
          price_ton: price,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось выставить на продажу'}`);
      } else {
        alert(data.message || 'Товар успешно выставлен на продажу!');
        loadOnchainItems();
        setOnchainPrices(prev => ({ ...prev, [item.address]: '' }));
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    } finally {
      setListingOnchain(prev => ({ ...prev, [item.address]: false }));
    }
  };

  const handleBuyOnchain = async (listingId: number, price: string) => {
    await handleBuyListing(listingId, price);
    loadOnchainItems();
  };

  const handleClaimOnchain = async (item: any) => {
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/claim`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          address: item.address,
          name: item.name,
          image: item.image,
          description: item.description,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось забрать подарок'}`);
      } else {
        alert(data.message || 'Подарок добавлен в ваш кошелек!');
        loadOnchainItems();
        if (token) loadProfile(token);
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleListFromProfile = async (giftId: number, itemAddress: string) => {
    const price = onchainPricesProfile[giftId];
    if (!price || parseFloat(price) <= 0) {
      alert('Укажите корректную цену в TON');
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/list`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          address: itemAddress,
          name: myOnchainInventory.find(g => g.id === giftId)?.name || 'Onchain Item',
          price_ton: price,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось выставить на продажу'}`);
      } else {
        alert(data.message || 'Объявление создано! Теперь передайте NFT в эскроу кошелек проекта для активации.');
        loadMyInventory();
        setOnchainPricesProfile(prev => ({ ...prev, [giftId]: '' }));
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleTransferToEscrow = async (listingId: number) => {
    if (!confirm('Передать NFT в эскроу-кошелек проекта? Это активирует продажу на маркетплейсе.')) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/transfer-to-escrow?listing_id=${listingId}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось передать в эскроу'}`);
      } else {
        alert(data.message || 'NFT успешно передан в эскроу проекта! Объявление активно.');
        loadMyInventory();
        loadMarketplace();
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleBuyViaWallet = async (listingId: number, price: string) => {
    if (!confirm(`Купить этот ончейн-подарок за ${price} TON с баланса вашего кошелька в приложении?`)) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/buy-via-wallet?listing_id=${listingId}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось выполнить покупку'}`);
      } else {
        alert(data.message || 'Успешная покупка! NFT зачислен в ваш кошелек.');
        loadOnchainItems();
        loadMarketplace();
        if (token) loadProfile(token);
      }
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const handleBuyViaTon = async (listingId: number, price: string) => {
    if (!confirm(`Открыть кошелёк для оплаты ${price} TON напрямую (ton:// диплинк с memo)?`)) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/onchain/payment-link?listing_id=${listingId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`Ошибка: ${data.detail || 'Не удалось сформировать ссылку на оплату'}`);
        return;
      }
      window.location.href = data.deeplink;
    } catch (err: any) {
      alert(`Ошибка: ${err.message}`);
    }
  };

  const toggleCart = (id: number) => {
    setCart(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  // Bulk Send
  const handleBulkSend = async () => {
    if (cart.size === 0) return;
    const to = prompt(`Отправить выбранные подарки (${cart.size} шт.) пользователю @username:`);
    if (!to) return;
    for (const giftId of Array.from(cart)) {
      await apiFetch(`${API_BASE}/api/gifts/${giftId}/send`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ gift_id: giftId, to_username: to.replace('@', '') }),
      });
    }
    setCart(new Set());
    loadGifts();
  };

  // Buy listed gift
  const handleBuyListing = async (listingId: number, price: string) => {
    if (!confirm(`Купить этот подарок за ${price} TON?`)) return;
    const res = await apiFetch(`${API_BASE}/api/marketplace/${listingId}/buy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    });
    const data = await res.json();
    if (res.ok) {
      alert(data.message);
      loadMarketplace();
      loadProfile(token);
    } else {
      alert(data.detail || 'Ошибка покупки');
    }
  };

  // Bid on auction
  const handlePlaceBid = async (auctionId: number) => {
    const amount = bidAmounts[auctionId];
    if (!amount || isNaN(parseFloat(amount)) || parseFloat(amount) <= 0) {
      alert('Введите корректную ставку');
      return;
    }

    const res = await apiFetch(`${API_BASE}/api/auctions/${auctionId}/bid`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ bid_amount_ton: amount }),
    });
    const data = await res.json();
    if (res.ok) {
      alert(data.message);
      setBidAmounts(prev => ({ ...prev, [auctionId]: '' }));
      loadAuctions();
      loadProfile(token);
    } else {
      alert(data.detail || 'Ошибка размещения ставки');
    }
  };

  // Complete auction
  const handleCompleteAuction = async (auctionId: number) => {
    const res = await apiFetch(`${API_BASE}/api/auctions/${auctionId}/complete`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    });
    const data = await res.json();
    if (res.ok) {
      alert(data.message);
      loadAuctions();
      loadProfile(token);
    } else {
      alert(data.detail || 'Ошибка закрытия аукциона');
    }
  };

  const toggleEmergencyStop = async () => {
    const newVal = !emergencyStop;
    const res = await apiFetch(`${API_BASE}/admin/emergency-stop`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ stop: newVal }),
    });
    const data = await res.json();
    if (res.ok) {
      setEmergencyStop(newVal);
      alert(data.message);
    }
  };

  // ── Filter + sort ─────────────────────────────────────────────
  const filtered = gifts
    .filter(g => filterStatus === 'all' || g.status === filterStatus)
    .filter(g => {
      if (filterModel === 'all') return true;
      if (filterModel === 'limited') return g.is_limited;
      return !g.is_limited;
    })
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
      
      {/* ── Main Tab Content ── */}
      <div style={{ flex: 1, paddingBottom: '76px' }}>
        
        {/* 1. MY GIFTS TAB */}
        {activeTab === 'gifts' && (
          <div style={s.tabContent}>
            {/* ── Filter & Control Row ── */}
            <div style={s.controlRow}>
              <div style={s.controlGroup}>
                <span style={s.controlLabel}>Gifts</span>
                <div style={s.selectWrapper}>
                  <select
                    style={s.customSelect}
                    value={filterStatus}
                    onChange={e => setFilterStatus(e.target.value as FilterStatus)}
                  >
                    <option value="all">All</option>
                    <option value="active">Active</option>
                    <option value="sent">Sent</option>
                  </select>
                  <span style={s.selectArrow}>⇅</span>
                </div>
              </div>

              <div style={s.controlGroup}>
                <span style={s.controlLabel}>Model</span>
                <div style={s.selectWrapper}>
                  <select
                    style={s.customSelect}
                    value={filterModel}
                    onChange={e => setFilterModel(e.target.value as ModelFilter)}
                  >
                    <option value="all">All</option>
                    <option value="limited">Limited</option>
                    <option value="normal">Normal</option>
                  </select>
                  <span style={s.selectArrow}>⇅</span>
                </div>
              </div>

              <div style={s.iconButtonsGroup}>
                <button style={s.iconBtn} onClick={() => alert('Вид изменен (Grid)')} title="Grid view">
                  <CubesIcon />
                </button>
                <button
                  style={{ ...s.iconBtn, opacity: cart.size > 0 ? 1 : 0.4 }}
                  onClick={handleBulkSend}
                  disabled={cart.size === 0}
                  title="Отправить выбранные"
                >
                  <ShareIcon />
                </button>
                <button style={s.iconBtn} onClick={() => setShowSearch(prev => !prev)} title="Search and sorting">
                  <ChevronDownIcon />
                </button>
              </div>
            </div>

            {/* ── Selection Progress & Cart Status Bar ── */}
            <div style={s.cartStatusBar}>
              <div style={s.cartStatusLeft}>
                <span style={{ fontSize: '15px' }}>🛒</span>
                <div style={s.selectionIndicator}>
                  <div style={{ ...s.selectionCircle, background: cart.size > 0 ? '#0098ea' : 'transparent' }} />
                </div>
              </div>
              <div style={s.cartLine} />
              <span style={s.cartCountNum}>{cart.size}</span>
            </div>

            {/* ── Conditional Search & Sort Bar ── */}
            {showSearch && (
              <div style={s.searchRow}>
                <div style={s.searchWrap}>
                  <span style={s.searchIcon}>🔍</span>
                  <input
                    style={s.searchInput}
                    placeholder="Search gifts..."
                    value={search}
                    onChange={e => setSearch(e.target.value)}
                  />
                  {search && (
                    <button style={s.searchClear} onClick={() => setSearch('')}>✕</button>
                  )}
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
            )}

            {/* ── Gift Grid ── */}
            {filtered.length === 0 ? (
              <div style={s.empty}>
                <div style={s.emptyIcon}>🎁</div>
                <p style={s.emptyText}>
                  {search ? 'Ничего не найдено' : (
                    <>
                      Нет активных подарков. Чтобы выставить подарок на продажу, отправьте его релееру{' '}
                      <a href="https://t.me/HolieRelayer" target="_blank" rel="noreferrer" style={{ color: '#3e7bfa', fontWeight: 600 }}>
                        @HolieRelayer
                      </a>{' '}
                      в Telegram — после этого он появится в вашем профиле.
                    </>
                  )}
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
                    onSend={handleSend}
                    onClick={() => router.push(`/gift/${gift.id}`)}
                  />
                ))}
              </div>
            )}
          </div>
        )}

        {/* 2. MARKETPLACE TAB */}
        {activeTab === 'market' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>P2P Маркетплейс</h2>
            {loadingMarket ? (
              <div style={s.center}><div style={s.spinner} /></div>
            ) : marketListings.length === 0 ? (
              <div style={s.empty}>
                <div style={s.emptyIcon}>🛒</div>
                <p style={s.emptyText}>Нет активных предложений о продаже.</p>
              </div>
            ) : (
              <div style={s.grid}>
                {marketListings.map(listing => {
                  const bg = cardColor(listing.gift_id);
                  return (
                    <div key={listing.listing_id} style={{ ...s.listingCard, background: '#151c27' }}>
                      <div style={{ ...s.listingImageWrapper, background: bg }}>
                        {listing.telegram_gift_id ? (
                          <img 
                            src={`https://api.changes.tg/original/${listing.telegram_gift_id}.png?size=128`} 
                            alt={listing.sticker_emoji || '🎁'} 
                            style={s.stickerImg}
                            onError={(e) => {
                              (e.target as HTMLElement).style.display = 'none';
                              const sibling = (e.target as HTMLElement).nextElementSibling as HTMLElement;
                              if (sibling) sibling.style.display = 'block';
                            }}
                          />
                        ) : null}
                        <span style={{ ...s.listingEmoji, display: listing.telegram_gift_id ? 'none' : 'block' }}>{listing.sticker_emoji || '🎁'}</span>
                      </div>
                      <div style={s.listingDetails}>
                        <div style={s.listingTextRow}>
                          <span style={s.listingTitle}>{listing.title || 'Подарок'}</span>
                          <span style={s.listingSeller}>продавец: @{listing.seller_username || 'user'}</span>
                        </div>
                        <button style={s.buyBtn} onClick={() => handleBuyListing(listing.listing_id, listing.price_ton)}>
                          <span>Купить за {listing.price_ton}</span>
                          <TonIcon color="#fff" size={12} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* 3. AUCTIONS TAB */}
        {activeTab === 'auctions' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>P2P Аукционы</h2>
            {loadingAuctions ? (
              <div style={s.center}><div style={s.spinner} /></div>
            ) : auctions.length === 0 ? (
              <div style={s.empty}>
                <div style={s.emptyIcon}>⏳</div>
                <p style={s.emptyText}>Нет активных аукционов.</p>
              </div>
            ) : (
              <div style={s.auctionsList}>
                {auctions.map(auc => {
                  const bg = cardColor(auc.gift_id);
                  const timeLeft = Math.max(0, auc.expires_at - Math.floor(Date.now() / 1000));
                  const isExpired = timeLeft <= 0;

                  return (
                    <div key={auc.auction_id} style={s.auctionCard}>
                      <div style={{ ...s.auctionImgCol, background: bg }}>
                        {auc.telegram_gift_id ? (
                          <img 
                            src={`https://api.changes.tg/original/${auc.telegram_gift_id}.png?size=128`} 
                            alt={auc.sticker_emoji || '🎁'} 
                            style={s.stickerImg}
                            onError={(e) => {
                              (e.target as HTMLElement).style.display = 'none';
                              const sibling = (e.target as HTMLElement).nextElementSibling as HTMLElement;
                              if (sibling) sibling.style.display = 'block';
                            }}
                          />
                        ) : null}
                        <span style={{ ...s.auctionEmoji, display: auc.telegram_gift_id ? 'none' : 'block' }}>{auc.sticker_emoji || '🎁'}</span>
                      </div>
                      <div style={s.auctionDetailCol}>
                        <div style={s.aucHeaderRow}>
                          <span style={s.aucTitle}>{auc.title || 'Подарок'}</span>
                          <span style={s.aucTime}>
                            {isExpired ? '⏳ Завершен' : `⏳ ${Math.floor(timeLeft / 3600)}ч ${Math.floor((timeLeft % 3600) / 60)}м`}
                          </span>
                        </div>
                        <div style={s.aucBidsRow}>
                          <span style={s.aucBidLabel}>Мин. ставка: {auc.min_bid_ton} TON</span>
                          <span style={s.aucBidLabel}>Текущая: <b style={{ color: '#0098ea' }}>{auc.highest_bid_ton || 'нет'} TON</b></span>
                        </div>
                        <p style={s.aucSeller}>Продавец: @{auc.seller_username} | Лидер: @{auc.bidder_username || 'нет'}</p>

                        {!isExpired ? (
                          <div style={s.bidActionGroup}>
                            <input
                              type="number"
                              step="0.1"
                              placeholder="Ставка TON"
                              style={s.bidInput}
                              value={bidAmounts[auc.auction_id] || ''}
                              onChange={e => setBidAmounts(prev => ({ ...prev, [auc.auction_id]: e.target.value }))}
                            />
                            <button style={s.bidBtn} onClick={() => handlePlaceBid(auc.auction_id)}>
                              Поставить
                            </button>
                          </div>
                        ) : (
                          <button style={s.completeAucBtn} onClick={() => handleCompleteAuction(auc.auction_id)}>
                            Завершить аукцион и забрать
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* 4. TRANSACTIONS TAB */}
        {activeTab === 'transactions' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>История транзакций</h2>
            {loadingTxs ? (
              <div style={s.center}><div style={s.spinner} /></div>
            ) : transactions.length === 0 ? (
              <div style={s.empty}>
                <div style={s.emptyIcon}>📊</div>
                <p style={s.emptyText}>Транзакции не найдены.</p>
              </div>
            ) : (
              <div style={s.txList}>
                {transactions.map((tx: any) => (
                  <div key={tx.id} style={s.txCard}>
                    <div style={s.txIconCol}>
                      {tx.type === 'gift_received' && <span style={{ fontSize: '20px' }}>📥</span>}
                      {tx.type === 'gift_sent' && <span style={{ fontSize: '20px' }}>📤</span>}
                      {tx.type === 'gift_bought' && <span style={{ fontSize: '20px' }}>🛒</span>}
                      {tx.type === 'gift_sold' && <span style={{ fontSize: '20px' }}>💰</span>}
                      {tx.type.startsWith('auction') && <span style={{ fontSize: '20px' }}>⏳</span>}
                    </div>
                    <div style={s.txDetailCol}>
                      <span style={s.txType}>{tx.type.replace(/_/g, ' ').toUpperCase()}</span>
                      <span style={s.txDate}>{new Date(tx.created_at * 1000).toLocaleString('ru-RU')}</span>
                    </div>
                    <div style={s.txAmountCol}>
                      <span style={{
                        ...s.txAmount,
                        color: tx.amount.startsWith('-') ? '#f05252' : '#3ec97a'
                      }}>
                        {tx.amount} TON
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 5. PROFILE TAB */}
        {activeTab === 'profile' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>Мой профиль</h2>

            <div style={s.relayerHint}>
              💡 Чтобы подарок появился у вас в профиле и стал доступен для продажи на маркете,
              отправьте его релееру{' '}
              <a href="https://t.me/HolieRelayer" target="_blank" rel="noreferrer" style={{ color: '#3e7bfa', fontWeight: 600 }}>
                @HolieRelayer
              </a>{' '}
              в Telegram.
            </div>

            <div style={s.profileCard}>
              <div style={s.profileAvatarLarge}>🤖</div>
              <h3 style={s.profileName}>{user?.first_name || 'Пользователь'}</h3>
              <p style={s.profileUsername}>@{user?.username || 'username'}</p>
              
              <div style={s.profileStatsGrid}>
                <div style={s.profileStatItem}>
                  <span style={s.profileStatLabel}>Баланс</span>
                  <span style={s.profileStatVal}>{parseFloat(user?.balance_ton || '0').toFixed(3)} TON</span>
                </div>
                <div style={s.profileStatItem}>
                  <span style={s.profileStatLabel}>Всего подарков</span>
                  <span style={s.profileStatVal}>{gifts.length}</span>
                </div>
              </div>

              <div style={s.walletContainer}>
                <span style={s.walletLabel}>TON App Balance:</span>
                <div style={{ fontSize: '15px', fontWeight: 'bold', color: '#fff', marginBottom: '8px' }}>
                  {parseFloat(user?.balance_ton || '0').toFixed(3)} TON
                </div>

                <span style={{ ...s.walletLabel, marginTop: '8px', display: 'block' }}>Derived On-chain Wallet:</span>
                <code style={{ ...s.walletAddr, wordBreak: 'break-all', display: 'block', padding: '6px', background: '#10141d', borderRadius: '6px', fontSize: '11px', color: '#0098ea', margin: '4px 0' }}>
                  {user?.onchain_wallet_address || 'Не сгенерирован'}
                </code>
                
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '8px' }}>
                  <span style={s.walletLabel}>On-chain Wallet Balance:</span>
                  <span style={{ fontWeight: 'bold', color: '#3ec97a', fontSize: '14px' }}>
                    {parseFloat(user?.onchain_balance_ton || '10.0').toFixed(2)} TON
                  </span>
                </div>

              </div>

              <div style={s.creditContainer}>
                <span style={s.creditText}>
                  powered by{' '}
                  <a href="https://api.changes.tg" target="_blank" rel="noreferrer" style={s.creditLink}>
                    @GiftChanges
                  </a>
                </span>
              </div>

              {/* Admin Kill Switch (if admin) */}
              {user?.is_admin && (
                <div style={s.killSwitchContainer}>
                  <div style={s.killSwitchTextCol}>
                    <h4 style={s.killSwitchTitle}>Аварийный стоп (Kill Switch)</h4>
                    <p style={s.killSwitchDesc}>Блокирует операции маркетплейса и релея.</p>
                  </div>
                  <button
                    style={{
                      ...s.killSwitchBtn,
                      background: emergencyStop ? '#f05252' : '#3ec97a'
                    }}
                    onClick={toggleEmergencyStop}
                  >
                    {emergencyStop ? 'Включен' : 'Выключен'}
                  </button>
                </div>
              )}
            </div>

            {/* My On-chain Inventory */}
            <div style={{ marginTop: '24px', paddingBottom: '30px' }}>
              <h3 style={{ fontSize: '16px', fontWeight: 'bold', marginBottom: '12px', color: '#fff' }}>
                Мой инвентарь ончейн подарков
              </h3>
              
              {loadingInventory ? (
                <div style={s.center}><div style={s.spinner} /></div>
              ) : myOnchainInventory.length === 0 ? (
                <div style={s.empty}>
                  <div style={s.emptyIcon}>📦</div>
                  <p style={s.emptyText}>В вашем ончейн-кошельке нет подарков.</p>
                </div>
              ) : (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '12px' }}>
                  {myOnchainInventory.map((item: any) => {
                    const activeListing = marketListings.find(ml => ml.gift_id === item.id && ml.status !== 'sold');
                    return (
                      <div key={item.id} style={{
                        background: '#151c27',
                        border: '1px solid rgba(255,255,255,0.06)',
                        borderRadius: '16px',
                        padding: '12px',
                        display: 'flex',
                        flexDirection: 'column',
                        justifyContent: 'space-between',
                        gap: '8px'
                      }}>
                        {item.image ? (
                          <img src={item.image} alt={item.name} style={{ width: '100%', height: '100px', objectFit: 'contain', borderRadius: '8px' }} />
                        ) : (
                          <div style={{ width: '100%', height: '100px', background: '#10141d', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '28px' }}>🍦</div>
                        )}
                        <div>
                          <h4 style={{ fontSize: '13px', fontWeight: 'bold', color: '#fff', margin: '2px 0' }}>{item.name}</h4>
                          <span style={{ fontSize: '9px', color: '#7e8b9b', wordBreak: 'break-all' }}>{item.address.substring(0, 10)}...</span>
                        </div>
                        
                        <div style={{ marginTop: 'auto', paddingTop: '6px', borderTop: '1px solid rgba(255,255,255,0.04)' }}>
                          {activeListing ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                              <span style={{ fontSize: '11px', color: '#f59e0b', fontWeight: 'bold', textAlign: 'center' }}>
                                Выставлен за {activeListing.price_ton} TON
                              </span>
                              {activeListing.status === 'active' ? (
                                <span style={{ fontSize: '10px', color: '#3ec97a', textAlign: 'center', fontWeight: 'bold' }}>Активен в продаже</span>
                              ) : (
                                <button
                                  onClick={() => handleTransferToEscrow(activeListing.id)}
                                  style={{
                                    background: '#f59e0b',
                                    color: '#fff',
                                    border: 'none',
                                    borderRadius: '6px',
                                    padding: '6px',
                                    fontSize: '10px',
                                    fontWeight: 'bold',
                                    cursor: 'pointer',
                                    width: '100%'
                                  }}
                                >
                                  Передать в эскроу
                                </button>
                              )}
                            </div>
                          ) : (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                              <input
                                type="text"
                                placeholder="Цена в TON"
                                value={onchainPricesProfile[item.id] || ''}
                                onChange={e => setOnchainPricesProfile(prev => ({ ...prev, [item.id]: e.target.value }))}
                                style={{
                                  background: '#10141d',
                                  border: '1px solid rgba(255,255,255,0.08)',
                                  borderRadius: '6px',
                                  padding: '4px',
                                  color: '#fff',
                                  fontSize: '11px',
                                  width: '100%',
                                  boxSizing: 'border-box'
                                }}
                              />
                              <button
                                onClick={() => handleListFromProfile(item.id, item.address)}
                                style={{
                                  background: '#0098ea',
                                  color: '#fff',
                                  border: 'none',
                                  borderRadius: '6px',
                                  padding: '6px',
                                  fontSize: '11px',
                                  fontWeight: 'bold',
                                  cursor: 'pointer',
                                  width: '100%'
                                }}
                              >
                                Выставить на продажу
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

          </div>
        )}

        {/* 6. ESCROW TAB (Disabled for now)
        activeTab === 'escrow' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>Escrow Каналов</h2>
            <p style={{ color: '#94a3b8', fontSize: '12px', marginBottom: '20px', textAlign: 'center', lineHeight: 1.4 }}>
              Продавайте свои Telegram-каналы безопасно через нашего гарант-бота. 
              Добавьте юзербота в ваш канал как администратора с правом приглашать и назначать админов (право promote), затем выставьте его на продажу.
            </p>

            <form onSubmit={handleCreateEscrow} style={s.escrowForm}>
              <h3 style={{ fontSize: '14px', fontWeight: 'bold', marginBottom: '12px', color: '#fff' }}>
                Выставить канал на продажу
              </h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <input
                  type="text"
                  placeholder="Юзернейм канала (например, @my_channel)"
                  value={newChannelUsername}
                  onChange={e => setNewChannelUsername(e.target.value)}
                  style={s.formInput}
                />
                <input
                  type="text"
                  placeholder="Цена в TON"
                  value={newChannelPrice}
                  onChange={e => setNewChannelPrice(e.target.value)}
                  style={s.formInput}
                />
                <button
                  type="submit"
                  disabled={creatingEscrow}
                  style={s.formBtn}
                >
                  {creatingEscrow ? 'Проверка прав и добавление...' : 'Выставить на продажу'}
                </button>
              </div>
            </form>

            {userTrades.length > 0 && (
              <div style={{ marginTop: '20px' }}>
                <h3 style={{ fontSize: '14px', fontWeight: 'bold', marginBottom: '10px', color: '#fff' }}>
                  Мои сделки
                </h3>
                <div style={s.txList}>
                  {userTrades.map((t: any) => (
                    <div key={t.id} style={s.txCard}>
                      <div style={s.txIconCol}>
                        <span style={{ fontSize: '18px' }}>📢</span>
                      </div>
                      <div style={s.txDetailCol}>
                        <span style={s.txType}>{t.channel_username}</span>
                        <span style={s.txDate}>
                          Роль: {t.seller_id === user?.id ? 'Продавец' : 'Покупатель'} | Статус:{' '}
                          <span style={{
                            color: t.status === 'completed' ? '#3ec97a' : 
                                   t.status === 'processing' ? '#f59e0b' : 
                                   t.status === 'pending' ? '#3b82f6' : '#94a3b8',
                            fontWeight: 'bold'
                          }}>
                            {t.status.toUpperCase()}
                          </span>
                        </span>
                      </div>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '4px' }}>
                        <span style={s.txAmount}>{t.price_ton} TON</span>
                        {(t.status === 'pending' || (t.status === 'processing' && user?.is_admin)) && (
                          <button
                            onClick={() => handleCancelEscrow(t.id)}
                            style={{
                              background: '#ef4444',
                              color: '#fff',
                              border: 'none',
                              borderRadius: '4px',
                              padding: '2px 8px',
                              fontSize: '11px',
                              cursor: 'pointer'
                            }}
                          >
                            Отмена
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div style={{ marginTop: '20px' }}>
              <h3 style={{ fontSize: '14px', fontWeight: 'bold', marginBottom: '10px', color: '#fff' }}>
                Каналы в продаже
              </h3>
              {loadingEscrow ? (
                <div style={s.center}><div style={s.spinner} /></div>
              ) : escrows.length === 0 || escrows.every(t => t.seller_id === user?.id) ? (
                <div style={s.empty}>
                  <div style={s.emptyIcon}>📢</div>
                  <p style={s.emptyText}>Нет доступных каналов для покупки.</p>
                </div>
              ) : (
                <div style={s.txList}>
                  {escrows.map((t: any) => {
                    if (t.seller_id === user?.id) return null;
                    return (
                      <div key={t.id} style={s.txCard}>
                        <div style={s.txIconCol}>
                          <span style={{ fontSize: '18px' }}>🌐</span>
                        </div>
                        <div style={s.txDetailCol}>
                          <span style={s.txType}>{t.channel_username}</span>
                          <span style={s.txDate}>Статус: {t.status.toUpperCase()}</span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                          <span style={s.txAmount}>{t.price_ton} TON</span>
                          <button
                            onClick={() => handleBuyEscrow(t.id)}
                            style={{
                              background: '#3ec97a',
                              color: '#fff',
                              border: 'none',
                              borderRadius: '6px',
                              padding: '6px 12px',
                              fontWeight: 'bold',
                              fontSize: '12px',
                              cursor: 'pointer'
                            }}
                          >
                            Купить
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

          </div>
        )
        */}

        {/* 7. ON-CHAIN GIFTS TAB */}
        {activeTab === 'onchain' && (
          <div style={s.tabContent}>
            <h2 style={s.tabTitle}>Ончейн-гифты (Collectibles)</h2>
            <p style={{ color: '#94a3b8', fontSize: '12px', marginBottom: '20px', textAlign: 'center', lineHeight: 1.4 }}>
              Для ончейн-торговли поддерживаются только экземпляры из проверенных коллекций TON.
              Оплата формируется как ton:// диплинк с memo, который откроется прямо в вашем кошельке.
            </p>

            {/* ── Collection filter chips/cards ── */}
            {onchainCollections.length > 0 && (
              <div style={{ display: 'flex', gap: '10px', overflowX: 'auto', paddingBottom: '12px', marginBottom: '8px' }}>
                <button
                  onClick={() => setSelectedCollection(null)}
                  style={{
                    flexShrink: 0,
                    background: selectedCollection === null ? 'rgba(0,152,234,0.18)' : '#151c27',
                    border: selectedCollection === null ? '1px solid #0098ea' : '1px solid rgba(255,255,255,0.06)',
                    borderRadius: '14px',
                    padding: '10px 14px',
                    color: selectedCollection === null ? '#0098ea' : '#9499b0',
                    fontSize: '12px',
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  Все коллекции
                </button>
                {onchainCollections.map((col: any) => (
                  <button
                    key={col.collection_address}
                    onClick={() => setSelectedCollection(col.collection_address)}
                    title={col.description || col.name}
                    style={{
                      flexShrink: 0,
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      background: selectedCollection === col.collection_address ? 'rgba(0,152,234,0.18)' : '#151c27',
                      border: selectedCollection === col.collection_address ? '1px solid #0098ea' : '1px solid rgba(255,255,255,0.06)',
                      borderRadius: '14px',
                      padding: '8px 14px 8px 8px',
                      cursor: 'pointer',
                      textAlign: 'left',
                    }}
                  >
                    {col.image ? (
                      <img src={col.image} alt={col.name} style={{ width: '32px', height: '32px', borderRadius: '8px', objectFit: 'cover' }} />
                    ) : (
                      <div style={{ width: '32px', height: '32px', borderRadius: '8px', background: '#10141d', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '16px' }}>🖼️</div>
                    )}
                    <div style={{ display: 'flex', flexDirection: 'column' }}>
                      <span style={{ fontSize: '12px', fontWeight: 700, color: selectedCollection === col.collection_address ? '#0098ea' : '#e8eaf0', whiteSpace: 'nowrap' }}>
                        {col.name || 'Коллекция'}
                      </span>
                      <span style={{ fontSize: '10px', color: '#7e8b9b' }}>
                        {col.active_listings > 0 ? `${col.active_listings} в продаже` : `${col.items_count || 0} экземпляров`}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}

            {selectedCollection && (() => {
              const col = onchainCollections.find((c: any) => c.collection_address === selectedCollection);
              return col?.description ? (
                <div style={{ ...s.relayerHint, marginBottom: '14px' }}>
                  <strong>{col.name}</strong>{col.description ? ` — ${col.description}` : ''}
                </div>
              ) : null;
            })()}

            {loadingOnchain ? (
              <div style={s.center}><div style={s.spinner} /></div>
            ) : onchainItems.length === 0 ? (
              <div style={s.empty}>
                <div style={s.emptyIcon}>🌐</div>
                <p style={s.emptyText}>Ончейн-подарки не найдены.</p>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: '12px', paddingBottom: '30px' }}>
                {onchainItems.map((item: any) => (
                  <div key={item.address} style={{
                    background: '#151c27',
                    border: '1px solid rgba(255,255,255,0.06)',
                    borderRadius: '16px',
                    padding: '12px',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    gap: '8px',
                  }}>
                    {item.image ? (
                      <img src={item.image} alt={item.name} style={{ width: '100%', height: '120px', objectFit: 'contain', borderRadius: '8px' }} />
                    ) : (
                      <div style={{ width: '100%', height: '120px', background: '#10141d', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '32px' }}>🍦</div>
                    )}
                    <div>
                      <h4 style={{ fontSize: '14px', fontWeight: 'bold', color: '#fff', margin: '4px 0 2px' }}>{item.name}</h4>
                      <p style={{ fontSize: '10px', color: '#7e8b9b', margin: 0 }}>
                        Экземпляр:
                      </p>
                      <code style={{ fontSize: '9px', wordBreak: 'break-all', display: 'block', background: '#10141d', padding: '4px', borderRadius: '4px', marginTop: '2px', color: '#e2e8f0' }}>
                        {item.address}
                      </code>
                      {item.collection_name && (
                        <span style={{ fontSize: '10px', background: 'rgba(0,152,234,0.1)', color: '#0098ea', borderRadius: '4px', padding: '2px 6px', display: 'inline-block', marginTop: '4px' }}>
                          {item.collection_name}
                        </span>
                      )}
                    </div>
                    
                    <div style={{ marginTop: 'auto', paddingTop: '8px', borderTop: '1px solid rgba(255,255,255,0.04)' }}>
                      {item.listing ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                          <span style={{ fontSize: '11px', color: '#3ec97a', fontWeight: 'bold', textAlign: 'center' }}>
                            В продаже: {item.listing.price_ton} TON
                          </span>
                          {item.listing.seller_id === user?.id ? (
                            <span style={{ fontSize: '10px', color: '#7e8b9b', fontStyle: 'italic', textAlign: 'center' }}>Ваше объявление</span>
                          ) : (
                            <>
                            <button
                              onClick={() => handleBuyViaWallet(item.listing.listing_id, item.listing.price_ton)}
                              style={{
                                background: '#3ec97a',
                                color: '#fff',
                                border: 'none',
                                borderRadius: '8px',
                                padding: '6px 10px',
                                fontSize: '12px',
                                fontWeight: 'bold',
                                cursor: 'pointer',
                                width: '100%',
                              }}
                            >
                              Купить с баланса
                            </button>
                            <button
                              onClick={() => handleBuyViaTon(item.listing.listing_id, item.listing.price_ton)}
                              style={{
                                background: 'transparent',
                                color: '#0098ea',
                                border: '1px solid rgba(0,152,234,0.4)',
                                borderRadius: '8px',
                                padding: '6px 10px',
                                fontSize: '11px',
                                fontWeight: 'bold',
                                cursor: 'pointer',
                                width: '100%',
                              }}
                            >
                              💎 Оплатить TON-кошельком
                            </button>
                            </>
                          )}
                        </div>
                      ) : item.owner_id ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', alignItems: 'center' }}>
                          <span style={{ fontSize: '10px', color: '#7e8b9b', fontStyle: 'italic' }}>
                            {item.owner_id === user?.id ? 'В вашем кошельке' : 'Занят другим кошельком'}
                          </span>
                        </div>
                      ) : (
                        <button
                          onClick={() => handleClaimOnchain(item)}
                          style={{
                            background: '#0098ea',
                            color: '#fff',
                            border: 'none',
                            borderRadius: '8px',
                            padding: '8px',
                            fontSize: '12px',
                            fontWeight: 'bold',
                            cursor: 'pointer',
                            width: '100%',
                          }}
                        >
                          Забрать в кошелек
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

      </div>

      {/* ── Mobile Navigation Menu Bar (Fixed Bottom) ── */}
      <div style={s.bottomNav}>
        <button
          style={{ ...s.navItem, ...(activeTab === 'gifts' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('gifts')}
        >
          <span style={{ fontSize: '18px' }}>🎁</span>
          <span>Подарки</span>
        </button>
        <button
          style={{ ...s.navItem, ...(activeTab === 'market' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('market')}
        >
          <span style={{ fontSize: '18px' }}>🛒</span>
          <span>Маркет</span>
        </button>
        <button
          style={{ ...s.navItem, ...(activeTab === 'auctions' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('auctions')}
        >
          <span style={{ fontSize: '18px' }}>⏳</span>
          <span>Аукционы</span>
        </button>
        <button
          style={{ ...s.navItem, ...(activeTab === 'onchain' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('onchain')}
        >
          <span style={{ fontSize: '18px' }}>🌐</span>
          <span>Ончейн</span>
        </button>
        <button
          style={{ ...s.navItem, ...(activeTab === 'transactions' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('transactions')}
        >
          <span style={{ fontSize: '18px' }}>📊</span>
          <span>История</span>
        </button>
        {/*
        <button
          style={{ ...s.navItem, ...(activeTab === 'escrow' ? s.navItemActive : {}) }}
          onClick={() => setActiveTab('escrow')}
        >
          <span style={{ fontSize: '18px' }}>📢</span>
          <span>Escrow</span>
        </button>
        */}
      </div>

    </div>
  );
}

// ── Icons ──

function TonIcon({ color = '#fff', size = 12 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ flexShrink: 0 }}>
      <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"
        stroke={color} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function CubesIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
      <path d="M12 2L2 7l10 5 10-5-10-5z" />
      <path d="M2 17l10 5 10-5" />
      <path d="M2 12l10 5 10-5" />
    </svg>
  );
}

function ShareIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="15 3 21 3 21 9" />
      <polyline points="9 21 3 21 3 15" />
      <line x1="21" y1="3" x2="14" y2="10" />
      <line x1="3" y1="21" x2="10" y2="14" />
    </svg>
  );
}

function ChevronDownIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="6 9 12 15 18 9" />
    </svg>
  );
}

// ── Styles ──

const s: Record<string, React.CSSProperties> = {
  page: {
    padding: '12px 12px 0',
    background: '#0b0e14',
    minHeight: '100vh',
    display: 'flex',
    flexDirection: 'column',
    position: 'relative',
  },
  center: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: '60vh',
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
  loadingText: { color: '#7e8b9b', fontSize: '14px' },
  errorIcon: { fontSize: '40px' },
  errorText: { color: '#f05252', fontSize: '14px', textAlign: 'center' },

  escrowForm: {
    background: '#151c27',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '16px',
    padding: '16px',
    marginBottom: '20px',
  },
  formInput: {
    background: '#10141d',
    border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: '8px',
    padding: '10px 12px',
    color: '#fff',
    fontSize: '14px',
    outline: 'none',
    width: '100%',
    boxSizing: 'border-box',
  },
  formBtn: {
    background: '#0098ea',
    color: '#fff',
    border: 'none',
    borderRadius: '8px',
    padding: '12px',
    fontWeight: '700',
    fontSize: '14px',
    cursor: 'pointer',
    width: '100%',
    textAlign: 'center' as const,
  },
  tabContent: {
    display: 'flex',
    flexDirection: 'column',
    gap: '12px',
  },
  tabTitle: {
    fontSize: '20px',
    fontWeight: '700',
    color: '#fff',
    margin: '8px 0',
  },

  // Web3 Top Bar
  web3TopBar: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    background: '#10141d',
    padding: '8px 12px',
    borderRadius: '14px',
    border: '1px solid rgba(255,255,255,0.04)',
  },
  web3Left: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
  },
  tonBadge: {
    display: 'flex',
    alignItems: 'center',
    gap: '6px',
    background: '#151b26',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '10px',
    padding: '6px 10px',
    cursor: 'pointer',
  },
  tonValue: {
    fontSize: '13px',
    fontWeight: '700',
    color: '#fff',
  },
  dropdownArrow: {
    fontSize: '8px',
    color: '#7e8b9b',
  },
  circleBtn: {
    width: '28px',
    height: '28px',
    borderRadius: '50%',
    background: '#0098ea',
    color: '#fff',
    border: 'none',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontWeight: '700',
    fontSize: '14px',
    cursor: 'pointer',
  },
  avatarCircle: {
    width: '28px',
    height: '28px',
    borderRadius: '50%',
    background: '#4ade80',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  connectBtn: {
    display: 'flex',
    alignItems: 'center',
    gap: '6px',
    background: '#0098ea',
    color: '#fff',
    border: 'none',
    borderRadius: '12px',
    padding: '6px 12px',
    fontWeight: '700',
    fontSize: '12px',
    cursor: 'pointer',
    boxShadow: '0 2px 8px rgba(0,152,234,0.3)',
  },

  // Control Row
  controlRow: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    background: '#10141d',
    padding: '8px 12px',
    borderRadius: '14px',
    border: '1px solid rgba(255,255,255,0.04)',
  },
  controlGroup: {
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
    flex: 1,
  },
  controlLabel: {
    fontSize: '10px',
    color: '#7e8b9b',
    fontWeight: '600',
    textTransform: 'uppercase',
    letterSpacing: '0.5px',
  },
  selectWrapper: {
    position: 'relative',
    display: 'flex',
    alignItems: 'center',
  },
  customSelect: {
    width: '100%',
    background: '#151b26',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '8px',
    color: '#fff',
    fontSize: '13px',
    fontWeight: '700',
    padding: '6px 20px 6px 8px',
    cursor: 'pointer',
    appearance: 'none',
    outline: 'none',
  },
  selectArrow: {
    position: 'absolute',
    right: '8px',
    pointerEvents: 'none',
    fontSize: '10px',
    color: '#7e8b9b',
  },
  iconButtonsGroup: {
    display: 'flex',
    alignItems: 'center',
    gap: '4px',
    background: '#151b26',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '10px',
    padding: '4px',
    alignSelf: 'flex-end',
    height: '32px',
  },
  iconBtn: {
    width: '26px',
    height: '26px',
    borderRadius: '6px',
    background: 'none',
    color: '#7e8b9b',
    border: 'none',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
  },

  // Cart Selection Status Bar
  cartStatusBar: {
    display: 'flex',
    alignItems: 'center',
    background: '#10141d',
    padding: '8px 14px',
    borderRadius: '10px',
    border: '1px solid rgba(255,255,255,0.03)',
  },
  cartStatusLeft: {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
  },
  selectionIndicator: {
    width: '18px',
    height: '18px',
    borderRadius: '50%',
    border: '1.5px solid #0098ea',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  selectionCircle: {
    width: '10px',
    height: '10px',
    borderRadius: '50%',
  },
  cartLine: {
    flex: 1,
    height: '1px',
    background: 'rgba(255,255,255,0.06)',
    margin: '0 12px',
  },
  cartCountNum: {
    fontSize: '13px',
    fontWeight: '700',
    color: '#fff',
  },

  // Search/Sort Row
  searchRow: {
    display: 'flex',
    gap: '8px',
    alignItems: 'center',
  },
  searchWrap: {
    flex: 1,
    display: 'flex',
    alignItems: 'center',
    background: '#10141d',
    borderRadius: '10px',
    border: '1px solid rgba(255,255,255,0.05)',
    padding: '0 10px',
  },
  searchIcon: { fontSize: '12px', marginRight: '6px', opacity: 0.5 },
  searchInput: {
    flex: 1,
    background: 'none',
    border: 'none',
    outline: 'none',
    color: '#fff',
    fontSize: '13px',
    padding: '6px 0',
  },
  searchClear: {
    background: 'none',
    border: 'none',
    color: '#7e8b9b',
    fontSize: '12px',
    cursor: 'pointer',
  },
  sortSelect: {
    background: '#10141d',
    border: '1px solid rgba(255,255,255,0.05)',
    borderRadius: '10px',
    color: '#7e8b9b',
    fontSize: '13px',
    padding: '6px 8px',
    cursor: 'pointer',
    outline: 'none',
  },

  // Grid
  grid: {
    display: 'grid',
    gridTemplateColumns: '1fr 1fr',
    gap: '12px',
  },

  // Empty State
  empty: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    padding: '80px 24px',
    gap: '12px',
  },
  emptyIcon: { fontSize: '48px' },
  emptyText: { color: '#7e8b9b', fontSize: '13px', textAlign: 'center', lineHeight: 1.5 },

  // Marketplace listings
  listingCard: {
    borderRadius: '16px',
    padding: '8px',
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
    border: '1px solid rgba(255,255,255,0.04)',
  },
  listingImageWrapper: {
    height: '110px',
    borderRadius: '12px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    border: '1px solid rgba(255,255,255,0.06)',
  },
  listingEmoji: {
    fontSize: '48px',
    filter: 'drop-shadow(0 4px 12px rgba(0,0,0,0.3))',
  },
  listingDetails: {
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
  },
  listingTextRow: {
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
    padding: '0 4px',
  },
  listingTitle: {
    fontSize: '13px',
    fontWeight: '700',
    color: '#fff',
  },
  listingSeller: {
    fontSize: '10px',
    color: '#7e8b9b',
  },
  buyBtn: {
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
    fontSize: '12px',
    cursor: 'pointer',
  },

  // Auctions styles
  auctionsList: {
    display: 'flex',
    flexDirection: 'column',
    gap: '10px',
  },
  auctionCard: {
    background: '#10141d',
    borderRadius: '16px',
    padding: '12px',
    display: 'flex',
    gap: '12px',
    border: '1px solid rgba(255,255,255,0.04)',
  },
  auctionImgCol: {
    width: '80px',
    height: '80px',
    borderRadius: '12px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
    border: '1px solid rgba(255,255,255,0.06)',
  },
  auctionEmoji: {
    fontSize: '36px',
    filter: 'drop-shadow(0 2px 8px rgba(0,0,0,0.3))',
  },
  auctionDetailCol: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    gap: '4px',
  },
  aucHeaderRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  aucTitle: {
    fontSize: '14px',
    fontWeight: '700',
    color: '#fff',
  },
  aucTime: {
    fontSize: '11px',
    color: '#f5a623',
    fontWeight: '600',
  },
  aucBidsRow: {
    display: 'flex',
    justifyContent: 'space-between',
    fontSize: '11px',
    color: '#7e8b9b',
  },
  aucBidLabel: {
    fontWeight: '500',
  },
  aucSeller: {
    fontSize: '10px',
    color: '#7e8b9b',
    borderBottom: '1px solid rgba(255,255,255,0.04)',
    paddingBottom: '4px',
    marginBottom: '4px',
  },
  bidActionGroup: {
    display: 'flex',
    gap: '6px',
  },
  bidInput: {
    width: '90px',
    background: '#151b26',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '8px',
    color: '#fff',
    padding: '6px 8px',
    fontSize: '12px',
    outline: 'none',
  },
  bidBtn: {
    background: '#0098ea',
    color: '#fff',
    border: 'none',
    borderRadius: '8px',
    padding: '6px 12px',
    fontSize: '12px',
    fontWeight: '700',
    cursor: 'pointer',
  },
  completeAucBtn: {
    width: '100%',
    background: '#3ec97a',
    color: '#fff',
    border: 'none',
    borderRadius: '8px',
    padding: '8px 0',
    fontSize: '12px',
    fontWeight: '700',
    cursor: 'pointer',
  },

  // Transactions list
  txList: {
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
  },
  txCard: {
    background: '#10141d',
    borderRadius: '12px',
    padding: '12px',
    display: 'flex',
    alignItems: 'center',
    border: '1px solid rgba(255,255,255,0.03)',
  },
  txIconCol: {
    marginRight: '12px',
  },
  txDetailCol: {
    display: 'flex',
    flexDirection: 'column',
    flex: 1,
    gap: '2px',
  },
  txType: {
    fontSize: '13px',
    fontWeight: '700',
    color: '#fff',
  },
  txDate: {
    fontSize: '11px',
    color: '#7e8b9b',
  },
  txAmountCol: {
    fontWeight: '700',
    fontSize: '14px',
  },
  txAmount: {
    letterSpacing: '0.3px',
  },

  // Profile styles
  profileCard: {
    background: '#10141d',
    borderRadius: '16px',
    padding: '24px',
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    border: '1px solid rgba(255,255,255,0.04)',
    gap: '12px',
  },
  profileAvatarLarge: {
    width: '72px',
    height: '72px',
    borderRadius: '50%',
    background: '#151b26',
    border: '1.5px solid #0098ea',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '36px',
  },
  profileName: {
    fontSize: '18px',
    fontWeight: '700',
    color: '#fff',
  },
  profileUsername: {
    fontSize: '13px',
    color: '#7e8b9b',
  },
  profileStatsGrid: {
    display: 'flex',
    width: '100%',
    justifyContent: 'space-around',
    borderTop: '1px solid rgba(255,255,255,0.05)',
    borderBottom: '1px solid rgba(255,255,255,0.05)',
    padding: '12px 0',
    margin: '8px 0',
  },
  profileStatItem: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    gap: '4px',
  },
  profileStatLabel: {
    fontSize: '10px',
    color: '#7e8b9b',
    textTransform: 'uppercase',
  },
  profileStatVal: {
    fontSize: '15px',
    fontWeight: '700',
    color: '#fff',
  },
  relayerHint: {
    background: 'rgba(62,123,250,0.1)',
    border: '1px solid rgba(62,123,250,0.25)',
    borderRadius: '12px',
    padding: '12px 14px',
    fontSize: '13px',
    lineHeight: 1.5,
    color: '#c2cbe0',
    marginBottom: '14px',
  },
  walletContainer: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    gap: '6px',
    background: '#151b26',
    borderRadius: '10px',
    padding: '10px',
    width: '100%',
  },
  walletLabel: {
    fontSize: '11px',
    color: '#7e8b9b',
  },
  walletAddr: {
    fontSize: '12px',
    color: '#0098ea',
    fontWeight: '600',
  },
  killSwitchContainer: {
    background: '#151b26',
    borderRadius: '12px',
    padding: '12px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    border: '1px solid rgba(255,255,255,0.03)',
    marginTop: '12px',
    width: '100%',
  },
  killSwitchTextCol: {
    display: 'flex',
    flexDirection: 'column',
    gap: '4px',
    flex: 1,
    marginRight: '12px',
  },
  killSwitchTitle: {
    fontSize: '12px',
    fontWeight: '700',
    color: '#fff',
  },
  killSwitchDesc: {
    fontSize: '10px',
    color: '#7e8b9b',
    lineHeight: 1.3,
  },
  killSwitchBtn: {
    border: 'none',
    color: '#fff',
    borderRadius: '8px',
    padding: '6px 10px',
    fontWeight: '700',
    fontSize: '11px',
    cursor: 'pointer',
  },

  // Bottom Nav bar (Mobile)
  bottomNav: {
    position: 'fixed',
    bottom: 0,
    left: 0,
    right: 0,
    background: '#10141d',
    borderTop: '1px solid rgba(255,255,255,0.06)',
    display: 'flex',
    justifyContent: 'space-around',
    padding: '8px 0 calc(8px + env(safe-area-inset-bottom))',
    zIndex: 100,
    backdropFilter: 'blur(10px)',
    WebkitBackdropFilter: 'blur(10px)',
  },
  navItem: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    gap: '4px',
    color: '#7e8b9b',
    background: 'none',
    border: 'none',
    cursor: 'pointer',
    fontSize: '10px',
    fontWeight: '600',
    width: '16%',
  },
  navItemActive: {
    color: '#0098ea',
  },
  stickerImg: {
    width: '60px',
    height: '60px',
    objectFit: 'contain' as const,
  },
  creditContainer: {
    marginTop: '24px',
    display: 'flex',
    justifyContent: 'center',
    alignItems: 'center',
    opacity: 0.6,
    fontSize: '11px',
  },
  creditText: {
    color: '#7e8b9b',
  },
  creditLink: {
    color: '#0098ea',
    textDecoration: 'none',
    fontWeight: 600,
    marginLeft: '4px',
  },
};
