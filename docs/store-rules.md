# CardputerZero Store rules for quadtop

Research notes from 2026-12-12 on what a `.deb` must look like to get into the CardputerZero AppStore. Read-only; nothing was forked, uploaded or submitted.

Sources, cloned at these revisions:

| Repo | Commit | URL |
|---|---|---|
| packages | f21329f (2026-12-11) | https://github.com/CardputerZero/packages |
| dev-portal | 5f41163 (2026-11-30) | https://github.com/CardputerZero/dev-portal |
| AppBuilder | fe26c88 (2026-11-30) | https://github.com/CardputerZero/AppBuilder |
| Template | 8974ae3 (2026-12-09) | https://github.com/CardputerZero/Template |
| Store (device app) | 1ceeaed (2026-11-17) | https://github.com/CardputerZero/Store |
| launcher (APPLaunch) | d59f159 (2026-11-25) | https://github.com/CardputerZero/launcher |
| cardputerzero.github.io (registry) | 4f0c7d5 (2026-12-11) | https://github.com/CardputerZero/cardputerzero.github.io |

Paths below are relative to those repos. The CI gate is `packages/.github/scripts/validate-package-pr.sh` for `czdev publish` fork PRs and `packages/.github/workflows/process-web-submission.yml` for the dev.cardputer.cc web upload. Both call the same two policy scripts.

## Recommended layout for quadtop

This passes every check below (verified against the policy scripts with a test `.deb`):

```
DEBIAN/control
usr/bin/quadtop                                   # the current bin/quadtop, pointing at /usr/share/quadtop
usr/share/quadtop/quadtop/*.py                    # the Python package (or usr/lib/quadtop/)
usr/share/quadtop/quadtop/fixtures/*.json
usr/share/APPLaunch/applications/quadtop.desktop
usr/share/APPLaunch/share/images/quadtop.png      # launcher icon, 100x100 like the stock icons
usr/share/doc/quadtop/copyright
```

```ini
[Desktop Entry]
Name=QuadTop
Exec=/usr/bin/quadtop
Terminal=true
Sysplause=false
Icon=share/images/quadtop.png
Type=Application
```

```
Package: quadtop
Version: 0.1.0
Architecture: all
Depends: python3 (>= 3.11)
Maintainer: Your Name <you@example-real-domain>   # or <login@users.noreply.github.com>
Section: utils
Priority: optional
Description: Read-only btop-style monitor for a Betaflight quad over USB
```

No maintainer scripts and no systemd unit are needed.

## 1. Install paths

`packages/.github/scripts/install_path_policy.py` judges every non-directory member of the data tarball (`rejected_paths`, lines 277-302). "Named after the package" means the name, with `-`, `_` and `.` removed and lowercased, starts with the package name (`named_after_pkg`, lines 63-74). So for `quadtop`, `quad_top` and `quadtop-data` pass, `quad` does not.

Accepted (`install_path_issue`, lines 87-145):

- `usr/share/APPLaunch/**` and `usr/share/doc/**`, anything, no naming rule (line 110).
- `usr/bin/<name>` with a package-named file and no subdirectory (lines 129-135).
- `usr/share/<pkgdir>/**`, `usr/lib/<pkgdir>/**`, `opt/<pkgdir>/**`, `var/lib/<pkgdir>/**`, where `<pkgdir>` is package-named (lines 22, 136-144).
- `etc/<pkg-named>` as a directory or a single file such as `etc/quadtop.conf` (lines 123-128).
- `etc/default/`, `etc/logrotate.d/`, `usr/share/lintian/overrides/`, `usr/share/bash-completion/completions/`, `usr/lib/tmpfiles.d/*.conf`, `usr/lib/udev/rules.d/NN-*.rules`, `usr/share/man/manN/*.N.gz`, with a package-named file and no subdirectory (lines 32-40, 112-120). udev rules must not use `RUN`, `PROGRAM` or `IMPORT{program}` (lines 41-43, 294-297).
- `lib/systemd/system/<pkg-named>.service` or `usr/lib/systemd/system/...`, flat (lines 27, 100-107).

Rejected:

- `usr/local/**` (line 98).
- `bin/ sbin/ lib/ lib32/ lib64/ libx32/` except the grandfathered `lib/systemd/system/` (lines 26, 108-109).
- Files directly in `usr/share/`, `usr/lib/`, `opt/`, `var/lib/` (line 139), and subdirectories in `usr/bin/` (line 131).
- Anything else, for example `home/`, `etc/systemd/system/`, `usr/lib/systemd/user/` (line 145).
- setuid/setgid and device files (`validate-package-pr.sh` lines 155-160).

