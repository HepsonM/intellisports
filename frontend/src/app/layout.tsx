import type { Metadata } from "next";
import { Inter, Space_Grotesk } from "next/font/google";

import { Providers } from "@/components/providers";

import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });
const display = Space_Grotesk({ variable: "--font-display", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "IntelliSports.AI",
  description: "Laboratório de modelos estatísticos para o mercado de futebol, somente com banca fictícia.",
};

// Aplica tema e modo daltonismo antes da pintura, evitando piscar o tema errado.
const themeScript = `try{var p=JSON.parse(localStorage.getItem("is-prefs")||"{}").state||{};var c=document.documentElement.classList;if(p.theme!=="light")c.add("dark");if(p.colorblind)c.add("cb")}catch(e){document.documentElement.classList.add("dark")}`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="pt-BR" className={`${inter.variable} ${display.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      {/* Extensões do navegador inserem atributos no body antes da hidratação. */}
      <body className="flex min-h-full flex-col" suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
