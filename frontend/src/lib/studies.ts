import type { ProtocolProgress } from "@/components/protocols-card";

/** Um estudo em teste, com os textos de leigo e a situação (services/study_catalog.py). */
export type Study = ProtocolProgress & {
  question_plain: string;
  why_plain: string | null;
  judged_by_plain: string | null;
  status: "fitting" | "calibrating" | "collecting" | "late" | "ready";
  status_label: string;
  verdict?: "approved" | "rejected" | "inconclusive" | null;
  verdict_summary?: string | null;
  detail_href: string;
};

export type StudiesView = {
  trials_in_n: number;
  breakdown: { tests: number; rules: number; protocols: number; explorations: number };
  studies: Study[];
  next_answer: { key: string; name: string; eta: string } | null;
};

export type StudyDetail = Study & {
  protocol: Record<string, unknown>;
  protocol_hash: string | null;
  result: Record<string, unknown> | null;
  progress: { day: string; done: number; unit: string; target: number }[];
};

export type Tested = {
  id: string;
  name: string;
  kind: string;
  tested_at: string;
  verdict: string;
  counts_in_n: boolean;
  lesson: string | null;
  href: string;
};

export type HistoryView = {
  items: Tested[];
  trials_in_n: number;
  breakdown: StudiesView["breakdown"];
};

export const dayMonth = (iso: string) => iso.slice(0, 10).split("-").reverse().slice(0, 2).join("/");
export const fullDate = (iso: string) => iso.slice(0, 10).split("-").reverse().join("/");
