import React, { useEffect, useRef, useState } from "react";
import { api } from "../api";

const SPEEDS = [0.5, 1, 1.5, 2];

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const m = String(Math.floor(sec / 60)).padStart(2, "0");
  const s = String(Math.floor(sec % 60)).padStart(2, "0");
  return `${m}:${s}`;
}

export default function AudioPlayer({ messageId, kind, label, audioUrl = null }) {
  const audioRef = useRef(null);
  const [src, setSrc] = useState(null);
  const [loading, setLoading] = useState(true);
  const [audioError, setAudioError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [speed, setSpeed] = useState(1);

  useEffect(() => {
    let active = true;
    let objectUrl = null;

    setLoading(true);
    setAudioError("");
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);

    api
      .fetchAudioBlobUrl(messageId, kind, audioUrl)
      .then((url) => {
        if (!active) {
          if (typeof URL.revokeObjectURL === "function") {
            URL.revokeObjectURL(url);
          }
          return;
        }
        objectUrl = url;
        setSrc(url);
        setLoading(false);
      })
      .catch(() => {
        if (!active) return;
        setAudioError("Audio unavailable. It may still be processing or was deleted.");
        setLoading(false);
      });

    return () => {
      active = false;
      if (objectUrl && typeof URL.revokeObjectURL === "function") {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [messageId, kind, audioUrl]);

  const togglePlay = async () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing) {
      audio.pause();
      setPlaying(false);
    } else {
      try {
        await audio.play();
        setPlaying(true);
      } catch {
        setAudioError("Audio unavailable. It may still be processing or was deleted.");
      }
    }
  };

  const handleSeek = (e) => {
    const next = Number(e.target.value);
    setCurrentTime(next);
    if (audioRef.current) {
      audioRef.current.currentTime = next;
    }
  };

  const handleSpeedChange = (nextSpeed) => {
    setSpeed(nextSpeed);
    if (audioRef.current) {
      audioRef.current.playbackRate = nextSpeed;
    }
  };

  if (loading) {
    return <span className="tagline">Loading {label || kind} audio...</span>;
  }
  if (audioError) {
    return (
      <div className="error-banner" role="alert">
        {audioError}
      </div>
    );
  }

  return (
    <div className="audio-player-wrap">
      {label && <small style={{ color: "var(--text-muted)", fontWeight: 600 }}>{label}</small>}
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime || 0)}
        onEnded={() => setPlaying(false)}
        onError={() =>
          setAudioError("Audio unavailable. It may still be processing or was deleted.")
        }
      />
      <div className="audio-controls-row">
        <button
          type="button"
          className="btn btn-secondary audio-play-btn"
          onClick={togglePlay}
          aria-label={playing ? `Pause ${label || kind}` : `Play ${label || kind}`}
        >
          {playing ? "Pause" : "Play"}
        </button>

        <input
          type="range"
          min={0}
          max={duration || 0}
          step={0.1}
          value={currentTime}
          onChange={handleSeek}
          aria-label={`Seek ${label || kind}`}
          className="audio-seek"
        />

        <span className="audio-time">
          {formatTime(currentTime)} / {formatTime(duration)}
        </span>

        <div className="audio-speed-group" role="group" aria-label="Playback speed">
          {SPEEDS.map((s) => (
            <button
              key={s}
              type="button"
              className={`speed-btn ${speed === s ? "active" : ""}`}
              onClick={() => handleSpeedChange(s)}
            >
              {s}x
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
