// A tiny signal so anything that can earn XP or Bond while the app is open (syncing,
// granting a wish, claiming a bounty, checking off a goal) can ask the celebration
// overlay to look for a level-up right away, instead of waiting for the next launch.
type Listener = () => void;

const listeners = new Set<Listener>();

export function onCelebrationCheck(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function requestCelebrationCheck(): void {
  listeners.forEach((listener) => listener());
}
