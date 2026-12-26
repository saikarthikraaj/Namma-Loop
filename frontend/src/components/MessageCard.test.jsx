import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import MessageCard from "./MessageCard";
import { api } from "../api";

vi.mock("../api", () => ({
  api: {
    fetchAudioBlobUrl: vi.fn().mockResolvedValue("blob:http://localhost/mock-audio"),
  },
}));

describe("MessageCard", () => {
  const sampleMessage = {
    id: 42,
    group_id: 1,
    sender_id: 2,
    sender_name: "Amma",
    original_language: "ta-IN",
    detected_language: "ta-IN",
    language_confidence: 0.92,
    language_corrected_by_user: false,
    target_language: "hi-IN",
    original_transcript: "வணக்கம்",
    translated_text: "नमस्ते",
    has_original_audio: true,
    has_translated_audio: true,
    processing_status: "completed",
    delivery_status: "delivered",
    error_details: null,
    created_at: "2026-12-25T12:00:00Z",
  };

  it("shows detected language, translated text, playback controls, and expands original", async () => {
    render(<MessageCard message={sampleMessage} currentUserId={2} onCorrectLanguage={vi.fn()} />);

    expect(screen.getByText("Amma")).toBeInTheDocument();
    expect(screen.getByText(/Detected:/)).toBeInTheDocument();
    expect(screen.getByText("नमस्ते")).toBeInTheDocument();

    expect(await screen.findByText("2x")).toBeInTheDocument();
    expect(api.fetchAudioBlobUrl).toHaveBeenCalledWith(42, "translated", null);

    fireEvent.click(screen.getByRole("button", { name: /show original/i }));
    expect(screen.getByText("வணக்கம்")).toBeInTheDocument();
    await waitFor(() => {
      expect(api.fetchAudioBlobUrl).toHaveBeenCalledWith(42, "original", null);
    });
  });

  it("shows retry button on partially_failed status and confirms before deletion", async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined);
    const onDelete = vi.fn().mockResolvedValue(undefined);
    render(
      <MessageCard
        message={{
          ...sampleMessage,
          processing_status: "partially_failed",
          error_details: "TTS timeout",
          has_translated_audio: false,
        }}
        currentUserId={2}
        onRetry={onRetry}
        onDelete={onDelete}
      />
    );

    expect(screen.getByText("TTS timeout")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry ai processing/i }));
    await waitFor(() => {
      expect(onRetry).toHaveBeenCalledWith(42);
    });

    fireEvent.click(screen.getByRole("button", { name: /delete message/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Delete$/ }));
    await waitFor(() => {
      expect(onDelete).toHaveBeenCalledWith(42);
    });
  });
});
