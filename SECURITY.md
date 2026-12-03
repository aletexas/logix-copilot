# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private reporting
instead: *Security → Report a vulnerability* on this repository. Include the version
(*? → Informazioni* / About), what you did and what happened.

This is a hobby project maintained in spare time: reports are read, but there is no guaranteed
response time.

## Scope

Things that are in scope, because the app does them:

- the local MCP server (`http://127.0.0.1:47615/mcp`) started by *Claude → Collega Claude Code*:
  it must only be reachable from the same PC and must never write the file to disk;
- the `--mcp-stdio` bridge used by the Claude desktop app;
- the Terminal tab (ConPTY + xterm.js inside Qt WebEngine);
- reading and writing L5X files (backups, atomic replace, byte-exact patches).

Out of scope: Studio 5000 / Logix Designer, the PLC itself, Claude Code or the Claude apps.
Report problems in those products to their vendors.

## Supported versions

Only the latest release on the `main` branch receives fixes.
