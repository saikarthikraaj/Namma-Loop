import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import AudioRecorder from "./AudioRecorder";

describe("AudioRecorder", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Record Voice Note button", () => {
    render(<AudioRecorder onSend={vi.fn()} />);
    expect(screen.getByRole("button", { name: /record voice note/i })).toBeInTheDocument();
  });

  it("shows error when microphone permission is denied", async () => {
    const err = new Error("Permission denied");
    err.name = "NotAllowedError";
    Object.defineProperty(navigator, "mediaDevices", {
      writable: true,
      value: {
        getUserMedia: vi.fn().mockRejectedValue(err),
      },
    });
    global.MediaRecorder = vi.fn();

    render(<AudioRecorder onSend={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /record voice note/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/permission denied/i);
    });
  });
});
