import { execFile } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { afterEach, describe, expect, it } from "vitest";
import packageJson from "../package.json" with { type: "json" };

const execFileAsync = promisify(execFile);
const projectRoot = dirname(dirname(fileURLToPath(import.meta.url)));
const tsxBinary = join(projectRoot, "node_modules", ".bin", "tsx");
const temporaryDirectories: string[] = [];

describe("entrypoint environment loading", () => {
  afterEach(async () => {
    await Promise.all(
      temporaryDirectories.splice(0).map((directory) =>
        rm(directory, { recursive: true, force: true })
      )
    );
  });

  // Each case starts a fresh Node or tsx process twice; during a parallel full-suite run
  // that can pass vitest's 5 s default (seen 2026-10-13), hence the explicit timeout.
  it.each([
    {
      name: "Node",
      command: process.execPath,
      args: ["--env-file-if-exists=ENV_PATH"],
    },
    {
      name: "tsx",
      command: tsxBinary,
      args: ["--env-file-if-exists=ENV_PATH"],
    },
  ])("preloads .env through the documented $name runtime", async ({ command, args }) => {
    const workingDirectory = await mkdtemp(join(tmpdir(), "scryfall-mcp-env-"));
    temporaryDirectories.push(workingDirectory);
    const envPath = join(workingDirectory, ".env");
    await writeFile(
      envPath,
      "SCRYFALL_MCP_ENV_TEST=loaded-from-env-file\n",
      "utf8"
    );

    const environment = { ...process.env };
    delete environment.SCRYFALL_MCP_ENV_TEST;
    const commandArgs = [
      ...args.map((arg) => arg.replace("ENV_PATH", envPath)),
      "--eval",
      'process.stdout.write(process.env.SCRYFALL_MCP_ENV_TEST ?? "missing")',
    ];
    const childEnvironment = { ...environment };
    const { stdout } = await execFileAsync(command, commandArgs, {
      cwd: projectRoot,
      env: childEnvironment,
    });
    expect(stdout).toBe("loaded-from-env-file");

    const explicitEnvironmentResult = await execFileAsync(command, commandArgs, {
      cwd: projectRoot,
      env: {
        ...childEnvironment,
        SCRYFALL_MCP_ENV_TEST: "explicit-process-value",
      },
    });
    expect(explicitEnvironmentResult.stdout).toBe("explicit-process-value");
  }, 30_000);

  it("loads .env in every documented npm entrypoint", () => {
    const scripts = packageJson.scripts as Record<string, string>;

    for (const script of [
      "dev:http",
      "dev:http:local",
      "start:http",
    ]) {
      expect(scripts[script]).toContain("--env-file-if-exists=.env");
    }
  });
});
