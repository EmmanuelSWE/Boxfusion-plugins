# Blind-agent protocol

A blind agent plays a person who has just installed the skill. It sees only what a real installer sees: the shipped files. That is what exposes docs that lead the wrong way.

## Setup (use the scratch command)

`prep_check.py scratch` returns JSON: `export` (committed skill content only), `home` (empty), `repo` (throwaway copy of committed files, a fresh git repo). Local uncommitted edits and the real repo are never visible to the agents. Commit (or stash) the fix you want tested, then export that ref.

## Rules for every brief

- Say what the agent is: a first-time user with the export folder as the skill and the scratch folders as the world.
- Tell it the only places it may write: the scratch folder and the scratch HOME. Give it the HOME as an environment value for every command (`HOME` and `USERPROFILE`).
- Forbid: reading outside the export and scratch folders, using the real repo, signing in anywhere, installing packages, contacting the network, pushing or committing to anything except the scratch repo.
- Do not tell it what you suspect is wrong. An agent handed a hypothesis tends to confirm it.
- Ask for facts it observed (commands run, output, files created) separately from opinions.

## Brief template

```
You are a developer who has just been given the skill folder at <export>/<skill path>. You have never seen it before.
Work only from what is in that folder. Your home folder for this task is <home>; the project you are working on is <repo>.
Set HOME and USERPROFILE to <home> for every command. Write only inside <scratch>. Do not read anything else on the machine,
do not use the network, do not sign in anywhere.

Task: <the realistic job, for example "get a map of this project", "save a script and run it", "add a navigation rule">.
Follow the skill as written. When it is unclear, do what a careful new user would do and note that it was unclear.

Report, in this order:
1. COMMANDS: each command you ran and what it printed (trimmed), and each file it created or changed.
2. MISLED: places where the docs sent you the wrong way, or where the defaults surprised you. Quote the line.
3. MISSING: what you needed and could not find.
4. TRIGGER: would the skill's description make you (or a model) pick it for this task? Which phrases would you add or remove?
5. RATING 1 to 10 for a first-time user, with the main reason.
```

## Roles that found real problems

- **First-time user** on the main task: finds wrong defaults and missing steps.
- **Skeptical reviewer** asked to break the safe defaults (write outside the scratch folder? leak a path? leave a file behind?): finds leaks and dangerous defaults.
- **Colleague on another machine** who only has the repo copy: finds docs that assume the author's setup.

## Which role for which skill

- Skill that reads or writes the user's data, vaults or credentials: add the **skeptical reviewer**.
- Skill that assumes a particular project, repo layout or tooling: add the **colleague on another machine**.
- Every skill: at least one **first-time user**.
- Run 2 or 3 agents at most; one brief per role, each pointing at the same export.

## Finding table (step 3 of the skill)

| Finding | Where (file:line) | Verdict (CONFIRMED / REFUTED / NOT TESTABLE) | Evidence | Fix |
|---|---|---|---|---|

## If the scratch step cannot run

It needs a git repo with the skill committed. Otherwise copy the skill folder by hand into a new scratch folder and an empty HOME, and brief the agents the same way; say in the report that the export was not taken from git.

## After the agents finish

1. Run `git status` in the real repo and in the skill repo; expect no change. If something changed, report it and restore it.
2. List every finding with the file and line it concerns. Open that file and decide: CONFIRMED, REFUTED (say why) or NOT TESTABLE. Do not pass an agent's claim on unchecked.
3. Fix the confirmed ones; re-run the scripted checks; write a scripted test for each behaviour fix.
4. Keep a short table for the PR description: finding, verdict, fix.

## Scoring a run (be honest with the user)

Rate the method too: did it find real problems, how many claims were wrong, was the real repo ever touched, did a real build run when C# changed, how long did it take. A run that touched the real repo or skipped the build is a failed run however good the findings were.