Where quadtop's files go. The entry point at `usr/bin/quadtop`, code in `usr/share/quadtop/` or `usr/lib/quadtop/`. The other common pattern, used by the published `pocket-notes`, puts everything under `usr/share/APPLaunch/` (`bin/<pkg>` shell wrapper plus `apps/<pkg>/*.py`). That passes too, because the whole APPLaunch tree is exempt, but `usr/bin` is the Debian-correct choice and the wrapper the Store's Exec repair looks for (see section 3).

The launcher `.desktop` file is mandatory and must be at `usr/share/APPLaunch/applications/*.desktop` (`validate-package-pr.sh` lines 149-153). The launcher reads only that directory, `/usr/share/APPLaunch/applications/` on the device (`launcher/projects/APPLaunch/main/ui/desktop_app_loader.cpp` line 116; `launcher/AGENTS.md` line 298).

Icon. `Icon=` is a path relative to `/usr/share/APPLaunch/` or absolute (`launcher/docs/APPLaunch-App-packaging-guide-ja.md` line 53). Convention is `share/images/<pkg>.png`. The Template warns that icons in the shared `share/images/` must carry the package name or two packages collide (`AppBuilder/README.md` lines 143-147). A `.desktop` whose `Icon` cannot be resolved is skipped (`desktop_app_loader.cpp` line 182). Both published Python apps ship a 100x100 PNG.

Desktop keys the launcher parses (`launcher/AGENTS.md` line 309): `Name` (required, at most 128 bytes), `Exec` (required, at most 512 bytes), `Icon`, `Terminal`, `Sysplause` (default true, shows "Press any key to return" after a `Terminal=true` app exits), `Type`, `Hidden`/`NoDisplay`. Others are ignored.

Allowed `Exec` forms (`launcher/ext_components/cp0_lvgl/src/cp0/cp0_desktop_exec_policy.cpp` lines 54-73):

