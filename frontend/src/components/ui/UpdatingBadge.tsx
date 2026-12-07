import { Loader2 } from 'lucide-react'

/** Shown while a page displays the copy from your last visit and the fresh one is loading. */
export function UpdatingBadge() {
  return (
    <span role="status" className="inline-flex items-center gap-1.5 text-xs text-fg-subtle" data-testid="updating">
      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> Updating…
    </span>
  )
}
