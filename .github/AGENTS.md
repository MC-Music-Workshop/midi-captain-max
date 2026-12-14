# CI/CD Agent Instructions

## Workflows

### CI (`ci.yml`) — Triggered on branch pushes AND `v*` tag pushes

- Lints with Ruff (ignores E501, F401, E402 for CircuitPython compatibility)
- Validates Python syntax + CircuitPython 7.x compatibility guard (greps for banned constructs)
- Writes `VERSION.txt` into firmware zip from `git describe`
- Runs pytest suite (`tests/`)
- Builds Config Editor for macOS, Windows, and Linux (Tauri + SvelteKit)
- Validates all `firmware/dev/config*.json` against `config.schema.json`
- Checks `types.generated.ts` is up to date

**Tag trigger is critical**: CI must run on tag push so `git describe` sees the tag and bakes the correct version into artifacts. Without this, artifacts get the pre-tag version (e.g., `1.8.0-rc1` instead of `1.8.0`).

**Docs-only PRs can't satisfy branch protection.** `ci.yml` uses `paths-ignore: ["**/*.md", "docs/**"]`, so docs-only changes run zero jobs. Branch protection's "required checks must pass" stays unreported. Merge with `gh pr merge --admin`. Long-term fix: an always-running "gate" job that short-circuits for docs-only.

**Firmware-zip artifact uses `archive: false`.** The zip payload is already compressed, so we skip GitHub's outer zip wrapper. `archive: false` ignores the `name:` input and takes the artifact name from the file's basename. Don't reintroduce `compression-level: 0` — empirically tested, it made the artifact ~10% *larger* (wrapper metadata compresses even when payload doesn't).

### CI retry (`ci-retry.yml`) — Started by CI's `retry-macos` job

- GitHub sometimes can't find a hosted macOS runner: the macOS build waits ~15 min, then GitHub cancels it with no runner ("The job was not acquired by Runner of type hosted even after multiple attempts") and the run fails. It happened 5 times between 2026-12-07 and 12-09, once on a release tag
- `ci.yml`'s `retry-macos` job is skipped unless the macOS job ended `cancelled` on the first attempt. `!cancelled()` also skips it when a newer push cancelled the whole run (the macOS job then ends `cancelled` too, often with no runner). It starts `ci-retry.yml` with `gh workflow run` (needs `actions: write`) on the CI run's own branch or tag, so that copy of `ci-retry.yml` runs. A run can't re-run itself while it runs, so the retry is a separate workflow
- `ci-retry.yml` waits for the CI run to end (`gh run watch`). When every job that didn't pass was cancelled without a runner, it re-runs the run's failed jobs once (`gh run rerun --failed`, needs `actions: write`). It leaves alone a real failure and a run whose branch has moved on: re-running an older run would cancel the newer one through `ci.yml`'s concurrency group
- The no-runner case can't be caused on demand. To test `ci-retry.yml`, start it by hand with the ID of a CI run that ended `failure`
- A starved tag build still fails its release: `release.yml`'s job gives up after 10 minutes, before the retry starts. Re-run the release once CI passes

### Wokwi (`wokwi.yml`) — Triggered on PR opened (non-draft) / ready for review / `wokwi` label, or manually

- Runs every `emulator/scenarios/<name>` on Wokwi's simulated STD10 (real CircuitPython 7.3.3) via `emulator/run-scenario.sh`, checks the firmware's serial lines, uploads `wokwi-serial-logs`
- **Costs Wokwi cloud minutes** (~1-2 per scenario run; free plan is 50/month), which is why it isn't on `push`. The same scenarios are replayed for free on every push by `tests/test_wokwi_scenarios.py` in CI's pytest step
- `paths:` limits it to PRs touching `firmware/dev/**` or `emulator/**`; rerun by removing and re-adding the `wokwi` label
- Needs the `WOKWI_CLI_TOKEN` secret, which is set at the **org level** (MC-Music-Workshop) and shared with this repo, not a repo secret; without it (fork PRs) the job warns and passes
- Details: [`emulator/README.md`](../emulator/README.md), [`tests/AGENTS.md`](../tests/AGENTS.md)

### Release (`release.yml`) — Triggered on `v*` tag pushes

