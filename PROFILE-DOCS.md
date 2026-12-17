# Dynamic GitHub Profile README — Documentation

A GitHub profile README whose statistics, featured projects, tech stack and
contribution graph are regenerated from the GitHub API every day. Nothing is
hardcoded, and nothing is invented: if a number cannot be fetched, the run
aborts rather than publishing a guess.

---

## 1. Deployment — the profile repository

GitHub only renders a profile README from a repository **named exactly after
the account**. For the account `SathyaMaragani` that is:

```
github.com/SathyaMaragani/SathyaMaragani
```

Any other name is an ordinary repository and will not appear on the profile.

**Bootstrap:**

1. Create a new **public** repository named exactly your username.
   GitHub shows a "you found a secret!" banner when the name matches.
2. Push the contents of this project to it (`README.md`, `profile.config.json`,
   `PROFILE-DOCS.md`, `scripts/`, `assets/`, `.github/`).
3. Edit `github_username` in `profile.config.json` if it does not already
   match the account.
4. **Actions → Update Profile README → Run workflow** to verify it end to end.

The profile repository is **never featured as a project** — the generator
excludes any repository whose name matches the account name, with or without
a config entry.

---

## 2. File structure

```
SathyaMaragani/
├── README.md                       # the profile (generated between markers)
├── profile.config.json             # the ONLY manually edited data file
├── PROFILE-DOCS.md                 # this file
├── scripts/
│   ├── update-profile.py           # fetch → validate → generate → validate → write
│   ├── fetch-icons.py              # vendors real icon sets into assets/icons/
│   └── test_update_profile.py      # self-check, no network, no framework
├── assets/                         # generated; do not edit by hand
│   ├── hero-banner.svg
│   ├── identity-card.svg
│   ├── about-cards.svg
│   ├── tech-stack.svg
│   ├── stats-card.svg
│   ├── activity-card.svg
│   ├── contribution-graph.svg
│   ├── repo-card-0.svg … repo-card-5.svg
│   ├── social-*.svg                # one per configured link
│   ├── footer.svg
│   └── icons/                      # vendored icon sets + NOTICE.md
└── .github/workflows/update-profile.yml
```

---

## 3. Which repositories are included

| | Fetched | Counted in stats | Eligible to be featured | Counted in tech stack |
|---|---|---|---|---|
| Public source repos | yes | yes | yes | yes |
| Forks | yes | in `public_repos` and the fork count only | no *(configurable)* | **no** |
| Archived repos | yes | yes | no *(configurable)* | yes |
| The profile repo (`user/user`) | yes | yes | **never** | yes |
| `exclude_repositories` entries | yes | yes | no | yes |
| Private repos | no | no | never | no |
| Org repos the user only contributes to | no | no | no | no |

Notes on the deliberate choices:

- **Pagination is exhaustive.** `?per_page=100` is walked page by page until a
  short page arrives — 2 repos fetch 2, 150 repos fetch all 150. The only cap
  is `max_repo_pages` (default 100 pages ≈ 10,000 repos), and hitting it is
  treated as a failure, not a silent truncation.
- **The fetched count is cross-checked** against `user.public_repos`. If
  fewer repos come back than GitHub says exist, the run aborts instead of
  publishing understated numbers.
- **"Total Stars Earned" excludes forks** — a fork inherits the upstream
  project's star count, and claiming those would be dishonest. Forks still
  appear in "Public Repositories", because that is GitHub's own count.
- **Org repositories are out of scope.** `type=owner` is used deliberately;
  a personal profile featuring an organisation's repositories would be
  misleading about ownership. Add them to `featured_repositories` by name
  only if you own them.

---

## 4. `profile.config.json` — the single source of manual data

This file holds **only** what the API cannot know. No GitHub statistic is
duplicated here; the self-check asserts that.

| Field | Purpose |
|---|---|
| `github_username` | Account to fetch. Overridden by `GITHUB_USERNAME`. |
| `name`, `tagline`, `bio`, `hero_subtitle` | Hero banner copy |
| `interests`, `side_text` | Hero tags and the vertical side text |
| `cards` | Focus / Mindset / Interests card contents |
| `quote`, `motto`, `footer_message` | About-card quote and footer copy |
| `socials` | Links. Empty strings are omitted from the README entirely |
| `featured_repositories` | Names to force to the top |
| `exclude_repositories` | Names to hide (the profile repo is automatic) |
| `include_forks_in_featured` | Default `false` |
| `include_archived_in_featured` | Default `false` |
| `max_featured_repos` | Default `6` |
| `max_repo_pages` | Pagination safety cap, default `100` pages |
| `tech_stack_overrides` | Extra technologies to claim explicitly |
| `language_min_share` | Ignore languages below this share of a repo's bytes |
| `ranking_weights` | See below |

