import React, { useState } from "react";
import AudioPlayer from "./AudioPlayer";
import ConfirmDialog from "./ConfirmDialog";
import { IconAlert, IconCheck, IconChevron, IconTrash } from "./Icons";
import { SUPPORTED_LANGUAGES } from "../languages";

function getLanguageName(code) {
  const found = SUPPORTED_LANGUAGES.find((l) => l.code === code);
  return found ? found.name : code || "Auto";
}

function getInitials(name) {
  if (!name) return "?";
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

function formatRelativeTime(iso) {
  if (!iso) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
  if (diffSec < 60) return "Just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs} hr ago`;
  return new Date(iso).toLocaleDateString();
}

export default function MessageCard({
  message,
  currentUserId,
  currentUserLanguage,
  onRetry,
  onCorrectLanguage,
  onDelete,
}) {
  const [showOriginal, setShowOriginal] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [actionError, setActionError] = useState("");

  const isFailed =
    message.processing_status === "partially_failed" ||
    message.processing_status === "failed";

  const isActiveProcessing = ["uploaded", "transcribing", "translating", "synthesizing"].includes(
    message.processing_status
  );

  const isSender = currentUserId != null && message.sender_id === currentUserId;

  const cardStateClass =
    message.processing_status === "completed"
      ? "state-completed"
      : message.processing_status === "partially_failed"
      ? "state-partially_failed"
      : message.processing_status === "failed"
      ? "state-failed"
      : "state-processing";

  const handleRetry = async () => {
    if (!onRetry) return;
    setActionError("");
    setRetrying(true);
    try {
      await onRetry(message.id);
    } catch (err) {
      setActionError(err.message || "Retry failed.");
    } finally {
      setRetrying(false);
    }
  };

  const handleLanguageCorrection = async (e) => {
    if (!onCorrectLanguage) return;
    setActionError("");
    try {
      await onCorrectLanguage(message.id, e.target.value);
    } catch (err) {
      setActionError(err.message || "Could not update language.");
    }
  };

  const handleConfirmedDelete = async () => {
    if (!onDelete) return;
    setConfirmDeleteOpen(false);
    setActionError("");
    setDeleting(true);
    try {
      await onDelete(message.id);
    } catch (err) {
      setActionError(err.message || "Could not delete message.");
    } finally {
      setDeleting(false);
    }
  };

  const confidencePct =
    typeof message.language_confidence === "number"
      ? `${Math.round(message.language_confidence * 100)}%`
      : null;

  const detectedCode = message.detected_language || message.original_language;
  const myLang = currentUserLanguage || message.target_language;
  const translationsMap = message.translations || {};
  const myTranslation = translationsMap[myLang];
  const hasAnyTranslationsMap = Object.keys(translationsMap).length > 0;
  const isSameAsMyLang = Boolean(
    myLang && message.original_language && myLang === message.original_language
  );

  const displayTranslatedText = myTranslation
    ? myTranslation.translated_text
    : !hasAnyTranslationsMap
    ? message.translated_text
    : null;
  const displayTranslatedAudioUrl = myTranslation
    ? myTranslation.translated_audio_url
    : null;
  const hasDisplayTranslatedAudio = myTranslation
    ? myTranslation.has_translated_audio
    : !hasAnyTranslationsMap && message.has_translated_audio;

  const senderDisplay = message.sender_name || `Member #${message.sender_id}`;

  return (
    <article className={`message-card ${cardStateClass}`} data-testid={`message-card-${message.id}`}>
      <div className="message-card-header">
        <div className="sender-meta">
          <div className="avatar" aria-hidden="true">
            {getInitials(senderDisplay)}
          </div>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              <span className="sender-name">{senderDisplay}</span>
              <span className="lang-direction-badge">
                {getLanguageName(message.original_language)} → {getLanguageName(myLang)}
              </span>
            </div>
            {message.created_at && (
              <span
                className="timestamp"
                title={new Date(message.created_at).toLocaleString()}
              >
                {formatRelativeTime(message.created_at)}
              </span>
            )}
          </div>
        </div>

        <div className="card-actions">
          {isSender && onDelete && (
            <button
              type="button"
              className="btn btn-secondary card-delete-btn"
              onClick={() => setConfirmDeleteOpen(true)}
              disabled={deleting || isActiveProcessing}
              aria-label="Delete message"
              title={
                isActiveProcessing
                  ? "Cannot delete while message is still processing"
                  : "Delete message"
              }
            >
              <IconTrash size={14} />
              <span>{deleting ? "Deleting..." : "Delete"}</span>
            </button>
          )}
        </div>
      </div>

      {detectedCode && (
        <div className="detected-row">
          <span style={{ color: "var(--text-secondary)" }}>
            Detected: <strong>{getLanguageName(detectedCode)}</strong>
            {confidencePct ? ` (${confidencePct})` : ""}
            {message.language_corrected_by_user ? " · Corrected" : ""}
          </span>
          {onCorrectLanguage && (
            <label style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
              <span style={{ color: "var(--text-secondary)" }}>Correct language:</span>
              <select
                aria-label="Correct detected language"
                value={message.original_language || detectedCode}
                onChange={handleLanguageCorrection}
                style={{
                  padding: "4px 8px",
                  borderRadius: "8px",
                  border: "1px solid var(--border)",
                  background: "var(--surface)",
                }}
              >
                {SUPPORTED_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}

      {isSameAsMyLang ? (
        <div className="transcript-section">
          <div className="transcript-label">
            Original · {getLanguageName(message.original_language)} (Your Language)
          </div>
          {message.has_original_audio && (
            <AudioPlayer
              messageId={message.id}
              kind="original"
              label={`Original · ${getLanguageName(message.original_language)}`}
            />
          )}
          <div className="transcript-box">
            {message.original_transcript ? (
              <p style={{ margin: 0 }}>{message.original_transcript}</p>
            ) : (
              <em style={{ color: "var(--text-secondary)" }}>
                {isActiveProcessing ? "Transcribing..." : "Original transcript not available yet."}
              </em>
            )}
          </div>
        </div>
      ) : (
        <div className="transcript-section">
          <div className="transcript-label">
            Translated · {getLanguageName(myLang)}
          </div>
          {hasDisplayTranslatedAudio && (
            <AudioPlayer
              messageId={message.id}
              kind="translated"
              audioUrl={displayTranslatedAudioUrl}
              label={`Translated · ${getLanguageName(myLang)}`}
            />
          )}
          <div className="transcript-box">
            {displayTranslatedText ? (
              <p style={{ margin: 0 }}>{displayTranslatedText}</p>
            ) : (
              <em style={{ color: "var(--text-secondary)" }}>
                {isActiveProcessing ? "Translating..." : "Translated text not available yet."}
              </em>
            )}
          </div>
        </div>
      )}

      <div style={{ marginTop: "10px" }}>
        <button
          type="button"
          className="original-toggle-btn"
          aria-expanded={showOriginal}
          onClick={() => setShowOriginal((v) => !v)}
        >
          <span>
            {showOriginal
              ? `Hide original ${getLanguageName(message.original_language)} transcript`
              : `Show original ${getLanguageName(message.original_language)} transcript`}
          </span>
          <IconChevron size={16} open={showOriginal} />
        </button>

        {showOriginal && (
          <div className="transcript-section" style={{ marginTop: "8px" }}>
            <div className="transcript-label">
              Original · {getLanguageName(message.original_language)}
            </div>
            <div className="transcript-box">
              {message.original_transcript ? (
                <p style={{ margin: 0 }}>{message.original_transcript}</p>
              ) : (
                <em style={{ color: "var(--text-secondary)" }}>
                  Original transcript not available yet.
                </em>
              )}
            </div>
            {message.has_original_audio && (
              <AudioPlayer
                messageId={message.id}
                kind="original"
                label={`Original · ${getLanguageName(message.original_language)}`}
              />
            )}
          </div>
        )}
      </div>

      {(isFailed || actionError) && (
        <div style={{ marginTop: "10px" }}>
          {(actionError || message.error_details) && (
            <div className="error-banner" style={{ marginBottom: "8px" }}>
              {actionError || message.error_details}
            </div>
          )}
          {isFailed && onRetry && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleRetry}
              disabled={retrying}
            >
              {retrying ? "Retrying..." : "Retry AI Processing"}
            </button>
          )}
        </div>
      )}

      <footer className="card-status-footer">
        <span className={`status-badge status-${message.processing_status}`}>
          {message.processing_status === "completed" ? (
            <IconCheck size={14} />
          ) : isFailed ? (
            <IconAlert size={14} />
          ) : (
            <span className="spinner" style={{ width: "12px", height: "12px", borderWidth: "2px" }} />
          )}
          <span>
            {message.processing_status === "completed"
              ? "Translated"
              : message.processing_status.replace("_", " ")}
          </span>
        </span>
        {message.delivery_status && (
          <span className="delivery-badge" title="Delivery status">
            {message.delivery_status}
          </span>
        )}
      </footer>

      <ConfirmDialog
        open={confirmDeleteOpen}
        title="Delete voice message?"
        description="This permanently removes the voice recording, transcripts, and translated audio for everyone in the family group."
        confirmLabel="Delete"
        destructive
        onConfirm={handleConfirmedDelete}
        onCancel={() => setConfirmDeleteOpen(false)}
      />
    </article>
  );
}
