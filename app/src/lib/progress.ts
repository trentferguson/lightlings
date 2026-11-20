import type { Content } from '@/lib/api';

// Done/total for one variant across a campaign's missions, e.g. "Legendary 6/8"
export function countVariant(parent: Content, variant: string): { done: number; total: number } {
  const goals = parent.children.flatMap((child) => child.goals.filter((g) => g.variant === variant));
  return { done: goals.filter((g) => g.completed).length, total: goals.length };
}