---

## 5. Ranking algorithm

```
days      = days since the repo was last pushed to
freshness = 0.5 ** (days / half_life_days)     slow decay of old credit
activity  = max(0, 1 - days / recency_days)    fast "worked on lately"

score = (stars×stars + forks×forks)                     popularity
          × (stars_floor + (1 − stars_floor) × freshness)  … decayed
      + recency     × activity
      + size        × min(size_kb / 5000, 1)
      + description × (1 if the repo has a description)
      + topics      × min(len(topics) / 3, 1)
      + 10000       if listed in featured_repositories
```

Two time terms, on purpose:

- `freshness` (half-life 180 days) stops a repo that earned stars years ago
  from permanently squatting on the profile — once ancient it keeps only
  `stars_floor` (40%) of that credit.
- `activity` (linear over 90 days) is what reorders repos with similar star
  counts, and is weighted high enough (25) to outrank every static bonus
  combined. Pushing to a repository visibly promotes it.

Defaults, all overridable in `ranking_weights`:

```json
{
  "stars": 5, "forks": 3, "recency": 25,
  "size": 3, "description": 3, "topics": 4,
  "recency_days": 90, "half_life_days": 180, "stars_floor": 0.4
}
```

Set `"stars_floor": 1.0, "recency": 0` for pure popularity ordering.

---

## 6. Tech stack detection

Technologies are only claimed when repository data supports them:

1. **Linguist language breakdown** (`/repos/:owner/:repo/languages`) — every
   language in the repo, not just the primary one. Requires a token; without
   one the primary `language` field is used instead. Languages below
   `language_min_share` (5%) of a repo's bytes are dropped, so one stray
   config file does not become a claimed skill.
2. **Repository topics** you set yourself, matched against the built-in
   technology table.
3. **`tech_stack_overrides`** — an explicit human claim. Unknown entries are
   ignored with a warning rather than rendered blank.

Explicitly **not** done: inferring frameworks from the mere existence of a
manifest. A `package.json` is not evidence of React. Frameworks appear only
if you topic-tag the repository or list them in the overrides.

Forks contribute nothing — upstream code is not your stack.

---

## 7. Authentication

| | Token | What works |
|---|---|---|
| GitHub Actions | built-in `GITHUB_TOKEN`, injected automatically | everything |
| Local, no token | none | profile, repos, stats, ranking, tech stack (primary language only). Contribution graph shows its honest fallback. |
| Local, with token | `GITHUB_TOKEN=…` env var | everything |

No credential is ever hardcoded, and the script logs only whether a token is
*present* — never its value.

```bash
python scripts/update-profile.py                      # anonymous, 60 req/hr
GITHUB_TOKEN=ghp_xxx python scripts/update-profile.py  # 5,000 req/hr
```

```powershell
$env:GITHUB_TOKEN = "ghp_xxx"; python scripts/update-profile.py
```

**Minimum permission for the contribution graph:** a classic PAT with the
single scope `read:user`. Nothing broader — never `repo`. In Actions the
built-in `GITHUB_TOKEN` normally suffices; if the GraphQL contributions query
is rejected for it, add a `read:user` PAT as a repository secret named
`PROFILE_TOKEN` and the workflow prefers it automatically.

### CLI flags

| Flag | Effect |
|---|---|
| *(none)* | Normal run |
| `--dry-run` | Fetch, generate and validate; write nothing |
| `--init` | Deliberately regenerate a README that has no markers (destructive) |

---

## 8. Failure policy

```
fetch → validate fetched data → generate → validate generated output → write
```

Nothing is written until every stage passes. The README is never replaced by
partial, empty or malformed content.

