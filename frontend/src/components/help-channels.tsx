import { ExternalLink } from "lucide-react";

/** Canais de ajuda, conferidos em fontes oficiais em 21/11/2026 (docs/fase-0-fundamentos.md). */
const CHANNELS = [
  {
    name: "Unidade Básica de Saúde (UBS)",
    detail: "Porta de entrada do SUS para quem sente que as apostas estão saindo do controle.",
  },
  {
    name: "CAPS (Centro de Atenção Psicossocial)",
    detail: "Atendimento especializado quando a vontade de apostar fica difícil de controlar.",
  },
  { name: "Disque 136 (OuvSUS)", detail: "Informações sobre onde buscar atendimento no SUS." },
  { name: "CVV: ligue 188", detail: "Apoio emocional gratuito, 24 horas, em todo o país." },
  { name: "SAMU: ligue 192", detail: "Em emergência, ou procure uma UPA." },
];

const SOURCES = [
  {
    label: "Ministério da Saúde: apostas online",
    href: "https://www.gov.br/saude/pt-br/campanhas-da-saude/2026/apostas-online",
  },
  {
    label: "Plataforma Centralizada de Autoexclusão",
    href: "https://www.gov.br/pt-br/servicos/plataforma-centralizada-de-autoexclusao-apostas",
  },
];

export function HelpChannels() {
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2">
        {CHANNELS.map((c) => (
          <li key={c.name}>
            <strong>{c.name}</strong>
            <span className="text-muted-foreground">: {c.detail}</span>
          </li>
        ))}
      </ul>
      <ul className="flex flex-col gap-1 text-sm">
        {SOURCES.map((s) => (
          <li key={s.href}>
            <a
              href={s.href}
              target="_blank"
              rel="noreferrer"
              className="text-primary inline-flex items-center gap-1 underline underline-offset-4"
            >
              {s.label} <ExternalLink className="size-3.5" aria-hidden="true" />
            </a>
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground text-xs">Fontes oficiais conferidas em 21/11/2026.</p>
    </div>
  );
}
