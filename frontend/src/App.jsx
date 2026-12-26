import React, { useCallback, useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "./api";
import AudioRecorder from "./components/AudioRecorder";
import { IconCopy, IconInfo, IconMenu, IconMic, IconUsers } from "./components/Icons";
import LanguageSelector from "./components/LanguageSelector";
import LoadingState from "./components/LoadingState";
import MessageCard from "./components/MessageCard";
import { MemberSkeletonList, MessageSkeletonList } from "./components/Skeletons";
import { ToastContainer, useToast } from "./components/Toast";
import { useGroupMessages } from "./hooks/useGroupMessages";

function getInitials(name) {
  if (!name) return "?";
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

export default function App() {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState("login");
  const [authForm, setAuthForm] = useState({
    name: "",
    email: "",
    password: "",
    preferred_language: "ta-IN",
  });
  const [authError, setAuthError] = useState("");

  const [groups, setGroups] = useState([]);
  const [selectedGroup, setSelectedGroup] = useState(null);
  const [members, setMembers] = useState([]);
  const [loadingMembers, setLoadingMembers] = useState(false);

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [infoOpen, setInfoOpen] = useState(false);

  const { toasts, addToast, dismiss } = useToast();

  const {
    messages,
    loading: loadingMessages,
    sseHealthy,
    upsertMessage,
    removeMessage,
  } = useGroupMessages(selectedGroup?.id);

  const [newGroupName, setNewGroupName] = useState("");
  const [joinCode, setJoinCode] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [sidebarError, setSidebarError] = useState("");

  const [sourceLang, setSourceLang] = useState("auto");
  const [targetLang, setTargetLang] = useState("hi-IN");

  const loadGroups = useCallback(async () => {
    const list = await api.listGroups();
    setGroups(list);
    setSelectedGroup((prev) => prev || list[0] || null);
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthLoading(false);
      return;
    }
    api
      .me()
      .then((u) => {
        setUser(u);
        setTargetLang(u.preferred_language || "hi-IN");
        return loadGroups();
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setAuthLoading(false));
  }, [loadGroups]);

  const loadGroupDetails = useCallback(async (groupId) => {
    if (!groupId) return;
    setLoadingMembers(true);
    try {
      const mems = await api.listMembers(groupId);
      setMembers(mems);
    } finally {
      setLoadingMembers(false);
    }
  }, []);

  useEffect(() => {
    if (selectedGroup?.id) {
      setInviteCode("");
      loadGroupDetails(selectedGroup.id);
    } else {
      setMembers([]);
    }
  }, [selectedGroup, loadGroupDetails]);

  const handleAuthSubmit = async (e) => {
    e.preventDefault();
    setAuthError("");
    try {
      const data =
        authMode === "login"
          ? await api.login({ email: authForm.email, password: authForm.password })
          : await api.register(authForm);
      setStoredToken(data.access_token);
      setUser(data.user);
      setTargetLang(data.user.preferred_language || "hi-IN");
      await loadGroups();
    } catch (err) {
      setAuthError(err.message);
    }
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
    setGroups([]);
    setSelectedGroup(null);
    setSidebarOpen(false);
    setInfoOpen(false);
  };

  const handleCreateGroup = async (e) => {
    e.preventDefault();
    setSidebarError("");
    if (!newGroupName.trim()) return;
    try {
      const created = await api.createGroup(newGroupName.trim());
      setNewGroupName("");
      setGroups((prev) => [created, ...prev]);
      setSelectedGroup(created);
      setSidebarOpen(false);
      addToast(`Created group "${created.group_name}"`);
    } catch (err) {
      setSidebarError(err.message);
    }
  };

  const handleJoinGroup = async (e) => {
    e.preventDefault();
    setSidebarError("");
    if (!joinCode.trim()) return;
    try {
      const joined = await api.joinGroup(joinCode.trim());
      setJoinCode("");
      await loadGroups();
      setSelectedGroup(joined);
      setSidebarOpen(false);
      addToast(`Joined "${joined.group_name}"`);
    } catch (err) {
      setSidebarError(err.message);
    }
  };

  const handleGenerateInvite = async () => {
    if (!selectedGroup) return;
    setSidebarError("");
    try {
      const res = await api.createInvite(selectedGroup.id);
      setInviteCode(res.invitation_code);
      addToast("Invitation code ready");
    } catch (err) {
      setSidebarError(err.message);
    }
  };

  const handleCopyInvite = async () => {
    if (!inviteCode) return;
    try {
      await navigator.clipboard.writeText(inviteCode);
      addToast("Invitation code copied");
    } catch {
      addToast("Copy failed", "error");
    }
  };

  const handleSendVoiceNote = async (blob, meta = {}) => {
    if (!selectedGroup) return;
    const formData = new FormData();
    formData.append("group_id", String(selectedGroup.id));
    formData.append("target_language", targetLang);
    if (sourceLang !== "auto") {
      formData.append("source_language", sourceLang);
    }
    if (meta.clientMessageId) {
      formData.append("client_message_id", meta.clientMessageId);
    }
    if (typeof meta.durationSeconds === "number" && meta.durationSeconds > 0) {
      formData.append("duration_seconds", String(meta.durationSeconds));
    }
    const ext = blob.type.includes("wav") ? "wav" : "webm";
    formData.append("file", blob, `voice_note.${ext}`);

    const created = await api.uploadMessage(formData);
    upsertMessage(created);
    addToast("Message sent");
  };

  const handleRetryMessage = async (messageId) => {
    const updated = await api.retryMessage(messageId, targetLang);
    upsertMessage(updated);
    addToast("Retrying AI processing", "info");
  };

  const handleCorrectLanguage = async (messageId, originalLanguage) => {
    const updated = await api.correctLanguage(messageId, originalLanguage);
    upsertMessage(updated);
    addToast("Language updated");
  };

  const handleDeleteMessage = async (messageId) => {
    await api.deleteMessage(messageId);
    removeMessage(messageId);
    addToast("Message deleted");
  };

  if (authLoading) {
    return (
      <div className="app-shell" style={{ padding: "48px 16px" }}>
        <LoadingState message="Loading NammaLoop..." />
      </div>
    );
  }

  const closeDrawers = () => {
    setSidebarOpen(false);
    setInfoOpen(false);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          {user && (
            <button
              type="button"
              className="icon-btn mobile-only"
              aria-label="Toggle family groups menu"
              onClick={() => {
                setInfoOpen(false);
                setSidebarOpen((v) => !v);
              }}
            >
              <IconMenu />
            </button>
          )}
          <div className="brand">
            <h1>NammaLoop</h1>
            <span className="tagline">No language barriers. Just family.</span>
          </div>
        </div>

        {user && (
          <div className="topbar-user">
            <div className="user-pill">
              <span className="avatar avatar-sm">{getInitials(user.name)}</span>
              <span>
                <strong>{user.name}</strong> · {user.preferred_language}
              </span>
            </div>
            <button
              type="button"
              className="icon-btn tablet-only"
              aria-label="Toggle family info panel"
              onClick={() => {
                setSidebarOpen(false);
                setInfoOpen((v) => !v);
              }}
            >
              <IconInfo />
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleLogout}>
              Log out
            </button>
          </div>
        )}
      </header>

      {!user ? (
        <main className="auth-container">
          <div className="auth-tabs">
            <button
              type="button"
              className={authMode === "login" ? "active" : ""}
              onClick={() => setAuthMode("login")}
            >
              Sign In
            </button>
            <button
              type="button"
              className={authMode === "register" ? "active" : ""}
              onClick={() => setAuthMode("register")}
            >
              Create Account
            </button>
          </div>

          {authError && (
            <div className="error-banner" style={{ marginBottom: "16px" }} role="alert">
              {authError}
            </div>
          )}

          <form onSubmit={handleAuthSubmit}>
            {authMode === "register" && (
              <div className="form-field">
                <label htmlFor="auth-name">Your Name</label>
                <input
                  id="auth-name"
                  required
                  value={authForm.name}
                  onChange={(e) => setAuthForm({ ...authForm, name: e.target.value })}
                  placeholder="e.g. Amma / Aarav"
                />
              </div>
            )}

            <div className="form-field">
              <label htmlFor="auth-email">Email</label>
              <input
                id="auth-email"
                type="email"
                required
                value={authForm.email}
                onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })}
                placeholder="you@example.com"
              />
            </div>

            <div className="form-field">
              <label htmlFor="auth-password">Password</label>
              <input
                id="auth-password"
                type="password"
                required
                minLength={6}
                value={authForm.password}
                onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
              />
            </div>

            {authMode === "register" && (
              <div style={{ marginBottom: "16px" }}>
                <LanguageSelector
                  id="auth-lang"
                  label="Preferred Language"
                  value={authForm.preferred_language}
                  onChange={(val) => setAuthForm({ ...authForm, preferred_language: val })}
                />
              </div>
            )}

            <button type="submit" className="btn btn-primary" style={{ width: "100%" }}>
              {authMode === "login" ? "Sign In" : "Join NammaLoop"}
            </button>
          </form>
        </main>
      ) : (
        <main className="workspace-3col">
          <div
            className={`drawer-backdrop ${sidebarOpen || infoOpen ? "visible" : ""}`}
            onClick={closeDrawers}
            aria-hidden="true"
          />

          {/* Left Sidebar: Groups & Join/Create */}
          <aside className={`sidebar-panel ${sidebarOpen ? "drawer-open" : ""}`} aria-label="Family groups">
            <div>
              <div className="panel-section-title">
                <IconUsers size={15} />
                <span>Family Groups</span>
              </div>
              {sidebarError && (
                <div className="error-banner" style={{ marginBottom: "10px" }}>
                  {sidebarError}
                </div>
              )}
              <div className="group-list">
                {groups.length === 0 ? (
                  <p style={{ color: "var(--text-secondary)", fontSize: "0.88rem", margin: 0 }}>
                    Create or join a family group to start sending voice notes.
                  </p>
                ) : (
                  groups.map((g) => (
                    <button
                      key={g.id}
                      type="button"
                      className={`group-item ${selectedGroup?.id === g.id ? "active" : ""}`}
                      onClick={() => {
                        setSelectedGroup(g);
                        setSidebarOpen(false);
                      }}
                    >
                      {g.group_name}
                    </button>
                  ))
                )}
              </div>
            </div>

            <form onSubmit={handleCreateGroup}>
              <div className="form-field">
                <label htmlFor="new-group">New Family Group</label>
                <input
                  id="new-group"
                  placeholder="e.g. Madurai & Delhi Family"
                  value={newGroupName}
                  onChange={(e) => setNewGroupName(e.target.value)}
                />
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                style={{ width: "100%" }}
                disabled={!newGroupName.trim()}
              >
                Create Group
              </button>
            </form>

            <form onSubmit={handleJoinGroup}>
              <div className="form-field">
                <label htmlFor="join-code">Join via Invite Code</label>
                <input
                  id="join-code"
                  placeholder="Enter code"
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value)}
                />
              </div>
              <button
                type="submit"
                className="btn btn-secondary"
                style={{ width: "100%" }}
                disabled={!joinCode.trim()}
              >
                Join Group
              </button>
            </form>
          </aside>

          {/* Center Main Conversation */}
          <section className="chat-panel" aria-label="Conversation">
            {!selectedGroup ? (
              <div className="empty-state">
                <div className="empty-state-icon">
                  <IconUsers size={26} />
                </div>
                <h2>Welcome to NammaLoop</h2>
                <p>Create a family group or join one with an invitation code to get started.</p>
              </div>
            ) : (
              <>
                <div className="chat-header">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                      <h2>{selectedGroup.group_name}</h2>
                      <span className={`live-pill ${sseHealthy ? "" : "polling"}`}>
                        <span className="live-dot" />
                        <span>{sseHealthy ? "Live (SSE)" : "Live (Polling 3s)"}</span>
                      </span>
                    </div>
                    <small style={{ color: "var(--text-secondary)" }}>
                      Every voice note is translated and spoken in each member&apos;s preferred language.
                    </small>
                  </div>

                  <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
                    <LanguageSelector
                      id="source-lang"
                      label="Speaking"
                      value={sourceLang}
                      onChange={setSourceLang}
                      includeAuto
                    />
                    <LanguageSelector
                      id="target-lang"
                      label="Default Target"
                      value={targetLang}
                      onChange={setTargetLang}
                    />
                  </div>
                </div>

                <div className="message-list">
                  {loadingMessages ? (
                    <MessageSkeletonList />
                  ) : messages.length === 0 ? (
                    <div className="empty-state">
                      <div className="empty-state-icon">
                        <IconMic size={26} />
                      </div>
                      <h2>No messages yet</h2>
                      <p>Record your first voice message below to start the family conversation.</p>
                    </div>
                  ) : (
                    messages.map((msg) => (
                      <MessageCard
                        key={msg.id}
                        message={msg}
                        currentUserId={user.id}
                        currentUserLanguage={user.preferred_language}
                        onRetry={handleRetryMessage}
                        onCorrectLanguage={handleCorrectLanguage}
                        onDelete={handleDeleteMessage}
                      />
                    ))
                  )}
                </div>

                <AudioRecorder onSend={handleSendVoiceNote} onNotify={addToast} />
              </>
            )}
          </section>

          {/* Right Info Panel: Members, Invite, How it works */}
          <aside className={`info-panel ${infoOpen ? "drawer-open" : ""}`} aria-label="Group info">
            {selectedGroup ? (
              <>
                <div>
                  <div className="panel-section-title">
                    <IconUsers size={15} />
                    <span>Family Members ({members.length})</span>
                  </div>
                  {loadingMembers ? (
                    <MemberSkeletonList />
                  ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                      {members.map((m) => (
                        <div key={m.user_id} className="member-row">
                          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                            <span className="avatar avatar-sm">{getInitials(m.name)}</span>
                            <span style={{ fontWeight: 600, fontSize: "0.88rem" }}>{m.name}</span>
                          </div>
                          <span className="lang-direction-badge">{m.preferred_language}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <div className="panel-section-title">Invite Family</div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ width: "100%" }}
                    onClick={handleGenerateInvite}
                  >
                    Generate Invite Code
                  </button>
                  {inviteCode && (
                    <div className="invite-box" style={{ marginTop: "10px" }}>
                      <div>
                        <small style={{ display: "block", color: "var(--text-secondary)" }}>
                          Share code:
                        </small>
                        <strong>{inviteCode}</strong>
                      </div>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ padding: "4px 10px", minHeight: "34px" }}
                        onClick={handleCopyInvite}
                        aria-label="Copy invite code"
                      >
                        <IconCopy size={14} />
                        <span>Copy</span>
                      </button>
                    </div>
                  )}
                </div>

                <div>
                  <div className="panel-section-title">How It Works</div>
                  <ol className="how-it-works-list">
                    <li>Record a voice note in your language.</li>
                    <li>Sarvam Saaras v4 transcribes &amp; detects language.</li>
                    <li>Mayura v1 translates for each family member.</li>
                    <li>Bulbul v4 Flash speaks it in their language.</li>
                  </ol>
                </div>
              </>
            ) : (
              <div style={{ color: "var(--text-secondary)", fontSize: "0.88rem" }}>
                Select a family group to see members and invite codes.
              </div>
            )}
          </aside>
        </main>
      )}

      <ToastContainer toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
