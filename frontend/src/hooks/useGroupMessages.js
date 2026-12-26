import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useGroupEvents } from "./useGroupEvents";

export function useGroupMessages(groupId) {
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [sseHealthy, setSseHealthy] = useState(true);

  const upsertMessage = useCallback((incoming) => {
    setMessages((prev) => {
      const idx = prev.findIndex((m) => m.id === incoming.id);
      if (idx === -1) {
        return [...prev, incoming];
      }
      const next = [...prev];
      next[idx] = incoming;
      return next;
    });
  }, []);

  const removeMessage = useCallback((messageId) => {
    setMessages((prev) => prev.filter((m) => m.id !== messageId));
  }, []);

  const refreshAll = useCallback(async (gid) => {
    if (!gid) return;
    const latest = await api.listMessages(gid);
    setMessages(latest);
  }, []);

  useEffect(() => {
    if (!groupId) {
      setMessages([]);
      return;
    }
    setLoading(true);
    refreshAll(groupId)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [groupId, refreshAll]);

  const handleEvent = useCallback(
    async (event) => {
      if (!event || !event.type) return;
      if (event.type === "message_deleted" && event.message_id) {
        removeMessage(event.message_id);
        return;
      }
      if ((event.type === "message_created" || event.type === "message_updated") && event.message_id) {
        try {
          const full = await api.getMessage(event.message_id);
          upsertMessage(full);
        } catch {
          // fallback to group refresh if single fetch fails
          refreshAll(groupId).catch(() => {});
        }
      }
    },
    [groupId, removeMessage, upsertMessage, refreshAll]
  );

  useGroupEvents(groupId, handleEvent, setSseHealthy, Boolean(groupId));

  // Polling fallback every 3 seconds when SSE is unhealthy
  useEffect(() => {
    if (sseHealthy || !groupId) return;
    const interval = setInterval(() => {
      refreshAll(groupId).catch(() => {});
    }, 3000);
    return () => clearInterval(interval);
  }, [groupId, sseHealthy, refreshAll]);

  return {
    messages,
    loading,
    sseHealthy,
    upsertMessage,
    removeMessage,
    refreshMessages: () => refreshAll(groupId),
  };
}