- Downloads artifacts from the CI run for the same commit (by SHA)
- Waits up to 10 minutes (the job's `timeout-minutes`) for CI to complete
- Fails fast if CI fails or is cancelled
- Creates and publishes the GitHub Release with artifacts (no drafts)
- Auto-detects alpha/beta/rc for the pre-release flag; stable releases are marked Latest

### Homebrew (`homebrew.yml`) — Dispatched by `release.yml` (also runs on `release: published` or manual dispatch with a tag)

- Bumps `version` + `sha256` from the published DMG in [`MC-Music-Workshop/homebrew-tap`](https://github.com/MC-Music-Workshop/homebrew-tap): `Casks/midi-captain-max@alpha.rb` on every release, `Casks/midi-captain-max@beta.rb` on beta, rc and stable releases (never alphas), `Casks/midi-captain-max.rb` on stable releases only (no `-` in the tag). The three casks `conflicts_with` each other; `@alpha` and `@beta` end up on the stable version after each stable release
- `release.yml` publishes every release with `GITHUB_TOKEN`, which doesn't fire workflow events, so it dispatches `homebrew.yml` (needs `actions: write`; `workflow_dispatch` is exempt from the `GITHUB_TOKEN` rule). `release: published` still covers a release published by hand
- Needs `HOMEBREW_TAP_TOKEN`: fine-grained PAT with **Contents: read and write** on `homebrew-tap` only (`GITHUB_TOKEN` can't push to another repo). Unset → warning, no bump
- Backfill or retry: `gh workflow run homebrew.yml -f tag=v1.14.0`
- Maintainer installs of any release (alphas and unpublished drafts included) don't go through Homebrew: `tools/install-release.sh [alpha|beta|rc|stable|latest|<tag>]` downloads the DMG with your `gh` login and replaces the app in `/Applications` (see `tools/AGENTS.md`)
- The cask references the download as `MIDI-Captain-MAX-Config-Editor-v{version}.app.tar.gz` (the in-app update archive, see below; releases without one fall back to the `.dmg`, and the job rewrites the cask's `url` to whichever it hashed) and the app as `MIDI Captain MAX Config Editor.app` — renaming either in `release.yml` / `productName` breaks `brew install` until the cask is edited to match
- When it switches a cask to the archive it also adds `auto_updates true`, so Homebrew reads the installed app's own version instead of fighting the in-app updater. Known wrinkle: after an in-app update, an explicit `brew upgrade --cask midi-captain-max` reinstalls the same version once and prints it as an upgrade from the version Homebrew last installed. Plain `brew upgrade` skips it
- **Second job, `update-feeds`**: copies the release's `latest.json` onto the orphan **`updater`** branch as `alpha.json` (every release), `beta.json` (beta, rc, stable) and `stable.json` (stable only), the same channel rules as the casks. A release without `latest.json` leaves the feeds alone. Needs only `GITHUB_TOKEN` (`contents: write`)

### In-app updates (#18)

The Config Editor checks `https://raw.githubusercontent.com/<repo>/updater/{stable,beta,alpha}.json` (`config-editor/src-tauri/src/updates.rs`). The header's **Beta updates** checkbox picks the feed: off → `stable.json`; on → `beta.json`, or `alpha.json` on an alpha build. Until the user sets it, it follows the running build (on for any prerelease); installing an update saves it (`localStorage` `mcm.betaUpdates`). That save is load-bearing: `beta.json` also carries stables, and when the feed was picked from the running version alone, a beta that updated to a stable dropped to `stable.json` and was never offered a beta again. Clicking Update downloads the platform's installer named in the feed, verifies it against the public key in `tauri.conf.json` (`plugins.updater.pubkey`), installs it and restarts.

- **Signing key**: `TAURI_SIGNING_PRIVATE_KEY` + `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` repo secrets (minisign key from `npx tauri signer generate`). The maintainer's copies are `~/.tauri/midi-captain-max-updater.key` and `.key.password`. **Don't use an empty password**: a key generated with `-p ""` fails to sign ("Wrong password for that key") because an empty password variable reads as "no password", and an unset secret arrives as exactly that. **Losing it means shipped apps can't verify any future update**: rotating needs a release signed with the old key that carries the new public key. Unset secret → CI builds without update artifacts and the feeds don't move (warning, not failure)
- **CI** passes `--config '{"bundle":{"createUpdaterArtifacts":true}}'` only when the secret is set, producing `.app.tar.gz` + `.sig` (macOS), `.msi.sig` / `-setup.exe.sig` (Windows) and `.AppImage.sig` / `.deb.sig` (Linux). The `.sig` files ride along in the existing artifacts; the macOS archive is its own artifact, `config-editor-updater-macos`
- **macOS notarization moved into the build**: the build step exports `APPLE_ID` / `APPLE_PASSWORD` / `APPLE_TEAM_ID` (from the existing notarization secrets) so Tauri notarizes and staples the `.app` before archiving it; "Verify update archive is notarized" unpacks the archive and runs `stapler validate` + `spctl`. The DMG is still notarized afterwards
- **`MCM_VERSION`** (the clean semver) is set for every editor build and compiled in. Windows builds carry a WiX-safe version (`1.15.0-beta.3` → `1.15.0-3`) that sorts *below* the real one, so comparing it against the feed would offer the same update forever; `updates.rs` compares against `MCM_VERSION` instead
- **`release.yml`** copies each installer's `.sig` to `sigs/<asset>.sig` and runs `tools/make-update-manifest.py`, which writes `latest.json` (a release asset; the release fails if a signature records a version other than the tag's, because the updater rejects that as `SignedVersionMismatch` — a future Tauri CLI signing Windows builds with the WiX-safe version would otherwise break every Windows update) with per-installer keys (`windows-x86_64-msi` / `-nsis`, `linux-x86_64-appimage` / `-deb`, …) plus a plain `{os}-{arch}` fallback
- Dev builds (`npm run tauri dev`, debug) never check for updates
- **macOS relaunch goes through Launch Services** (`open -n <bundle>`), not `AppHandle::restart`. `restart` spawns the new binary as a child of the old process; once the old one quits, macOS showed "MIDI Captain MAX Config Editor.app is running in the background" after the first real in-app update (v1.16.0-alpha.2 → alpha.3). Windows' installer and Linux still use `restart`

---

## Versioning

- **Semantic Versioning** with pre-release tags
- Tag format: `v{major}.{minor}.{patch}[-{prerelease}.{n}]`
- `VERSION.txt` is written by both `deploy.sh` and `ci.yml` from `git describe --tags --always`
- `firmware/dev/VERSION.txt` is gitignored (generated artifact)

### Version Flow

- `git describe --tags --always` → strip `v` prefix and commit-distance suffix → SEMVER
- Examples: `v1.8.0` → `1.8.0`, `v1.8.0-rc1` → `1.8.0-rc1`, `v1.5.0-11-gabc1234` → `1.5.0`
- **macOS**: uses SEMVER as-is (Tauri accepts semver pre-release identifiers)
- **Windows**: WiX MSI rejects non-numeric pre-release identifiers; conversion step strips alpha chars: `1.8.0-rc1` → `1.8.0-1`
- **Tauri v2 requires strict semver** (3-part with optional pre-release) — 4-part versions like `1.8.0.1` are rejected

### Creating a Release

```bash
git tag v1.0.0-alpha.1
git push origin v1.0.0-alpha.1
```

---

## Release Process

1. Before tagging a firmware release, run `tools/bench/run.sh` on at least one device and paste its table into the release notes (setup in [docs/bench-tests.md](../docs/bench-tests.md))
2. Push tag `v1.x.0` (CI must trigger on tags so version is baked in correctly)
3. CI builds artifacts with clean version
4. Release workflow publishes the release (stable releases become Latest) and updates the Homebrew casks — test with a beta or rc tag first
5. For a stable release, write the announcement as a post in `docs/user/news/` (front matter `title`, `date`, `summary`; the News page lists posts from it). Merging it to `main` publishes it with the docs. Reddit and other channels get a short version that links to the post

**Tauri binary versions are baked at build time.** They cannot be patched post-build due to code signing. This is why CI must run on the tag.

**Test with beta/rc tags** — releases publish immediately, so a stable tag ships straight to Homebrew and the Gumroad `latest` links. Beta/rc releases go to `@beta` and `@alpha` only; alphas go to `@alpha` only.

**Promoting a beta to final requires re-tagging the same commit.** Tag `v1.10.0` on the same commit as `v1.10.0-beta1` and let CI rebuild — otherwise artifacts will still say `1.10.0-beta1` internally.

### Merging Release Branches

**Always use fast-forward merge** to keep the tag on main's history:
```bash
git checkout main
git merge --ff-only <branch>
git push
```
GitHub's "Rebase and merge" UI option **rewrites commit SHAs** even when a fast-forward is possible, causing the tag to point to a commit no longer on main.

---

## Artifact Flow

- **CI uploads**: `actions/upload-artifact@v7`
- **Release downloads**: `actions/download-artifact@v7`
- These are different actions — don't confuse them (easy mistake)
- Release workflow patches `/VERSION.txt` inside the firmware zip with the clean tag

---

## Deploy Scripts

`tools/deploy.sh` and `tools/deploy.ps1` share the same deploy order and progress style:
- Per-file/directory labels with `(no changes)` when nothing was updated
- Shows current firmware version on device and incoming version at start
- `sync_dir` / `sync_file` helpers (bash) wrap rsync and strip itemize-changes prefixes

All distribution paths must include the same set of files and write `VERSION.txt`. If you add a new directory under `firmware/dev/`, update **all** of these:
1. `tools/deploy.sh` — dev deploy via rsync
2. `.github/workflows/ci.yml` — firmware zip (`build-zip` job)
3. `config-editor/src-tauri/resources/firmware/` — bundled into Config Editor app (use `tools/bundle-firmware-for-dev.sh` for local dev)

**`deploy.sh` and `deploy.ps1` must stay at feature parity** — when adding device types, config files, or changing deploy logic, update both scripts.

---

## Code Signing

See [docs/macos-code-signing.md](../docs/macos-code-signing.md) for macOS setup (Team ID: `9WNXKEF4SM`) and [docs/linux-build.md](../docs/linux-build.md) for Linux GPG signing.

**Notarization 403:** Apple updated the Developer Program License Agreement — Account Holder must accept at App Store Connect, then re-run the failed CI job. No code change needed.

**Linux GPG signing** (`build-config-editor-linux`) mirrors `boomerang-plugin`: imports `GPG_PRIVATE_KEY` (ASCII-armored, not base64), detached-signs each artifact (`.asc`) with `GPG_PASSPHRASE`, then verifies. Both secrets optional — unset → unsigned build with a warning, like the macOS cert. Signatures are over file content, so `release.yml` renames artifact + `.asc` together safely.

---

## Linux CI Dependencies

`libudev-dev` required by the `serialport` crate (used by `test-config-editor-rust` and `build-config-editor-linux`).

**`build-config-editor-linux` pins `ubuntu-22.04`** (not `ubuntu-latest`): AppImage/deb link against the runner's glibc, so the oldest supported runner maximizes user-distro compatibility. Builds `--bundles appimage,deb` only (no rpm — runner has no `rpmbuild`). Needs `libwebkit2gtk-4.1-dev` + `libfuse2`, with `APPIMAGE_EXTRACT_AND_RUN=1` for the FUSE-less runner. Also needs `xdg-utils` (`/usr/bin/xdg-open`) for the AppImage bundler — preinstalled on the amd64 runner image but **not** the arm64 one, so it must be in the apt list or the arm64 leg fails with `xdg-open binary not found`.

**2-arch matrix** (`fail-fast: false`): `amd64`/`ubuntu-22.04` + `arm64`/`ubuntu-22.04-arm` (native, free for public repos). Upload artifact names are arch-suffixed — `config-editor-{appimage,deb}-${{ matrix.arch }}` — so the two legs don't collide. `release.yml` loops `for arch in amd64 arm64`, globbing the artifact *directory* (`config-editor-appimage-${arch}`) not the filename, since Tauri stamps `aarch64` into AppImage names but `arm64` into deb names. Each release ships 4 binaries + 4 `.asc` (amd64/arm64 × AppImage/deb), named `..._${arch}.{AppImage,deb}`.
