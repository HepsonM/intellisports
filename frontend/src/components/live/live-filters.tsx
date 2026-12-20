"use client";

import { Save, SlidersHorizontal, Trash2, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { EMPTY_FILTER, type LiveFilter, useLiveView } from "@/lib/stores";
import type { BoardRow } from "@/lib/types";
import { cn } from "@/lib/utils";

// Filtros da lista ao vivo (pedido do usuário, 19/12/2026, inspirado no CornerPro): escolhem quais jogos aparecem em
// "Agora". Só mudam a tela: não geram entrada nem aposta e não somam no N. Ficam guardados neste aparelho.

export function isEmpty(f: LiveFilter) {
  return f.pressure === null && f.appm === null && f.from === null && f.to === null && f.score === "any";
}

export function passes(row: BoardRow, f: LiveFilter): boolean {
  if (f.pressure !== null && Math.max(...(row.pressure_now ?? [0, 0])) < f.pressure) return false;
  if (f.appm !== null && Math.max(...(row.appm_10 ?? [0, 0])) < f.appm) return false;
  const minute = row.minute ?? 0;
  if (f.from !== null && minute < f.from) return false;
  if (f.to !== null && minute > f.to) return false;
  const diff = Math.abs((row.home_goals ?? 0) - (row.away_goals ?? 0));
  if (f.score === "level" && diff !== 0) return false;
  if (f.score === "one" && diff > 1) return false;
  return true;
}

export function describe(f: LiveFilter): string {
  const parts = [];
  if (f.pressure !== null) parts.push(`pressão ${f.pressure}+`);
  if (f.appm !== null) parts.push(`APPM ${String(f.appm).replace(".", ",")}+`);
  if (f.from !== null || f.to !== null) parts.push(`${f.from ?? 0}'–${f.to ?? 90}'`);
  if (f.score === "level") parts.push("empate");
  if (f.score === "one") parts.push("até 1 gol de diferença");
  return parts.join(" · ") || "sem filtro";
}

const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(",", ".")));

function Field({
  label,
  value,
  onChange,
  step = 1,
  hint,
}: {
  label: string;
  value: number | null;
  onChange: (v: number | null) => void;
  step?: number;
  hint: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs">
      <span className="font-medium">{label}</span>
      <input
        type="number"
        inputMode="decimal"
        step={step}
        min={0}
        value={value ?? ""}
        onChange={(e) => onChange(num(e.target.value))}
        className="bg-background h-10 w-full rounded-lg border px-2 text-sm tabular-nums"
      />
      <span className="text-muted-foreground text-[11px]">{hint}</span>
    </label>
  );
}

/** Painel de filtros: campos, filtros guardados e "Salvar como". */
export function FilterPanel({ value, onChange }: { value: LiveFilter; onChange: (f: LiveFilter) => void }) {
  const saved = useLiveView((s) => s.saved);
  const save = useLiveView((s) => s.saveFilter);
  const remove = useLiveView((s) => s.removeFilter);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const set = <K extends keyof LiveFilter>(k: K, v: LiveFilter[K]) => onChange({ ...value, [k]: v });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <Button
          variant={isEmpty(value) ? "outline" : "default"}
          className="h-8 text-xs"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
        >
          <SlidersHorizontal className="size-3.5" aria-hidden="true" /> Filtro
          {!isEmpty(value) && <span className="font-normal">: {describe(value)}</span>}
        </Button>
        {!isEmpty(value) && (
          <Button variant="ghost" className="h-8 px-2 text-xs" onClick={() => onChange(EMPTY_FILTER)}>
            <X className="size-3.5" aria-hidden="true" /> Limpar
          </Button>
        )}
        {saved.map((s) => (
          <button
            key={s.name}
            type="button"
            onClick={() => onChange(s.filter)}
            title={describe(s.filter)}
            aria-pressed={JSON.stringify(s.filter) === JSON.stringify(value)}
            className={cn(
              "h-8 rounded-full border px-3 text-xs whitespace-nowrap",
              JSON.stringify(s.filter) === JSON.stringify(value)
                ? "bg-primary text-primary-foreground border-primary"
                : "hover:bg-muted",
            )}
          >
            {s.name}
          </button>
        ))}
      </div>
      {open && (
        <div className="bg-muted/30 flex flex-col gap-3 rounded-xl border p-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Field
              label="Pressão agora, mínima"
              value={value.pressure}
              onChange={(v) => set("pressure", v)}
              hint="0 a 100, do time que mais pressiona"
            />
            <Field
              label="APPM 10', mínimo"
              value={value.appm}
              step={0.1}
              onChange={(v) => set("appm", v)}
              hint="ataques perigosos por minuto (próprio)"
            />
            <Field label="Do minuto" value={value.from} onChange={(v) => set("from", v)} hint="ex.: 22" />
            <Field label="Até o minuto" value={value.to} onChange={(v) => set("to", v)} hint="ex.: 35" />
          </div>
          <label className="flex flex-col gap-1 text-xs">
            <span className="font-medium">Placar</span>
            <select
              value={value.score}
              onChange={(e) => set("score", e.target.value as LiveFilter["score"])}
              className="bg-background h-10 rounded-lg border px-2 text-sm"
            >
              <option value="any">Qualquer</option>
              <option value="level">Empate</option>
              <option value="one">Até 1 gol de diferença</option>
            </select>
          </label>
          <div className="flex flex-wrap items-end gap-2">
            <label className="flex min-w-40 flex-1 flex-col gap-1 text-xs">
              <span className="font-medium">Guardar este filtro como</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="ex.: Pressão alta HT"
                className="bg-background h-10 rounded-lg border px-2 text-sm"
              />
            </label>
            <Button
              className="h-10"
              disabled={!name.trim() || isEmpty(value)}
              onClick={() => {
                save({ name: name.trim(), filter: value });
                setName("");
              }}
            >
              <Save className="size-4" aria-hidden="true" /> Guardar
            </Button>
          </div>
          {saved.length > 0 && (
            <ul className="flex flex-col gap-1 text-xs">
              {saved.map((s) => (
                <li key={s.name} className="flex items-center justify-between gap-2">
                  <span>
                    <b>{s.name}</b> <span className="text-muted-foreground">{describe(s.filter)}</span>
                  </span>
                  <Button
                    variant="ghost"
                    className="h-8 px-2"
                    aria-label={`Apagar o filtro ${s.name}`}
                    onClick={() => remove(s.name)}
                  >
                    <Trash2 className="size-3.5" aria-hidden="true" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-muted-foreground text-[11px]">
            O filtro só escolhe quais jogos aparecem em &quot;Agora&quot;: não gera entrada e não conta no N. Fica
            guardado neste aparelho. A pressão é um índice próprio dos últimos 10 minutos (mais peso nos últimos 5);
            descreve o jogo, não provou prever gol.
          </p>
        </div>
      )}
    </div>
  );
}
