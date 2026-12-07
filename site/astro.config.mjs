// The DeckHA website: a hand-made front page and the documentation, built by Starlight.
import starlight from "@astrojs/starlight";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";

const REPOSITORY = "https://github.com/adrianoamalfi/deckha";

export default defineConfig({
  site: "https://adrianoamalfi.github.io",
  base: "/deckha",
  trailingSlash: "always",
  devToolbar: { enabled: false },
  integrations: [
    starlight({
      title: "DeckHA",
      logo: {
        dark: "./src/assets/brand/deckha-lockup-dark.png",
        light: "./src/assets/brand/deckha-lockup-light.png",
        alt: "DeckHA",
        replacesTitle: true,
      },
      favicon: "/brand/deckha-favicon.svg",
      head: [
        { tag: "link", attrs: { rel: "icon", href: "/deckha/favicon.ico", type: "image/x-icon" } },
        { tag: "link", attrs: { rel: "icon", href: "/deckha/brand/deckha-icon-32.png", type: "image/png", sizes: "32x32" } },
        { tag: "link", attrs: { rel: "apple-touch-icon", href: "/deckha/brand/deckha-app-icon-180.png", sizes: "180x180" } },
        { tag: "link", attrs: { rel: "manifest", href: "/deckha/site.webmanifest" } },
      ],
      description: "Turn an Ulanzi D200X into a Home Assistant controller with a Raspberry Pi.",
      social: [{ icon: "github", label: "GitHub", href: REPOSITORY }],
      components: { Footer: "./src/components/Footer.astro" },
      customCss: ["@fontsource-variable/inter", "./src/styles/docs.css"],
      sidebar: [
        { label: "Start", items: ["docs", "docs/getting-started", "docs/configuration", "docs/troubleshooting"] },
        { label: "Use", items: ["docs/web-editor", "docs/keys", "docs/controls", "docs/knobs", "docs/wide-window", "docs/pages", "docs/rest"] },
        { label: "Home Assistant", items: ["docs/automations", "docs/safety"] },
        { label: "Project", items: ["docs/status", "docs/limits", "docs/development"] },
      ],
    }),
  ],
  vite: { plugins: [tailwindcss()] },
});
