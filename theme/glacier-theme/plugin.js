// Glacier — a Hermes Desktop theme built around Glacier #E8F2FF.
// Disk plugin: $HERMES_HOME/desktop-plugins/glacier-theme/plugin.js (folder name = id).
// Registers the "Glacier" theme for every profile (Settings → Appearance / ⌘K / /skin glacier) and switches the
// profiles in AUTO_APPLY_PROFILES to it ONCE; after that the user's own theme choice always wins.
// No network, no telemetry, no credentials: only THEMES_AREA, requestTheme and plugin-scoped ctx.storage.
//
// Contrast (WCAG) on #E8F2FF: text #0B2545 13.6:1 · accent #1D5FC4 5.3:1 · muted #4A6687 5.3:1 ·
// error #B4263F 5.7:1 · white on accent 6.0:1.

import { THEMES_AREA, host, requestTheme } from '@hermes/plugin-sdk'

const AUTO_APPLY_PROFILES = [] // filled in by install.ps1 with the profile it sets up

const colors = {
  background: '#E8F2FF', // Glacier
  foreground: '#0B2545', // deep glacial navy
  card: '#F3F8FF',
  cardForeground: '#0B2545',
  muted: '#DCE9FB',
  mutedForeground: '#4A6687', // slate ice
  popover: '#F7FBFF', // fresh snow
  popoverForeground: '#0B2545',
  primary: '#1D5FC4', // crevasse blue
  primaryForeground: '#FFFFFF',
  secondary: '#D3E4FC',
  secondaryForeground: '#0B2545',
  accent: '#D9E8FD',
  accentForeground: '#0B2545',
  border: '#BCD4F2', // frost line
  input: '#F7FBFF',
  ring: '#1D5FC4',
  midground: '#1D5FC4',
  midgroundForeground: '#FFFFFF',
  composerRing: '#3B7BE0',
  destructive: '#B4263F',
  destructiveForeground: '#FFFFFF',
  sidebarBackground: '#E1EDFD',
  sidebarBorder: '#C6DAF4',
  userBubble: '#D6E7FF',
  userBubbleBorder: '#B5CFF1'
}

const terminal = {
  foreground: '#0B2545',
  cursor: '#1D5FC4',
  selectionBackground: '#1D5FC440',
  black: '#0B2545',
  red: '#B4263F',
  green: '#12795D',
  yellow: '#8A5A00',
  blue: '#1D5FC4',
  magenta: '#7A3DB8',
  cyan: '#0E7490',
  white: '#C9D8EC',
  brightBlack: '#4A6687',
  brightRed: '#D14560',
  brightGreen: '#1A9A77',
  brightYellow: '#A86F00',
  brightBlue: '#3B7BE0',
  brightMagenta: '#9457D6',
  brightCyan: '#138FAF',
  brightWhite: '#F7FBFF'
}

