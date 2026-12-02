import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Brain,
  BookOpen,
  LogOut,
  Menu,
  MessageCircle,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Users,
  Wallet,
  X,
} from "lucide-react";
import { api, type Case, type Info, type Session, type Usage } from "./api";
import { useAuth } from "./AuthContext";
import { errorText } from "./format";
import { Notice, UsageTable } from "./ui";
import { Login } from "./Login";
import { Workspace } from "./Workspace";
import { Accounts } from "./Accounts";
import { AdminPanel } from "./AdminPanel";
import { SessionSetup } from "./SessionSetup";
import { Review } from "./Review";

type Tab = "session" | "review" | "usage" | "overview" | "accounts" | "traces";

function Dashboard() {
  const { user, logout } = useAuth();
  const [tab, setTab] = useState<Tab>("session");
  const [info, setInfo] = useState<Info | null>(null);
  const [cases, setCases] = useState<Case[]>([]);
  const [caseId, setCaseId] = useState("");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [selected, setSelected] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [working, setWorking] = useState(false);
  const [usage, setUsage] = useState<Usage[]>([]);
  const [focused, setFocused] = useState(true);
  const [sidebarVisible, setSidebarVisible] = useState(true);
  const [setupOpen, setSetupOpen] = useState(false);
  const setupDialog = useRef<HTMLDialogElement>(null);
  const caseSelector = useRef<HTMLDivElement>(null);
  const sessionActive =
    selected?.stage === "interview" || selected?.stage === "presentation";
  const focusMode =
    tab === "session" &&
    sessionActive &&
    selected?.owner_id === user?.id &&
    focused;
  const showSetup = ["session", "review", "usage"].includes(tab);
  const current =
    selected && selected.owner_id === user?.id && selected.stage !== "completed"
      ? selected
      : (sessions.find(
          (item) => item.owner_id === user?.id && item.stage !== "completed",
        ) ?? null);

  async function load() {
    setBusy(true);
    setError("");
    try {
      const [config, catalog, history] = await Promise.all([
        api<Info>("/system"),
        api<Case[]>("/cases"),
        api<Session[]>("/sessions"),
      ]);
      setInfo(config);
      setCases(catalog);
      setSessions(history);
      setCaseId((previous) =>
        catalog.some((item) => item.id === previous)
          ? previous
          : (catalog[0]?.id ?? ""),
      );
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  useEffect(() => {
    if (tab !== "usage") return;
    const controller = new AbortController();
    setBusy(true);
    Promise.all(
      sessions.map((session) =>
        api<Usage[]>(
          `/sessions/${session.id}/usage`,
          undefined,
          "GET",
          controller.signal,
        ),
      ),
    )
      .then((results) =>
        setUsage(results.flat().sort((a, b) => b.created - a.created)),
      )
      .catch((error) => {
        if (!controller.signal.aborted) setError(errorText(error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [tab, sessions]);
  useEffect(() => {
    const dialog = setupDialog.current;
    if (setupOpen && dialog && !dialog.open) dialog.showModal();
    if (!setupOpen && dialog?.open) dialog.close();
  }, [setupOpen]);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 1024px)");
    const changed = () => {
      if (desktop.matches) setSetupOpen(false);
    };
    desktop.addEventListener("change", changed);
    return () => desktop.removeEventListener("change", changed);
  }, []);
  async function start() {
    if (!caseId) return;
    setBusy(true);
    setError("");
    try {
      const session = await api<Session>("/sessions", { case_id: caseId });
      setSessions((previous) => [session, ...previous]);
      setSelected(session);
      setTab("session");
      setFocused(true);
      setSetupOpen(false);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function open(session: Session) {
    setError("");
    if (selected?.id === session.id) {
      setTab("session");
      setFocused(true);
      setSetupOpen(false);
      return;
    }
    setBusy(true);
    try {
      setSelected(await api<Session>(`/sessions/${session.id}`));
      setTab("session");
      setFocused(true);
      setSetupOpen(false);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  function choosePatient() {
    if (window.matchMedia("(min-width: 1024px)").matches) {
      setSidebarVisible(true);
      requestAnimationFrame(() =>
        caseSelector.current?.querySelector("select")?.focus(),
      );
    } else setSetupOpen(true);
  }
  function navigate(next: Tab) {
    setTab(next);
    setFocused(true);
    setBusy(false);
  }
  const navigation: { id: Tab; icon: ReactNode; text: string }[] = [
    { id: "session", icon: <MessageCircle />, text: "Session" },
    { id: "review", icon: <BookOpen />, text: "My Review" },
    { id: "usage", icon: <Wallet />, text: "My Usage" },
    ...(user?.role === "admin"
      ? [
          {
            id: "overview" as const,
            icon: <Activity />,
            text: "Dashboard & Costs",
          },
          { id: "traces" as const, icon: <ShieldCheck />, text: "Debug" },
          { id: "accounts" as const, icon: <Users />, text: "Users" },
        ]
      : []),
  ];
  const setup = (
    <SessionSetup
      cases={cases}
      caseId={caseId}
      current={current}
      busy={busy || working}
      onSelect={setCaseId}
      onStart={() => void start()}
      onResume={() => {
        if (current) void open(current);
      }}
    />
  );
  return (
    <div className={`workspace-shell ${focusMode ? "focused-session" : ""}`}>
      {!focusMode && showSetup && sidebarVisible && (
        <aside className="setup-pane" aria-label="Session setup">
          <div ref={caseSelector}>{setup}</div>
        </aside>
      )}
      <main className="workspace-main">
        {focusMode ? (
          <header className="focus-header">
            <button
              className="secondary"
              disabled={working}
              onClick={() => setFocused(false)}
            >
              <ArrowLeft size={16} />
              Back to workspace
            </button>
            <span className="focus-brand">
              <Brain size={20} />
              Learning Buddy
            </span>
            <span className="badge good">Session active</span>
          </header>
        ) : (
          <header className="workspace-header">
            <div className="workspace-toolbar">
              <div className="workspace-user">
                {showSetup && (
                  <>
                    <button
                      className="icon-button mobile-setup-toggle"
                      aria-label="Open session setup"
                      onClick={() => setSetupOpen(true)}
                    >
                      <Menu size={20} />
                    </button>
                    <button
                      className="icon-button desktop-setup-toggle"
                      aria-label={
                        sidebarVisible
                          ? "Hide session setup"
                          : "Show session setup"
                      }
                      onClick={() => setSidebarVisible((previous) => !previous)}
                    >
                      {sidebarVisible ? (
                        <PanelLeftClose size={20} />
                      ) : (
                        <PanelLeftOpen size={20} />
                      )}
                    </button>
                  </>
                )}
                <span className="user-avatar">
                  {user?.username.slice(0, 2).toUpperCase()}
                </span>
                <strong>{user?.username}</strong>
              </div>
              <nav
                aria-label="Main navigation"
                className="workspace-navigation"
              >
                {navigation.map((item) => (
                  <button
                    key={item.id}
                    aria-current={tab === item.id ? "page" : undefined}
                    disabled={working}
                    onClick={() => navigate(item.id)}
                  >
                    {item.icon}
                    {item.text}
                  </button>
                ))}
              </nav>
              <button
                className="sign-out"
                disabled={working}
                onClick={() =>
                  void logout().catch((error) => setError(errorText(error)))
                }
              >
                <LogOut size={17} />
                <span>Sign Out</span>
              </button>
            </div>
          </header>
        )}
        <div
          className={`workspace-scroll ${focusMode ? "interview-scroll" : ""}`}
        >
          <div
            className={`workspace-content ${focusMode ? "interview-content" : ""}`}
          >
            <div className="mode-note">
              <ShieldCheck size={15} />
              <span>{info?.disclosure ?? "Loading workspace…"}</span>
            </div>
            {error && (
              <Notice>
                {error}
                <button className="text-button" onClick={() => void load()}>
                  Refresh workspace
                </button>
              </Notice>
            )}
            {busy && (
              <p role="status" className="loading-note">
                Loading workspace…
              </p>
            )}
            {tab === "session" &&
              (selected && info ? (
                <Workspace
                  key={selected.id}
                  session={selected}
                  info={info}
                  onBusyChange={setWorking}
                  onChange={(session) => {
                    setSelected(session);
                    setSessions((previous) =>
                      previous.map((item) =>
                        item.id === session.id ? session : item,
                      ),
                    );
                  }}
                />
              ) : (
                <section className="welcome-session card">
                  <div className="welcome-icon">
                    <Users size={28} />
                  </div>
                  <h1>Start New Session</h1>
                  <p>
                    Choose a patient profile to practise an interview, present
                    the case and receive feedback.
                  </p>
                  <button
                    className="primary"
                    onClick={choosePatient}
                    disabled={busy}
                  >
                    Choose patient
                    <ArrowRight size={17} />
                  </button>
                  <div className="welcome-stages">
                    <span>1. Interview</span>
                    <span>2. Case presentation</span>
                    <span>3. Feedback</span>
                  </div>
                </section>
              ))}
            {tab === "review" && (
              <Review
                sessions={sessions}
                busy={busy}
                admin={user?.role === "admin"}
                onRefresh={() => void load()}
                onOpen={(session) => void open(session)}
              />
            )}
            {tab === "usage" && (
              <>
                <div className="section-heading">
                  <div>
                    <h1>My Usage</h1>
                    <p className="muted">
                      Calls, timing and estimated costs across your recent
                      sessions.
                    </p>
                  </div>
                </div>
                <section className="card">
                  <UsageTable events={usage} />
                </section>
              </>
            )}
            {tab === "accounts" && <Accounts />}
            {(tab === "overview" || tab === "traces") && (
              <AdminPanel key={tab} tab={tab} />
            )}
          </div>
        </div>
      </main>
      <dialog
        ref={setupDialog}
        className="mobile-setup-dialog"
        aria-labelledby="setup-dialog-title"
        onCancel={() => setSetupOpen(false)}
        onClose={() => setSetupOpen(false)}
      >
        <header>
          <h2 id="setup-dialog-title">Session setup</h2>
          <button
            className="icon-button"
            aria-label="Close session setup"
            onClick={() => setSetupOpen(false)}
          >
            <X size={21} />
          </button>
        </header>
        {setup}
      </dialog>
    </div>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading)
    return (
      <div className="initial-loading" role="status">
        <Brain />
        Opening your workspace…
      </div>
    );
  return user ? <Dashboard /> : <Login />;
}
