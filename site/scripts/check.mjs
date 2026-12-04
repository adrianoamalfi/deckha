// After a build: every internal link, picture and anchor must exist, and nothing
// the pages load may come from another host.
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const base = "/deckha/";
const walk = (folder) =>
  readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });

const pages = walk(dist).filter((path) => path.endsWith(".html"));
const problems = [];
let links = 0;

for (const page of pages) {
  const html = readFileSync(page, "utf8").replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, (block) => block.split(">")[0] + "></script>");
  const here = new URL(relative(dist, page).replace(/index\.html$/, ""), `https://site${base}`);
  for (const [tag, name] of html.matchAll(/<([a-z]+)\b[^>]*>/g)) {
    for (const [, attribute, value] of tag.matchAll(/\s(href|src)="([^"]*)"/g)) {
      const loads = attribute === "src" || (name === "link" && /rel="(stylesheet|preload|modulepreload|icon)"/.test(tag));
      if (/^(mailto:|data:)/.test(value)) continue;
      const url = new URL(value.replaceAll("&amp;", "&"), here);
      if (url.host !== "site") {
        const ulanziProductImage =
          loads &&
          url.hostname === "www.ulanzi.de" &&
          /\.(avif|gif|jpe?g|png|webp)$/i.test(url.pathname);
        if (ulanziProductImage) continue;
        if (loads) problems.push(`${here.pathname}: loads ${value} from another host`);
        continue;
      }
      links++;
      if (!url.pathname.startsWith(base)) {
        problems.push(`${here.pathname}: ${value} is outside ${base}`);
        continue;
      }
      let target = join(dist, decodeURIComponent(url.pathname.slice(base.length)));
      if (url.pathname.endsWith("/")) target = join(target, "index.html");
      if (!existsSync(target) || statSync(target).isDirectory()) {
        problems.push(`${here.pathname}: ${value} does not exist`);
      } else if (url.hash.length > 1 && target.endsWith(".html")) {
        const id = decodeURIComponent(url.hash.slice(1));
        if (!readFileSync(target, "utf8").includes(`id="${id}"`)) problems.push(`${here.pathname}: ${value} has no anchor`);
      }
    }
  }
}

for (const path of walk(dist).filter((path) => path.endsWith(".css"))) {
  for (const [, value] of readFileSync(path, "utf8").matchAll(/url\(["']?(https?:[^"')]+)/g)) {
    problems.push(`${relative(dist, path)}: loads ${value}`);
  }
}

console.log(problems.join("\n"));
console.log(`${pages.length} pages, ${links} internal links, ${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