| Scenario | Behaviour |
|---|---|
| API unreachable / 5xx | 3 retries with backoff, then exit 1, files untouched |
| Rate limited (403, remaining 0) | Logged with the reset time, exit 1, files untouched |
| Failure part-way through pagination | Exit 1 — partial repo lists are never published |
| Fetched count < `public_repos` | Exit 1 — treated as dropped repositories |
| Malformed JSON / wrong shape | Rejected as malformed, exit 1 |
| Repo deleted, renamed or made private | Simply absent from the next run's data |
| Missing description / language / topics / avatar | Rendered with a neutral placeholder |
| No social links configured | The Connect section is omitted entirely |
| Contribution data unavailable | "Contribution activity unavailable" — no fake grid |
| No language or topic data at all | Honest text instead of a broken image link |
| Generated SVG malformed or script-bearing | Exit 1 before anything is written |
| README markers missing or corrupted | Exit 1 with the exact problem named |
| Nothing changed | Files left byte-identical; the workflow makes no commit |

---

## 9. README marker integrity

Generated content lives strictly between:

```html
<!-- PROFILE:SECTION:START -->
<!-- PROFILE:SECTION:END -->
```

Sections, in render order: `HERO`, `IDENTITY`, `ABOUT`, `TECHSTACK`,
`STATS`, `ACTIVITY`, `CONTRIBUTIONS`, `REPOS`, `CONNECT`, `FOOTER`.

`ACTIVITY` and `CONNECT` render empty when there is nothing real to show —
no contribution data, or no links configured. The markers still exist, so a
later run fills them in without touching anything else.

Everything outside the markers is preserved byte for byte — add your own
sections freely.

Before writing, the markers are checked for: unbalanced START/END pairs,
duplicates, an END before its START, and unknown section names. Any problem
**aborts the run with a message naming the section**, because the alternative
— regenerating the file — would destroy hand-written content. A README with
no markers at all is likewise refused; pass `--init` if you genuinely want it
replaced.

---

## 10. Idempotency

Running the generator repeatedly produces byte-identical output:

```
python scripts/update-profile.py     # updates
python scripts/update-profile.py     # "No changes detected."
python scripts/update-profile.py     # "No changes detected."
```

No timestamp, date or "last updated" string is written into the README or the
assets — a timestamp would force a commit every single day even when nothing
about the profile actually changed. The decorative starfield and skyline use
fixed random seeds for the same reason. Files are only written when their
content differs, so an unchanged asset does not even get its mtime touched.

The only things that legitimately change day to day are real data: the
contribution graph, repository ranking as activity shifts, and the counts.

---

## 11. GitHub Actions workflow

```yaml
permissions:
  contents: write     # required: the job pushes the regenerated files back
```

- **Daily** at 00:00 UTC, plus **manual** `workflow_dispatch`.
- `concurrency: update-profile` — a scheduled and a manual run cannot push
  simultaneously.
- `timeout-minutes: 10` so a hung request cannot burn Actions minutes.
- The self-check (`test_update_profile.py`) runs **before** the generator; a
  broken generator fails the job instead of writing bad output.
- Secrets are passed as environment variables and never echoed. The script
  logs only `Token: present`.
- `git add README.md assets` — scoped, so no stray file is ever swept into a
  commit. Commits only happen when `git diff --cached` is non-empty.
- **No infinite loop:** the workflow has no `push` trigger, and pushes made
  with `GITHUB_TOKEN` do not trigger workflow runs by design.
- If the script exits non-zero the job fails before the commit step, leaving
  the repository exactly as it was.

---

## 12. SVG safety and rendering

Generated SVGs contain **no** `<script>`, `<foreignObject>`, `<use>`,
`<image>`, `<a>`, event-handler attributes, external stylesheets, web fonts,
or any external reference. Every asset is self-contained. This is enforced,
not assumed: `validate_svg()` parses each file and fails the run on any
violation, and the self-check verifies the validator itself catches script
tags, `foreignObject`, `onclick`, malformed XML and a missing `viewBox`.

Motion is CSS `@keyframes` in an inline `<style>` block, and it is
deliberately rationed:

| Where | What moves | Kind |
|---|---|---|
| Hero | stars twinkle, clouds breathe ~15px, foliage sways, a meteor crosses every 12s, town windows blink | ambient loop |
| Hero headline | letters arrive one by one, then a gold rule draws itself underneath | once |
| Panels and cards | the border strokes draw themselves, then contents fade or rise in | once |
| Section rules | hairlines draw left to right | once |
| Stat and activity numbers | count up, then hold | once |
| Stats | language bars grow from zero | once |
| Section hairlines, card accent bars, the identity spine, repo card top edges, the footer rule | breathe between 50% and 100% opacity on 6.5–7.5s cycles, each offset from the next | loop |
| Stats language bars | a soft highlight travels along each bar, clipped to its own length | loop |
| Brand marks, contribution calendar, numbers, bar lengths | **nothing** | — |

