const VARIANT_LABELS: Record<string, string> = {
  clear: 'Clear',
  flawless: 'Flawless',
  solo: 'Solo',
  solo_flawless: 'Solo Flawless',
  normal: 'Normal',
  legendary: 'Legendary',
  legend: 'Legend',
  expert: 'Expert',
  master: 'Master',
  master_solo_flawless: 'Master Solo Flawless',
  complete: 'Complete',
};

export function variantLabel(variant: string): string {
  return VARIANT_LABELS[variant] ?? variant;
}

// "grasp-of-avarice:solo" -> "Solo"
export function goalVariantLabel(goalId: string): string {
  return variantLabel(goalId.split(':').pop() ?? goalId);
}

export function timeAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return 'never';
  const seconds = Math.round((now.getTime() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString();
}

// Time left until `iso`: "3h 20m", "45m", "1d 2h", or "now" once it's passed
export function timeUntil(iso: string, now: Date = new Date()): string {
  const minutes = Math.ceil((new Date(iso).getTime() - now.getTime()) / 60_000);
  if (minutes <= 0) return 'now';
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return minutes % 60 ? `${hours}h ${minutes % 60}m` : `${hours}h`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

// "Nov 9" - with the year only once it's a different one
export function shortDate(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  });
}
