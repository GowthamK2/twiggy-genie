import GroupOrderPanel from './GroupOrderPanel'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useVoice } from './voice'
import { api, ApiError, timedChat, streamOrderEvents } from './api'
import type { OrderStatusUpdate } from './api'
import {
  ArrowRight, ArrowUp, Archive, Check, ChevronDown, CircleCheck, Clock3,
  Leaf, LoaderCircle, LogOut, MapPin, Menu, Minus, Plus, ReceiptText,
  Settings2, ShieldCheck, ShoppingBag, Sparkles, Trash2, Truck,
  UtensilsCrossed, X, Mic, MicOff, Volume2, Square,
} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

import type {
  Address, Allergen, AuthResponse, Cart, Confirmation, Conversation, Diet,
  Execution, Message, Money, Order, Recommendation, Tracking, User,
} from './types'

const allergens: Allergen[] = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']
const dietNames: Record<Diet, string> = {
  veg: 'Vegetarian', nonveg: 'Non-vegetarian', egg: 'Eggetarian', jain: 'Jain',
}
const cities = [
  { name: 'Chennai', lat: 13.0827, lng: 80.2707 },
  { name: 'Bengaluru', lat: 12.9716, lng: 77.5946 },
  { name: 'Mumbai', lat: 19.076, lng: 72.8777 },
  { name: 'Delhi', lat: 28.6139, lng: 77.209 },
  { name: 'Hyderabad', lat: 17.385, lng: 78.4867 },
  { name: 'Pune', lat: 18.5204, lng: 73.8567 },
]
const rupees = (money: Money | null | undefined) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(money ?? 0))
const humanize = (value: string) => value.replaceAll('_', ' ')
const explain = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Please try again.'
const messageId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`

function Brand() {
  return <div className="brand">
    <div className="brand-mark"><UtensilsCrossed size={22} strokeWidth={2.2} /></div>
    <div><strong>Twiggy<span> Genie</span></strong><small>FOOD, MADE SIMPLE</small></div>
  </div>
}

function Preferences({
  diet, onDiet, selected, onSelected, budget, onBudget,
}: {
  diet: Diet; onDiet: (diet: Diet) => void
  selected: Allergen[]; onSelected: (items: Allergen[]) => void
  budget: string; onBudget: (budget: string) => void
}) {
  return <>
    <label className="field">Dietary preference
      <select value={diet} onChange={e => onDiet(e.target.value as Diet)}>
        {Object.entries(dietNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select>
    </label>
    <fieldset className="allergen-field">
      <legend>Allergens to exclude</legend>
      <div className="choices">
        {allergens.map(allergen => <label key={allergen} className={selected.includes(allergen) ? 'chip selected' : 'chip'}>
          <input type="checkbox" checked={selected.includes(allergen)}
            onChange={() => onSelected(selected.includes(allergen)
              ? selected.filter(item => item !== allergen) : [...selected, allergen])} />
          {selected.includes(allergen) && <Check size={12} />} {humanize(allergen)}
        </label>)}
      </div>
    </fieldset>
    <label className="field">Default order budget (₹)
      <input type="number" min="1" max="999999" step="0.01" placeholder="Optional" value={budget} onChange={e => onBudget(e.target.value)} />
    </label>
  </>
}

function AuthScreen({ onAuth }: { onAuth: (response: AuthResponse) => void }) {
  const [signup, setSignup] = useState(false)
  const [email, setEmail] = useState('')
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [diet, setDiet] = useState<Diet>('nonveg')
  const [selected, setSelected] = useState<Allergen[]>([])
  const [budget, setBudget] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = signup
        ? await api.signup({
          email, password, full_name: fullName, diet, allergens: selected,
          default_budget: budget ? Number(budget) : null,
        })
        : await api.login({ email, password })
      onAuth(result)
    } catch (err) { setError(explain(err)) }
    finally { setBusy(false) }
  }
  return <main className="auth-shell">
    <section className="auth-story">
      <Brand />
      <div className="auth-story-main">
        <div className="auth-icon"><Sparkles size={42} strokeWidth={1.5} /></div>
        <h1>Craving something?<br /><em>Just ask.</em></h1>
        <p>Find dishes that respect your tastes, your budget and your dietary restrictions. Review every order before it is placed.</p>
        <div className="example-prompt">“Something spicy under ₹300. Vegetarian, no peanuts.”</div>
        <div className="auth-benefits">
          <span><ShieldCheck size={18} /> Code-enforced safety checks</span>
          <span><ShoppingBag size={18} /> Verified live cart</span>
        </div>
      </div>
      <small className="auth-note">MCP-powered food ordering · simulated restaurants and delivery</small>
    </section>
    <section className="auth-main">
      <form className="auth-form" onSubmit={submit}>
        <div className="mobile-brand"><Brand /></div>
        <h2>{signup ? 'Create your account' : 'Welcome back'}</h2>
        <p className="muted">{signup ? 'Set your preferences and start exploring.' : 'Sign in to your Genie workspace.'}</p>
        {signup && <label className="field">Full name<input value={fullName} onChange={e => setFullName(e.target.value)} required autoComplete="name" maxLength={150} /></label>}
        <label className="field">Email address<input type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="email" placeholder="you@example.com" /></label>
        <label className="field">Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={signup ? 8 : 1} maxLength={128} required autoComplete={signup ? 'new-password' : 'current-password'} /></label>
        {signup && <Preferences diet={diet} onDiet={setDiet} selected={selected} onSelected={setSelected} budget={budget} onBudget={setBudget} />}
        {error && <div className="error-box" role="alert">{error}</div>}
        <button className="primary wide" disabled={busy}>{busy ? <LoaderCircle className="spin" size={19} /> : signup ? 'Create account' : 'Sign in'} {!busy && <ArrowRight size={18} />}</button>
        <div className="auth-switch">{signup ? 'Already registered?' : 'New to Genie?'} <button type="button" className="text-button" disabled={busy} onClick={() => { setSignup(!signup); setError('') }}>{signup ? 'Sign in' : 'Create an account'}</button></div>
      </form>
    </section>
  </main>
}

function ProfileDialog({ user, addresses, token, onClose, onUser, onAddress }: {
  user: User; addresses: Address[]; token: string; onClose: () => void
  onUser: (user: User) => void; onAddress: (addresses: Address[]) => void
}) {
  const [diet, setDiet] = useState(user.diet)
  const [selected, setSelected] = useState(user.allergens)
  const [budget, setBudget] = useState(user.default_budget == null ? '' : String(user.default_budget))
  const [city, setCity] = useState(addresses.find(item => item.is_default)?.city || 'Chennai')
  const initialCity = cities.find(item => item.name === city) ?? cities[0]
  const [lat, setLat] = useState(String(initialCity.lat))
  const [lng, setLng] = useState(String(initialCity.lng))
  const [label, setLabel] = useState('Home')
  const [addressLine, setAddressLine] = useState('')
  const [postal, setPostal] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function savePreferences(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(''); setNotice('')
    try {
      const saved = await api.saveProfile(token, { diet, allergens: selected, default_budget: budget ? Number(budget) : null })
      onUser(saved)
      setNotice('Preferences saved.')
    } catch (err) { setError(explain(err)) }
    finally { setBusy(false) }
  }
  async function saveAddress(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(''); setNotice('')
    try {
      await api.addAddress(token, {
        label, address_line: addressLine, city,
        postal_code: postal || null, lat: Number(lat), lng: Number(lng), is_default: true
      })
      onAddress(await api.addresses(token))
      setAddressLine('')
      setPostal('')
      setNotice('Default delivery address saved.')
    } catch (err) { setError(explain(err)) }
    finally { setBusy(false) }
  }
  function changeCity(value: string) {
    const preset = cities.find(item => item.name === value)
    setCity(value)
    if (preset) { setLat(String(preset.lat)); setLng(String(preset.lng)) }
  }
  return <div className="modal-backdrop" onClick={onClose}>
    <section className="modal" role="dialog" aria-modal="true" aria-label="Profile and delivery settings" onClick={e => e.stopPropagation()}>
      <div className="section-heading"><div><h2>Profile & delivery</h2><p className="muted">{user.email}</p></div><button className="icon-button" aria-label="Close settings" onClick={onClose}><X /></button></div>
      {error && <div className="error-box" role="alert">{error}</div>}
      {notice && <div className="success-box">{notice}</div>}
      <form className="settings-section" onSubmit={savePreferences}>
        <h3>Food preferences</h3>
        <Preferences diet={diet} onDiet={setDiet} selected={selected} onSelected={setSelected} budget={budget} onBudget={setBudget} />
        <button className="primary" disabled={busy}>Save preferences</button>
      </form>
      <form className="settings-section" onSubmit={saveAddress}>
        <h3>Delivery address</h3>
        {addresses.find(item => item.is_default) && <p className="muted">Current: {addresses.find(item => item.is_default)?.label}, {addresses.find(item => item.is_default)?.city}</p>}
        <label className="field">City<select value={city} onChange={e => changeCity(e.target.value)}>{cities.map(item => <option key={item.name}>{item.name}</option>)}</select></label>
        <div className="form-row">
          <label className="field">Label<input value={label} onChange={e => setLabel(e.target.value)} required maxLength={50} /></label>
          <label className="field">Postal code<input value={postal} onChange={e => setPostal(e.target.value)} placeholder="Optional" /></label>
        </div>
        <label className="field">Street / address<input value={addressLine} onChange={e => setAddressLine(e.target.value)} required placeholder="A simulated delivery address" /></label>
        <div className="form-row">
          <label className="field">Latitude<input required type="number" min="-90" max="90" step="any" value={lat} onChange={e => setLat(e.target.value)} /></label>
          <label className="field">Longitude<input required type="number" min="-180" max="180" step="any" value={lng} onChange={e => setLng(e.target.value)} /></label>
        </div>
        <p className="muted fine-print">The prefilled coordinates are approximate city centres for the simulation. Edit them for a more specific distance-based ETA.</p>
        <button className="primary" disabled={busy}>Save default address</button>
      </form>
    </section>
  </div>
}

const orderStages = ['placed', 'confirmed', 'preparing', 'out_for_delivery', 'delivered']
function OrdersPanel({ orders, selected, tracking, onSelect, onCancel, busy }: {
  orders: Order[]; selected: Order | null; tracking: Tracking | null
  onSelect: (order: Order) => void; onCancel: (id: string) => void; busy: boolean
}) {
  const status = tracking?.order_id === selected?.id ? tracking?.status : selected?.status
  const normalized = status === 'accepted' ? 'confirmed' : status
  const stage = orderStages.indexOf(normalized || '')
  return <section className="orders-view">
    <h2>Your orders</h2>
    <p className="muted">Track simulated delivery progress.</p>
    {orders.length === 0 && <div className="empty-state"><ReceiptText size={38} /><h3>Nothing ordered yet</h3><p>Place an order in chat to see it here.</p></div>}
    <div className="orders-grid">
      {orders.length > 0 && <div className="order-list">
        {orders.map(order => <button key={order.id} className={`order-list-item ${selected?.id === order.id ? 'active' : ''}`} onClick={() => onSelect(order)}>
          <strong>{order.items[0]?.dish_name ?? 'Food order'}</strong>
          <small>{new Date(order.created_at).toLocaleString()} · {rupees(order.total_amount)}</small>
          <span className="order-status">{humanize(order.status)}</span>
        </button>)}
      </div>}
      {selected && <article className="order-details">
        <div className="section-heading"><h3>{humanize(status ?? selected.status)}</h3><Truck size={24} /></div>
        <p className="muted fine-print">Order {selected.id}</p>
        {status === 'cancelled' ? <p className="error-box">This order was cancelled.</p> : <>
          <div className="tracking-timeline">
            {orderStages.map((step, index) => <div key={step} className={`tracking-step ${index <= stage ? 'done' : ''}`}>
              <span>{index <= stage ? <Check size={13} /> : index + 1}</span><strong>{step === 'confirmed' ? 'Accepted' : humanize(step)}</strong>
            </div>)}
          </div>
          {tracking && <p><Clock3 size={15} /> {tracking.remaining_minutes} minutes remaining (estimated)</p>}
        </>}
        {selected.items.map((item, i) => <div className="order-line" key={i}><span>{item.dish_name} × {item.quantity}</span><strong>{rupees(item.line_total)}</strong></div>)}
        <div className="order-line total"><span>Total</span><strong>{rupees(selected.total_amount)}</strong></div>
        {tracking?.cancellation_allowed && <button className="secondary danger" disabled={busy} onClick={() => onCancel(selected.id)}>Cancel order</button>}
        <p className="muted fine-print">Status refreshes automatically every 4 seconds.</p>
      </article>}
    </div>
  </section>
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('twiggy-token') || '')
  const [user, setUser] = useState<User | null>(null)
  const [addresses, setAddresses] = useState<Address[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [recommendations, setRecommendations] = useState<Recommendation[]>([])
  const [cart, setCart] = useState<Cart | null>(null)
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<Confirmation | null>(null)
  const [execution, setExecution] = useState<Execution | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [streamedReply, setStreamedReply] = useState('')
  const [liveTrace, setLiveTrace] = useState<Array<{
    tool_name: string
    success: boolean | null
    latency_ms?: number
  }>>([])
  const [operation, setOperation] = useState('')
  const [busy, setBusy] = useState(false)
  const [cartBusy, setCartBusy] = useState(false)
  const [error, setError] = useState('')
  const [view, setView] = useState<'chat' | 'orders'>('chat')
  const voice = useVoice(
    `${token}-${view}-${conversation?.id ?? ''}-${busy}`,
    text => setDraft(previous =>
      `${previous.trimEnd()} ${text}`.trim().slice(0, 4000)
    ),
  )
  const [settings, setSettings] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [mobileCart, setMobileCart] = useState(false)
  const [orders, setOrders] = useState<Order[]>([])
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [tracking, setTracking] = useState<Tracking | null>(null)
  const [orderUpdates, setOrderUpdates] = useState<OrderStatusUpdate[]>([])
  const [orderEventRevision, setOrderEventRevision] = useState(0)
  const orderStatusesRef = useRef(new Map<string, string>())
  const scrollRef = useRef<HTMLDivElement>(null)
  const sessionRef = useRef(token)

  function logout() {
    orderStatusesRef.current.clear()
    setOrderUpdates([])
    sessionRef.current = ''
    sessionStorage.removeItem('twiggy-token')
    setToken(''); setUser(null); setAddresses([]); setConversations([])
    setConversation(null); setMessages([]); setCart(null); setRecommendations([])
    setPending(null); setOrders([]); setSelectedOrder(null); setTracking(null)
    setExecution(null); setLiveTrace([]); setStreamedReply(''); setOperation(''); setDraft(''); setError(''); setView('chat')
    setSettings(false); setSidebarOpen(false); setMobileCart(false); setBusy(false); setCartBusy(false)
  }
  function acceptAuth(response: AuthResponse) {
    orderStatusesRef.current.clear()
    setOrderUpdates([])
    sessionRef.current = response.access_token
    sessionStorage.setItem('twiggy-token', response.access_token)
    setToken(response.access_token); setUser(response.user)
  }
  useEffect(() => {
    if (!token) return
    let active = true
    Promise.all([api.me(token), api.addresses(token), api.conversations(token), api.cart(token)])
      .then(([account, locations, chats, currentCart]) => {
        if (!active) return
        setUser(account); setAddresses(locations); setConversations(chats.items); setCart(currentCart)
        if (locations.length === 0) setSettings(true)
      })
      .catch(err => {
        if (!active) return
        if (err instanceof ApiError && err.status === 401) {
          sessionRef.current = ''; sessionStorage.removeItem('twiggy-token'); setToken(''); setUser(null)
        } else {
          setError(explain(err))
          // Keep an already-authenticated account usable if auxiliary APIs fail.
          api.me(token).then(account => { if (active) setUser(account) }).catch(() => {
            if (active) { sessionRef.current = ''; sessionStorage.removeItem('twiggy-token'); setToken('') }
          })
        }
      })
    return () => { active = false }
  }, [token])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, busy, recommendations, streamedReply, orderUpdates])

  useEffect(() => {
    if (!token) return

    const controller = new AbortController()
    let active = true
    let retryTimer: number | undefined

    function onSnapshot(snapshot: OrderStatusUpdate[]) {
      if (!active || sessionRef.current !== token) return

      const notifications: OrderStatusUpdate[] = []

      for (const update of snapshot) {
        const previous = orderStatusesRef.current.get(update.order_id)
        const terminal = update.status === 'delivered' || update.status === 'cancelled'

        if (previous !== update.status && (previous !== undefined || !terminal)) {
          notifications.push(update)
        }

        orderStatusesRef.current.set(update.order_id, update.status)
      }

      if (notifications.length > 0) {
        setOrderUpdates(previous => [...previous, ...notifications].slice(-10))
      }
    }

    async function connect() {
      try {
        const result = await streamOrderEvents(
          token, controller.signal, onSnapshot,
        )

        if (!active || controller.signal.aborted) return

        retryTimer = window.setTimeout(
          () => void connect(),
          result === 'idle' ? 20000 : 1500,
        )
      } catch (err) {
        if (!active || controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 401) return
        retryTimer = window.setTimeout(() => void connect(), 5000)
      }
    }

    void connect()

    return () => {
      active = false
      controller.abort()
      if (retryTimer !== undefined) window.clearTimeout(retryTimer)
    }
  }, [token, orderEventRevision])

  const trackedId = selectedOrder?.id
  useEffect(() => {
    if (!token || !trackedId || view !== 'orders') return
    let active = true
    const refresh = () => {
      api.track(token, trackedId).then(result => { if (active) setTracking(result) }).catch(err => {
        if (active) setError(explain(err))
      })
    }
    refresh()
    const timer = window.setInterval(refresh, 4000)
    return () => { active = false; window.clearInterval(timer) }
  }, [token, trackedId, view])

  function newChat() {
    setConversation(null); setMessages([]); setRecommendations([]); setPending(null)
    setExecution(null); setLiveTrace([]); setStreamedReply(''); setOperation(''); setDraft(''); setError('')
    setView('chat'); setSidebarOpen(false)
  }
  function upsertConversation(updated: Conversation) {
    setConversations(previous => [updated, ...previous.filter(item => item.id !== updated.id)])
  }
  async function openConversation(item: Conversation) {
    if (busy || cartBusy) return
    setBusy(true); setError(''); setSidebarOpen(false)
    try {
      const history = await api.history(token, item.id)
      if (sessionRef.current !== token) return
      setConversation(history.conversation)
      const restored: Message[] = []
      for (const record of [...history.messages].sort((a, b) => a.sequence - b.sequence)) {
        const payload = record.payload as {
          content?: unknown
          data?: { content?: unknown }
        } | null | undefined

        const content = payload?.content ?? payload?.data?.content
        if ((record.role === 'human' || record.role === 'ai') && typeof content === 'string') {
          restored.push({ id: record.id, role: record.role, text: content })
        }
      }
      setMessages(restored); setRecommendations([]); setPending(null); setExecution(null); setLiveTrace([]); setStreamedReply(''); setOperation(''); setView('chat')
    } catch (err) { setError(explain(err)) }
    finally { if (sessionRef.current === token) setBusy(false) }
  }
  async function archiveConversation(item: Conversation) {
    if (busy || cartBusy || !window.confirm('Archive this conversation?')) return
    try {
      await api.archive(token, item.id)
      if (sessionRef.current !== token) return
      setConversations(previous => previous.filter(chat => chat.id !== item.id))
      if (conversation?.id === item.id) newChat()
    } catch (err) { setError(explain(err)) }
  }
  async function sendMessage(input: string) {
    const text = input.trim()
    if (!text || !token || busy || cartBusy) return
    setBusy(true); setError(''); setDraft(''); setView('chat'); setRecommendations([])
    setExecution(null); setLiveTrace([]); setStreamedReply(''); setOperation('')
    const optimisticId = messageId()
    setMessages(previous => [...previous, { id: optimisticId, role: 'human', text }])

    try {
      const current = conversation ?? await api.createConversation(token, text.slice(0, 90))
      if (sessionRef.current !== token) return
      setConversation(current); upsertConversation(current)
      const { result, durationMs } = await timedChat(token, current, text, event => {
        if (sessionRef.current !== token) return

        if (event.type === 'message_delta') {
          setStreamedReply(previous => previous + event.text)
        } else if (event.type === 'tool_started') {
          setLiveTrace(previous => [
            ...previous,
            { tool_name: event.tool_name, success: null },
          ])
        } else if (event.type === 'tool_finished') {
          setLiveTrace(previous => previous.map((trace, index) =>
            index === previous.length - 1
              ? {
                  tool_name: event.tool_name,
                  success: event.success,
                  latency_ms: event.latency_ms,
                }
              : trace
          ))
        }
      })
      if (sessionRef.current !== token) return
      setConversation(result.conversation); upsertConversation(result.conversation)
      setMessages(previous => [...previous, { id: messageId(), role: 'ai', text: result.response }])
      setRecommendations(result.recommendations ?? [])
      setExecution(result.execution); setElapsed(durationMs)
      if (result.order) {
        setOperation('Order placed')
        setOrderEventRevision(value => value + 1)
        setOrders(previous => [result.order!, ...previous.filter(item => item.id !== result.order?.id)])
        setSelectedOrder(result.order); setTracking(null)
      } else if (result.checkout_preview) {
        setOperation('Checkout preview prepared')
      } else if (result.checkout_confirmation) {
        setOperation('Confirmation state returned')
      } else if (result.cart) {
        setOperation('Cart state returned')
      }
      if (result.checkout_preview && result.checkout_preview.status === 'pending') {
        setPending({
          confirmation_id: result.checkout_preview.confirmation_id,
          total_amount: result.checkout_preview.total_amount,
          status: result.checkout_preview.status,
          required_approvals: result.checkout_preview.required_approvals,
          approval_count: result.checkout_preview.approval_count,
        })
      } else if (result.checkout_confirmation?.status === 'pending' && result.checkout_confirmation.approval_count > 0 &&
        text.toLowerCase().trim().replace(/[.!]+$/, '') === 'yes') {
        setPending(result.checkout_confirmation)
      } else {
        setPending(null)
      }
      if (result.cart) setCart(result.cart)
      else api.cart(token).then(updated => { if (sessionRef.current === token) setCart(updated) }).catch(() => { /* The completed chat remains valid. */ })
    } catch (err) {
      if (sessionRef.current !== token) return
      setError(explain(err))
      setMessages(previous => previous.filter(message => message.id !== optimisticId))
      setDraft(text)
      // A stale conversation must be refreshed before another mutation.
      if (err instanceof ApiError && err.status === 409 && conversation) {
        try {
          const fresh = await api.history(token, conversation.id)
          if (sessionRef.current !== token) return
          setConversation(fresh.conversation)
          setPending(null)
        } catch { /* Preserve the original error. */ }
      }
    } finally { if (sessionRef.current === token) {
        setStreamedReply('')
        setBusy(false)
      } }
  }

  async function clearActiveCart() {
    if (busy || cartBusy || !cart?.cart_id) return

    if (!window.confirm(
      'Clear this cart and its order-specific restrictions? Your saved profile preferences will remain unchanged.'
    )) return

    setCartBusy(true)
    setError('')

    try {
      const updated = await api.clearCart(token)

      if (sessionRef.current !== token) return

      setCart(updated)
      setPending(null)
      setRecommendations([])
    } catch (err) {
      setError(explain(err))
    } finally {
      if (sessionRef.current === token) setCartBusy(false)
    }
  }

  async function changeQuantity(dishId: string, quantity: number) {
    if (busy || cartBusy) return
    setCartBusy(true); setError('')
    try {
      const updated = quantity < 1 ? await api.removeItem(token, dishId) : await api.setQuantity(token, dishId, quantity)
      if (sessionRef.current !== token) return
      setCart(updated); setPending(null)
    } catch (err) { setError(explain(err)) }
    finally { if (sessionRef.current === token) setCartBusy(false) }
  }
  async function openOrders() {
    setView('orders'); setSidebarOpen(false); setError('')
    try {
      const list = await api.orders(token)
      if (sessionRef.current !== token) return
      setOrders(list.items)
      setSelectedOrder(previous => (previous && list.items.find(item => item.id === previous.id)) || list.items[0] || null)
      setTracking(null)
    } catch (err) { setError(explain(err)) }
  }
  async function cancelOrder(id: string) {
    if (!window.confirm('Cancel this simulated order?')) return
    try {
      const updated = await api.cancel(token, id)
      if (sessionRef.current !== token) return
      setSelectedOrder(updated); setOrders(previous => previous.map(item => item.id === id ? updated : item)); setTracking(null)
    } catch (err) { setError(explain(err)) }
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    void sendMessage(draft)
  }

  if (!token) return <AuthScreen onAuth={acceptAuth} />
  if (!user) return <div className="session-check"><LoaderCircle className="spin" size={27} /><p>Loading your workspace…</p>{error && <p>{error}</p>}<button className="text-button" onClick={logout}>Sign out</button></div>

  const address = addresses.find(item => item.is_default)
  const city = address?.city ?? 'Chennai'
  const firstName = user.full_name.split(' ')[0]
  const activeChats = conversations.filter(item => item.status === 'active')
  const starters = [
    { icon: <Sparkles size={20} />, title: 'Find something spicy', text: `Find spicy food in ${city} under ₹300. Show five dishes.` },
    { icon: <Leaf size={20} />, title: 'Vegetarian choices', text: `Find vegetarian food in ${city} under ₹250.` },
    { icon: <Clock3 size={20} />, title: 'A quick delivery', text: `Find food in ${city} that can arrive within 30 minutes.` },
  ]
  return <div className="workspace">
    {sidebarOpen && <button className="mobile-scrim" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />}
    <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
      <Brand />
      <button className="new-chat" disabled={busy || cartBusy} onClick={newChat}><Plus size={20} /><span>New conversation</span></button>
      <nav className="workspace-nav">
        <button className={view === 'chat' ? 'active' : ''} onClick={() => { setView('chat'); setSidebarOpen(false) }}><Sparkles size={19} /> Genie chat</button>
        <button className={view === 'orders' ? 'active' : ''} onClick={() => void openOrders()}><ReceiptText size={19} /> My orders</button>
      </nav>
      <div className="sidebar-label">Recent conversations</div>
      <div className="history-list">
        {activeChats.length === 0 && <p>No conversations yet</p>}
        {activeChats.map(item => <div className={`history-row ${conversation?.id === item.id ? 'selected' : ''}`} key={item.id}>
          <button title={item.title} disabled={busy} className="history-title" onClick={() => void openConversation(item)}>{item.title}</button>
          <button className="archive-button" disabled={busy} aria-label={`Archive ${item.title}`} title="Archive" onClick={() => void archiveConversation(item)}><Archive size={14} /></button>
        </div>)}
      </div>
      <div className="sidebar-bottom">
        <div className="profile-summary">
          <div className="avatar">{firstName.slice(0, 1).toUpperCase()}</div>
          <div><strong>{user.full_name}</strong><small>{dietNames[user.diet]}</small></div>
          <button className="sidebar-icon" aria-label="Profile settings" onClick={() => setSettings(true)}><Settings2 size={18} /></button>
        </div>
        <button className="logout" disabled={busy || cartBusy} onClick={logout}><LogOut size={17} /> Sign out</button>
      </div>
    </aside>
    <main className="main-pane">
      <header className="topbar">
        <button className="icon-button mobile-menu" aria-label="Open sidebar" onClick={() => setSidebarOpen(true)}><Menu /></button>
        <div className="topbar-title"><strong>{view === 'chat' ? 'Genie assistant' : 'Order tracking'}</strong><small>Simulated food delivery</small></div>
        <div className="topbar-actions">
          <GroupOrderPanel
            key={token}
            token={token}
            city={address?.city}
            disabled={busy || cartBusy}
            onMerged={updated => {
              if (sessionRef.current !== token) return
              setCart(updated)
              setPending(null)
              setView('chat')
            }}
          />

          <button className="location-button" onClick={() => setSettings(true)}><MapPin size={17} /><span>{address ? address.city : 'Set delivery address'}</span><ChevronDown size={14} /></button>
          <button className="icon-button mobile-cart-button" aria-label="Show cart" onClick={() => setMobileCart(true)}><ShoppingBag size={20} />{(cart?.item_count ?? 0) > 0 && <span className="cart-dot">{cart?.item_count}</span>}</button>
        </div>
      </header>
      {error && <div className="workspace-error" role="alert"><span>{error}</span><button className="icon-button" aria-label="Dismiss error" onClick={() => setError('')}><X size={18} /></button></div>}
      {view === 'orders' ? <OrdersPanel orders={orders} selected={selectedOrder} tracking={tracking} busy={busy} onSelect={order => { setSelectedOrder(order); setTracking(null) }} onCancel={id => void cancelOrder(id)} /> : <>
        <div className="chat-scroll" ref={scrollRef}>
          <div className="chat-content">
            {messages.length === 0 && <div className="welcome">
              <div className="welcome-emblem"><Sparkles size={30} strokeWidth={1.7} /></div>
              <h1>Hey, {firstName}.<br /><span>What are you craving?</span></h1>
              <p>Tell me what sounds good. I'll find matching dishes, respect your preferences and help you check out.</p>
              <div className="preference-strip">
                <span><Leaf size={14} />{dietNames[user.diet]}</span>
                {user.default_budget !== null && <span>Budget {rupees(user.default_budget)}</span>}
                {user.allergens.length > 0 && <span><ShieldCheck size={14} />{user.allergens.length} allergen exclusion{user.allergens.length === 1 ? '' : 's'}</span>}
              </div>
              <div className="starter-grid">
                {starters.map(starter => <button className="starter-card" disabled={busy} key={starter.title} onClick={() => void sendMessage(starter.text)}>
                  <span className="starter-icon">{starter.icon}</span><strong>{starter.title}</strong><ArrowRight size={16} />
                </button>)}
              </div>
            </div>}
            {messages.map(message => <article key={message.id} className={`message ${message.role}`}>
              {message.role === 'ai' && <div className="message-icon"><Sparkles size={21} /></div>}
              <div className="message-body">
                <small className="message-author">{message.role === 'ai' ? 'Genie' : 'You'}</small>
                {message.role === 'human' ? <div className="human-text">{message.text}</div> : <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.text}</ReactMarkdown></div>}
                {message.role === 'ai' && voice.canSpeak && (
                  <button
                    type="button"
                    className="voice-control read-aloud"
                    disabled={voice.listening}
                    onClick={() => voice.toggleSpeaking(String(message.id), message.text)}
                  >
                    {voice.speakingId === String(message.id)
                      ? <><Square size={15} /> Stop speaking</>
                      : <><Volume2 size={15} /> Read aloud</>}
                  </button>
                )}
              </div>
            </article>)}
            {busy && streamedReply && <article className="message ai">
              <div className="message-icon"><Sparkles size={21} /></div>
              <div className="message-body">
                <small className="message-author">Genie</small>
                <div className="markdown">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamedReply}</ReactMarkdown>
                </div>
              </div>
            </article>}
            {busy && !streamedReply && <div className="thinking"><LoaderCircle className="spin" size={19} /><span>Genie is working...</span></div>}
            {orderUpdates.length > 0 && (
              <section className="order-live-updates" aria-live="polite" aria-label="Live order updates">
                <div className="order-live-heading">
                  <span><Truck size={18} /> Live order updates</span>
                  <button className="text-button" onClick={() => void openOrders()}>View orders</button>
                </div>
                {orderUpdates.map(update => (
                  <article
                    className={`order-live-card ${update.status}`}
                    key={`${update.order_id}-${update.status}`}
                  >
                    <div className="order-live-icon"><Truck size={19} /></div>
                    <div>
                      <strong>{update.title}</strong>
                      <p>{update.message}</p>
                      <small>Order {update.order_id.slice(0, 8)} ? {new Date(update.updated_at).toLocaleTimeString()}</small>
                    </div>
                  </article>
                ))}
              </section>
            )}
            {!busy && recommendations.length > 0 && <div className="recommendation-list">
              {recommendations.map(item => <div className="recommendation-card" key={item.dish_id}><div><strong>{item.name}</strong><small>{item.dish_id} · {rupees(item.price)}</small></div><button className="secondary small" disabled={cartBusy} onClick={() => void sendMessage(`Add ${item.dish_id} to my cart`)}><Plus size={14} /> Add</button></div>)}
            </div>}
            {!busy && pending && <div className="confirmation-card">
              <div><strong>{pending.approval_count > 0 ? 'Second confirmation required' : 'Review and confirm'}</strong><p>{rupees(pending.total_amount)} · {pending.approval_count}/{pending.required_approvals} approvals recorded</p></div>
              <button className="primary" disabled={cartBusy} onClick={() => void sendMessage('yes')}>Confirm order <ArrowRight size={16} /></button>
            </div>}
          </div>
        </div>
        {(execution || busy || liveTrace.length > 0) && <details className="activity" open={busy || liveTrace.length > 0}>
          <summary>
            <span>{busy ? <LoaderCircle className="spin" size={15} /> : <CircleCheck size={15} />} Agent activity</span>
            <span>{busy ? `${liveTrace.length} tool events` : execution ? `${execution.tool_call_count} tool calls - ${(elapsed / 1000).toFixed(1)}s` : 'Interrupted'}</span>
          </summary>
          <div className="activity-body">
            {busy && liveTrace.length === 0 && <span>Processing request...</span>}
            {liveTrace.map((trace, i) => <div className="trace" key={i}>
              <span>{trace.success === null ? 'Running' : trace.success ? 'Success' : 'Failed'} - {trace.tool_name}</span>
              <span>{trace.success === null ? 'Running...' : `${trace.latency_ms?.toFixed(0)}ms`}</span>
            </div>)}
            {execution && <span>Result: {humanize(execution.stop_reason)}</span>}
            {operation && <span>Backend: {operation}</span>}
          </div>
        </details>}
        <div className="composer-area">
          <form className="composer" onSubmit={submit}>
            <textarea value={draft} rows={2} maxLength={4000} onChange={e => setDraft(e.target.value)} placeholder="Ask Genie to find food, edit your cart, or order…" aria-label="Chat message"
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (!voice.listening) void sendMessage(draft) } }} />
            {voice.error && <p className="voice-error" role="status">{voice.error}</p>}
            {voice.listening && <p className="voice-listening" role="status">Listening... review the transcript before sending.</p>}
            <div className="composer-footer">
              <span>Catalogue data only. Review allergens and order totals.</span>
              <div className="voice-actions">
                <select
                  className="voice-language"
                  aria-label="Voice language"
                  value={voice.language}
                  disabled={voice.listening || Boolean(voice.speakingId)}
                  onChange={e => voice.setLanguage(e.target.value)}
                >
                  <option value="en-IN">English</option>
                  <option value="hi-IN">Hindi</option>
                  <option value="ta-IN">Tamil</option>
                </select>
                <button
                  type="button"
                  className={`voice-control mic-toggle ${voice.listening ? 'recording' : ''}`}
                  disabled={!voice.canListen || busy || cartBusy}
                  aria-label={voice.listening ? 'Stop listening' : 'Start voice input'}
                  title={voice.canListen ? 'Voice input' : 'Voice input unavailable in this browser'}
                  aria-pressed={voice.listening}
                  onClick={voice.toggleListening}
                >
                  {voice.listening ? <MicOff size={20} /> : <Mic size={20} />}
                </button>
                <button className="send-button" aria-label="Send message"
                  disabled={!draft.trim() || busy || cartBusy || voice.listening}>
                  {busy ? <LoaderCircle className="spin" size={20} /> : <ArrowUp size={21} />}
                </button>
              </div>
            </div>
          </form>
        </div>
      </>}
    </main>
    {mobileCart && <button className="mobile-scrim" aria-label="Close cart" onClick={() => setMobileCart(false)} />}
    <aside className={`cart-panel ${mobileCart ? 'open' : ''}`}>
      <div className="cart-header"><div><span className="cart-heading"><ShoppingBag size={22} /> Your cart</span><p>{cart?.item_count ?? 0} items</p></div><button className="icon-button cart-close" aria-label="Close cart" onClick={() => setMobileCart(false)}><X /></button></div>
      <div className="cart-content">
        {!cart?.items.length ? <div className="empty-state cart-empty"><div className="empty-icon"><ShoppingBag size={32} strokeWidth={1.5} /></div><h3>Your cart is empty</h3><p>Find something you love in chat, then add it here.</p></div> : cart.items.map(item => <article className="cart-item" key={item.dish_id}>
          <div className="cart-item-top"><div><strong>{item.dish_name}</strong><small>{item.restaurant_name}</small></div><strong>{rupees(item.line_total)}</strong></div>
          <div className="cart-item-bottom"><span className={`diet-dot ${item.veg_type === 'nonveg' ? 'nonveg' : ''}`}>{item.veg_type}</span>
            <div className="quantity"><button aria-label={`Decrease ${item.dish_name}`} disabled={busy || cartBusy} onClick={() => void changeQuantity(item.dish_id, item.quantity - 1)}><Minus size={15} /></button><span>{item.quantity}</span><button aria-label={`Increase ${item.dish_name}`} disabled={busy || cartBusy || item.quantity >= 99} onClick={() => void changeQuantity(item.dish_id, item.quantity + 1)}><Plus size={15} /></button></div>
            <button className="icon-button remove-button" aria-label={`Remove ${item.dish_name}`} disabled={busy || cartBusy} onClick={() => void changeQuantity(item.dish_id, 0)}><Trash2 size={17} /></button>
          </div>
        </article>)}
        {cart?.violations.filter(violation =>
          violation.code !== 'EMPTY_CART'
        ).map(violation => <div key={violation.code + violation.message} className="error-box">{violation.message}</div>)}
      </div>
      <div className="cart-bottom">
        {cart?.effective_max_total != null && <div className="budget-box"><div><span>Budget used</span><strong>{rupees(cart.total)} / {rupees(cart.effective_max_total)}</strong></div><div className="progress-track"><div style={{ width: `${Math.min(100, Number(cart.total) / Math.max(1, Number(cart.effective_max_total)) * 100)}%` }} /></div></div>}
        <div className="cost-row"><span>Subtotal</span><strong>{rupees(cart?.subtotal)}</strong></div>
        <div className="cost-row"><span>Delivery fee</span><strong>{rupees(cart?.delivery_fee)}</strong></div>
        <div className="cost-row grand-total"><span>Total</span><strong>{rupees(cart?.total)}</strong></div>
        {cart?.cart_id && (
          <button
            className="secondary wide"
            disabled={busy || cartBusy}
            onClick={() => void clearActiveCart()}
          >
            <Trash2 size={16} /> Clear cart
          </button>
        )}
        <button className="primary wide checkout-button" disabled={busy || cartBusy || !cart?.checkout_allowed || !cart.items.length} onClick={() => { setMobileCart(false); void sendMessage('Place my order') }}>Review checkout <ArrowRight size={18} /></button>
        <div className="safe-caption"><ShieldCheck size={16} /> Orders require explicit confirmation.</div>
      </div>
    </aside>
    {settings && <ProfileDialog user={user} addresses={addresses} token={token} onClose={() => setSettings(false)} onUser={setUser} onAddress={setAddresses} />}
  </div>
}

export default App
