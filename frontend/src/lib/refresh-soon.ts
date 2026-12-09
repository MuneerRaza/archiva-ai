import type { QueryClient, QueryKey } from "@tanstack/react-query";

/**
 * Refresh queries after server-side changes (uploads landing, processing
 * events), at most about once a second.
 *
 * During a big upload these changes arrive several times a second. Plain
 * invalidation would restart the refetch each time, discarding the one still
 * loading, so with slow requests no result would ever be used and the page
 * would look frozen. Batching, plus letting an in-flight refetch finish
 * (cancelRefetch: false), keeps the data moving.
 */
const pending = new Map<string, QueryKey>();
let timer: ReturnType<typeof setTimeout> | null = null;

export function refreshSoon(queryClient: QueryClient, keys: QueryKey[]) {
  for (const key of keys) pending.set(JSON.stringify(key), key);
  if (timer) return;
  timer = setTimeout(() => {
    timer = null;
    const batch = [...pending.values()];
    pending.clear();
    for (const queryKey of batch) {
      void queryClient.invalidateQueries({ queryKey }, { cancelRefetch: false });
    }
  }, 1000);
}
