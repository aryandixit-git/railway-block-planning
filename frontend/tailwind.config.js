/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Railway signalling console palette (see index.css for the story).
        ink: "#0B1F33", // deep railway navy — primary text/headers
        steel: "#33475B", // secondary text
        paper: "#F5F7FA", // cool off-white surface (deliberately not cream)
        panel: "#FFFFFF",
        line: "#D9E1EA", // hairline borders
        rail: {
          DEFAULT: "#0E7C86", // teal brand accent (enamel/IR signage)
          dark: "#0A5C63",
          light: "#E4F2F3",
        },
        // Signal aspects — used SEMANTICALLY, never decoratively.
        signal: {
          red: "#C0362C", // danger / blocked / safety
          amber: "#D8930B", // caution / overdue / attention
          green: "#1E8E4E", // clear / scheduled / ok
          blue: "#2563A6", // information / rerouted
        },
      },
      fontFamily: {
        display: ['"Space Grotesk"', "system-ui", "sans-serif"],
        sans: ['"IBM Plex Sans"', "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: { xl: "0.75rem", "2xl": "1rem" },
      boxShadow: {
        panel: "0 1px 2px rgba(11,31,51,0.04), 0 8px 24px -12px rgba(11,31,51,0.12)",
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
      },
      animation: {
        shimmer: "shimmer 1.4s infinite",
        "fade-in": "fade-in 0.2s ease-out",
      },
    },
  },
  plugins: [],
};
