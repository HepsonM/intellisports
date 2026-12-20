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

// Lista ao vivo (19/12/2026): ordem, filtro atual e filtros guardados neste aparelho. Só mudam a tela.
export type LiveSort = "minute" | "pressure" | "goal" | "goal10";
export type LiveFilter = {
  pressure: number | null; // pressão agora (0–100) do time que mais pressiona
  appm: number | null; // APPM próprio dos últimos 10 min do time que mais ataca
  from: number | null; // minuto
  to: number | null;
  score: "any" | "level" | "one"; // qualquer, empate, diferença de até 1
};
export type SavedFilter = { name: string; filter: LiveFilter };
export const EMPTY_FILTER: LiveFilter = { pressure: null, appm: null, from: null, to: null, score: "any" };

type LiveViewState = {
  sort: LiveSort;
  filter: LiveFilter;
  saved: SavedFilter[];
  setSort: (sort: LiveSort) => void;
  setFilter: (filter: LiveFilter) => void;
  saveFilter: (item: SavedFilter) => void;
  removeFilter: (name: string) => void;
};

export const useLiveView = create<LiveViewState>()(
  persist(
    (set) => ({
      sort: "minute",
      filter: EMPTY_FILTER,
      saved: [],
      setSort: (sort) => set({ sort }),
      setFilter: (filter) => set({ filter }),
      saveFilter: (item) => set((s) => ({ saved: [...s.saved.filter((x) => x.name !== item.name), item] })),
      removeFilter: (name) => set((s) => ({ saved: s.saved.filter((x) => x.name !== name) })),
    }),
    { name: "is-live-view" },
  ),
);