- No shell metacharacters from `| & ; < > `` ` `` $ \` or newline (line 23).
- First token containing `/` must be a regular, executable file (lines 63-66). Use an absolute path.
- A bare first token must be one of `bash python3 vim vi nano sh` (line 68). So `Exec=python3 /usr/share/quadtop/main.py` is legal to the launcher.
- Arguments after the first token are allowed by the launcher. `asciicam` ships `Exec=/usr/bin/asciicam --fb`.
- An `Exec` identical to a built-in app or to another loaded entry is skipped (`desktop_app_loader.cpp` lines 172, 176). A bare `Exec=python3` would shadow the built-in Python app.
- At most 128 desktop apps are loaded (`launcher/projects/APPLaunch/main/ui/desktop_app_loader.hpp` line 14).

Keep `Exec=/usr/bin/quadtop` with no arguments anyway, because of the Store's Exec rewrite in section 3.

## 2. Control fields, naming, version, architecture

- `Package`, `Version`, `Architecture` and `Maintainer` must be present (`dev-portal/site/debparse.js` lines 498-500).
- Package name matches `^[a-z0-9][a-z0-9.+\-]+$` (`validate-package-pr.sh` lines 219-221). It equals the `pool/main/<dir>` name (line 127) and is first-come-first-served by GitHub login (lines 238-260). `quadtop` is free and not in a takedown list as of this snapshot.
- `Architecture` must be `arm64` or `all` (lines 141-144). `all` is fine and is what the Python apps use (`asciicam_0.4.0_all`, `pocket-notes_1.0.0_all`, about 30 `_all` packages in `pool/main/`).
- `Depends: python3` is fine. The Store installs the local `.deb` with `apt-get` (`Store/main/backend/appstore_native.cpp` line 1949), so dependencies are resolved. The registry shows Depends strings to users, for example `python3, python3-numpy, python3-picamera2, python3-pil, fonts-dejavu-core` for asciicam.
- Release filename is `<pkg>_<version>_<arch>.deb` (lines 222-226). GitHub turns `~` and `:` into `.`, and two versions that differ only there collide (`process-web-submission.yml` lines 190-197).
- Each new version must be strictly newer than the highest published one by `dpkg --compare-versions` (lines 261-263). Only the highest version is kept (`packages/README.md`, "Automatic replacement of old versions").
- Maintainer must not be a template placeholder (`store_meta_policy.py` lines 73-90). Rejected are names `m5stack`, `your name`, `your name here`, `todo` or anything starting `todo`, and emails ending `@m5stack.com`, containing `@example.`, or ending `.invalid`. AppBuilder's own `scripts/pack_deb.py` line 81 writes `Maintainer: m5stack <m5stack@m5stack.com>`, so do not use it unmodified. Ownership is keyed on the PR author's login via `uploaded_by`, not the Maintainer email (lines 228-236). A GitHub noreply Maintainer address is what both reference packages use and also serves the legacy owner fallback (lines 248-256).

## 3. Maintainer scripts and launcher refresh

Forbidden patterns in `preinst`, `postinst`, `prerm`, `postrm` (`validate-package-pr.sh` lines 175-181):

```
rm [-flags] /   or rm ... /bin|/etc|/usr|/var|/home|/boot|/lib...
curl|wget ... | sh / bash
mkfs
/etc/passwd, /etc/shadow, /etc/sudoers
dd ... of=/dev/
```

The portal's browser pre-check also warns on `base64 -d`, `nc`, `chmod` of special bits and `crontab`, and notes `systemctl enable|start` as info (`dev-portal/site/debparse.js` lines 409-420). Bundled system services must declare a non-root `User=` or `DynamicUser=yes` in `[Service]` (lines 184-218). quadtop needs no service, so leave it out and declare `background_service: false`.

Launcher restart. Neither is required nor done by the Store.

- The current launcher polls `applications/` every 3 s (`launcher/projects/APPLaunch/main/ui/app_directory_watcher.cpp` line 18) and picks up added, changed and removed `.desktop` files without a restart (`launcher/AGENTS.md` line 298; `launcher/docs/APPLaunch-App-packaging-guide-ja.md` lines 344-345).
- The Store backend contains no `systemctl` or `APPLaunch.service` call anywhere in `Store/main`.
- A `postinst` runs as root under the Store's privileged helper, so `systemctl --user restart APPLaunch.service` there would address root's user manager, not the `pi` user's launcher. Don't ship it. It isn't on the forbidden list, but it wouldn't work.
- This repo's `CLAUDE.md` says the launcher only reads new entries after a restart and that `Exec` takes no arguments, and `bin/install.sh` restarts it. Launcher d59f159 contradicts both, so the device probably runs an older build. Check the device's APPLaunch version before relying on the watcher.

Store Exec rewrite. After install the Store "repairs" a desktop entry (`Store/main/backend/appstore_native.cpp` lines 1306-1315, 1602-1625, 2004). It picks the file `applications/<share_code lowercased>.desktop` unless the registry has `app.applaunch.desktop_entry` (the generated registry has none today). If that file exists it replaces `Exec=` with the first existing executable among the registry `applaunch.exec`, `/usr/lib/<pkg>/<pkg>_zero_device`, `/usr/bin/<pkg>`, `/usr/lib/<pkg>/<pkg>` (lines 1299-1303), dropping any arguments. With `quadtop.desktop` and a share code other than `QUADTOP` nothing happens. With `Exec=/usr/bin/quadtop` and no arguments it is harmless either way.

## 4. Store metadata

`packages/.github/scripts/store_meta_policy.py` checks `pool/main/<pkg>/meta.json`. `czdev publish` builds it from the `store` section of `app-builder.json` (`AppBuilder/scripts/czdev/publish.py` lines 381-406, 419-461), and the web portal builds it from its form. Schema doc in `AppBuilder/docs/APP_BUILDER_JSON.md` lines 18-110.

Required (errors):

| Field | Rule | Lines |
|---|---|---|
| `title` | non-empty, not a placeholder, unique store-wide ignoring case and whitespace. From `app_name` in app-builder.json | 126-130, 236-238 |
| `summary` | non-empty, at most 80 characters | 131-137 |
| `license` | non-empty SPDX id | 139-143 |
| `categories` | 1 or 2 from the enum below | 30-34, 146-152 |
| `author.display_name` | non-empty, not a placeholder; `author.email` must not be `@m5stack.com` or `@example.` | 155-164 |
| `share_code` | exactly 4 letters or digits, unique store-wide, not `TEMP TODO YOUR XXXX MYAP` | 41, 52, 167-171, 233-235 |
| `permissions` | exactly 7 booleans, no extra keys | 36-39, 174-189 |
| `icon` | bare filename next to meta.json, square PNG, 128 to 512 px (256 recommended) | 44, 192-202 |
| `screenshots` | 1 to 6 entries, each `screenshots/<file>`, PNG exactly 320x170 | 42-43, 205-220 |

Categories: `System Tools`, `Development`, `Hardware & IoT`, `Security`, `Radio & Comms`, `AI`, `Creative & Office`, `Media`, `Games`, `Emulators`, `Education`, `Lifestyle`, `Other`. For quadtop, `Hardware & IoT` plus `Radio & Comms` or `System Tools`.

Permission keys: `camera`, `microphone`, `imu`, `network`, `additional_hardware`, `background_service`, `external_display`. quadtop talks to an external flight controller over USB, so `additional_hardware: true` and the rest false. `lokictl` sets `additional_hardware: true` for its add-on hardware.

Recommended (warnings): `description`, `locales` (localized `title`/`summary`, for example `zh-CN`, `ja`), `source_repo` (lines 241-251). When given, `source_repo` must be an `http(s)` URL and must not point at `CardputerZero/Template` or `CardputerZero/FactoryTest`. For quadtop, `https://github.com/mattjoyce/quadtop` if that repo is public.