Every loop is decorative. Nothing that carries a value moves: a number or a
bar that pulses reads as data flickering, which is worse than static. The
language-bar sheen is a highlight passing *over* the bar, clipped to it — the
bar itself does not change.

Loops live on a wrapper `<g>`, never on the element that also draws itself:
`animation` is a single shorthand property, so two classes on one element
means the later rule silently wins and the draw never runs.

Three mechanics do most of the work:

- **`_drawn(length, delay)`** sets `stroke-dasharray` to the path length with
  `stroke-dashoffset: 0` — the *finished* state — and the keyframe pulls the
  offset back to that length, carried in a `--len` custom property because a
  shared keyframe cannot know how long any given path is. If custom
  properties are unavailable the rule is dropped and the stroke simply
  renders complete.
- **`_letters()`** staggers `fill-opacity` across `<tspan>`s inside one
  `<text>`. Staggering opacity rather than a transform means the browser
  still lays the line out normally, so proportional fonts and long names
  cannot end up mis-spaced — the failure mode of per-glyph `x` positions.
- **`_count_up()`** stacks the intermediate values at the same spot and
  cross-dissolves them. Each intermediate carries `opacity="0"` as an
  *attribute*, so with animation off only the final value is visible.
  Anything under ten just appears; a three-frame count to 2 is fidgeting.

Brand marks hold still — a spinning logo is decoration, not information —
and the contribution calendar is the one panel that is pure data. Nothing
loops forever outside the hero.

Two traps worth remembering: a horizontal `<line>` has a zero-height
bounding box, so an `objectBoundingBox` gradient on one degenerates and the
stroke vanishes (use a flat colour or `gradientUnits="userSpaceOnUse"`); and
CSS `transform` overrides the `transform` *attribute*, so anything animated
with a transform needs a plain positioning `<g>` wrapped around it.

### prefers-reduced-motion is deliberately not honoured

This profile animates for every visitor, including those whose OS asks for
reduced motion. That is a considered decision by the owner, matching what
most animated GitHub READMEs do.

It works because browsers never disable CSS animation on their own —
`prefers-reduced-motion` only *exposes* the preference, and the media query
an author writes is the only thing that acts on it. There simply isn't one
here. To restore the behaviour, add one line to `ANIM_CSS`:

```css
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
```

The trade-off, stated plainly: for a small number of people, perpetual
motion causes nausea or triggers migraine, and this page gives them no way
to opt out. The loops are slow and low-amplitude, which limits the harm, but
does not remove it.

CSS rather than SMIL: staggering entrance delays costs one inline
`animation-delay` each instead of an `<animate>` element per target, and
every element's *static* state is still the finished one — a renderer with
no CSS-in-SVG support shows the completed image rather than a blank box.
That is the failure mode of the common SMIL pattern, which parks content at
`opacity="0"` and depends on the animation to reveal it.

Every animated element is authored so its **static** state is the finished
state. If animation never runs — reduced motion, an old renderer, a feed
reader — the image still reads correctly; nothing is stranded at `opacity:0`.

Icons and brand marks are drawn as paths, never emoji codepoints: a README
image renders with the *viewer's* fonts, so an emoji is a coin toss between
colour, monochrome and tofu.

All text is XML-escaped through `safe_text()`. A repository described as
`A <B> & C project` renders literally and cannot break the document —
verified by the self-check.

Fonts are system stacks (`-apple-system, Segoe UI, Helvetica, Arial`), a
monospace stack for code-ish labels, and a cursive stack for the handwritten
margin note and motto, so nothing is fetched at render time.

---

## 13. Text overflow

Truncation is **width-based, not character-based**. A 28-character limit
overflows the moment a name is uppercase, Japanese, or full of emoji, because
those glyphs are far wider than lowercase Latin. `fit_text()` measures an
approximate advance width per character (narrow / normal / wide / full-width
and emoji at ~1.15em) and trims to a pixel budget, appending `…`.

Applied to repository names, descriptions, topic pills, language labels,
technology labels, the hero name and subtitle, interest tags, about-card
items, the quote (wrapped by width, with over-long single words trimmed
rather than allowed to overflow), and the footer copy.

Topic pills and interest tags additionally stop early rather than run past
the edge of their container. The self-check asserts that no text element in a
repository card extends past the 380px card boundary, across 200-character
names, 500-character descriptions, CJK, emoji and empty strings.

