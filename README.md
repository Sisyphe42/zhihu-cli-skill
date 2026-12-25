# Zhihu CLI Skill Mirror

[![Sync](https://github.com/Sisyphe42/zhihu-cli-skill/actions/workflows/sync.yml/badge.svg)](https://github.com/Sisyphe42/zhihu-cli-skill/actions/workflows/sync.yml)
[![Latest release](https://img.shields.io/github/v/release/Sisyphe42/zhihu-cli-skill?sort=semver)](https://github.com/Sisyphe42/zhihu-cli-skill/releases/latest)

This repository is an **unofficial read-only mirror** of [https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/skill/zhihu-cli-skill.zip](https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/skill/zhihu-cli-skill.zip), maintained by automation.

- **Version tracking**: every upstream content change produces one commit and one tag, so `git log` is the change history.
- **Stable archives**: every tag has a GitHub release with a verifiable archive and a `SHA256SUMS.txt`.
- **Ready to use**: the `skill/` directory is always the normalized, complete skill; copy it directly or download it from the release assets.

## How it syncs

| Item | Value |
| --- | --- |
| Upstream source | [https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/skill/zhihu-cli-skill.zip](https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/skill/zhihu-cli-skill.zip) |
| Upstream type | `archive` |
| Mode | A (fully cloud, GitHub Actions) |
| How it syncs | GitHub Actions on a schedule and on demand; everything runs in the cloud |
| Change detection | Decided by the actual content change reported by `git status --porcelain skill/`; if nothing changed, no commit, tag or release is produced |
| Version | Read in this order: the `skill/SKILL.md` frontmatter `version`, `package.json`, `manifest.json`, `version.txt`, a version-like upstream ref; if none yields a version or the tag already exists, fall back to `vYYYY.MM.DD-<short SHA256>` |

The source, checksums and time of the latest sync are recorded in [`upstream-meta.json`](upstream-meta.json).

## Get the skill

- Install with the skills CLI:

  ```bash
  npx skills add Sisyphe42/zhihu-cli-skill
  ```

- Use the repository content directly: copy the [`skill/`](skill/) directory; or
- Download a stable archive: open [Releases](https://github.com/Sisyphe42/zhihu-cli-skill/releases), download the assets and verify them:

  ```bash
  sha256sum -c SHA256SUMS.txt
  ```


## Cloud sync (GitHub Actions)

`sync.yml` runs on the `0 */6 * * *` schedule and can also be triggered manually from **Actions -> Sync upstream skill -> Run workflow**. The flow is: fetch the upstream -> normalize into `skill/` -> detect content changes -> commit and tag -> publish the release with `release.yml`.

- Check `force_release` on a manual run to tag and publish again even when the content has not changed.
- Private upstream: add `MIRROR_UPSTREAM_TOKEN` under the repository's **Settings -> Secrets and variables -> Actions**.
- Scheduled runs only happen on the default branch; `concurrency` keeps scheduled and manual runs from writing at the same time.


## Disclaimer and copyright

- This project is an **unofficial mirror** and has no affiliation, authorization or official partnership with the upstream owners.
- All code, documentation and resources under `skill/` are the intellectual property and copyright of their original authors or organizations. This repository only performs automated mirroring and historical archiving, and gives no warranty about the accuracy, safety or availability of the upstream content.
- **Takedown channel**: if the upstream copyright holder wants the mirror stopped or content removed, please open an issue in this repository; the maintainers will cooperate with the removal promptly.

---

Made with [skill-mirror-creator](https://github.com/Sisyphe42/skill-mirror-creator-skill).