czdev adds `author.github`, `published_at`, `updated_at`, and keeps an existing `uuid` and `share_code` (`publish.py` lines 446-460). Example of a published entry: `packages/pool/main/asciicam/meta.json`.

Screenshots for quadtop. The device framebuffer `/dev/fb0` is 320x170 RGB565, so a straight framebuffer dump is already the required size.

## 5. Existing Python and terminal apps

Both downloaded from their manifest URLs into `/tmp/store-research/deb-*/` and checked against the manifest sha256.

asciicam 0.4.0 (`pool/main/asciicam/asciicam_0.4.0_all.deb.release.json`, URL `https://github.com/ErnestG4/packages/releases/download/czdev-buffer/asciicam_0.4.0_all.deb`). The closest model for quadtop, a terminal Python app.

```
Package: asciicam   Version: 0.4.0   Architecture: all   Section: video
Depends: python3, python3-numpy, python3-picamera2, python3-pil, fonts-dejavu-core
Maintainer: ErnestG4 <ErnestG4@users.noreply.github.com>

./usr/bin/asciicam                                    -rwxr-xr-x  single-file script, #!/usr/bin/env python3
./usr/share/APPLaunch/applications/asciicam.desktop
./usr/share/APPLaunch/share/images/asciicam.png       100x100 PNG
./usr/share/doc/asciicam/copyright
(no maintainer scripts)

[Desktop Entry]
Type=Application
Name=AsciiCam
Comment=Live camera feed as ASCII art in the terminal
Exec=/usr/bin/asciicam --fb
Icon=share/images/asciicam.png
Terminal=true
Categories=AudioVideo;
StartupNotify=false
```

Python launches through the shebang of an executable in `usr/bin`. The store listing has a 256x256 `asciicam_icon.png` and three 320x170 screenshots.

pocket-notes 1.0.0 (`pool/main/pocket-notes/pocket-notes_1.0.0_all.deb.release.json`). A multi-file Python app.

```
Package: pocket-notes   Architecture: all   Depends: python3, python3-pil
Maintainer: New-Kringster <114382954+New-Kringster@users.noreply.github.com>

./usr/share/APPLaunch/applications/pocket-notes.desktop
./usr/share/APPLaunch/apps/pocket-notes/cz.py
./usr/share/APPLaunch/apps/pocket-notes/main.py
./usr/share/APPLaunch/bin/pocket-notes                 #!/bin/sh
                                                        exec python3 /usr/share/APPLaunch/apps/pocket-notes/main.py "$@"
./usr/share/APPLaunch/share/images/pocket-notes.png    100x100 PNG

Exec=/usr/share/APPLaunch/bin/pocket-notes
Terminal=false
```

Other terminal or Python candidates in the pool: `cardterm` (arm64, `background_service: true`) and `lokictl` (arm64, `network` and `additional_hardware` true).

## 6. Running the checks locally

Needs `dpkg-deb` and Python 3. Run from a clone of `packages`.

```sh
P=/tmp/store-research/packages     # git clone https://github.com/CardputerZero/packages
DEB=dist/quadtop_0.1.0_all.deb

# Install paths. Writes nothing when clean, so test with [ -s ].
BOT_COMMENT_LANGUAGE=en python3 -I $P/.github/scripts/install_path_policy.py \
  quadtop "$DEB" /tmp/bad-paths.txt /tmp/path-help.md
[ -s /tmp/bad-paths.txt ] && cat /tmp/bad-paths.txt

# Store metadata. Stage pool/main/quadtop/{meta.json,<icon>.png,screenshots/*.png} first.
# Third arg is the pool for uniqueness checks; "-" skips them.
DEB_MAINTAINER="$(dpkg-deb -f "$DEB" Maintainer)" BOT_COMMENT_LANGUAGE=en \
  python3 -I $P/.github/scripts/store_meta_policy.py \
  quadtop stage/pool/main/quadtop $P/pool/main /tmp/meta-err.txt /tmp/meta-warn.txt /tmp/meta-help.md
cat /tmp/meta-err.txt /tmp/meta-warn.txt 2>/dev/null

# The rest of validate-package-pr.sh, by hand.
dpkg-deb -f "$DEB" Package Version Architecture Maintainer
dpkg-deb -c "$DEB" | grep 'usr/share/APPLaunch/applications/.*\.desktop$'
dpkg-deb -c "$DEB" | awk '{print $1}' | grep -E '^[-l].{2}[sS]|^[-l].{5}[sS]|^[bc]'   # must print nothing
dpkg-deb -e "$DEB" /tmp/ctrl && ls /tmp/ctrl                                           # only control, ideally
```

