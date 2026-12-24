import { useEffect, useState } from "react";
import { getStoredToken } from "@/lib/api";
import type { RunSSEEvent } from "@/lib/types";

const TERMINAL_STATES = new Set(["completed", "failed", "cancelled"]);

/**
 * Subscribes to GET /api/evaluations/{runId}/events using fetch + ReadableStream
 * (so we can send the Authorization Bearer header).
 * Automatically reconnects with exponential backoff when the backend hard-closes
 * the SSE stream after ~90s while a long Ollama-judge run is still executing.
 */
export function useRunStream(runId: string | undefined, active: boolean) {
  const [event, setEvent] = useState<RunSSEEvent | null>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!runId || !active) {
      setConnected(false);
      return;
    }

    let cancelled = false;
    let attempt = 0;
    let controller: AbortController | null = null;

    async function connect() {
      while (!cancelled) {
        controller = new AbortController();
        const token = getStoredToken();
        try {
          const resp = await fetch(`/api/evaluations/${runId}/events`, {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
            signal: controller.signal,
          });
          if (!resp.ok || !resp.body) {
            throw new Error(`SSE HTTP ${resp.status}`);
          }
          setConnected(true);
          attempt = 0;

          const reader = resp.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";

          while (!cancelled) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const chunks = buffer.split("\n\n");
            buffer = chunks.pop() || "";
            for (const chunk of chunks) {
              const line = chunk
                .split("\n")
                .find((l) => l.startsWith("data: "));
              if (!line) continue;
              const raw = line.slice(6).trim();
              if (!raw) continue;
              const parsed = JSON.parse(raw) as RunSSEEvent;
              setEvent(parsed);
              if (TERMINAL_STATES.has(parsed.status)) {
                setConnected(false);
                return;
              }
            }
          }
        } catch {
          // Network/90s close — fall through to reconnect backoff
        } finally {
          setConnected(false);
        }

        if (cancelled) break;
        attempt += 1;
        const delayMs = Math.min(1000 * Math.pow(1.5, attempt), 8000);
        await new Promise((r) => setTimeout(r, delayMs));
      }
    }

    connect();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [runId, active]);

  return { event, connected };
}
