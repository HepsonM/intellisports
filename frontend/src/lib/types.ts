export type Me = { email: string; totp_enabled: boolean };

export type ConnectionStatus = "connected" | "error" | "not_tested" | "not_configured";

export type Connection = {
  provider: string;
  name: string;
  description: string;
  fields: string[];
  available: boolean;
  available_phase: number;
  testable: boolean;
  status: ConnectionStatus;
  source: "database" | "env" | null;
  masked: Record<string, string>;
  last_tested_at: string | null;
  last_error_code: string | null;
  notice: string | null;
};

export type ConnectionTest = {
  ok: boolean;
  code: string;
  message: string;
  facts: Record<string, string>;
  connection: Connection;
};

export type OnboardingStep = { id: number; title: string; phase: number; available: boolean; completed: boolean };

export type Onboarding = { current_step: number; progress_pct: number; steps: OnboardingStep[] };

export type SeasonCoverage = {
  league: string;
  season: string;
  matches: number;
  with_time: number;
  with_stats: number;
  with_xg: number;
  closing_1x2: Record<string, number>;
};

export type MarginRow = {
  league: string;
  market: string;
  bookmaker: string;
  phase: "pre_closing" | "closing";
  mean_margin: number;
  markets: number;
};

export type SourceCheck = {
  league: string;
  reference: string;
  matches: number;
  mean_abs_diff: number;
  mean_home_diff: number;
  pinnacle_margin: number;
};

export type FixtureStatus = "scheduled" | "live" | "finished" | "postponed" | "cancelled";

export type Fixture = {
  id: number;
  league: string;
  season: string;
  matchday: number | null;
  kickoff_utc: string;
  status: FixtureStatus;
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
};

export type FixturesResponse = {
  last_sync_at: string | null;
  window_start: string;
  window_end: string;
  fixtures: Fixture[];
};

export type Pause = { paused: boolean; paused_until: string | null; min_days: number; max_days: number };

// --- Avaliador (Fase 3) ---

export type TrialKind = "strategy" | "model" | "control";
export type RunStatus = "running" | "done" | "error" | "invalid";
export type VerdictStatus = "aprovado" | "reprovado" | "inconclusivo" | "controle";

export type TrialSummary = {
  id: string;
  registered_at: string;
  kind: TrialKind;
  name: string;
  counts_in_n: boolean;
  leagues: string[];
  evaluation_seasons: string[];
  markets: string[];
  latest_status: RunStatus | null;
  verdict: VerdictStatus | null;
  bets: number | null;
  roi: number | null;
  clv_pinnacle: number | null;
};

export type TrialList = { trials_in_n: number; trials: TrialSummary[] };

export type RunView = {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: RunStatus;
  trials_at_run: number;
  error_code: string | null;
  error_message: string | null;
};

export type BreakdownRow = {
  key: string;
  bets: number;
  staked: number;
  profit: number;
  roi: number | null;
  clv_pinnacle: number | null;
};

export type ClvStats = {
  n: number;
  mean: number;
  median: number;
  positive_share: number;
  t: number | null;
  p: number | null;
};

export type BettingReport = {
  bets: number;
  staked?: number;
  profit?: number;
  roi?: number;
  roi_ci?: [number, number] | null;
  hit_rate?: number;
  average_odd?: number;
  average_edge?: number | null;
  final_bankroll?: number;
  max_drawdown?: number;
  ruined_at?: string | null;
  skipped_for_funds?: number;
  sharpe?: number | null;
  psr?: number | null;
  dsr?: number | null;
  trials?: number;
  clv?: Record<string, ClvStats>;
  by_season?: BreakdownRow[];
  by_league?: BreakdownRow[];
  by_market?: BreakdownRow[];
  by_odds_band?: BreakdownRow[];
  by_stretch?: BreakdownRow[];
  bankroll?: [string, number][];
};

export type CalibrationBin = { low: number; high: number; n: number; predicted: number; observed: number };

export type BenchmarkComparison = {
  n: number;
  model_log_loss: number;
  log_loss: number;
  model_brier: number;
  brier: number;
  log_loss_diff: [number, number, number] | null;
};

export type ForecastSection = {
  n: number;
  model: { log_loss: number; brier: number };
  benchmarks: Record<string, BenchmarkComparison>;
  calibration: CalibrationBin[];
};

export type Verdict = { status: VerdictStatus; checks: { name: string; ok: boolean; detail: string }[] };

