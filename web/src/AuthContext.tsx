import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, type Identity } from "./api";

const Auth = createContext<{
  user: Identity | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
} | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Identity | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    api<Identity>("/auth/me", undefined, "GET", controller.signal)
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
    const expire = () => setUser(null);
    window.addEventListener("session-expired", expire);
    return () => {
      controller.abort();
      window.removeEventListener("session-expired", expire);
    };
  }, []);
  return (
    <Auth.Provider
      value={{
        user,
        loading,
        login: async (username, password) =>
          setUser(await api<Identity>("/auth/login", { username, password })),
        logout: async () => {
          await api("/auth/logout", {});
          setUser(null);
        },
      }}
    >
      {children}
    </Auth.Provider>
  );
}

export function useAuth() {
  const context = useContext(Auth);
  if (!context) throw new Error("AuthProvider is required.");
  return context;
}
