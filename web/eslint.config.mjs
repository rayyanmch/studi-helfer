import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    ".next-export/**", // iPad-Export (ORDO_EXPORT=1)
    "build/**",
    "next-env.d.ts",
    "public/pdfjs/**", // fertiges pdf.js (PDF-Vorschau), nicht unser Code
  ]),
]);

export default eslintConfig;
