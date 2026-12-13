# PUB-TOOL runtime changes

## 0.3.3

- Add the AI collaboration tab: build a SCREEN/NOTE package for an external
  model, preview its reply, apply it and undo it.
- A read-and-screening DEMO project (AC16, 141 articles with notes) is loaded on
  first install and reloaded by every update. The previous DEMO, including any
  notes written in it, is moved to the trash. Rename the DEMO to keep your own
  copy. Other projects are not changed.

- **Database schema 2** (adds project-specific abstract highlights). The first
  start upgrades your database after writing a verified copy to
  `backups/pre_schema_2_*.sqlite3` beside it.
- The upgrade is one-way. Version 0.3.2 and older refuse an upgraded database.
  To go back, restore that backup; work saved after the upgrade is not in it.
  Close every PUB-TOOL window and back up your data folder before updating.

## 0.3.1

- Add canvas revision deletion and opt-in retention, stable node display numbers,
  RWTD-style connection routing and query/resolver execution states.
- Add grouped Style Settings and local WebEngine compatibility preferences.
- Update the in-APP upper-left logo and tagline to "Beyond the Search."
- Add EndNote RIS export with abstracts and saved screening notes.
- Add the LM Studio/OpenAI-compatible local connection interface, model listing
  and an explicit text-response test. No automatic model deployment or screening.
- Inject the bundled Qt WebChannel script before frontend initialization and
  report connection failures without a misleading fallback version number.
- Include Python Debug support modules in the update runtime. Development
  source checkouts have a version/local-Git toolbar and reviewed CSS persistence;
  normal installations keep source-write controls disabled.
- Publish the runtime through local foreground tools. No GitHub Actions
  workflows or Launcher binaries are included in this update payload.

Source hot reload and local Git snapshots require the full development checkout.
This update does not rebuild an existing Launcher. New Launcher shortcut/GPU UI
customizations require a separately built local installer.

The user-run 2026-11-05 16:27 checks recorded 151 Python tests, 12 frontend tests
and 8 Launcher policy tests passing. Publication runs fresh build/check steps;
installation, real updates and EndNote/LM Studio interoperability remain manual
acceptance checks. Tests are not a guarantee of every desktop interaction.

## 0.3.0

Initial public runtime/update tree with PubMed search, article fetching,
manual screening, reading clipboard handoff and Excel export.
