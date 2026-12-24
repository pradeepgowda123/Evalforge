/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        bg: "#09090b",
        surface: "#0f0f12",
        elevated: "#16161b",
        border: "#27272a",
        muted: "#71717a",
        accent: "#e4e4e7",
      },
    },
  },
  plugins: [],
};
