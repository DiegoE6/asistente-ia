// Lanza Vitest con la letra de unidad en mayúscula (Windows).
//
// Si la terminal abre la carpeta como "c:\..." (VS Code lo hace), Vitest 5 se carga dos veces:
// una como file:///c:/... y otra como file:///C:/... Node las trata como módulos distintos y las
// pruebas fallan con "Cannot read properties of undefined (reading 'config')". Lanzarlo por su
// ruta absoluta con "C:" lo evita. En Linux y macOS no cambia nada.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const upperDrive = (p) => p.replace(/^[a-z]:/, (drive) => drive.toUpperCase());

const webDir = upperDrive(path.resolve(path.dirname(fileURLToPath(import.meta.url)), ".."));
const entry = path.join(webDir, "node_modules", "vitest", "vitest.mjs");

const result = spawnSync(process.execPath, [entry, ...process.argv.slice(2)], {
  cwd: webDir,
  stdio: "inherit",
});
process.exit(result.status ?? 1);
