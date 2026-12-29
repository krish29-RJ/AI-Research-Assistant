import { defineConfig, globalIgnores } from "eslint/config";
import nextPlugin from "@next/eslint-plugin-next";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

const eslintConfig = defineConfig([
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{js,jsx,ts,tsx}"],
    plugins: {
      "@next/next": nextPlugin,
      "react-hooks": reactHooks,
    },
    rules: {
      ...nextPlugin.configs.recommended.rules,
      ...reactHooks.configs.recommended.rules,
    },
  },
  globalIgnores([
    ".next/**",
    "out/**",
    "build/**",
    "public/assets/browser-app.js",
    "public/assets/webllm-worker.js",
    "public/assets/pdf.worker.min.mjs",
    "public/assets/LICENSE.pdfjs.txt",
    "public/assets/chunks/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
