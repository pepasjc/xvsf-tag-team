/* The page downloads the pre-baked data (patcher/src/worker.js fetchPrebaked); the harnesses copy the repository's
 * folder into the same place of Pyodide's file system instead.  -> seconds taken (0 when there is none or FULL=1). */
const fs = require("fs"), path = require("path");
module.exports = function (py, game, image) {
  image = image || "2mb";
  const src = path.join(__dirname, "..", "..", "builder", "data", "prebaked", game + "_" + image);
  if (process.env.FULL || !fs.existsSync(path.join(src, "index.json"))) return 0;
  const t = Date.now(), dir = "/xvsf/builder/data/prebaked/" + game + "_" + image;
  py.FS.mkdirTree(dir);
  for (const f of fs.readdirSync(src)) py.FS.writeFile(dir + "/" + f, new Uint8Array(fs.readFileSync(path.join(src, f))));
  return (Date.now() - t) / 1000;
};
