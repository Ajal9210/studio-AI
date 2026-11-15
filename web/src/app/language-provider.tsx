"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import "./language-provider.css";

export type Language = "uz" | "ru" | "en";
type LanguageContextValue = { language: Language; setLanguage: (value: Language) => void };
const LanguageContext = createContext<LanguageContextValue | null>(null);
const labels = {
  uz: { home: "Bosh sahifa", studio: "Studio", account: "Hisob", devices: "Qurilmalar", language: "Til" },
  ru: { home: "Главная", studio: "Студия", account: "Аккаунт", devices: "Устройства", language: "Язык" },
  en: { home: "Home", studio: "Studio", account: "Account", devices: "Devices", language: "Language" },
} as const;

export function useLanguage() {
  const value = useContext(LanguageContext);
  if (!value) throw new Error("useLanguage must be used inside LanguageProvider");
  return { ...value, labels: labels[value.language] };
}

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguage] = useState<Language>(() => {
    if (typeof window === "undefined") return "uz";
    const saved = window.localStorage.getItem("studio-ai-language");
    return saved === "uz" || saved === "ru" || saved === "en" ? saved : "uz";
  });
  useEffect(() => { document.documentElement.lang = language; }, [language]);
  const changeLanguage = (value: Language) => {
    setLanguage(value);
    window.localStorage.setItem("studio-ai-language", value);
  };
  const context = useMemo(() => ({ language, setLanguage: changeLanguage }), [language]);
  return <LanguageContext.Provider value={context}>
    {children}
    <div className="global-language-switch" role="group" aria-label={labels[language].language}>
      {(["uz", "ru", "en"] as const).map((item) => <button key={item} type="button" onClick={() => changeLanguage(item)} aria-pressed={language === item} className={language === item ? "active" : ""}>{item.toUpperCase()}</button>)}
    </div>
  </LanguageContext.Provider>;
}
