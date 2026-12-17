---
name: skill-pr-prep
description: Gets a Claude skill or several skills ready for a pull request with scripted checks, then blind sub-agents that act as a new user, then a fix-and-recheck pass. Use when the user says "/skill-pr-prep", "prep this skill for PR", "get my skills ready for a PR", "pre-PR check", "QA my skill", "test my skill before I push", "review my skills before pushing", "is this skill ready to ship", or asks how a skill behaves for someone who just installed it.
---

# Skill PR prep

Two layers, in this order. The scripts are fast and need no login; the blind agents find what scripts cannot (confusing docs, wrong defaults, descriptions that do not trigger).

`<skill dir>` below is this skill's base directory, shown when the skill loads.

## 1. Scripted checks (always first)

```
python "<skill dir>/scripts/prep_check.py" check <skill folder or skills/ folder> --base origin/main [--forbid-coauthor] [--build]
```

It checks, per skill:

| Check | Level |
|---|---|
| front matter present, `name` equals the folder, description present and at most 1024 characters, says when to use it | ERROR / WARN |
| `SKILL.md` over 500 lines, relative links that do not resolve | ERROR |
| personal data in any text file: absolute user paths, emails, secret-looking values, your own git name, dated "tested on" asides | ERROR / WARN |
| files that must not ship: `*.local.json`, `__pycache__`, `.pyc`, `.bak`, `.previous`, `.log`, `.env` | ERROR |
| Python: every file parses; no function over 300 lines | ERROR |
| git: protected files untouched (default `README.md`; change with `--protect`), commit subjects follow the repo's own `[type]- ` style when most recent commits do, no `Co-Authored-By` lines with `--forbid-coauthor` | ERROR |
| C# touched: with `--build`, every touched project builds with 0 errors | ERROR |

Checks that need a git repo (protected files, commit style, co-author lines, build) are skipped outside one, and the output says so with a WARN. A clean result with that WARN is not a full pass.

Prove the tool works on your machine: `cd "<skill dir>/scripts" && python -B -m unittest test_prep_check`.

Fix every ERROR. Judge each WARN (a name in a sample is fine; a personal note is not). Re-run until it is clean.

`--build` must be a real build. An item check (for example `msbuild -getItem`) compiles nothing and is not evidence.

## 2. Blind sub-agents (after the scripts are clean)

Read [references/blind-agent-protocol.md](references/blind-agent-protocol.md) first. In short:

1. Make the isolated area: `python "<skill dir>/scripts/prep_check.py" scratch --skill-repo <repo> --ref <branch> --skill-path plugins/<plugin>/skills/<skill> [more skill folders] [--repo <real repo to test on> --only backend]`. It prints JSON with a clean export of only the named skill folders as committed, an empty HOME and a throwaway copy of the repo. Name the skill folders: exporting a whole plugin can break Windows' 260-character path limit. `--skill-path` values are repo-relative, for example `plugins/shesha-utils/skills/pd`. It needs a git repo with the skill committed, and stops with a clear message otherwise. Without `--dir` the scratch folder is a new temp folder; pass `--dir` to keep it where the agents may write.

   Example output: `{"scratch": "<dir>", "home": "<dir>/home", "export": "<dir>/export", "repo": "<dir>/repo"}` (`repo` only with `--repo`). The skill sits at `<export>/<repo-relative skill path>`.
2. Start 2 or 3 sub-agents in the background (Agent tool, one message). Each gets only the export folder, the scratch HOME, the scratch repo and a role (for example "first-time user", "skeptical reviewer", "colleague who never saw the project"). They must not see your notes or your own copy of the skill, and they must never be pointed at the real repo.
3. They report what they did, where the docs misled them, what was missing and a rating.

## 3. Verify, fix, recheck

- **Check every claim against the files before acting on it.** In a past run about 1 in 25 agent claims was wrong. Refute it with the file and line, or confirm it.
- Group the confirmed findings, fix them in one commit, then run step 1 again and, for behaviour changes, a small scripted test (a throwaway script in the scratch folder that drives the real commands) rather than another agent.
- If the agents did something unexpected (for example wrote into a repo), check the real repo with `git status` and say so.

## PR hygiene

- Branch from a freshly fetched `origin/main`; one concern per PR.
- Bump the plugin version in `plugin.json` when a skill is added or changed, as recent PRs do.
- Stage explicit paths (never `git add .`); never commit private vaults or JSON data files, caches or scratch files.
- Do not change the repo README unless the user asks.
- Commit subject in the repo's style, for example `[feature]- ...`. Add a `Co-Authored-By` line only if the user wants one.
- Push to the user's fork when they have no write access to the upstream repo.
- Report what was found, what was fixed, what was refuted and what was not tested.

## Windows pitfalls seen in practice

- Shells and heredocs collapse backslashes: write regexes and paths with the Edit or Write tool, or use `chr(92)`, then print the pattern to confirm.
- Do not run a script with `python -I` if it imports its sibling modules; isolation drops the script folder from the path.
- Set `PYTHONIOENCODING=utf-8` when output may contain non-ASCII characters.
- A git checkout's object files are read-only; delete a scratch repo with a handler that clears the flag.
- `claude -p` in a clean config folder is not logged in. Use sub-agents of the current session for the blind tests instead of a second login.
