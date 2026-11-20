import { useEffect, useRef } from 'react';
import { AppState } from 'react-native';

// Calls `onResume` whenever the app comes back to the foreground (not on first
// launch - mount-time loading handles that)
export function useAppResume(onResume: () => void) {
  const callback = useRef(onResume);
  callback.current = onResume;

  useEffect(() => {
    let previous = AppState.currentState;
    const subscription = AppState.addEventListener('change', (next) => {
      if ((previous === 'inactive' || previous === 'background') && next === 'active') {
        callback.current();
      }
      previous = next;
    });
    return () => subscription.remove();
  }, []);
}
