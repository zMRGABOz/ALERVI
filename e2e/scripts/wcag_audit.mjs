import { createRequire } from "module";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { spawn } from "child_process";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const require = createRequire(import.meta.url);
const { chromium } = require(path.join(repoRoot, "e2e/node_modules/playwright"));
const axeSource = fs.readFileSync(
  path.join(repoRoot, "apps/web-municipal/node_modules/axe-core/axe.min.js"),
  "utf8",
);

const PORT = process.env.WCAG_AUDIT_PORT ?? "3099";
const BASE_URL = `http://127.0.0.1:${PORT}`;

async function waitForServer(url, timeoutMs = 60000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`Next.js no respondió en ${url} dentro de ${timeoutMs}ms`);
}

async function auditPage(page, route, label) {
  await page.goto(`${BASE_URL}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForTimeout(2000);
  await page.addScriptTag({ content: axeSource });
  const results = await page.evaluate(async () => {
    return await window.axe.run(document, {
      runOnly: {
        type: "tag",
        values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
      },
    });
  });
  return {
    route,
    finalUrl: new URL(page.url()).pathname,
    label,
    passes: results.passes.length,
    incomplete: results.incomplete.length,
    violationsCount: results.violations.length,
    violations: results.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      help: v.help,
      nodes: v.nodes.length,
    })),
  };
}

async function main() {
  const server = spawn("npx", ["next", "dev", "-p", PORT, "-H", "127.0.0.1"], {
    cwd: path.join(repoRoot, "apps/web-municipal"),
    env: {
      ...process.env,
      NEXT_PUBLIC_API_MODE: "mock",
      NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8000",
    },
    stdio: "ignore",
  });

  try {
    await waitForServer(BASE_URL);
    const browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();

    const report = [];
    report.push(await auditPage(page, "/", "Mapa público (redirige a /mapa)"));
    report.push(await auditPage(page, "/login", "Inicio de sesión"));
    report.push(await auditPage(page, "/resumen", "Resumen municipal (Inspector)"));
    report.push(await auditPage(page, "/ranking", "Ranking de puntos (Inspector)"));
    report.push(await auditPage(page, "/terreno", "Fichas de terreno (Inspector)"));

    await page.goto(`${BASE_URL}/resumen`, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(1500);
    const selector = page.getByLabel("Perfil de demostración");
    if (await selector.isVisible().catch(() => false)) {
      await selector.selectOption("administrador");
      await page.waitForTimeout(300);
    }
    report.push(await auditPage(page, "/ponderaciones", "Ponderaciones (Administrador)"));
    report.push(await auditPage(page, "/inspectores", "Gestión de inspectores (Administrador)"));

    await browser.close();
    console.log(JSON.stringify(report, null, 2));
  } finally {
    server.kill("SIGTERM");
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
