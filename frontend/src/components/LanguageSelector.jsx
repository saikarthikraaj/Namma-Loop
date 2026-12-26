import React from "react";
import { SUPPORTED_LANGUAGES } from "../languages";

export default function LanguageSelector({
  value,
  onChange,
  label = "Language",
  id = "language-selector",
  includeAuto = false,
  disabled = false,
}) {
  return (
    <div className="form-field" style={{ marginBottom: 0 }}>
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
      >
        {includeAuto && <option value="auto">Auto-detect</option>}
        {SUPPORTED_LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code}>
            {lang.name} ({lang.native}) — {lang.code}
          </option>
        ))}
      </select>
    </div>
  );
}
