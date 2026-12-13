// Offline syntax check for every .js/.jsx file under src/. Uses esbuild when installed (it ships with Vite).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { transformSync } from "esbuild";
const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
let bad = 0;
for (const f of walk("src").filter((f) => /\.jsx?$/.test(f))) {
  try { transformSync(readFileSync(f, "utf8"), { loader: "jsx", sourcefile: f }); }
  catch (e) { bad++; console.error("FAIL", f, e.message); }
}
console.log(bad ? `${bad} file(s) failed` : "all files parse OK");
process.exit(bad ? 1 : 0);
