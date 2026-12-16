import { spawn } from "node:child_process";
import { createHash, X509Certificate } from "node:crypto";
import { once } from "node:events";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { homedir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = process.cwd();
const state = fileURLToPath(new URL("../.mock-mcp-oauth/", import.meta.url));
const snapChromium = "/snap/bin/chromium";
let browserPath;
if (process.argv.includes("--open")) {
  const searchPaths = (process.env.PATH ?? "").split(delimiter).filter(Boolean);
  browserPath = process.env.MOCK_MCP_OAUTH_BROWSER || [
    ...searchPaths.map((directory) => join(directory, "google-chrome")),
    snapChromium,
    ...searchPaths.map((directory) => join(directory, "chromium")),
    ...searchPaths.map((directory) => join(directory, "chromium-browser")),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
  ].find((candidate) => existsSync(candidate));
  if (!browserPath) {
    throw new Error("Install Chrome or Chromium, or set MOCK_MCP_OAUTH_BROWSER to its executable path.");
  }
}
const pem = readFileSync(join(state, "server.pem"));
const { createServer } = createRequire(join(root, "package.json"))("vite");
const server = await createServer({
  root,
  cacheDir: join(state, "vite-cache"),
  server: {
    host: "127.0.0.1",
    port: 8443,
    strictPort: true,
    https: { cert: pem, key: pem },
  },
});
await server.listen();
server.printUrls();

if (browserPath) {
  const certificate = new X509Certificate(pem);
  const publicKey = certificate.publicKey.export({ type: "spki", format: "der" });
  const pin = createHash("sha256").update(publicKey).digest();
  // Snap Chromium needs its profile inside the snap's writable directory.
  const profileRoot = browserPath === snapChromium
    ? join(homedir(), "snap", "chromium", "common", "fred-mock-mcp-oauth")
    : join(state, "browser");
  const profile = join(profileRoot, pin.toString("hex"));
  const browser = spawn(
    browserPath,
    [
      "--user-data-dir=" + profile,
      "--ignore-certificate-errors-spki-list=" + pin.toString("base64"),
      "--no-first-run",
      "--no-default-browser-check",
      "https://localhost:8443",
    ],
    { cwd: homedir(), detached: true, stdio: "ignore" },
  );
  await once(browser, "spawn");
  browser.unref();
}