export type TrialReport = {
  matches: number;
  forecast: Record<string, ForecastSection>;
  betting: BettingReport;
  verdict: Verdict;
  // Explicação do modelo, quando ele tem (ex.: pesos do meta-modelo).
  model?: {
    name: string;
    fits: number;
    train_1x2: number;
    coefficients_1x2?: Record<string, Record<string, number>>;
    coefficients_ou?: Record<string, number>;
  };
};

export type TrialDetail = TrialSummary & {
  hypothesis: string;
  expected_result: string | null;
  config: Record<string, unknown>;
  config_hash: string;
  runs: RunView[];
  report: TrialReport | null;
  official_run_id: string | null;
};

export type EvaluationOptions = {
  leagues: { id: string; name: string; seasons: string[] }[];
  models: { name: string; label: string; control_only: boolean }[];
  markets: string[];
  rules: string[];
  price_sources: string[];
  devig_methods: string[];
  clv_references: string[];
  limits: { max_stake_fraction: number; max_kelly_fraction: number; min_odds: number; max_odds: number };
  criteria: {
    min_bets: number;
    clv_reference: string;
    clv_max_p: number;
    min_dsr: number;
    min_positive_seasons: number;
  };
};

// --- Fase 5: banca fictícia, apostas no papel, sinais e odds ---------------------------------------------------

export type RiskCheck = { name: string; ok: boolean; detail: string };

export type RiskLimits = {
  stake_fraction: number;
  kelly_fraction: number;
  daily_loss: number;
  drawdown: number;
  round_exposure: number;
  min_odds: number;
  max_odds: number;
};

export type Bankroll = {
  initial: number;
  balance: number;
  profit: number;
  roi: number | null;
  open_stakes: number;
  open_bets: number;
  settled_bets: number;
  hit_rate: number | null;
  peak: number;
  daily_loss: number;
  drawdown: number;
  can_bet: boolean;
  kill_switch: boolean;
  auto_mode: boolean;
  drawdown_paused_at: string | null;
  review_available_at: string | null;
  can_review: boolean;
  checks: RiskCheck[];
  limits: RiskLimits;
  ceilings: RiskLimits;
  clv: { reference: string; n: number; mean: number }[];
  curve: { at: string; balance: number }[];
  can_change_initial: boolean;
  min_initial: number;
  max_initial: number;
  min_stake: number;
  odds_max_age_minutes: number;
  review_days: number;
};

export type PaperBet = {
  id: string;
  match_id: number;
  league: string;
  home: string;
  away: string;
  kickoff_utc: string;
  created_at: string;
  origin: "manual" | "signal";
  market: string;
  line: number;
  selection: string;
  odd: number;
  odds_captured_at: string;
  expected_profit: number | null;
  stake: number;
  status: "open" | "settled" | "void";
  outcome: string | null;
  profit: number | null;
  settled_at: string | null;
  home_goals: number | null;
  away_goals: number | null;
  clv: Record<string, number>;
  checks: RiskCheck[];
};

export type RiskEvent = { at: string; kind: string; detail: string };

export type BetPreview = {
  approved: boolean;
  stake: number;
  odd: number;
  odds_captured_at: string;
  checks: RiskCheck[];
  potential_profit: number;
};

export type MarketPrices = { bookmaker: string; market: string; line: number; prices: Record<string, number> };

export type MatchOdds = {
  match_id: number;
  league: string;
  matchday: number | null;
  kickoff_utc: string;
  home: string;
  away: string;
  captured_at: string | null;
  fresh: boolean;
  markets: MarketPrices[];
};

export type UpcomingOdds = {
  credits_remaining: number | null;
  credit_reserve: number;
  credits_per_refresh: number;
  odds_max_age_minutes: number;
  leagues: {
    league: string;
    last_captured_at: string | null;
    events: number | null;
    linked: number | null;
    unmatched: string[];
  }[];
  matches: MatchOdds[];
};

export type Signal = {
  id: string;
  trial_id: string;
  trial_name: string;
  match_id: number;
  league: string;
  home: string;
  away: string;
  kickoff_utc: string;
  created_at: string;
  market: string;
  line: number;
  selection: string;
  odd: number;
  odds_captured_at: string;
  model_probability: number | null;
  market_probability: number | null;
  expected_profit: number;
  explanation: string;
  status: "pending" | "approved" | "rejected" | "vetoed" | "expired";
  decided_at: string | null;
  veto_reasons: string[];
};