// Finishing layer: aurora light, frosted glass, soft icy depth. Colour and light only — no layout changes — and it
// targets the app's documented data-* hooks, so a renamed hook simply stops styling instead of breaking anything.
const customCSS = `
:root {
  --glacier-snow: rgba(247, 251, 255, 0.80);
  --glacier-frost: rgba(188, 212, 242, 0.90);
  --glacier-ink: #0B2545;
  --glacier-blue: #1D5FC4;
  --glacier-glow: rgba(29, 95, 196, 0.20);
  --glacier-depth: 0 1px 2px rgba(11, 37, 69, 0.05), 0 10px 30px rgba(11, 37, 69, 0.08);
}
body, [data-hermes-desktop-host] {
  background:
    radial-gradient(1000px 520px at 4% -14%, rgba(140, 196, 255, 0.85), transparent 60%),
    radial-gradient(880px 520px at 106% 114%, rgba(165, 222, 250, 0.85), transparent 60%),
    radial-gradient(720px 360px at 70% -8%, rgba(190, 200, 255, 0.65), transparent 64%),
    linear-gradient(180deg, #F1F7FF 0%, #E8F2FF 46%, #DFEBFD 100%) !important;
  background-attachment: fixed !important;
}
[data-slot="sidebar-container"] {
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.82), rgba(236, 244, 255, 0.66)) !important;
  backdrop-filter: blur(22px) saturate(150%);
  border-right: 1px solid var(--glacier-frost) !important;
  box-shadow: inset -1px 0 0 rgba(255, 255, 255, 0.9), 6px 0 24px rgba(11, 37, 69, 0.05);
}
[data-slot="pane-tab"][data-state="active"], [data-slot="pane-tab"][aria-selected="true"] {
  box-shadow: inset 0 -2px 0 var(--glacier-blue);
  color: var(--glacier-ink) !important;
}
[data-slot="composer-surface"] {
  background: var(--glacier-snow) !important;
  backdrop-filter: blur(14px) saturate(150%);
  border: 1px solid var(--glacier-frost) !important;
  box-shadow: var(--glacier-depth);
  transition: box-shadow 180ms ease, border-color 180ms ease;
}
[data-slot="composer-surface"]:focus-within {
  border-color: var(--glacier-blue) !important;
  box-shadow: 0 0 0 3px var(--glacier-glow), var(--glacier-depth);
}
[data-slot="dialog-content"], [data-slot="popover-content"], [data-slot="dropdown-menu-content"],
[data-slot="select-content"], [data-slot="thread-timeline-popover"] {
  background: rgba(247, 251, 255, 0.90) !important;
  backdrop-filter: blur(20px) saturate(150%);
  border: 1px solid var(--glacier-frost) !important;
  box-shadow: 0 14px 44px rgba(11, 37, 69, 0.16);
}
[data-slot="code-card"], [data-slot="tool-block"], [data-slot="file-diff-panel"] {
  border: 1px solid var(--glacier-frost) !important;
  box-shadow: var(--glacier-depth);
}
[data-slot="statusbar"] {
  background: linear-gradient(90deg, rgba(214, 231, 252, 0.92), rgba(232, 242, 255, 0.92)) !important;
  border-top: 1px solid var(--glacier-frost) !important;
}
::selection { background: #C9DEFF; color: var(--glacier-ink); }
[data-slot="scroll-area-thumb"] { background: rgba(29, 95, 196, 0.26) !important; border-radius: 999px; }
[data-slot="scroll-area-thumb"]:hover { background: rgba(29, 95, 196, 0.45) !important; }
`

const GLACIER = {
  name: 'glacier',
  label: 'Glacier',
  description: 'Frosted ice, deep-sea ink and a crevasse-blue accent on Glacier #E8F2FF.',
  colors, // no darkColors: Glacier stays the Glacier palette in light and dark mode
  typography: {
    fontSans: '"Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Inter", system-ui, sans-serif',
    fontMono: '"Cascadia Code", "Cascadia Mono", "JetBrains Mono", Consolas, monospace',
    lineHeight: '1.6',
    letterSpacing: '0.005em'
  },
  terminal,
  customCSS
}

export default {
  id: 'glacier-theme',
  name: 'Glacier Theme',
  description: 'Glacier (#E8F2FF) desktop theme; applied once to the profiles the installer set up.',
  register(ctx) {
    ctx.register({ id: 'glacier', area: THEMES_AREA, data: GLACIER })

    const applyOnce = profile => {
      const key = String(profile || 'default').trim().toLowerCase()
      if (!AUTO_APPLY_PROFILES.includes(key) || ctx.storage.get(`applied:${key}`, false)) return
      // Registration lands on the next tick; retry briefly until the picker can resolve the name.
      let tries = 0
      const attempt = () => {
        if (requestTheme('glacier')) {
          ctx.storage.set(`applied:${key}`, true)
        } else if (++tries < 20) {
          setTimeout(attempt, 250)
        }
      }
      setTimeout(attempt, 0)
    }

    applyOnce(host.state.profile.get())
    const stop = host.state.profile.subscribe(applyOnce)
    ctx.onDispose(() => stop && stop())
  }
}
