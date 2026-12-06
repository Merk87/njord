import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { api, errorText } from '../../api/client'
import { Button, Card, ErrorText, Modal, SkeletonRows } from '../../components/ui'
import { isDemo } from '../../demo/mode'
import { useApi } from '../../lib/useApi'

interface Sharing {
  state: 'off' | 'on' | 'paused' | 'unavailable'
  address: string | null
  url: string | null
  address_changed: boolean
  fingerprint: string | null
}

interface Pairing {
  url: string
  qr_payload: string
  qr_svg: string
  pin: string
  fingerprint: string
  expires_at: string
}

const SAYS: Record<Sharing['state'], (s: Sharing) => string> = {
  off: () => 'Off. Only this computer can open Njord.',
  on: (s) => `On at ${s.url}. Phones and computers at home open it once they are added.`,
  paused: () => 'Sharing paused: not on your home network. Nothing on this network can reach Njord; it carries on when this computer is back home.',
  unavailable: () => 'Sharing works in the Njord app, on the computer that runs it.',
}

const left = (until: string, now: number) => {
  const seconds = Math.max(0, Math.round((Date.parse(until) - now) / 1000))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

// "Add a device": the QR the phone scans, the code both screens show, and how long it stays open.
function AddDevice({ pairing, onClose, onAgain }: { pairing: Pairing; onClose: () => void; onAgain: () => void }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const expired = Date.parse(pairing.expires_at) <= now
  const src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(pairing.qr_svg)}`
  return (
    <Modal title="Add a device" onClose={onClose}>
      <div className="space-y-4">
        {expired ? (
          <p className="text-sm text-ink">This code has expired.</p>
        ) : (
          <img src={src} alt="QR code to add a device" className="mx-auto size-56 rounded-control" />
        )}
        <ol className="list-decimal space-y-1 pl-5 text-sm text-ink">
          <li>On the phone or other computer, on your home Wi-Fi, scan the code with the camera.</li>
          <li>Follow the steps it shows: it adds Njord to that device once.</li>
          <li>Then sign in there with that person’s own sign-in.</li>
        </ol>
        <p className="text-small text-muted">
          The device shows this code too: <span className="figure font-semibold text-ink">{pairing.fingerprint}</span>
          {!expired && <> · Open for {left(pairing.expires_at, now)}</>}
        </p>
        <div className="flex flex-wrap gap-2">
          {expired && <Button onClick={onAgain}>New code</Button>}
          <Button variant="ghost" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    </Modal>
  )
}

// Settings › Phones and other devices, in the desktop app only: share Njord on the home network,
// add each device with a QR code, or start again.
export function Devices() {
  const demo = isDemo()
  const res = useApi<Sharing>(demo ? null : '/host/sharing')
  const [shown, setShown] = useState<Sharing | null>(null)
  const [pairing, setPairing] = useState<Pairing | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const sharing = shown ?? (res.data && typeof res.data.state === 'string' ? res.data : null)
  // "Add a device…" in the menu bar or tray opens this page with ?add=1; setup, when phones were
  // chosen, with ?share=1 (turn sharing on, then add the first device).
  const [params] = useSearchParams()
  const askedToShare = useRef(params.get('share') === '1')
  const askedToAdd = useRef(params.get('add') === '1' || askedToShare.current)

  async function act(run: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await run()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const turn = (on: boolean) => act(async () => setShown(await api.put<Sharing>('/host/sharing', { on })))
  const add = () => act(async () => setPairing(await api.post<Pairing>('/host/pairing')))
  const close = () => {
    setPairing(null)
    void api.delete('/host/pairing').catch(() => undefined)
    res.reload()
    setShown(null)
  }
  useEffect(() => {
    if (askedToShare.current && sharing?.state === 'off') {
      askedToShare.current = false
      void turn(true)
    } else if (askedToAdd.current && sharing?.state === 'on') {
      askedToAdd.current = false
      void add()
    }
  })

  const reset = () =>
    act(async () => {
      await api.post('/host/sharing/reset')
      setConfirming(false)
      setShown(null)
      res.reload()
    })

  if (demo) {
    return (
      <Card title="Phones and other devices">
        <p className="text-sm text-ink">On the computer that runs Njord, this is where you share it with the phones and computers at home, and add each one with a QR code. The demo shares nothing.</p>
      </Card>
    )
  }

  return (
    <div className="space-y-4">
      <Card title="Share on this home network">
        {!sharing ? (
          <SkeletonRows rows={2} />
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-ink">{SAYS[sharing.state](sharing)}</p>
            {sharing.state === 'on' && sharing.address_changed && (
              <p className="text-sm font-semibold text-warn">Your computer’s address changed: scan again on each device.</p>
            )}
            <div className="flex flex-wrap gap-2">
              {sharing.state === 'on' && (
                <Button disabled={busy} onClick={() => void add()}>
                  Add a device
                </Button>
              )}
              {sharing.state === 'off' && (
                <Button disabled={busy} onClick={() => void turn(true)}>
                  Turn on sharing
                </Button>
              )}
              {(sharing.state === 'on' || sharing.state === 'paused') && (
                <Button variant="ghost" disabled={busy} onClick={() => void turn(false)}>
                  Turn off sharing
                </Button>
              )}
            </div>
            <p className="text-small text-muted">Only on the network where you turn it on, never on the internet. Each device adds Njord once, then signs in as usual.</p>
          </div>
        )}
        {error && <ErrorText>{error}</ErrorText>}
      </Card>
      {sharing && sharing.state !== 'unavailable' && (
        <Card title="Start again">
          <p className="text-sm text-muted">Makes a new certificate for this computer. Every phone and computer has to add Njord again.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {confirming ? (
              <>
                <Button variant="danger" disabled={busy} onClick={() => void reset()}>
                  Reset, every device adds Njord again
                </Button>
                <Button variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </>
            ) : (
              <Button variant="ghost" onClick={() => setConfirming(true)}>
                Reset sharing
              </Button>
            )}
          </div>
        </Card>
      )}
      {pairing && <AddDevice pairing={pairing} onClose={close} onAgain={() => void add()} />}
    </div>
  )
}
