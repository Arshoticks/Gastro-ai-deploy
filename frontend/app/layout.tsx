import type { Metadata } from "next";
import { LanguageProvider } from "./lib/i18n";
import "./globals.css";

export const metadata: Metadata = {
  title: "Gastro ai — Restaurant operations",
  description: "Your restaurant operations and personal dining assistant.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ru"><body><LanguageProvider>{children}</LanguageProvider></body></html>;
}
