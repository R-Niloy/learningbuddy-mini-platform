import { useEffect, useState, type FormEvent } from "react";
import { Plus } from "lucide-react";
import { api, type Account } from "./api";
import { useAuth } from "./AuthContext";
import { errorText } from "./format";
import { Notice } from "./ui";

export function Accounts() {
  const { user } = useAuth();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const load = () => api<Account[]>("/admin/users").then(setAccounts);
  useEffect(() => {
    load()
      .catch((error) => setError(errorText(error)))
      .finally(() => setLoading(false));
  }, []);
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setError("");
    try {
      await api("/admin/users", {
        username: data.get("username"),
        password: data.get("password"),
        role: data.get("role"),
      });
      form.reset();
      await load();
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function toggle(account: Account) {
    setBusy(true);
    setError("");
    try {
      await api(
        `/admin/users/${account.id}`,
        { active: !account.active },
        "PATCH",
      );
      await load();
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">Access control</span>
          <h2>People and permissions</h2>
          <p className="muted">
            Learners access their own sessions. Administrators can review
            sessions, usage and diagnostics.
          </p>
        </div>
      </div>
      {error && <Notice>{error}</Notice>}
      <div className="account-grid">
        <section className="card">
          {loading ? (
            <p>Loading accounts…</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Username</th>
                    <th>Role</th>
                    <th>Access</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {accounts.map((account) => (
                    <tr key={account.id}>
                      <td>
                        <strong>{account.username}</strong>
                        {account.id === user?.id && <small>You</small>}
                      </td>
                      <td>{account.role}</td>
                      <td>
                        <span
                          className={`badge ${account.active ? "good" : "warm"}`}
                        >
                          {account.active ? "Active" : "Disabled"}
                        </span>
                      </td>
                      <td>
                        <button
                          className="text-button"
                          disabled={busy || account.id === user?.id}
                          onClick={() => void toggle(account)}
                        >
                          {account.active ? "Disable" : "Enable"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <form className="card account-form" onSubmit={create}>
          <h3>Create an account</h3>
          <label>
            New username
            <input name="username" pattern="[a-zA-Z0-9_.-]{3,40}" required />
          </label>
          <label>
            Temporary password
            <input
              name="password"
              type="password"
              minLength={12}
              maxLength={128}
              required
              autoComplete="new-password"
            />
          </label>
          <label>
            Role
            <select name="role">
              <option value="learner">Learner</option>
              <option value="admin">Administrator</option>
            </select>
          </label>
          <button className="primary" disabled={busy}>
            <Plus size={16} />
            Create account
          </button>
          <small>
            Use at least 12 characters. Share the password separately.
          </small>
        </form>
      </div>
    </>
  );
}
