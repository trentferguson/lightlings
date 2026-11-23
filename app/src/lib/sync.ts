// "Sync now": the server answers at once with the run, and we follow it until it's
// done. A veteran's first sync can take minutes; a normal one a few seconds.
import { api, ApiError, type SyncRun } from '@/lib/api';

const POLL_MS = 1500;
const GIVE_UP_MS = 10 * 60_000;
// A dropped poll or two (phone switching networks) shouldn't fail the whole sync
const MAX_POLL_ERRORS = 3;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function runSync(onProgress?: (run: SyncRun) => void): Promise<SyncRun> {
  let { run } = await api.sync();
  const deadline = Date.now() + GIVE_UP_MS;
  let errors = 0;
  while (run.status === 'running') {
    if (Date.now() > deadline) throw new ApiError('Sync is taking a long time - check back later');
    onProgress?.(run);
    await sleep(POLL_MS);
    try {
      run = await api.syncRun(run.id);
      errors = 0;
    } catch (err) {
      if (++errors >= MAX_POLL_ERRORS) throw err;
    }
  }
  return run;
}