---

## 14. Mobile rendering

Measured in headless Chrome: `document.scrollWidth == clientWidth` and
`horizontalScroll = false`. The page does not require horizontal scrolling.

- Every SVG carries a `viewBox` and is embedded at `width="100%"`, so it
  scales to GitHub's column width instead of overflowing it.
- Featured repository cards are `width="48%"` images rather than a
  fixed-width `<table>`. Two 380px table cells force roughly 800px of
  horizontal scroll on a phone; percentage widths cannot overflow their
  container at any viewport size.
- Repository cards are 380×150, or 380×122 when no featured repo has topics —
  the topics row is dropped for the whole set rather than leaving a band of
  dead space on every card. All cards in a set share one height so they tile
  evenly.
- There are no markdown tables left in the generated output, so nothing can
  force the page wider than the viewport.

Known limitation: markdown cannot carry media queries, so the two-column card
grid stays two-up on a phone (~170px per card) rather than stacking. Set
`max_featured_repos` lower, or accept slightly small cards on narrow screens.

---

## 15. Running the self-check

```bash
python scripts/test_update_profile.py
```

No network, no framework, no writes outside a temp directory. It covers:
XML escaping of `& < > " '`; 200-character, CJK and emoji names; missing
descriptions and languages; 0 / 1 / 2 / 10 / 100 / 150 repositories;
pagination across three pages; mid-pagination failure; malformed responses;
fork / archived / private / profile-repo exclusion; recency actually
outranking stale stars; unknown config overrides; contribution fallback
honesty; SVG safety; marker corruption in four shapes; and a full end-to-end
`main()` run over 157 hostile repositories, including a second run that must
change nothing on disk.

---

## 16. Troubleshooting

**"Fetched N repos but the API reports M"** — pagination lost repositories,
almost always rate limiting. Set `GITHUB_TOKEN` and re-run.

**"README.md marker block is corrupted"** — the message names the section and
the problem. Restore the marker pair, or delete `README.md` and re-run to
regenerate from scratch.

**"Contribution activity unavailable"** — expected without a token locally.
In Actions, add a `read:user` PAT as the `PROFILE_TOKEN` secret if the
built-in token is rejected.

**SVGs look stale on github.com** — GitHub's image proxy caches aggressively.
Wait a few minutes, or hard-refresh.

**Workflow never runs** — scheduled workflows are disabled on repositories
with no activity for 60 days; check the Actions tab and re-enable. Confirm
the repository name matches the username exactly.

---

## 17. Design system

Green phosphor: a monochrome CRT. One gun, burning at different
intensities — there is no second hue anywhere in the design.

| Token | Colour | Usage |
|---|---|---|
| Void | `#010A06` | Unlit glass, the ground everything is projected onto |
| Panel | `#04140C` | Panel and card fills |
| Edge | `#10402A` (glow `#00FF9C`) | Chamfered outlines, chip edges |
| Phosphor | `#00FF9C` | The beam: accents, rules, headers |
| Phosphor pale / deep | `#BFFFE0` / `#0A8F55` | Full burn, and decay |
| Ghost | `#B6FF4A` | Misregistration: the warm chroma copy |
| Phosphor white | `#E4FFF1` | The headline itself |
| Contribution heat | `#0A1F14` → `#00FF9C` → `#DFFF7A` | Calendar levels 0–4 |
| Text bright / secondary / muted | `#D8FFE9` / `#69AE88` / `#4C8467` | Type |

**Chroma error on a monochrome tube** is a misregistered beam, not a second
colour, so the headline's two offset copies are a warmer and a cooler green
rather than the cyan/magenta split a colour display would show.

Palette keys are named for what they *are* — `cyan`, `magenta`, `void` — not
for a role they once filled. The previous theme reached the point where a key
called `accent_purple` held green and `gold` held a mint, which made every
colour question a lookup. Renaming came before re-valuing.

**Three rules hold the look together.** Panels are chamfered, never rounded:
`_holo_frame()` cuts the top-left and bottom-right corners so a panel reads
as apparatus rather than as a UI card. Labels, numbers, headers and repo
names are monospace and upper-case; body copy and personal names stay proportional,
because a mono paragraph is a wall. Section headers are prefixed `//` in
cyan, so every band opens like a comment in a terminal.

