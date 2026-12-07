# Setting up Claude Code on the work PC

You only need three things; Claude Code does the rest.

1. Install Claude Code (PowerShell): `irm https://claude.ai/install.ps1 | iex`
2. Clone the repo and open it:
   ```powershell
   cd C:\
   git clone https://github.com/Neko-Bytes/EEG_Game.git
   cd EEG_Game
   claude
   ```
   Log in, and answer **yes** when asked to trust this folder.
3. Type `/setup-pc`.

Claude then installs the missing tools, sets up Python, logs in to GitHub (you approve in the
browser), installs the CARLA Python package and plugin, starts CARLA, runs the checks and helps
you set the wheel axes. It asks before installing anything. The full procedure it follows is
`.claude/skills/setup-pc/SKILL.md`.

## Daily use
```powershell
cd C:\EEG_Game
claude
```
Type `/start-session` to begin and `/end-session` to finish (checks, work log, pull request).

The repo's `.claude/settings.json` allows routine commands without asking, always asks before
pushing, and blocks force-pushes and pushes to `main`.
