// Tipos e imagens dos menus de Competições, Clubes e Jogadores.

// Escudos, logos e fotos vêm do servidor de imagens da API-Football (não gastam cota).
export const teamLogo = (apiId: number) => `https://media.api-sports.io/football/teams/${apiId}.png`;
export const leagueLogo = (apiId: number) => `https://media.api-sports.io/football/leagues/${apiId}.png`;
export const playerPhoto = (id: number) => `https://media.api-sports.io/football/players/${id}.png`;

export type CompetitionSummary = {
  code: string;
  name: string;
  country: string;
  api_id: number;
  season: string;
  games_played: number;
  live_now: number;
  next_kickoff: string | null;
};

export type ExploreGame = {
  match_id: number;
  league: string;
  kickoff_utc: string;
  status: string;
  home: string;
  away: string;
  home_id: number;
  away_id: number;
  home_api_id: number | null;
  away_api_id: number | null;
  home_goals: number | null;
  away_goals: number | null;
};

export type Standing = {
  group: string;
  rank: number;
  team: string;
  team_id: number | null;
  api_team_id: number;
  played: number;
  win: number;
  draw: number;
  lose: number;
  goals_for: number;
  goals_against: number;
  points: number;
  form: string;
  description: string;
};

export type SeasonNumbers = {
  games: number;
  goals_per_game?: number;
  over_2_5?: number;
  btts?: number;
  home_win?: number;
  draw?: number;
  away_win?: number;
  corners_per_game?: number | null;
  yellow_per_game?: number | null;
};

export type CompetitionDetail = {
  summary: CompetitionSummary;
  numbers: SeasonNumbers;
  standings: Standing[];
  standings_error: string | null;
  upcoming: ExploreGame[];
  results: ExploreGame[];
};

export type ClubItem = { id: number; name: string; api_id: number | null };
export type ClubGroup = { code: string; name: string; clubs: ClubItem[] };

export type FormGame = {
  kickoff_utc: string;
  competition: string;
  home: boolean;
  opponent: string;
  goals_for: number;
  goals_against: number;
  result: "V" | "E" | "D";
  match_id: number | null;
};

export type SideFrequencies = {
  games: number;
  o05ht: number | null;
  o15: number | null;
  o25: number | null;
  btts: number | null;
  win: number | null;
  draw: number | null;
  lose: number | null;
};

export type SquadPlayer = { id: number; name: string; age: number | null; number: number | null; position: string };

export type ClubDetail = {
  id: number;
  name: string;
  country: string;
  api_id: number | null;
  competitions: string[];
  recent: FormGame[];
  home: SideFrequencies;
  away: SideFrequencies;
  upcoming: ExploreGame[];
  squad: SquadPlayer[];
  squad_error: string | null;
};

export type PlayerSearchItem = {
  id: number;
  name: string;
  age: number | null;
  nationality: string | null;
  position: string | null;
};

export type PlayerCompetition = {
  competition: string;
  team: string;
  team_id: number | null;
  api_team_id: number;
  position: string;
  appearances: number;
  minutes: number | null;
  rating: number | null;
  goals: number;
  assists: number;
  shots: number;
  shots_on: number;
  key_passes: number;
  pass_accuracy: number | null;
  tackles: number;
  duels_won: number;
  dribbles: number;
  fouls: number;
  fouls_drawn: number;
  yellow: number;
  red: number;
  saves: number;
};

export type PlayerDetail = {
  id: number;
  name: string;
  firstname: string;
  lastname: string;
  age: number | null;
  birth_date: string | null;
  nationality: string | null;
  height: string | null;
  weight: string | null;
  injured: boolean;
  competitions: PlayerCompetition[];
};

export const POSITION_NAMES: Record<string, string> = {
  Goalkeeper: "Goleiro",
  Defender: "Defensor",
  Midfielder: "Meio-campista",
  Attacker: "Atacante",
  G: "Goleiro",
  D: "Defensor",
  M: "Meio-campista",
  F: "Atacante",
};
