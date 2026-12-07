# Setting up Claude Code on the work PC

Do these once, in order. Use **PowerShell** (Start menu -> "Terminal" or "PowerShell").

## 1. Prerequisites
1. **Git for Windows**: https://git-scm.com/downloads/win (defaults are fine). Claude Code uses
   its Git Bash in the background for commands; you keep typing in PowerShell.
2. **Python 3.12**: https://www.python.org/downloads/ (tick "Add python.exe to PATH").
3. **Node.js LTS**: https://nodejs.org (needed by CARLA's MCP server).
3b. **GitHub CLI**: https://cli.github.com, then run `gh auth login` once (GitHub.com, HTTPS,
    login with a web browser). This lets Claude open pull requests for you.
4. **CARLA 1.0** unzipped to `C:\CARLA`, NVIDIA driver 570+, Logitech G HUB, LabRecorder,
   eego software with LSL options on (see README section 1).

Close and reopen PowerShell, then check: `git --version`, `python --version`, `node --version`.

## 2. Install Claude Code
```powershell
irm https://claude.ai/install.ps1 | iex
```
Open a **new** PowerShell window and run `claude --version`. If "not recognized", see
https://code.claude.com/docs/en/troubleshoot-install

## 3. Get the project
```powershell
cd C:\
git clone https://github.com/Neko-Bytes/EEG_Game.git
cd EEG_Game
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest ruff
```
If PowerShell refuses to run `Activate.ps1`, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## 4. Start Claude Code in the project and log in
```powershell
cd C:\EEG_Game
claude
```
Follow the browser login (a Pro/Max/Team account, or a Console API key). Claude Code reads
`CLAUDE.md` and `docs/PROJECT_CONTEXT.md` from this folder, which is how it knows the project.

## 5. Add CARLA's agentic plugin (inside Claude Code)
Type these into the Claude Code prompt:
```
/plugin marketplace add carla-simulator/carla-agentic-tools
/plugin install carla@carla-agentic-tools
```
Restart Claude Code (`/exit`, then `claude`), then ask:
> Use the carla plugin: set CARLA_ROOT to C:\CARLA and check the prerequisites.

Run `/mcp` to confirm the `carla` server shows as connected.

## 6. First task to give it
> Read docs/PROJECT_CONTEXT.md. Install the CARLA Python package from C:\CARLA into .venv,
> start CARLA, run tools/check_setup.py and fix anything that fails. Then help me run
> tools/wheel_test.py and set the G923 axes in config/session.yaml.

## Daily use
```powershell
cd C:\EEG_Game
claude
```
Then type `/start-session`. Claude catches up from the work log, syncs with GitHub and proposes
the next step. When you stop for the day, type `/end-session`: it runs the checks, writes the
work log, pushes a branch and opens a pull request you can review on GitHub.

The repo's `.claude/settings.json` already allows routine commands (python, pytest, git commit)
without asking, always asks before pushing, and blocks force-pushes, pushes to `main` and reading
participant data. The first time you open the folder, accept the "trust this folder" prompt so
these settings apply.

## Tips
- Claude asks before running commands or editing files. Read the request, then allow.
- Work on a branch per milestone and open a pull request; `main` stays working.
- When a decision changes, ask Claude to update `docs/PROJECT_CONTEXT.md`.