Both scripts exit 0 whatever they find. Run against `asciicam` they reported no path problems and one metadata warning (no `locales`). A test `.deb` with `usr/local/bin/quadtop` and `usr/share/quad.txt` got both rejected.

`validate-package-pr.sh` itself needs GitHub Actions variables (`PR_HEAD_REPOSITORY`, `BASE_SHA`, `HEAD_SHA`, `PR_AUTHOR`, `GITHUB_OUTPUT`) and a manifest, so it isn't meant to run locally. `czdev publish` runs `store_meta_policy.py` locally before uploading (`publish.py` lines 464-512). The packages repo's own tests run with `python3 -m unittest discover -s tests -v`.

Private registry. Not possible with the current Store. `--add-registry`, `--edit-registry`, `--remove-registry`, `--enable-registry` and `--disable-registry` now return `custom registries are not supported; use region selection` (`Store/main/backend/appstore_native.cpp` lines 2379-2383; `Store/README.md` lines 135-137). They were removed in Store commit a1bbc41 (2026-10-22, "restrict the Store to built-in mirrors"). Before that, `--add-registry <url> [--registry-name NAME]` fetched and merged any URL serving the same JSON as `https://cardputerzero.github.io/generated/registry.json` (Store b870560, lines 2221-2230). That format is a top-level object `{schema_version: 2, registry_id, device_targets, i18n, apps: [...]}`. Each app needs `review.status: "approved"`, `download.type: "deb"`, `download.url`, `download.md5` and `download.package` to be installable (current Store lines 1393-1399). See the asciicam entry in `cardputerzero.github.io/generated/registry.json` for a full example. If the device runs a Store build older than a1bbc41, that path still works; otherwise test with `sudo apt install ./quadtop_*.deb` or `dpkg -i`.

## 7. Other rejection causes

- A first release of a new package never auto-merges. A maintainer merges after you post a short video of the app running on a real device in the PR (`validate-package-pr.sh` lines 352-358; `APP_BUILDER_JSON.md` lines 107-110). Updates auto-merge.
- The PR may only touch `pool/main/` (line 41) and only the author's own package directories (lines 58-73).
- No raw `.deb` in git; ship a `*.deb.release.json` manifest with `url`, `sha256`, `filename`, `package`, `version`, `architecture`, `uploaded_by` (lines 75-78, 98-136, 231-236). The manifest filename must be `<filename>.release.json` (line 105) and its identity fields must match the control file (lines 132-136).
- Published manifests are immutable (lines 85-87).
- A taken-down package name stays reserved (`policy/takedowns.json`, line 138).
- Template leftovers are auto-rejected in title, summary, license, author, share code, source_repo and Maintainer (`store_meta_policy.py` lines 46-54). The Template's own `cmake/templates/app.service.in` has no `User=`, so a Template-built package with the service enabled fails the root-service check too.
- Size limits are 2 GiB per release asset for czdev (`publish.py` line 85) and 80 MB for the web portal (`dev-portal/worker/wrangler.toml` line 25). quadtop is a few hundred KB.
- The portal pre-check flags world-writable files, `..` in paths, files over 50 MB, non-arm64 ELF binaries and symlinks to absolute paths outside the package (`dev-portal/site/debparse.js` lines 422-451). These are warnings, and CI does not enforce them, but avoid them.

## Open items

- Check the device's APPLaunch and Store versions (`dpkg -l applaunch` and the Store package) to settle whether the 3 s watcher and custom registries apply on our unit.
- Pick a share code (`QTOP` and `QUAD` were both free on 2026-12-11) and confirm the title `QuadTop` is still unique.
- Make 1 to 6 screenshots at 320x170 from the framebuffer, plus a 256x256 store icon and a 100x100 launcher icon.
- Decide between `usr/share/quadtop/` and `usr/lib/quadtop/` for the Python package, and change `bin/quadtop` to add that directory to `sys.path` instead of its own parent.
