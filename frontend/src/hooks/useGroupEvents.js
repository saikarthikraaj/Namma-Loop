import { useEffect, useRef } from "react";
import { API_BASE, getStoredToken } from "../api";

export function useGroupEvents(groupId, onEvent, onHealthChange, enabled = true) {
  const onEventRef = useRef(onEvent);
  const onHealthRef = useRef(onHealthChange);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    onHealthRef.current = onHealthChange;
  }, [onHealthChange]);

  useEffect(() => {
    if (!enabled || !groupId) return;

    const controller = new AbortController();
    let cancelled = false;
    let retryDelay = 1000;
    const maxRetryDelay = 30000;
    let reconnectTimer = null;

    async function connect() {
      if (cancelled) return;
      try {
        const token = getStoredToken();
        if (!token) return;

        const response = await fetch(`${API_BASE}/api/groups/${groupId}/events`, {
          headers: {
            Authorization: `Bearer ${token}`,
            Accept: "text/event-stream",
          },
          signal: controller.signal,
        });
        if (!response.ok || !response.body) {
          throw new Error(`SSE failed: ${response.status}`);
        }

        retryDelay = 1000;
        onHealthRef.current?.(true);

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (!cancelled) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() || "";
          for (const frame of frames) {
            if (frame.startsWith("data: ")) {
              try {
                const parsed = JSON.parse(frame.slice(6));
                onEventRef.current?.(parsed);
              } catch {
                // ignore malformed SSE frame
              }
            }
          }
        }

        if (!cancelled) {
          throw new Error("SSE stream ended unexpectedly");
        }
      } catch (err) {
        if (cancelled || err.name === "AbortError") return;
        onHealthRef.current?.(false);

        reconnectTimer = setTimeout(() => {
          reconnectTimer = null;
          connect();
        }, retryDelay);
        retryDelay = Math.min(retryDelay * 2, maxRetryDelay);
      }
    }

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      controller.abort();
    };
  }, [groupId, enabled]);
}
