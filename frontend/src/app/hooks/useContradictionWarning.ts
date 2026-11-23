import { useEffect, useState } from "react";
import { listFeedbackContradictions } from "../../services/feedback";

/** One debounced read per project/data revision; no polling and no self-triggering effect. */
export function useContradictionWarning(projectId: string, feedback: unknown, revision: number) {
  const [result, setResult] = useState<{ projectId: string; total?: number; pending?: number; error?: boolean }>();
  useEffect(() => {
    let current = true;
    setResult(undefined);
    const timer = setTimeout(() => {
      listFeedbackContradictions(projectId, 1).then((response) => {
        if (current) setResult({ projectId, total: response.meta.total, pending: response.pending_pair_count ?? (response.data.length === response.meta.total ? response.data.filter((pair) => pair.review?.status !== "RESOLVED").length : undefined) });
      }, () => { if (current) setResult({ projectId, error: true }); });
    }, 150);
    return () => { current = false; clearTimeout(timer); };
  }, [projectId, feedback, revision]);
  return result?.projectId === projectId ? result : undefined;
}
