"""Scripted pre-PR checks for a Claude skill, plus an isolated scratch setup for blind-agent testing.

check    structure, personal data, stray files, Python size and PR rules. No model and no login needed.
scratch  a throwaway folder with a clean export of the skill, an empty HOME and (optionally) a copy of a repo.

Exit code of `check` is 1 when any ERROR is found.
"""
import argparse
import ast
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import namedtuple
from pathlib import Path

SKILL_FILE = "SKILL.md"
MAX_SKILL_LINES = 500
MAX_DESCRIPTION_CHARS = 1024
LONG_DESCRIPTION_CHARS = 600
MAX_FUNCTION_LINES = 300
MIN_NAME_TOKEN = 4
STYLE_SAMPLE = 20
STYLE_SHARE = 0.8
SKIP_DIRS = {".git", "node_modules", "__pycache__", "bin", "obj"}
STRAY_SUFFIXES = (".pyc", ".bak", ".previous", ".local.json", ".log")
STRAY_NAMES = (".env",)
PLACEHOLDER_USERS = {"you", "user", "username", "name", "yourname", "me", "public", "default", "example"}
SAFE_EMAIL = re.compile(r"(?i)(@example\.|\.invalid$|^noreply@|@users\.noreply\.)")
USER_PATH = re.compile(r"(?i)[A-Z]:\\Users\\([a-z0-9][^\\\s<>%]*)|/Users/([a-z0-9][^/\s<>]*)|/home/([a-z0-9][^/\s<>]*)")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
SECRET = re.compile(r"(?i)ghp_[A-Za-z0-9]{20,}|xox[bp]-[\w-]{10,}|AKIA[0-9A-Z]{16}|bearer\s+[A-Za-z0-9._-]{20,}|password\s*[:=]\s*['\"][^'\"]{3,}")
DATED_NOTE = re.compile(r"\((?:tested|added|verified)\s+\d{4}-\d{2}-\d{2}", re.I)
MD_LINK = re.compile(r"\]\(([^)#\s]+)\)")
CODE_SPAN = re.compile(r"```.*?```|`[^`\n]*`", re.S)
ENV_VAR_LOGIN = re.compile(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+@")
STYLE_PREFIX = re.compile(r"^\[\w+\]- ")
BUILD_ERRORS = re.compile(r"(\d+) Error\(s\)")
Finding = namedtuple("Finding", "level where message")


def git(repo, *args):
    """Run git in a folder and return the completed process (never raises)."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def read_frontmatter(text):
    """Return the name/description fields of a SKILL.md front matter block, or None when it is missing."""
    match = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
    if not match:
        return None
    fields, key = {}, None
    for line in match.group(1).splitlines():
        top = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if top and not line.startswith(" "):
            key = top.group(1)
            fields[key] = top.group(2).strip().lstrip(">|").strip()
        elif key:
            fields[key] = f"{fields[key]} {line.strip()}".strip()
    return fields


def skill_folders(path):
    """The skill folder itself, or every child folder that holds a SKILL.md."""
    path = Path(path).resolve()
    if (path / SKILL_FILE).exists():
        return [path]
    return sorted(p for p in path.iterdir() if (p / SKILL_FILE).exists())


def project_files(folder):
    """Every file under the folder except build output, caches and .git."""
    return [p for p in folder.rglob("*") if p.is_file() and not SKIP_DIRS.intersection(p.relative_to(folder).parts)]


def check_structure(folder):
    """Front matter, name, description and size limits of one SKILL.md, plus relative links that must resolve."""
    skill = folder / SKILL_FILE
    text = skill.read_text(encoding="utf-8")
    where = f"{folder.name}/{SKILL_FILE}"
    meta = read_frontmatter(text)
    if meta is None:
        return [Finding("ERROR", where, "front matter missing")]
    found = []
    if meta.get("name") != folder.name:
        found.append(Finding("ERROR", where, f"name '{meta.get('name')}' must equal the folder name '{folder.name}'"))
    description = meta.get("description", "")
    if not description:
        found.append(Finding("ERROR", where, "description missing"))
    if len(description) > MAX_DESCRIPTION_CHARS:
        found.append(Finding("ERROR", where, f"description is {len(description)} chars (limit {MAX_DESCRIPTION_CHARS})"))
    elif len(description) > LONG_DESCRIPTION_CHARS:
        found.append(Finding("WARN", where, f"description is {len(description)} chars; shorter triggers more reliably"))
    if description and not re.search(r"(?i)\buse (this skill )?when(ever)?\b|\btrigger", description):
        found.append(Finding("WARN", where, "description does not say when to use it ('Use when ...')"))
    if len(text.splitlines()) > MAX_SKILL_LINES:
        found.append(Finding("ERROR", where, f"SKILL.md has {len(text.splitlines())} lines (limit {MAX_SKILL_LINES})"))
    for target in MD_LINK.findall(CODE_SPAN.sub("", text)):
        if not re.match(r"(?i)https?:|mailto:", target) and not (folder / target).exists():
            found.append(Finding("ERROR", where, f"link target not found: {target}"))
    return found


def check_stray(folder):
    """Files that must never ship: private data files, caches, backups, logs, env files."""
    return [Finding("ERROR", f"{folder.name}/{p.relative_to(folder).as_posix()}", "stray or private file")
            for p in project_files(folder) if p.name.endswith(STRAY_SUFFIXES) or p.name in STRAY_NAMES]


def git_identity():
    """The user's git name tokens and email, so their own details are caught in shared files."""
    name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=False).stdout.strip()
    email = subprocess.run(["git", "config", "user.email"], capture_output=True, text=True, check=False).stdout.strip()
    tokens = [t.lower() for t in re.split(r"\W+", name) if len(t) >= MIN_NAME_TOKEN]
    return tokens, email.lower()


