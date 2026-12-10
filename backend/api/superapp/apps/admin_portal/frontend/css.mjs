// Builds the admin's stylesheet with Tailwind's own compiler, scanner and
// optimizer (@tailwindcss/node, @tailwindcss/oxide), the steps of `tailwindcss
// -i IN -o OUT --minify`, without the CLI: the CLI depends on a file-watcher
// package (@parcel/watcher) that brings picomatch, whose advisory has no fix
//. The output is the CLI's, byte for byte.
//   node css.mjs <input.css> <output.css> [--watch]
// Writes the output only when it changed. --watch looks again every second,
// as the CLI's --poll does: Tailwind's scanner reads only the files changed
// since its last look (a change to the input or a file it imports compiles
// anew). Polling, not file events: through the Docker VM's file sharing
// (Colima) an edit on the Mac reaches no watcher in a container. An error is
// shown and the watch goes on; Ctrl-C stops it.
import fs from "node:fs/promises";
import path from "node:path";
import { compile, optimize } from "@tailwindcss/node";
import { clearRequireCache } from "@tailwindcss/node/require-cache";
import { Scanner } from "@tailwindcss/oxide";

const POLL_MS = 1000;
const [inputArg, outputArg, ...flags] = process.argv.slice(2);
if (!inputArg || !outputArg || flags.some((flag) => flag !== "--watch")) {
    console.error("usage: node css.mjs <input.css> <output.css> [--watch]");
    process.exit(2);
}
const input = path.resolve(inputArg);
const output = path.resolve(outputArg);

// The input compiled (with the files it imports) and a scanner over what it
// names as sources: everything under the working folder if it names no root.
async function setup() {
    const dependencies = [input];
    const compiler = await compile(await fs.readFile(input, "utf8"), {
        from: input,
        base: path.dirname(input),
        onDependency: (file) => dependencies.push(file),
    });
    const root = compiler.root === "none" ? []
        : compiler.root === null ? [{ base: process.cwd(), pattern: "**/*", negated: false }]
        : [{ ...compiler.root, negated: false }];
    const scanner = new Scanner({
        sources: [
            ...root,
            ...compiler.sources,
            { base: path.dirname(process.execPath), pattern: path.basename(process.execPath), negated: true },
            { base: path.dirname(input), pattern: path.basename(input), negated: false },
        ],
    });
    return { compiler, scanner, dependencies };
}

// Minified, and written only when it differs (no needless change to serve).
async function write(css) {
    const minified = optimize(css, { file: input, minify: true }).code;
    const before = await fs.readFile(output, "utf8").catch(() => null);
    if (before === minified) return false;
    await fs.mkdir(path.dirname(output), { recursive: true });
    await fs.writeFile(output, minified, "utf8");
    return true;
}

let state = await setup();
await write(state.compiler.build(state.scanner.scan()));
if (!flags.includes("--watch")) process.exit(0);

console.error(`Watching for changes every ${POLL_MS / 1000} s (Ctrl-C to stop): ${outputArg}`);
for (;;) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    try {
        const started = Date.now();
        const candidates = state.scanner.scan();
        const changed = state.scanner.scannedFiles.filter((file) => file !== output);
        if (changed.length === 0) continue;
        let css;
        if (changed.some((file) => state.dependencies.includes(file))) {
            clearRequireCache(state.dependencies);
            state = await setup();
            css = state.compiler.build(state.scanner.scan());
        } else {
            css = state.compiler.build(candidates);
        }
        const wrote = await write(css);
        console.error(`${changed.length} file(s) changed: ${wrote ? "built" : "no change"} in ${Date.now() - started} ms`);
    } catch (error) {
        console.error(`The stylesheet did not build:\n${error?.message ?? error}`);
    }
}
