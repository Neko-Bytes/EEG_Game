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
1. Type `/start-session`. Claude catches up, tidies branches and carries on with the next item.
2. Or type `/next` (or just say "build M2") to go straight to the next piece of work.
3. Claude asks you only for things a person must do: drive, look, listen, approve a push.
4. When a piece is merged, type `/clear` before the next one. A fresh conversation keeps
   Claude sharp and uses far fewer tokens. Everything it needs is in the repo docs.
5. `/end-session` when you stop for the day (checks, work log, PR).

Good to know:
- `/usage` shows how much you have used. `/context` shows what fills the conversation.
- Pick the model once at the start (`/model`) and leave it. Changing mid-conversation costs more.
- Press Esc to stop Claude if it heads the wrong way; `/rewind` undoes the last steps.
- Helpers Claude uses by itself: `python tools/status.py` (session snapshot), `python
  tools/check.py` (format + lint + tests in one line), and two subagents in `.claude/agents/`:
  `reviewer` (checks a change once before the PR) and `log-analyst` (long run logs only).
- Hooks (in `.claude/settings.json`): at start, `python` is pointed at the repo's `.venv`; after
  every file edit, the Python file is formatted and lint problems go straight back to Claude.
  The git pre-commit hook in `.githooks/` blocks commits that fail the checks.
- Fewer tokens per message: in Claude Code type `/mcp` and disable connectors this project does
  not use (Figma, Claude Docs). Their instructions are otherwise sent with every message.
  Keep the `carla` plugin.

The repo's `.claude/settings.json` allows routine commands without asking, asks before
pushing (choose "always allow" for `git push` on the PC if you want fewer prompts), and blocks
force-pushes and pushes to `main`.
