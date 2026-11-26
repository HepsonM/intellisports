import { create } from "zustand";
import { persist } from "zustand/middleware";

// O token de acesso fica só na memória: some ao fechar a aba e nunca vai para o localStorage.
// A sessão é retomada pelo refresh token, guardado em cookie httpOnly.
type AuthState = {
  accessToken: string | null;
  setAccessToken: (token: string | null) => void;
};

export const useAuth = create<AuthState>()((set) => ({
  accessToken: null,
  setAccessToken: (accessToken) => set({ accessToken }),
}));

type PrefsState = {
  theme: "dark" | "light";
  colorblind: boolean;
  toggleTheme: () => void;
  toggleColorblind: () => void;
  // Diário: valor de cada entrada simulada só para exibir o lucro em reais (null = em unidades).
  entryStake: number | null;
  setEntryStake: (value: number | null) => void;
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
};

export const usePrefs = create<PrefsState>()(
  persist(
    (set) => ({
      theme: "dark",
      colorblind: false,
      toggleTheme: () => set((s) => ({ theme: s.theme === "dark" ? "light" : "dark" })),
      toggleColorblind: () => set((s) => ({ colorblind: !s.colorblind })),
      entryStake: null,
      setEntryStake: (entryStake) => set({ entryStake }),
      sidebarCollapsed: false,
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
    }),
    { name: "is-prefs" },
  ),
);