export type SignalsView = {
  components: { id: string; name: string; kind: string; leagues: string[]; markets: string[] }[];
  trials_registered: number;
  signals: Signal[];
};

export type GenerateResult = { components: number; matches: number; created: number; notes: string[] };

// --- Fase 6: Claude (orçamento), Notícias e Professor ------------------------------------------------------------

export type LlmUsage = {
  monthly_budget_usd: number;
  spent_usd: number;
  remaining_usd: number;
  month_start: string;
  news_model: string;
  professor_model: string;
  by_purpose: Record<string, number>;
  calls: number;
  recent: {
    at: string;
    purpose: string;
    model: string;
    input_tokens: number;
    output_tokens: number;
    cache_read_tokens: number;
    web_searches: number;
    cost_usd: number;
    ok: boolean;
    error_code: string | null;
  }[];
  models: { id: string; label: string; input: number; output: number }[];
  max_budget_usd: number;
  web_search_usd: number;
};

export type NewsNote = {
  id: number;
  team: string | null;
  kind: string;
  status: string;
  player: string | null;
  summary: string;
  created_at: string;
  source: string;
  link: string;
  title: string;
  published_at: string;
};

export type NewsView = {
  league: string;
  feeds: {
    id: string;
    name: string;
    league: string;
    last_fetched_at: string | null;
    status: string | null;
    items: number | null;
  }[];
  pending_items: number;
  matches: { match_id: number; kickoff_utc: string; home: string; away: string; notes: NewsNote[] }[];
  other_notes: NewsNote[];
  items: { source: string; title: string; link: string; published_at: string; analyzed: boolean }[];
};

export type ProfessorNote = {
  id: number;
  kind: string;
  ref: string;
  created_at: string;
  model: string;
  text: string;
  cost_usd: number;
};

export type TeamForm = {
  team: string;
  results: string;
  games: number;
  goals_for: number | null;
  goals_against: number | null;
  yellow: number | null;
  red: number | null;
  opponent_yellow: number | null;
  corners: number | null;
  card_games: number;
};

export type MatchContext = {
  match_id: number;
  home: TeamForm;
  away: TeamForm;
  head_to_head: {
    games: {
      kickoff_utc: string;
      league: string;
      season: string;
      home: string;
      away: string;
      home_goals: number;
      away_goals: number;
    }[];
    home_wins: number;
    draws: number;
    away_wins: number;
    average_goals: number | null;
    over_2_5: number | null;
    both_scored: number | null;
  };
  notes: string[];
};

// --- Fase 7: ao vivo, pressão e alertas ---------------------------------------------------------------------------

export type LiveTrack = {
  id: number;
  match_id: number;
  home: string;
  away: string;
  league: string;
  status: "active" | "finished" | "stopped" | "error";
  started_at: string;
  last_polled_at: string | null;
  polls: number;
  interval_seconds: number;
  last_error: string | null;
  error_message: string | null;
  source: string;
};

export type LiveOverview = {
  matches: {
    match_id: number;
    league: string;
    kickoff_utc: string;
    status: string;
    home: string;
    away: string;
    home_goals: number | null;
    away_goals: number | null;
    tracked: boolean;
    auto_source: string | null;
  }[];
  tracks: LiveTrack[];
  quota_remaining: number | null;
  max_active: number;
  interval_seconds: number;
};

export type LiveStat = {
  key: string;
  home_total: number;
  away_total: number;
  home_per_min: number | null;
  away_per_min: number | null;
  home_last5: number | null;
  away_last5: number | null;
  home_last10: number | null;
  away_last10: number | null;
};

export type LiveAlert = {
  id: number;
  rule: string;
  minute: number;
  at: string;
  message: string;
  side?: "home" | "away" | null;
  market?: string | null;
  line?: number | null;
  odd?: number | null;
  fair?: number | null;
  status?: string | null;
  profit?: number | null;
};

export type LiveMarketRow = {
  market: "1x2" | "next_goal" | "ou";
  line: number | null;
  n: number | null;
  overround: number;
  selections: { key: string; odd: number; fair: number; model: number | null }[];
};

export type LiveMarket = {
  captured_at: string;
  minute: number | null;
  blocked: boolean;
  rows: LiveMarketRow[];
};

export type LiveAction = {
  minute: number;
  side: "home" | "away";
  kind: "shot_on" | "shot_off" | "corner";
  count: number;
  who: string[];
  after_gap?: boolean; // somado de um trecho sem fotos (não aconteceu naquele minuto)
};

