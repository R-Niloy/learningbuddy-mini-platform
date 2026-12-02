import { useState, type FormEvent } from "react";
import { ArrowRight, Brain, CircleHelp, ShieldCheck } from "lucide-react";
import { useAuth } from "./AuthContext";
import { errorText } from "./format";
import { Notice } from "./ui";

export function Login() {
  const { login } = useAuth();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const data = new FormData(event.currentTarget);
    try {
      await login(String(data.get("username")), String(data.get("password")));
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login-layout">
      <section className="login-form">
        <div className="login-brand">
          <span className="brand-icon">
            <Brain />
          </span>
          <h1>Learning Buddy</h1>
          <p>Clinical interview training</p>
        </div>
        <div className="form-inner">
          <h2>Sign in</h2>
          <p className="muted">
            Sign in with a local learner or administrator account.
          </p>
          <form onSubmit={submit}>
            <label>
              Username
              <input
                name="username"
                autoComplete="username"
                required
                maxLength={60}
              />
            </label>
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
              />
            </label>
            {error && <Notice>{error}</Notice>}
            <button className="primary wide" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
              <ArrowRight size={17} />
            </button>
          </form>
          <div className="setup-note">
            <CircleHelp size={18} />
            <p>
              First visit? Run the <code>bootstrap</code> setup command in the
              README to create your local accounts.
            </p>
          </div>
        </div>
        <p className="login-disclosure">
          <ShieldCheck size={16} />
          Fictional cases for practice
        </p>
      </section>
    </main>
  );
}