def line_findings(where, line, tokens, email):
    """Personal-data findings for one line of text."""
    found = []
    for match in USER_PATH.finditer(line):
        user = next(g for g in match.groups() if g)
        if user.lower() not in PLACEHOLDER_USERS:
            found.append(Finding("ERROR", where, f"absolute user path: {match.group(0)}"))
    for match in EMAIL.finditer(line):
        if ENV_VAR_LOGIN.fullmatch(match.group(0).split("@")[0] + "@"):
            continue
        if not SAFE_EMAIL.search(match.group(0)) or match.group(0).lower() == email:
            found.append(Finding("ERROR", where, f"email address: {match.group(0)}"))
    if SECRET.search(line):
        found.append(Finding("ERROR", where, "secret-looking value"))
    if DATED_NOTE.search(line):
        found.append(Finding("WARN", where, "dated personal note (a 'tested on <date>' aside)"))
    found += [Finding("WARN", where, f"your git name appears: '{t}'") for t in tokens if re.search(rf"\b{re.escape(t)}\b", line, re.I)]
    return found


def check_personal(folder):
    """Scan every text file in the skill for paths, emails, secrets, dated notes and the user's own name."""
    tokens, email = git_identity()
    found = []
    for path in project_files(folder):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(lines, 1):
            found += line_findings(f"{folder.name}/{path.relative_to(folder).as_posix()}:{number}", line, tokens, email)
    return found


def check_python(folder):
    """Every .py file must parse, and no function may exceed the size ceiling."""
    found = []
    for path in project_files(folder):
        if path.suffix != ".py":
            continue
        where = f"{folder.name}/{path.relative_to(folder).as_posix()}"
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as error:
            found.append(Finding("ERROR", where, f"syntax error line {error.lineno}"))
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno - node.lineno + 1 > MAX_FUNCTION_LINES:
                found.append(Finding("ERROR", f"{where}:{node.lineno}", f"function {node.name} is over {MAX_FUNCTION_LINES} lines"))
    return found


def commit_style_ok(repo, base):
    """The repo's own commit prefix convention (for example '[fix]- '), when most recent base commits follow one."""
    subjects = git(repo, "log", base, f"-{STYLE_SAMPLE}", "--format=%s").stdout.splitlines()
    return bool(subjects) and sum(bool(STYLE_PREFIX.match(s)) for s in subjects) / len(subjects) >= STYLE_SHARE


def check_pr_rules(repo, base, protect, forbid_coauthor):
    """Rules that live in git: protected files untouched, commit style, no co-author lines when asked."""
    if git(repo, "rev-parse", "--verify", base).returncode != 0:
        return [Finding("WARN", "git", f"base '{base}' not found; PR rules skipped (git fetch first)")]
    changed = set(git(repo, "diff", "--name-only", base).stdout.split()) | set(git(repo, "ls-files", "--others", "--exclude-standard").stdout.split())
    found = [Finding("ERROR", p, "protected file changed") for p in sorted(changed) if p in protect]
    messages = git(repo, "log", f"{base}..HEAD", "--format=%s%x1f%b%x1e").stdout.split("\x1e")
    enforce_style = commit_style_ok(repo, base)
    for entry in (m.strip() for m in messages if m.strip()):
        subject, _, body = entry.partition("\x1f")
        if enforce_style and not STYLE_PREFIX.match(subject):
            found.append(Finding("ERROR", f"commit '{subject[:50]}'", "subject does not follow the repo's '[type]- ' style"))
        if forbid_coauthor and re.search(r"(?im)^co-authored-by:", body):
            found.append(Finding("ERROR", f"commit '{subject[:50]}'", "has a Co-Authored-By line"))
    if any(p.endswith((".cs", ".csproj")) for p in changed):
        found.append(Finding("WARN", "git", "C# files changed: run again with --build (a real build, 0 errors)"))
    return found


