// i18n scaffold. Only English is shipped. Other languages (Assamese, Bengali, Hindi, Manipuri, Khasi, Mizo, Nepali ...)
// must be added by qualified translators: machine translation is NOT used for emergency or safety text.
export const LANGS = { en: "English" };
const messages = {
  en: {
    "app.name": "NER-LOGIX AI",
    "app.tagline": "Smart logistics & accessibility intelligence for North Eastern India",
    "status.unavailable": "Unavailable",
    "status.stale": "Stale",
    "status.fresh": "Fresh",
    "disclaimer.decision_support": "Decision-support prototype. Predictions are not verified incidents. No road or route is certified safe.",
  },
};
let lang = "en";
export const t = (key, fallback) => messages[lang]?.[key] ?? messages.en[key] ?? fallback ?? key;
export const setLang = (l) => { if (messages[l]) lang = l; };
