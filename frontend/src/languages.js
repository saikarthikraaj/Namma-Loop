export const SUPPORTED_LANGUAGES = [
  { code: "ta-IN", name: "Tamil", native: "தமிழ்" },
  { code: "hi-IN", name: "Hindi", native: "हिन्दी" },
  { code: "en-IN", name: "English (India)", native: "English" },
  { code: "bn-IN", name: "Bengali", native: "বাংলা" },
  { code: "kn-IN", name: "Kannada", native: "ಕನ್ನಡ" },
  { code: "ml-IN", name: "Malayalam", native: "മലയാളം" },
  { code: "mr-IN", name: "Marathi", native: "मराठी" },
  { code: "te-IN", name: "Telugu", native: "తెలుగు" },
  { code: "gu-IN", name: "Gujarati", native: "ગુજરાતી" },
  { code: "pa-IN", name: "Punjabi", native: "ਪੰਜਾਬੀ" },
  { code: "od-IN", name: "Odia", native: "ଓଡ଼ିଆ" },
];

export function getLanguageLabel(code) {
  const found = SUPPORTED_LANGUAGES.find((l) => l.code === code);
  return found ? `${found.name} (${found.native})` : code || "Auto";
}
