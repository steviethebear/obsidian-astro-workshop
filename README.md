# obsidian-astro-workshop

Keep **Obsidian** as your writing environment and CMS, and publish a fast, custom **Astro 5** static site on **Cloudflare Workers**—with zero databases, zero external font requests, and one-click publishing from inside Obsidian.

## What You Get

- **Read-only vault sync (`sync_from_vault.py`, pure Python 3 stdlib):**
  - Copies only allowlisted folders (`✨ About/`, `🎯 Projects/`, `✍️ Writing/`, `🗂️ Notes/`, `privacy.md`, and `Assets/`). Never touches `_inbox`, `_archive`, `Templates`, or `CLAUDE.md`.
  - Strips Obsidian `%% ... %%` comments automatically.
  - Resolves `[[wikilinks]]` and `[[folder/Note|Alias]]` to canonical `permalink:` URLs (gracefully falling back to plain text if a link points to an unpublished note).
  - Resolves `![[image.png]]` embeds to local Astro-optimized assets.
  - Preserves first-publish dates via `published-dates.json` without cluttering cards with loud timestamps.
  - Generates Cloudflare `301` `_redirects` from legacy Obsidian Publish URLs (`+` spaces, percent-encoding, folder paths) to clean slugs.
- **Workshop + Library Astro Frontend:**
  - Self-hosted **Inter Variable** typography (`@fontsource-variable/inter`).
  - **Working Notes** index with hand-stacked, off-axis index cards per category (`Overview.md` headings drive stacks automatically), dedicated `/notes/category/<slug>` spread pages, unstacked off-kilter live search/tag filtering, and an interactive SVG **Note Graph**.
  - Editorial essay reading layout (centered `44rem` measure under full-width banners, auto-collapsible TOC for 3+ headings, RSS feed, `sitemap.xml`).
  - **Projects** showcase driven dynamically by `🎯 Projects/Overview.md`, plus automatic **Referenced By** backlinks across notes, essays, and projects.
  - Static **`⌘K` search** powered by Pagefind.
  - Optional **Umami** analytics (`site.config.json`).
- **One-click Obsidian Publish Plugin (`obsidian-plugin/`):**
  - Adds a left-ribbon cloud icon and `Cmd+P` command (`Publish site`) that runs `publish.sh` to sync, build, commit, and push to GitHub/Cloudflare.

## Quickstart

### 1. Install & test with the included sample vault

```bash
npm install
npm run sync
npm run build
npm run preview
```

### 2. Point it at your own Obsidian vault

Edit `site.config.json`:

```json
{
  "siteName": "My Workshop",
  "siteUrl": "https://yourdomain.com",
  "authorName": "Your Name",
  "authorRole": "Writer, Researcher, Builder",
  "siteDescription": "Essays, working notes, and projects synced directly from Obsidian.",
  "rssDescription": "New essays and notes.",
  "vaultPath": "~/path/to/your/obsidian-vault",
  "vault": {
    "folders": {
      "about": "✨ About",
      "projects": "🎯 Projects",
      "writing": "✍️ Writing",
      "notes": "🗂️ Notes"
    },
    "standaloneFiles": {
      "privacy.md": "pages"
    },
    "assetsDir": "Assets",
    "notesOverview": "🗂️ Notes/Overview.md",
    "excludeDirs": ["_archive", "_inbox", "_substack", "Templates", ".obsidian", ".git"]
  },
  "logoAsset": "",
  "umamiScriptUrl": "",
  "umamiWebsiteId": "",
  "readingListPermalink": "writing/worth-reading",
  "featuredEssay": "writing/welcome-essay"
}
```

Also update:
- `public/robots.txt` with your `sitemap.xml` URL.
- `wrangler.jsonc` with your Cloudflare Worker `name`.

### 3. Deploy to Cloudflare Workers Static Assets

1. Push this repo to GitHub.
2. In **Cloudflare Dashboard → Workers & Pages → Create → Connect to Git**, select your repo and set:
   - **Build command:** `npm run build`
   - **Deploy command:** `npx wrangler deploy`
3. Attach your custom domain under **Settings → Domains & Routes**.

### 4. (Optional) Add the one-click publish button in Obsidian

1. Copy `obsidian-plugin/` into `<your-vault>/.obsidian/plugins/obsidian-astro-publish/`.
2. Update `REPO_DIR` in `main.js` to the absolute path of your local clone.
3. Enable **Publish Workshop Site** under **Settings → Community plugins** in Obsidian.

You can also symlink `publish.sh` onto your `PATH` (for example `ln -s /path/to/repo/publish.sh ~/bin/publish-site`) to publish from any terminal directory.

## Folder Conventions (Configurable)

Change any folder name, attachment directory, overview note, excluded folder, or standalone file right inside `site.config.json` under `vault`—no Python edits required. The defaults below match `sample-vault/`:

| Vault Folder / File | Astro Route |
|---|---|
| `✨ About/Welcome.md` | `/welcome` (also drives homepage `Selected Working Notes`) |
| `✨ About/About Me.md` | `/about` |
| `✨ About/CV.md` | `/cv` |
| `🎯 Projects/Overview.md` | `/projects` (also drives homepage project cards) |
| `🎯 Projects/<Name>.md` | `/projects/<slug>` |
| `✍️ Writing/<Essay>.md` | `/writing/<slug>` (add `featured: true` to pin to homepage) |
| `✍️ Writing/Worth Reading.md` | `/writing/worth-reading` (also drives homepage reading shelf) |
| `🗂️ Notes/Overview.md` | `/notes` (`## Heading` sections create stacks + `/notes/category/<slug>` pages) |
| `🗂️ Notes/<Note>.md` | `/notes/<slug>` |
| `privacy.md` | `/privacy` |
| `Assets/` | Top-level vault images embedded via `![[image.png]]` (only referenced files are copied to `public/assets/`) |
| `src/assets/editorial/` | Optional theme/section banner images committed directly in the repo |

## License

MIT
