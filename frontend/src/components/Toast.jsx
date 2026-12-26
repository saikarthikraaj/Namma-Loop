import React, { useCallback, useState } from "react";
import { IconAlert, IconCheck } from "./Icons";

export function useToast() {
  const [toasts, setToasts] = useState([]);

  const dismiss = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback(
    (message, type = "success") => {
      const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      setToasts((prev) => [...prev, { id, message, type }]);
      if (type !== "error") {
        setTimeout(() => {
          dismiss(id);
        }, 4000);
      }
    },
    [dismiss]
  );

  return { toasts, addToast, dismiss };
}

export function ToastContainer({ toasts, onDismiss }) {
  if (!toasts || toasts.length === 0) return null;
  return (
    <div className="toast-container" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast-item toast-${t.type}`} role="status">
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            {t.type === "error" ? (
              <span style={{ color: "var(--error)" }}><IconAlert size={16} /></span>
            ) : (
              <span style={{ color: "var(--success)" }}><IconCheck size={16} /></span>
            )}
            <span>{t.message}</span>
          </div>
          <button
            type="button"
            onClick={() => onDismiss(t.id)}
            aria-label="Dismiss notification"
            style={{
              background: "transparent",
              border: "none",
              color: "var(--text-muted)",
              fontWeight: 700,
              fontSize: "1rem",
              padding: "0 4px",
            }}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