export type LiveWindow = {
  key: "all" | "1H" | "2H" | "last15";
  label: string;
  pressure: [number, number];
  dominance: number | null;
  stats: Record<string, [number, number]>;
  possession_home: number | null;
  incomplete?: boolean; // houve trecho sem fotos dentro do período
};

export type MatchLive = {
  gaps?: [number, number][]; // trechos sem fotos com a bola rolando (minuto antes, minuto depois)
  market: LiveMarket | null;
  prematch: { home: number; draw: number; away: number; book: string; captured_at: string } | null;
  actions: LiveAction[];
  possession_recent: [number, number][];
  peaks: [number, "home" | "away"][];
  windows: LiveWindow[];
  strong_pressure: "home" | "away" | null;
  superiority: "home" | "away" | null;
  formation: Record<string, string>;
  match_id: number;
  league: string;
  home: string;
  away: string;
  kickoff_utc: string;
  status: string;
  minute: number | null;
  home_goals: number | null;
  away_goals: number | null;
  last_update: string | null;
  pressure: { minute: number; home: number; away: number }[];
  probabilities: {
    minute: number;
    home: number;
    draw: number;
    away: number;
    over_2_5: number;
    next_goal_home: number;
    next_goal_away: number;
    no_more_goals: number;
  }[];
  lambdas: [number, number];
  lambdas_source: string;
  events: { minute: number; extra: number; side: "home" | "away"; type: string; detail: string; player: string }[];
  stats: LiveStat[];
  alerts: LiveAlert[];
  rules?: {
    rule_id: number;
    name: string;
    side: "home" | "away" | null;
    done: number;
    total: number;
    items: [string, boolean][];
    fired: boolean;
  }[];
  delay_note: string;
  source: string;
  sources: string[];
  players: LivePlayer[];
};

export type BoardRow = {
  match_id: number;
  league: string;
  kickoff_utc: string;
  status: "live" | "scheduled" | "finished";
  minute: number | null;
  period: string | null;
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
  source: string | null;
  stats: Record<string, [number, number]>;
  pressure_now: [number, number] | null;
  momentum: [number, number, number][]; // mini gráfico: minuto, mandante, visitante (só ao vivo)
  hot: "home" | "away" | null;
  superiority: "home" | "away" | null;
  next_goal: [number, number, number] | null;
  appm_10?: [number, number] | null;
  goal_10?: [number, number] | null;
  alerts_recent: number;
  last_update: string | null;
  probs: [number, number, number] | null; // mandante, empate, visitante agora (modelo ao vivo v2)
  reds: [number, number];
  market: { home: number; draw: number; away: number; book: string; captured_at: string } | null;
  result: "home" | "draw" | "away" | null;
  result_prob: number | null;
  league_name: string;
  league_country: string;
  league_order: number;
  home_api_id: number | null;
  away_api_id: number | null;
  data_minutes: number;
  gaps?: [number, number][];
  stale?: boolean; // bola rolando e a última foto tem mais de 5 min
  recent?: { type: "goal" | "red"; side: "home" | "away"; minute: number } | null;
  big_chance?: { side: "home" | "away"; minute: number; xg: number } | null;
};

export type LiveBoard = {
  rows: BoardRow[];
  generated_at: string;
  strong_level: number;
  strong_minutes: number;
  strong_window: number;
  superiority_gap: number;
  quota_remaining: number | null;
};

export type LivePlayer = {
  player_id: number;
  side: "home" | "away";
  name: string;
  number: number | null;
  starter: boolean;
  formation_field: string | null;
  stats: Record<string, number>;
};

