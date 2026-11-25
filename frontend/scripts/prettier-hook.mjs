// Hook do pre-commit: roda o Prettier dentro de frontend/, onde estão a configuração e o plugin.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const files = process.argv.slice(2).map((file) => path.relative(frontend, path.resolve(file)));
if (files.length === 0) process.exit(0);

const prettier = path.join(frontend, "node_modules", "prettier", "bin", "prettier.cjs");
const result = spawnSync(process.execPath, [prettier, "--write", "--ignore-unknown", ...files], {
  cwd: frontend,
  stdio: "inherit",
});
process.exit(result.status ?? 1);