def nearest_project(repo, changed):
    """Distinct .csproj files nearest to each changed .cs file."""
    projects = set()
    for rel in changed:
        for parent in (Path(repo) / rel).parents:
            hits = sorted(parent.glob("*.csproj"))
            if hits:
                projects.add(hits[0])
                break
    return projects


def check_build(repo, base):
    """Build every touched C# project; the build must report 0 errors."""
    changed = [p for p in git(repo, "diff", "--name-only", base).stdout.split() if p.endswith(".cs")]
    found = []
    for project in sorted(nearest_project(repo, changed)):
        done = subprocess.run(["dotnet", "build", str(project), "-nologo", "-v", "q"], capture_output=True, text=True, check=False)
        errors = BUILD_ERRORS.search(done.stdout)
        ok = done.returncode == 0 and errors and errors.group(1) == "0"
        found.append(Finding("INFO" if ok else "ERROR", project.name, "build: 0 errors" if ok else "build failed or not 0 errors"))
    return found


def run_check(args):
    """Run every scripted check and print the findings; return the exit code."""
    folders = skill_folders(args.path)
    findings = []
    for folder in folders:
        findings += check_structure(folder) + check_stray(folder) + check_personal(folder) + check_python(folder)
    repo = git(folders[0], "rev-parse", "--show-toplevel").stdout.strip() if folders else ""
    if not repo:
        findings.append(Finding("WARN", "git", "not inside a git repo: protected-file, commit-style, co-author and build checks were SKIPPED"))
    if repo:
        findings += check_pr_rules(repo, args.base, set(args.protect), args.forbid_coauthor)
        findings += check_build(repo, args.base) if args.build else []
    for level, where, message in sorted(findings, key=lambda f: (f.level != "ERROR", f.level != "WARN", f.where)):
        print(f"{level:5}  {where}  {message}")
    errors = sum(f.level == "ERROR" for f in findings)
    print(f"\n{len(folders)} skill(s): {errors} error(s), {sum(f.level == 'WARN' for f in findings)} warning(s)")
    return 1 if errors else 0


def export_tree(repo, ref, dest, subpaths=()):
    """Extract the committed content of ref (optionally only some sub-folders) into dest, so scratch tests never see local edits."""
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest.parent / f"{dest.name}.tar"
    with open(archive, "wb") as handle:
        subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", ref, *subpaths], stdout=handle, check=True)
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    archive.unlink()


def run_scratch(args):
    """Create the isolated test area and print where everything is as JSON (for the blind-agent briefs)."""
    top = git(args.skill_repo, "rev-parse", "--show-toplevel").stdout.strip()
    if not top or git(top, "rev-parse", "--verify", args.ref).returncode != 0:
        raise SystemExit(f"'{args.skill_repo}' is not a git repo with a commit named '{args.ref}'. "
                         "Run this in the repo that holds the skill (commit first), or copy the folder by hand.")
    root = Path(args.dir).resolve() if args.dir else Path(tempfile.mkdtemp(prefix="skillprep-"))
    home = root / "home"
    home.mkdir(parents=True, exist_ok=True)
    export_tree(top, args.ref, root / "export", args.skill_path)
    result = {"scratch": str(root), "home": str(home), "export": str(root / "export")}
    if args.repo:
        target = root / "repo"
        export_tree(args.repo, "HEAD", target, [args.only] if args.only else [])
        identity = ["-c", "user.name=qa", "-c", "user.email=qa@example.invalid"]
        for step in (["init", "-q"], ["add", "-A"], [*identity, "commit", "-q", "-m", "seed"]):
            git(target, *step)
        result["repo"] = str(target)
    print(json.dumps(result, indent=2))
    return 0


def parse_args(argv):
    """Command line for check and scratch."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("path", help="a skill folder, or a skills/ folder holding several")
    check.add_argument("--base", default="origin/main")
    check.add_argument("--protect", nargs="*", default=["README.md"], help="repo files this PR must not change")
    check.add_argument("--forbid-coauthor", action="store_true", help="fail on Co-Authored-By lines in the branch's commits")
    check.add_argument("--build", action="store_true", help="also build touched C# projects (must report 0 errors)")
    scratch = sub.add_parser("scratch")
    scratch.add_argument("--skill-repo", default=".", help="repo that holds the skill (default: current folder)")
    scratch.add_argument("--ref", default="HEAD", help="branch or commit to export (default HEAD)")
    scratch.add_argument("--skill-path", nargs="*", default=[], help="repo-relative skill folders to export (default: the whole repo; Windows paths get too long, so name them)")
    scratch.add_argument("--repo", help="a repo to copy (committed files only) for the agent to work on instead of the real one")
    scratch.add_argument("--only", default="", help="copy only this sub-folder of --repo")
    scratch.add_argument("--dir", help="scratch folder (default: a new temp folder)")
    return parser.parse_args(argv)


if __name__ == "__main__":
    options = parse_args(sys.argv[1:])
    sys.exit(run_check(options) if options.command == "check" else run_scratch(options))
