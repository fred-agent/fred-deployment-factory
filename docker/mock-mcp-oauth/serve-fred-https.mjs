import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = process.cwd();
const state = fileURLToPath(new URL("../.mock-mcp-oauth/", import.meta.url));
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
