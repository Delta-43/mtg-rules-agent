# Scryfall fork

The project's map, commands and shared rules are in [`../../CLAUDE.md`](../../CLAUDE.md).

`server/scryfall_mcp/` is vendored source (MIT, upstream commit `fd585a0`, attribution in
`UPSTREAM_README.md`), not a submodule or a build-time clone, because it needs local edits.
Both the Dockerfile and CI use `npm ci`, so commit `package-lock.json` with every
`package.json` change. TypeScript stays on 5.x until typescript-eslint supports 7.
`get_card_rulings` is a local addition. **Its output shape (`Official rulings for
{name}:\n- (date) comment`) is regexed back out by `_RULING_CARD_PATTERN` in `agent.py`**:
read the comment on `formatCardRulings()` before changing it. New tools get a vitest test;
tests that touch real ruling data live in their own `*.live.test.ts` (the mocked file mocks
the client module-wide) and hit the real Scryfall API.
