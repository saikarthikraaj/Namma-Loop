import React, { useEffect, useRef, useState } from "react";
import { IconMic } from "./Icons";
import LoadingState from "./LoadingState";

function formatDuration(seconds) {
  const mins = String(Math.floor(seconds / 60)).padStart(2, "0");
  const secs = String(seconds % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function generateIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `nl-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function AudioRecorder({ onSend, onNotify, disabled = false }) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [audioBlob, setAudioBlob] = useState(null);
  const [clientMessageId, setClientMessageId] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [levels, setLevels] = useState([20, 35, 50, 30, 45, 25, 40, 20]);

  const mediaRecorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);
  const animRef = useRef(null);

  useEffect(() => {
    return () => {
      clearInterval(timerRef.current);
      cancelAnimationFrame(animRef.current);
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
      if (previewUrl && typeof URL.revokeObjectURL === "function") {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const startRecording = async () => {
    setError("");
    setAudioBlob(null);
    setClientMessageId("");
    if (previewUrl && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl("");
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const msg = "Microphone recording is not supported in this browser.";
      setError(msg);
      onNotify?.(msg, "error");
      return;
    }

    if (typeof MediaRecorder === "undefined") {
      const msg = "MediaRecorder is not supported in this browser.";
      setError(msg);
      onNotify?.(msg, "error");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const mimeOptions = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg", "audio/mp4"];
      const supportedMime = mimeOptions.find((m) =>
        typeof MediaRecorder.isTypeSupported === "function" ? MediaRecorder.isTypeSupported(m) : false
      );

      const recorder = supportedMime
        ? new MediaRecorder(stream, { mimeType: supportedMime })
        : new MediaRecorder(stream);

      mediaRecorderRef.current = recorder;
      chunksRef.current = [];

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          chunksRef.current.push(e.data);
        }
      };

      recorder.onstop = () => {
        clearInterval(timerRef.current);
        cancelAnimationFrame(animRef.current);
        stream.getTracks().forEach((t) => t.stop());

        const blobType = recorder.mimeType || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: blobType });
        if (blob.size === 0) {
          setError("Recording was empty. Please try speaking closer to the mic.");
          return;
        }
        setAudioBlob(blob);
        setClientMessageId(generateIdempotencyKey());
        setPreviewUrl(URL.createObjectURL(blob));
      };

      recorder.start();
      setRecording(true);
      setSeconds(0);
      timerRef.current = setInterval(() => {
        setSeconds((s) => s + 1);
      }, 1000);

      const tickWave = () => {
        setLevels((prev) => prev.map(() => 15 + Math.floor(Math.random() * 80)));
        animRef.current = requestAnimationFrame(tickWave);
      };
      animRef.current = requestAnimationFrame(tickWave);
    } catch (err) {
      if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
        const msg = "Microphone permission denied. Please allow mic access in browser settings.";
        setError(msg);
        onNotify?.("Microphone permission denied", "error");
      } else if (err.name === "NotFoundError") {
        const msg = "No microphone found. Please connect a microphone and try again.";
        setError(msg);
        onNotify?.(msg, "error");
      } else {
        const msg = err.message || "Could not start recording.";
        setError(msg);
        onNotify?.(msg, "error");
      }
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
    setRecording(false);
  };

  const handleCancel = () => {
    setAudioBlob(null);
    setClientMessageId("");
    if (previewUrl && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl("");
    }
    setSeconds(0);
    setError("");
  };

  const handleSend = async () => {
    if (!audioBlob || uploading) return;
    setUploading(true);
    setError("");
    try {
      await onSend(audioBlob, {
        clientMessageId,
        durationSeconds: seconds,
      });
      handleCancel();
    } catch (err) {
      const msg = err.message || "Upload failed. Please try again.";
      setError(msg);
      onNotify?.("Upload failed. Please try again.", "error");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="recorder-bar">
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      {uploading ? (
        <LoadingState message="Uploading voice note..." />
      ) : (
        <div className="recorder-controls">
          {!recording && !audioBlob && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={startRecording}
              disabled={disabled}
            >
              <IconMic size={16} />
              <span>Record Voice Note</span>
            </button>
          )}

          {recording && (
            <>
              <button type="button" className="btn btn-danger" onClick={stopRecording}>
                Stop ({formatDuration(seconds)})
              </button>
              <div className="waveform" aria-label="Recording waveform">
                {levels.map((h, idx) => (
                  <div
                    key={idx}
                    className="waveform-bar"
                    style={{ height: `${Math.min(100, h)}%` }}
                  />
                ))}
              </div>
              {seconds > 30 && (
                <small style={{ color: "var(--text-secondary)" }}>
                  Long recording (&gt;30s): will use Sarvam Batch STT.
                </small>
              )}
            </>
          )}

          {!recording && audioBlob && previewUrl && (
            <>
              <audio controls src={previewUrl} aria-label="Recorded audio preview" />
              <button type="button" className="btn btn-primary" onClick={handleSend}>
                Send Voice Note
              </button>
              <button type="button" className="btn btn-secondary" onClick={handleCancel}>
                Cancel
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
