import { useEffect, useRef, useState } from 'react'
import { Users, Link2, RefreshCw, ShoppingBag, X, Check } from 'lucide-react'
import { api, ApiError } from './api'
import type { GroupOrder } from './api'
import type { Cart } from './types'
import './group-order.css'

interface Props {
  token: string
  city?: string
  disabled: boolean
  onMerged: (cart: Cart) => void
}

function readInvitation(): string | null {
  const id = new URLSearchParams(window.location.hash.slice(1)).get('group')
  return id && /^[0-9a-f-]{36}$/i.test(id) ? id : null
}

const money = (value: string | number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
  }).format(Number(value))

export default function GroupOrderPanel({
  token, city, disabled, onMerged,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [groupId, setGroupId] = useState(readInvitation)
  const [open, setOpen] = useState(() => Boolean(readInvitation()))
  const [group, setGroup] = useState<GroupOrder | null>(null)
  const [loading, setLoading] = useState(() => Boolean(readInvitation()))
  const [needsJoin, setNeedsJoin] = useState(false)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  useEffect(() => {
    function handleHash() {
      const id = readInvitation()
      if (!id) return

      setGroupId(id)
      setGroup(null)
      setNeedsJoin(false)
      setError('')
      setLoading(true)
      setOpen(true)
    }

    window.addEventListener('hashchange', handleHash)
    return () => window.removeEventListener('hashchange', handleHash)
  }, [])

  useEffect(() => {
    if (!open || !groupId) return
    let active = true

    api.getGroup(token, groupId)
      .then(result => {
        if (!active) return

        setGroup(previous =>
          previous?.group_id === result.group_id &&
          previous.version > result.version
            ? previous
            : result,
        )
        setNeedsJoin(false)
      })
      .catch(err => {
        if (!active) return

        if (err instanceof ApiError && err.status === 404) {
          setNeedsJoin(true)
          setGroup(null)
        } else {
          setError(err instanceof Error ? err.message : 'Unable to load group')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => { active = false }
  }, [open, groupId, token])

  function remember(result: GroupOrder) {
    setGroup(result)
    setGroupId(result.group_id)
    setNeedsJoin(false)

    window.history.replaceState(
      null,
      '',
      `${window.location.pathname}${window.location.search}#group=${result.group_id}`,
    )
  }

  function clearLocalGroup() {
    setGroup(null)
    setGroupId(null)
    setNeedsJoin(false)
    setNotice('')
    setError('')
    setLoading(false)

    window.history.replaceState(
      null,
      '',
      `${window.location.pathname}${window.location.search}`,
    )
  }

  async function perform(action: () => Promise<void>) {
    if (working || disabled) return

    setWorking(true)
    setError('')
    setNotice('')

    try {
      await action()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Group operation failed')
    } finally {
      setWorking(false)
    }
  }

  const invite = group
    ? `${window.location.origin}${window.location.pathname}#group=${group.group_id}`
    : ''

  const unavailable = working || loading || disabled

  return <>
    <button
      className="group-topbar-button"
      disabled={disabled}
      title="Group ordering"
      aria-label="Open group ordering"
      onClick={() => {
        if (groupId) setLoading(true)
        setOpen(true)
      }}
    >
      <Users size={18} />
      <span>Group order</span>
    </button>

    <dialog
      ref={dialogRef}
      className="group-dialog"
      aria-labelledby="group-dialog-title"
      onCancel={event => {
        event.preventDefault()
        if (!working) setOpen(false)
      }}
      onClose={() => setOpen(false)}
    >
      <div className="group-dialog-header">
        <div>
          <h2 id="group-dialog-title"><Users size={23} /> Group order</h2>
          <p>Choose together. Checkout with the host.</p>
        </div>
        <button
          className="group-close"
          aria-label="Close group ordering"
          disabled={working}
          onClick={() => setOpen(false)}
        ><X size={22} /></button>
      </div>

      {error && <div className="group-error" role="alert">{error}</div>}
      {notice && <div className="group-notice" role="status">{notice}</div>}
      {loading && <p className="group-muted">Loading shared group...</p>}

      {!loading && !group && !needsJoin && !groupId && <>
        <div className="group-welcome">
          <div className="group-emblem"><Users size={32} /></div>
          <h3>Eating with friends?</h3>
          <p>Create an invitation, let everyone share their food selections, then review the combined cart.</p>
          <p className="group-muted">
            {city ? `Delivery city: ${city}` : 'Set a delivery address first.'}
          </p>
        </div>
        <button
          className="group-primary"
          disabled={!city || unavailable}
          onClick={() => void perform(async () => {
            if (!city) return
            remember(await api.createGroup(token, city))
            setNotice('Group created. Share the invitation with your friends.')
          })}
        ><Users size={18} /> Create group</button>
      </>}

      {!loading && needsJoin && groupId && <>
        <div className="group-welcome">
          <div className="group-emblem"><Link2 size={30} /></div>
          <h3>You've been invited!</h3>
          <p>Join the group using your account and share your own cart when you're ready.</p>
        </div>
        <button
          className="group-primary"
          disabled={unavailable}
          onClick={() => void perform(async () => {
            remember(await api.joinGroup(token, groupId))
            setNotice('Joined successfully. Return to Genie to select your food.')
          })}
        >Join group</button>
        <button className="group-secondary" onClick={clearLocalGroup}>
          Cancel invitation
        </button>
      </>}

      {!loading && !group && groupId && !needsJoin && (
        <button className="group-secondary" onClick={clearLocalGroup}>
          Close unavailable invitation
        </button>
      )}

      {group && <>
        <div className="group-meta">
          <div>
            <strong>{group.city}</strong>
            <small>{group.members.length} of 10 members</small>
          </div>
          <span className={`group-status ${group.status}`}>
            {group.status === 'merged' ? 'Merged' :
              group.status === 'expired' ? 'Expired' : 'Open'}
          </span>
        </div>

        {group.status === 'open' && <>
          <label className="group-label" htmlFor="group-invitation">
            Shareable invitation
          </label>
          <div className="group-invite-row">
            <input
              id="group-invitation"
              value={invite}
              readOnly
              onFocus={event => event.currentTarget.select()}
            />
            <button
              className="group-secondary"
              disabled={unavailable}
              onClick={() => void perform(async () => {
                await navigator.clipboard.writeText(invite)
                setNotice('Invitation copied!')
              })}
            ><Link2 size={16} /> Copy</button>
          </div>

          <p className="group-muted">
            Expires {new Date(group.expires_at).toLocaleString('en-IN')}.
            Participants must sign in.
          </p>
        </>}

        <div className="group-members-title">
          <h3>Members & selections</h3>
          <button
            className="group-secondary"
            disabled={unavailable}
            onClick={() => void perform(async () => {
              remember(await api.getGroup(token, group.group_id))
              setNotice('Group refreshed.')
            })}
          ><RefreshCw size={15} /> Refresh</button>
        </div>

        <div className="group-members">
          {group.members.map((member, index) => (
            <article className="group-member" key={index}>
              <div className="group-member-heading">
                <span className="group-avatar">
                  {member.name.charAt(0).toUpperCase()}
                </span>
                <div className="group-member-name">
                  <strong>{member.name}{member.is_you ? ' (you)' : ''}</strong>
                  <small>{member.is_host ? 'Host' : 'Member'}</small>
                </div>
                <span className={member.shared ? 'group-ready' : 'group-muted'}>
                  {member.shared ? <><Check size={15} /> Shared</> : 'Not shared'}
                </span>
              </div>
              {member.items.map(item => (
                <div className="group-member-item" key={item.dish_id}>
                  <div>
                    {item.dish_name} ? {item.quantity}
                    <small>{item.restaurant_name}</small>
                  </div>
                  <strong>{money(item.line_total)}</strong>
                </div>
              ))}
              {member.shared && member.items.length === 0 &&
                <p className="group-muted">Empty selection.</p>}
              <div className="group-member-total">
                <span>Subtotal</span>
                <strong>{money(member.subtotal)}</strong>
              </div>
            </article>
          ))}
        </div>

        <div className="group-total">
          <span>Shared subtotal</span>
          <strong>{money(group.total)}</strong>
        </div>

        {group.status === 'open' && <>
          <p className="group-muted">
            Add dishes using Genie, then share your cart here.
            Share again whenever your selection changes.
          </p>
          <button
            className="group-primary"
            disabled={unavailable}
            onClick={() => void perform(async () => {
              remember(await api.shareGroupCart(token, group.group_id))
              setNotice('Your current cart has been shared.')
            })}
          ><ShoppingBag size={18} /> Share my cart</button>

          {group.is_host && <>
            <button
              className="group-secondary group-merge"
              disabled={!group.can_merge || unavailable}
              onClick={() => void perform(async () => {
                const result = await api.mergeGroup(
                  token, group.group_id, group.version,
                )

                remember(result.group)
                onMerged(result.cart)
                setNotice('Guest selections merged. Review your cart before checkout.')
              })}
            >Merge guest selections into my cart</button>

            <p className="group-muted">
              All members must share first. Refresh before merging.
              Your cart safety and budget restrictions still apply.
            </p>
          </>}
        </>}

        {group.status === 'merged' && (
          <div className="group-notice">
            {group.is_host
              ? 'Group merged into your cart. Review checkout when ready.'
              : 'The host has merged the shared selections. Your own cart is unchanged.'}
            {' '}No order has been placed by the group merge.
          </div>
        )}

        <button
          className="group-secondary"
          onClick={() => setOpen(false)}
          disabled={working}
        >Back to Genie</button>

        {group.status !== 'open' &&
          <button className="group-secondary" onClick={clearLocalGroup}>
            Start another group
          </button>}

        <p className="group-muted">
          Catalogue allergen information only. The shared subtotal
          excludes possible checkout charges.
        </p>
      </>}
    </dialog>
  </>
}
