# Build rules for agents working in this repository

- Design notes and measurements: docs/DESIGN.md. Update DESIGN.md when the build changes.
- Standard library only. Python 3.8 or later. No new dependencies.
- The hook (`twin_hook.py`) makes no model or network call, never prints on error, and always exits 0.
- Mask text when it is read (`twin_common.mask`), before any other use.
- This repository holds code only. Never commit transcripts (`*.jsonl`), notes, state pages, pinned files, `~/.twin` or `~/twin-kb` content, or real meeting notes. Test fixtures are synthetic.
- Run `python3 -m unittest discover -s tests` before every commit. Turn on the pre-commit check once per clone: `git config core.hooksPath .githooks`.
- Do not install Twin into a real `~/.claude/settings.json` without the owner's say-so. Tests use a temporary home folder.
- Writing style for docs: no dashes as punctuation, sentence case, sentences under 25 words.
