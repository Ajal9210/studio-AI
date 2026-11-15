"use client";

import { createContext, useContext, useEffect, useMemo, useSyncExternalStore } from "react";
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

const LANGUAGE_EVENT = "studio-ai-language-change";
function subscribeLanguage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(LANGUAGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(LANGUAGE_EVENT, onChange);
  };
}
function getLanguageSnapshot(): Language {
  const saved = window.localStorage.getItem("studio-ai-language");
  return saved === "uz" || saved === "ru" || saved === "en" ? saved : "uz";
}
function getServerLanguageSnapshot(): Language { return "uz"; }

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  // useSyncExternalStore keeps SSR hydration stable, then reads the saved browser preference.
  const language = useSyncExternalStore(subscribeLanguage, getLanguageSnapshot, getServerLanguageSnapshot);
  useEffect(() => { document.documentElement.lang = language; }, [language]);
  const changeLanguage = (value: Language) => {
    window.localStorage.setItem("studio-ai-language", value);
    window.dispatchEvent(new Event(LANGUAGE_EVENT));
  };
  const context = useMemo(() => ({ language, setLanguage: changeLanguage }), [language]);
  return <LanguageContext.Provider value={context}>
    {children}
    <div className="global-language-switch" role="group" aria-label={labels[language].language}>
      {(["uz", "ru", "en"] as const).map((item) => <button key={item} type="button" onClick={() => changeLanguage(item)} aria-pressed={language === item} className={language === item ? "active" : ""}>{item.toUpperCase()}</button>)}
    </div>
  </LanguageContext.Provider>;
}
