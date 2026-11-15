import type { Metadata } from "next";
import "./globals.css";
import { LanguageProvider } from "./language-provider";

export const metadata: Metadata = {
  title: "Studio AI | Creative Intelligence Platform",
  description: "Studio AI — universal creative intelligence platform for video, motion, audio and digital content production. Product by Karimov Production.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="uz"><body><LanguageProvider>{children}</LanguageProvider></body></html>;
}
