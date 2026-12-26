import {build} from "esbuild";
import {readFileSync, writeFileSync, existsSync} from "node:fs";
import path from "node:path";

const out = "../../ui/assets/vendor/markdown";
const {metafile} = await build({
  entryPoints: ["editor.js"], outfile: out + "/editor.js", bundle: true,
  format: "iife", globalName: "DewiarMarkdown", minify: true,
  target: ["safari16", "chrome110"], loader: {".css":"text"}, metafile: true
});
const deps = new Set();
for (const input of Object.keys(metafile.inputs)) {
  if (!input.startsWith("node_modules/")) continue;
  let dir = path.dirname(input);
  while (dir !== "." && (!existsSync(dir + "/package.json") || !JSON.parse(readFileSync(dir + "/package.json", "utf8")).name)) dir = path.dirname(dir);
  if (dir !== ".") deps.add(dir);
}
const notices = [...deps].sort().map(dir => {
  const pkg = JSON.parse(readFileSync(dir + "/package.json", "utf8"));
  const file = ["LICENSE", "LICENSE.md", "LICENSE.txt", "LICENSE-MIT.txt"].find(x => existsSync(dir + "/" + x));
  if (!file) throw new Error("Missing license: " + dir);
  return pkg.name + " " + pkg.version + "\n" + readFileSync(dir + "/" + file, "utf8");
});
writeFileSync(out + "/LICENSES.txt", notices.join("\n\n").replace(/[ \t]+$/gm,"").trimEnd()+"\n");
