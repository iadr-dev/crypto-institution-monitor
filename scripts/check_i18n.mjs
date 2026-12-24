// Fails if a language table in web/shared/i18n/ is missing a key, has an extra one or uses different
// {placeholders}, or if browser-language detection picks the wrong table.
// Run: node scripts/check_i18n.mjs   (also run by backend/tests/test_i18n.py)

import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

// The module reads the browser's saved and preferred language on import.
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
Object.defineProperty(globalThis, "navigator", { value: { languages: ["en"] }, configurable: true });

// Imported from data: URLs so Node reads them as ES modules without a package.json. A data: URL can't
// resolve relative imports, so i18n.js gets its table specifiers replaced by the tables' own data URLs.
const shared = new URL("../web/shared/", import.meta.url);
const read = (path) => readFileSync(new URL(path, shared), "utf8");
const dataUrl = (source) => `data:text/javascript,${encodeURIComponent(source)}`;
const tableUrl = (lang) => dataUrl(read(`i18n/${lang}.js`));

const source = read("i18n.js").replaceAll(/"\.\/i18n\/([\w-]+)\.js"/g, (_, lang) => `"${tableUrl(lang)}"`);
const i18n = await import(dataUrl(source));

const files = readdirSync(new URL("i18n/", shared)).map((name) => name.replace(/\.js$/, ""));
const byName = (a, b) => a.localeCompare(b);
assert.deepEqual(files.sort(byName), [...i18n.LANGS].sort(byName));

const placeholders = (text) => (text.match(/\{\w+\}/g) ?? []).sort(byName).join(" ");
const problems = [];
const tables = new Map();
for (const lang of i18n.LANGS) tables.set(lang, (await import(tableUrl(lang))).default);
const en = tables.get("en");
for (const [lang, table] of tables) {
  for (const key of Object.keys(en)) {
    if (!(key in table)) problems.push(`${lang} is missing ${key}`);
    else if (placeholders(table[key]) !== placeholders(en[key])) problems.push(`${lang} ${key}: placeholders differ`);
  }
  for (const key of Object.keys(table)) {
    if (!(key in en)) problems.push(`${lang} has extra ${key}`);
  }
}
assert.deepEqual(problems, []);

// setLang really loads each table: the app name must come from the new one, never the bare key.
for (const lang of ["zh-TW", "zh-CN", "en"]) {
  await i18n.setLang(lang);
  assert.equal(i18n.t("app.name"), tables.get(lang)["app.name"], `setLang(${lang})`);
}
assert.equal(i18n.t("no.such.key"), "no.such.key");

const DETECTION = {
  "zh-TW": ["zh-TW", "zh-HK", "zh-MO", "zh-Hant", "zh-Hant-CN"],
  "zh-CN": ["zh-CN", "zh-SG", "zh", "zh-Hans", "zh-Hans-HK"],
  en: ["en-US", "ja", ""],
};
for (const [lang, tags] of Object.entries(DETECTION)) {
  for (const tag of tags) assert.equal(i18n.detectLang([tag]), lang, `detectLang(${tag})`);
}

// The pages' inline preload script must pick the same table as i18n.js would. It is a classic script,
// so it is imported here as a module with its pure function exported, and called directly.
const preload = readFileSync(new URL("../web/preload-language.js", import.meta.url), "utf8");
const { pickWhaleMonitorLanguage } = await import(dataUrl(`${preload}\nexport { pickWhaleMonitorLanguage };`));
for (const tag of Object.values(DETECTION).flat()) {
  assert.equal(pickWhaleMonitorLanguage(null, [tag]), i18n.detectLang([tag]), `preload for ${tag}`);
}
for (const lang of i18n.LANGS) assert.equal(pickWhaleMonitorLanguage(lang, ["ja"]), lang, `saved ${lang}`);
assert.equal(pickWhaleMonitorLanguage("xx", ["ja"]), "en", "invalid saved value falls back to detection");

console.log(`i18n ok: ${i18n.LANGS.length} languages, ${Object.keys(en).length} keys each`);
