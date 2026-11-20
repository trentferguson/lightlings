import { useState } from 'react';

import { isToggleable } from '@/components/goal-rung';
import { api, type Goal } from '@/lib/api';
import { requestCelebrationCheck } from '@/lib/celebration-events';

// Shared check/uncheck behavior for any screen showing goals.
// `reload` refetches the screen's data afterwards - implied rungs change too,
// so patching the one goal locally wouldn't be enough.
export function useGoalToggle(reload: () => Promise<void>) {
  const [busyGoalId, setBusyGoalId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = async (goal: Goal) => {
    if (!isToggleable(goal) || busyGoalId) return;
    setBusyGoalId(goal.id);
    setError(null);
    try {
      await (goal.completed ? api.uncheck(goal.id) : api.check(goal.id));
      await reload();
      if (!goal.completed) requestCelebrationCheck();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyGoalId(null);
    }
  };

  return { busyGoalId, error, toggle };
}