export type AlertRuleConfig = {
  minute_from: number;
  minute_to: number;
  score_state: "any" | "level" | "home_ahead" | "away_ahead" | "not_level";
  max_total_goals: number | null;
  pressure_side: "none" | "home" | "away" | "either" | "losing" | "favorite";
  pressure_min: number;
  pressure_minutes: number;
  min_shots_on_10: number;
  min_corners_10: number;
  min_shots_10: number;
  min_xg_10: number;
  min_possession_5: number;
  red_card: "any" | "opponent_down" | "no_red" | "focus_not_down";
  require_strong_pressure: boolean;
  min_fouls_10: number;
  min_cards: number;
  max_cards: number | null;
  target:
    | "next_goal_side"
    | "over_main"
    | "next_corner_side"
    | "corners_over_main"
    | "cards_over_main"
    | "goals_limit_ft"
    | "goals_limit_ht"
    | "corners_limit_ft"
    | "corners_limit_ht"
    | "corners_asian_next"
    | "corners_asian_ht"
    | "corners_asian_main"
    | "corners_asian_main_ht"
    | "corner_race"
    | "pre_over25"
    | "pre_under25"
    | "pre_home"
    | "pre_away";
  race_n: number;
  min_total_corners: number;
  max_total_corners: number | null;
  max_goal_diff: number | null;
  scenarios?: ("level" | "favorite_behind_by_1" | "leader_down_by_1")[];
  min_shots_on_total?: number;
  min_possession_total?: number;
  max_possession_total?: number | null;
  focus_not_favorite?: boolean;
  min_appm_total?: number;
  min_appm_10?: number;
  min_cg_total?: number;
  focus_score?: "level_or_behind_1" | "level_or_behind" | "behind" | "ahead" | null;
  recent_shots_on_or?: number;
  recent_appm_or?: number;
  min_corners_5?: number;
  min_shots_5?: number;
  min_activity_10?: number;
  no_goal_from?: number | null;
  no_goal_to?: number | null;
  min_shot_rate_total?: number;
  // Regras pré-live (avaliadas antes do apito) usam a mesma tabela: `kind` as separa.
  kind?: "prelive";
  cooldown_minutes: number;
  min_odd?: number | null;
  max_odd?: number | null;
  min_corner_lead_ht?: number;
  min_peak_pressure_ht?: number;
  max_line_ahead?: number | null;
};

export type PreliveRuleConfig = {
  kind: "prelive";
  leagues: string[];
  target: "pre_over25" | "pre_under25" | "pre_home" | "pre_away";
  min_games: number;
  min_over25: number;
  max_over25: number;
  min_over15: number;
  min_btts: number;
  min_home_win: number;
  min_away_win: number;
  min_edge: number | null;
  odd_min: number;
  odd_max: number;
};

export type AlertRuleView = {
  id: number;
  name: string;
  hypothesis: string;
  config: AlertRuleConfig;
  active: boolean;
  created_at: string;
  alerts: number;
  evaluated: number;
  goal_after: number;
  target: AlertRuleConfig["target"];
  with_odds: number;
  settled: number;
  wins: number;
  profit: number;
  avg_odd: number | null;
  market_prob: number | null;
  conditions: string[];
};

export type AlertRules = {
  rules: AlertRuleView[];
  trials_in_n: number;
  defaults_missing: number;
  follow_up_minutes: number;
  defaults: AlertRuleConfig;
};

// --- Tabela de frequências ("Jogos · Gols") -----------------------------------------------------------------------

export type FrequencyCell = {
  market: string;
  hits: number;
  n: number;
  frequency: number | null;
  fair_odd: number | null;
  margin: number | null;
  market_probability: number | null;
  market_odd: number | null;
  difference: number | null;
};

export type FrequencyTable = {
  date: string;
  markets: Record<string, string>;
  games_per_side: number;
  matches: {
    match_id: number;
    league: string;
    kickoff_utc: string;
    status: string;
    home: string;
    away: string;
    home_goals: number | null;
    away_goals: number | null;
    home_games: number;
    away_games: number;
    cells: FrequencyCell[];
  }[];
  leagues: { league: string; season: string; games: number; goals_per_game: number | null; over_2_5: number | null }[];
};

// --- Fase 8: notificações, componentes e Modo Automático --------------------------------------------------------

export type NotificationItem = {
  id: number;
  created_at: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  read: boolean;
};

export type NotificationsView = {
  unread: number;
  items: NotificationItem[];
  kinds: { id: string; label: string; explain: string; muted: boolean }[];
  browser: boolean;
};

export type ComponentState = {
  trial_id: string;
  name: string;
  status: "active" | "disabled";
  checked_at: string | null;
  bets_with_closing: number | null;
  mean_clv: number | null;
};

// --- Observação no papel (Fase 9) ---

export type ObservationQuestion = {
  id: string;
  name: string;
  counts_in_n: boolean;
  hypothesis: string;
  criterion: string;
  sample?: string;
  stop_rule?: string;
};

export type ObservationProtocol = {
  version: number;
  min_days: number;
  questions: ObservationQuestion[];
  auto_track_rule: string;
};

export type ClvStat = { n: number; mean: number; p_value: number | null };

export type BetsBlock = {
  bets: number;
  open: number;
  settled: number;
  won: number;
  staked: number;
  profit: number;
  roi: number | null;
  roi_ci: [number, number] | null;
  clv: Record<string, ClvStat>;
};

