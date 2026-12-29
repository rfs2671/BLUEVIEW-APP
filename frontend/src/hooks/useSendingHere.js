import { useCallback, useSyncExternalStore } from 'react';
import { sendingHere, watchSending } from '../utils/setSending';

/** What this phone is sending for a job, or left behind (utils/setSending.sendingHere): the same on every screen. */
export default function useSendingHere(projectId) {
  const look = useCallback(() => sendingHere(projectId), [projectId]);
  return useSyncExternalStore(watchSending, look, look);
}