**Glitch, and its budget.** `flick` dips the projection, `slice` shoves a
band sideways, `jitter` nudges a pixel, `chroma` drifts the cyan and magenta
copies of the headline apart. Each returns to the clean, untransformed state,
so the static render is the sound one. All of them fire about twice inside a
5–7s cycle: far below the three-flashes-per-second ceiling for
photosensitivity (WCAG 2.3.1), and no keyframe flashes the whole frame to
high contrast. Keep it that way when adding more.

The chroma copies are duplicated `<text>` elements, not `<use>` clones —
`validate_svg` bans `<use>` and every `href`, so the usual RGB-split trick
would fail the run rather than render. Noise is `feTurbulence` for the same
reason: `<image>` is banned, and a filter costs no bytes. Turbulence
repaints every frame, so it lives in the hero alone and never in the nine
panels below it.

**Brand marks are re-lit, not flattened.** A monochrome tube has one gun, so
`phosphor()` keeps each brand colour's *luminance* and re-lights it in green:
JavaScript's yellow still burns brighter than C#'s dark teal, and the grid
stays readable as a set of distinct marks. Flattening them all to one green
would have made it a row of identical smudges. Identity never rests on hue
here — every mark is labelled underneath. Multi-colour Devicon originals
carry their own fills, so they go through the `phosGun` filter instead of
being tinted. Anything without a drawn mark still falls back to a monogram
tile, so adding a language to `TECH_DB` never leaves a hole.

### Restoring the forest-dusk design

The generator *is* the design — the daily Action rebuilds every asset from
it, so swapping assets alone would be undone within a day. The previous
theme is kept whole on the remote:

```bash
git checkout design/forest-dusk-2026-12 -- scripts/ assets/icons/ PROFILE-DOCS.md
python scripts/update-profile.py
```

Branch `backup/forest-dusk` points at the same commit.

The palette is deliberately dark-only. GitHub renders README images
identically in both themes, and a light-theme variant would double every
asset for no gain.

---

## 18. Icons

No icon in this profile is drawn by hand or typed as an emoji. A README
image renders with the *viewer's* fonts, so an emoji codepoint is a coin
toss between colour, monochrome and tofu — and a hand-approximated brand
mark is worse than no mark at all.

`scripts/fetch-icons.py` vendors real sets into `assets/icons/`:

| Set | Licence | Used for |
|---|---|---|
| [Simple Icons](https://github.com/simple-icons/simple-icons) | CC0-1.0 | technology brand marks |
| [Devicon](https://github.com/devicons/devicon) | MIT | marks Simple Icons has dropped (Java, the CSS3 shield, LinkedIn) |
| [Octicons](https://github.com/primer/octicons) | MIT | GitHub's own UI glyphs — section headers, metadata rows, star/fork counts |

They are **committed to the repository**, not hot-linked. A README that
depends on a CDN breaks silently the day that CDN moves a path, and the
daily workflow makes no network call for icons at all.

Re-run the vendor script only when adding a technology:

```bash
python scripts/fetch-icons.py
```

Anything the sets do not carry falls back to a clean wordmark chip — a
label, never a guessed logo. Brand colours come from Simple Icons' own
data, passed through `readable()`, which lifts a colour that would vanish
against the dark card while keeping its hue (Lua's navy, the several
pure-black marks). Colour is never the only carrier of meaning: every mark
is labelled in text beside it.

---

## 19. What a README cannot do

The profile **sidebar** — avatar, bio, location, website, social links,
"Joined", achievements — is GitHub's own page chrome, rendered from account
settings. No README markup can reach it, and nothing in this repository
controls it. To fill it in: **Settings → Public profile**, and the
`social_accounts` API for the link icons.

The generator reads those same fields back through the API, so anything set
there also appears in `identity-card.svg`. Fields left unset are simply
omitted from the card rather than invented.

### If nothing appears to animate

The one-time reveals are over about two seconds after an image renders, so
scrolling down to a panel means its entrance has already finished — that is
why the loops exist. To check whether animation is running at all, open an
asset directly and run in the console:

```js
document.getAnimations().length
```

Zero on a freshly loaded asset means CSS animation is genuinely not running;
a non-zero count with everything looking still means you are past the
entrances and watching the loops, which are deliberately slow.

Also unavailable inside a README, by GitHub's HTML sanitiser: `<style>`
blocks, `class`/`style` attributes, JavaScript, and hover states. CSS works
only *inside* an SVG file, which is why every panel here is an SVG rather
than styled HTML.