export type PressureSection = {
  games: number;
  goals: number;
  qualified: number;
  min_goals: number;
  ready: boolean;
  result: {
    qualified: number;
    observed_rate: number | null;
    expected_rate: number | null;
    z: number | null;
    p_value: number | null;
  } | null;
  verdict: "approved" | "rejected" | "inconclusive" | null;
};

export type PressureV2Section = {
  registered: boolean;
  protocol: Record<string, unknown>;
  registered_at?: string;
  protocol_hash?: string;
  target?: number;
  games?: number;
  games_without_odds?: number;
  goals?: number;
  qualified?: number;
  ready?: boolean;
  result?: PressureSection["result"];
  verdict?: PressureSection["verdict"];
  frozen_at?: string;
};

export type AlertRuleReport = {
  rule_id: number;
  name: string;
  active: boolean;
  alerts: number;
  evaluated: number;
  goal_rate: number | null;
  expected_rate: number | null;
};

export type EarlyCornersSection = {
  registered: boolean;
  registered_at?: string;
  protocol_hash?: string;
  protocol: Record<string, unknown>;
  calibration_target?: number;
  test_target?: number;
  calibration_games?: number;
  test_games?: number;
  skipped?: number;
  calibration?: { m: number; rate: number; frozen_at: string } | null;
  ready?: boolean;
  result?: {
    bets: number;
    over_bets: number;
    won: number;
    roi: number | null;
    roi_ci: [number, number] | null;
    p_value: number | null;
    verdict: "approved" | "rejected" | "inconclusive";
  } | null;
};

export type GoalSignalSection = {
  registered: boolean;
  registered_at?: string;
  protocol_hash?: string;
  protocol?: Record<string, unknown>;
  train_games?: number;
  train_target?: number;
  test_games?: number;
  test_target?: number;
  weights?: Record<string, number> | null;
  ready?: boolean;
  result?: {
    games: number;
    observations: number;
    goals: number;
    base_log_loss: number | null;
    model_log_loss: number | null;
    gain: number | null;
    p_value: number | null;
    verdict: "approved" | "rejected" | "inconclusive";
  } | null;
};

export type PressureOddsSection = {
  registered: boolean;
  registered_at?: string;
  protocol_hash?: string;
  protocol: Record<string, unknown>;
  target?: number;
  games?: number;
  collected?: number;
  ready?: boolean;
  result?: {
    entries: number;
    won: number;
    hit_rate: number | null;
    market_prob: number | null;
    roi: number | null;
    roi_ci: [number, number] | null;
    p_value: number | null;
    verdict: "approved" | "rejected" | "inconclusive";
  } | null;
};

export type LineValueResult = {
  entries: number;
  won: number;
  hit_rate: number | null;
  model_prob: number | null;
  market_prob: number | null;
  roi: number | null;
  roi_ci: [number, number] | null;
  p_value: number | null;
  clv: number | null;
  clv_entries: number;
  verdict: "approved" | "rejected" | "inconclusive";
};

export type LineValueSection = {
  registered: boolean;
  registered_at?: string;
  protocol_hash?: string;
  protocol: Record<string, unknown>;
  target?: number;
  games?: number;
  pending?: number;
  collected?: number;
  corners_entries?: number;
  ready?: boolean;
  result?: LineValueResult | null;
  corners?: LineValueResult | null;
};

export type ObservationReport = {
  generated_at: string;
  final: boolean;
  days_elapsed: number;
  days_total: number;
  bets: { all: BetsBlock; by_origin: Record<string, BetsBlock>; signals: number };
  pressure: PressureSection;
  pressure_v2?: PressureV2Section;
  early_corners?: EarlyCornersSection;
  pressure_odds?: PressureOddsSection;
  goal_signal?: GoalSignalSection;
  line_value?: LineValueSection;
  line_value_shots?: LineValueSection;
  line_value_team_corners?: LineValueSection;
  alerts: AlertRuleReport[];
};

export type CollectionJob = {
  name: string;
  label: string;
  every_hours: number;
  last_run_at: string | null;
  ok: boolean | null;
  detail: string | null;
};

export type ObservationView = {
  started: boolean;
  protocol: ObservationProtocol;
  protocol_hash: string | null;
  started_at: string | null;
  min_end_at: string | null;
  finished_at: string | null;
  auto_track: boolean;
  can_finish: boolean;
  report: ObservationReport | null;
  collection: CollectionJob[];
};
