// Fails if a language table in web/shared/i18n.js is missing a key, has an extra one or uses different
// {placeholders}, or if browser-language detection picks the wrong table.
// Run: node scripts/check_i18n.mjs   (also run by backend/tests/test_i18n.py)

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The module reads the browser's saved and preferred language on import.
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
Object.defineProperty(globalThis, "navigator", { value: { languages: ["en"] }, configurable: true });

// Imported from a data: URL so Node reads it as an ES module without a package.json.
const source = readFileSync(new URL("../web/shared/i18n.js", import.meta.url), "utf8");
const i18n = await import(`data:text/javascript,${encodeURIComponent(source)}`);

const placeholders = (text) => (text.match(/\{\w+\}/g) ?? []).sort().join(" ");
const problems = [];
const { en, ...others } = i18n.MESSAGES;
assert.deepEqual(Object.keys(i18n.MESSAGES), i18n.LANGS);
for (const [lang, table] of Object.entries(others)) {
  for (const key of Object.keys(en)) {
    if (!(key in table)) problems.push(`${lang} is missing ${key}`);
    else if (placeholders(table[key]) !== placeholders(en[key])) problems.push(`${lang} ${key}: placeholders differ`);
  }
  for (const key of Object.keys(table)) {
    if (!(key in en)) problems.push(`${lang} has extra ${key}`);
  }
}
assert.deepEqual(problems, []);

const DETECTION = {
  "zh-TW": ["zh-TW", "zh-HK", "zh-MO", "zh-Hant", "zh-Hant-CN"],
  "zh-CN": ["zh-CN", "zh-SG", "zh", "zh-Hans", "zh-Hans-HK"],
  en: ["en-US", "ja", ""],
};
for (const [lang, tags] of Object.entries(DETECTION)) {
  for (const tag of tags) assert.equal(i18n.detectLang([tag]), lang, `detectLang(${tag})`);
}

console.log(`i18n ok: ${i18n.LANGS.length} languages, ${Object.keys(en).length} keys each`);
