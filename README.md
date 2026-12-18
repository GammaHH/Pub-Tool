**[講中文 🇹🇼](README.zh-TW.md)** · [Windows downloads](https://github.com/GammaHH/Pub-Tool/releases) · [Version notes](CHANGELOG.md)

# PUB-TOOL

**Build a PubMed search you can explain. Keep the reasons behind each screening decision.**

PUB-TOOL is an independently developed Windows workspace for biomedical researchers. Different names for the same concept can hide relevant papers. When results move between tabs and spreadsheets, it also becomes hard to tell why a paper was kept.

## From a question to a reading list

Suppose you want to find studies of exercise and sleep in adults.

| Step | What you do | What to check |
| --- | --- | --- |
| Define concepts | Look up MeSH terms and synonyms. For chemicals, consult PubChem aliases. | Does each term mean what you intend? |
| Build the search | Group alternatives on the canvas, for example `(exercise OR physical activity) AND sleep`. | Review the query before sending it to PubMed. Decide whether to screen for age manually. |
| Screen records | Retrieve titles and available abstracts. Record decisions and notes. | Distinguish a missing abstract from a failed download. |
| Share results | Export a table to Excel or transfer references to EndNote via RIS. | Check imported fields and read full texts before drawing conclusions. |

<!-- public-screenshots -->

Document your final query, search date and eligibility criteria. PubMed alone may miss studies. Abstracts cannot establish study quality.

## Start on Windows

> **Before updating to v0.3.3**, close all PUB-TOOL windows and back up your data folder. First launch upgrades existing databases to schema 2 after verifying a backup. This is a one-way upgrade. Versions through 0.3.2 cannot open the upgraded database.

Download the setup package or portable archive from the [v0.3.2 Windows release](https://github.com/GammaHH/Pub-Tool/releases/tag/v0.3.2). Install the setup package or extract the archive, then open the PUB-TOOL launcher. Keep it open while it installs or updates the app. First-time setup may download an isolated Python 3.12 runtime and its dependencies. Node.js is not required. Select **Start** when the app is ready. Searches contact external services. Keep confidential information out of queries and model inputs.

## Development milestones

| Version | Scope |
| --- | --- |
| v0.3.0 | Initial public search, manual screening and Excel export |
| 0.3.1 development record | Canvas revisions, RIS export and optional local model connection testing |
| [v0.3.2 Windows release](https://github.com/GammaHH/Pub-Tool/releases/tag/v0.3.2) | Launcher software rendering option for display compatibility |
| [v0.3.3 application update](https://github.com/GammaHH/Pub-Tool/tree/v0.3.3) | DEMO project, project-specific abstract highlights and optional AI collaboration |

## Try v0.3.3

The v0.3.2 Windows installer provides the launcher. The launcher delivers v0.3.3 as an application update. Check the installed application version in Settings.

**Practice screening.** The first launch after installation and each update loads the AC16 DEMO with 141 articles and Traditional Chinese notes. Each update moves the previous DEMO and its notes to the project trash. **Rename DEMO before updating to keep your work as a separate project.** Other projects are unaffected by this replacement.

**Optional AI assistance.** Prepare a SCREEN or NOTE package, review its contents before sharing it with an external model, then preview the reply. You decide whether to apply the proposed decisions or notes and can undo them. Verify every suggestion against the paper.

## Engineering and validation

A React interface runs inside a PySide6 desktop window. Python handles literature services and stores projects locally in SQLite. Separately versioned core and application packages check compatibility at startup. Payload hashes check consistency without authenticating the publisher.

The [0.3.1 record](CHANGELOG.md) reports **151 Python, 12 frontend and 8 launcher policy tests** passing on 5 November 2026. These historical offline results do not verify current installers, live searches, external integrations or research accuracy.

<details>
<summary>Backups and version compatibility</summary>

Close all app windows before backing up `%LOCALAPPDATA%\PUB-TOOL`. Keep the database and matching WAL and SHM files together.

The schema 2 upgrade is one-way. A verified backup precedes migration. Versions through 0.3.2 refuse the upgraded database. To return, close the app, preserve the current database and sidecars elsewhere, restore the matching `backups/pre_schema_2_*.sqlite3` as `literature.sqlite3`, then select the older version. Later edits are absent from that backup. There is no automatic rollback.

</details>

<details>
<summary>Launcher updates and runtime boundaries</summary>

The [PyAppify launcher](https://github.com/ok-oldking/pyappify) checks Git tags for application updates. Stable automatic updates exclude prerelease tags. Use the launcher’s version menu to choose an available version and check database compatibility before selecting an older one. The launcher manages updates separately from starting the app.

This public repository contains the application update payload, including runtime Python and bundled JavaScript. The launcher binaries are distributed separately. Normal launcher starts keep developer mode off. Source editing and local Git operations require a separate development checkout. Development sources, test tools and user databases are outside the update payload.

Validating the packaged launcher still requires a real first install, application start and update on Windows.

</details>

[Third-party icon notices](frontend/dist/THIRD_PARTY_NOTICES.html) · [Public distribution](https://github.com/GammaHH/Pub-Tool)
