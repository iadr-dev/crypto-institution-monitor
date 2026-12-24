// Inlined into both pages' <head> by the server (backend/app/web_assets.py): starts fetching the current
// language's table together with the other modules instead of after shared/i18n.js has run. A classic
// script cannot import, so it repeats i18n.js's rules; scripts/check_i18n.mjs fails if they disagree.
(() => {
  const saved = localStorage.getItem("whale-monitor.lang");
  const detect = () => {
    const first = (navigator.languages ?? [navigator.language])[0] ?? "";
    const [language, ...subtags] = String(first).toLowerCase().split("-");
    if (language !== "zh") return "en";
    if (subtags.includes("hant")) return "zh-TW";
    if (subtags.includes("hans")) return "zh-CN";
    if (subtags.some((tag) => new Set(["tw", "hk", "mo"]).has(tag))) return "zh-TW";
    return !subtags.length || subtags.some((tag) => new Set(["cn", "sg"]).has(tag)) ? "zh-CN" : "en";
  };
  const lang = new Set(["en", "zh-TW", "zh-CN"]).has(saved) ? saved : detect();
  const url = `/shared/i18n/${lang}.js`;
  const importMap = document.querySelector('script[type="importmap"]');
  const link = document.createElement("link");
  link.rel = "modulepreload";
  link.href = importMap ? JSON.parse(importMap.textContent).imports[url] : url;
  document.head.append(link);
})();
