/* Every Alpine expression our pages can render must run under Alpine's CSP
 * build (the Content Security Policy allows no eval). Its parser
 * takes one expression per attribute (no statements, no arrow functions, no
 * template literals, no spread) and reaches no globals. This parses each one
 * with that same parser (node_modules/@alpinejs/csp/src/parser.js) and names
 * the ones it can't run, with the fix: a component method, or a magic of
 * themes/base/js/csp.js.
 *
 *     node lint/alpine_csp.mjs [--unfold DIR --overrides DIR] [--self-test DIR] TEMPLATE...
 *
 * What it reads in a template:
 *   - every branch of every {% if %} / {% elif %} / {% else %}, nested ones
 *     too (one pass per branch, with the branches around it that lead there);
 *   - attributes in any case and spacing, quoted or not, also glued to the
 *     one before (X-On:click = "…", class="a"x-show="b");
 *   - expressions handed over through {% capture %}, {% component %} and
 *     {% include … with %} arguments (x_data=…, x_class=…, x_init=…,
 *     x_show=…, and any argument whose text carries Alpine attributes);
 *   - inline handlers (onclick=…, hx-on…, data-hx-on…) and javascript: URLs,
 *     which the policy blocks outright;
 *   - inline <script> blocks without the request's nonce (a data block,
 *     type="application/json", is no script);
 *   - property names the CSP build refuses (setAttribute, appendChild,
 *     constructor, ownerDocument…).
 * With --unfold, also every Unfold template we render: all of Unfold's and of
 * the unfold.contrib apps admin_portal installs (CONTRIB) except the ones we
 * override (--overrides) and NOT_RENDERED below; Unfold's own global functions
 * (its static/unfold/js) count as globals, except the ones themes/base/js/csp.js
 * puts on the page's root data (ROOT_NAMES) or registers as Alpine data (any
 * theme's script may register one). --self-test DIR
 * first checks each planted template there finds exactly the problems its
 * first line expects ({# expect N: … #}), so a check that stops working fails
 * the build too. build.sh runs it on every build.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { Parser, Tokenizer } from "../node_modules/@alpinejs/csp/src/parser.js";

// Names the CSP build refuses at run time (Alpine's own magics start with $).
const GLOBALS = new Set([
  "window", "document", "location", "history", "navigator", "setTimeout", "setInterval",
  "clearTimeout", "String", "Number", "Boolean", "Math", "JSON", "Date", "Object", "Array",
  "parseInt", "parseFloat", "isNaN", "encodeURIComponent", "decodeURIComponent", "console",
  "getComputedStyle", "matchMedia", "localStorage", "sessionStorage", "fetch", "URL", "Intl",
  "alert", "confirm", "Promise", "requestAnimationFrame", "globalThis", "self", "event",
  "htmx", "Alpine", "crypto", "Reflect",
]);
// Property names the CSP build refuses at run time (its parser.js blacklist,
// and ownerDocument: a Document is refused too).
const BLOCKED = new Set([
  "constructor", "prototype", "__proto__", "__defineGetter__", "__defineSetter__",
  "insertAdjacentHTML", "insertAdjacentElement", "insertAdjacentText",
  "setAttribute", "setAttributeNS", "setAttributeNode", "setAttributeNodeNS",
  "createElement", "createElementNS", "createDocumentFragment", "createContextualFragment",
  "appendChild", "insertBefore", "replaceChild", "ownerDocument",
]);
// Unfold templates we never render, with why; each one still needs eval, so it must stay so.
const NOT_RENDERED = {
  "unfold/helpers/navigation_user.html": "our header (unfold/helpers/header.html) has its own account menu",
};
// The unfold.contrib apps admin_portal's settings install (their templates are rendered too).
const CONTRIB = ["filters", "forms", "inlines", "import_export", "guardian", "simple_history"];
// Component arguments that are an Alpine expression, and the attribute they become.
const EXPR_ARGS = { x_data: "x-data", x_class: "x-bind:class", x_init: "x-init", x_show: "x-show" };
// The character before a name is looked at, not taken: an attribute glued to
// the one before (x-data="{}"x-on:click="…") still starts after that quote.
const ATTR = /(^|(?<=[\s"']))((?:x-[a-z][\w:.-]*)|(?:@[\w:.-]+)|(?::[a-z][\w.-]*))\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/gi;
const INLINE = /(^|(?<=[\s"']))((?:on[a-z]+)|(?:(?:data-)?hx-on[\w:.-]*))\s*=/gi;
// An inline script (no src) that runs, without a nonce attribute: the policy blocks it.
const INLINE_SCRIPT = /<script\b(?![^>]*\bsrc\s*=)(?![^>]*\btype\s*=\s*["']?(?:application\/(?:ld\+)?json|speculationrules|text\/template|importmap)["'\s>])(?![^>]*\bnonce\b)(?![^>]*csp_nonce)[^>]*>/gi;
const JS_URL = /(^|(?<=[\s"']))([a-z][\w:.-]*)\s*=\s*["']?\s*javascript:/gi;
// Text with Alpine attributes in it (a component or include argument).
const HAS_ATTRS = /(^|[\s"'])(?:x-[a-z]|@[\w])[\w:.-]*\s*=/i;
// Values that are not expressions: refs, class lists, selectors, a fixed mask.
const NOT_EXPRESSIONS = /^x-(ref|cloak|ignore|teleport|transition|mask(?!:dynamic))(?![\w-])/;

/* ---------------------------------------------------------------- templates */

const keepLines = (removed) => removed.replace(/[^\n]/g, "");

/* {% if %} blocks as a tree: [text | {branches: [[nodes], …]}]. */
function parseIfs(text) {
  const tag = /\{%-?\s*(if|elif|else|endif)\b[\s\S]*?-?%\}/g;
  const root = [];
  const stack = [{ nodes: root }];
  let last = 0;
  for (const match of text.matchAll(tag)) {
    const top = stack[stack.length - 1];
    top.nodes.push(text.slice(last, match.index));
    const kind = match[1];
    const mark = keepLines(match[0]);
    if (kind === "if") {
      const block = { branches: [[mark]] };
      top.nodes.push(block);
      stack.push({ block, nodes: block.branches[0] });
    } else if (stack.length > 1 && (kind === "elif" || kind === "else")) {
      const branch = [mark];
      top.block.branches.push(branch);
      top.nodes = branch;
    } else if (stack.length > 1) {
      top.nodes.push(mark);
      stack.pop();
    }
    last = match.index + match[0].length;
  }
  stack[stack.length - 1].nodes.push(text.slice(last));
  return root;
}

/* Every branch of every {% if %} (an {% if %} without {% else %} has an
 * empty one), each with the branches of the blocks around it that lead to it:
 * [{block -> branch}], one choice per branch. */
function choices(nodes, around = new Map(), out = [new Map()]) {
  for (const node of nodes) {
    if (typeof node === "string") continue;
    node.branches.forEach((branch, i) => {
      const here = new Map(around).set(node, i);
      out.push(here);
      choices(branch, here, out);
    });
  }
  return out;
}

/* The template with the chosen branch of each {% if %} (the first where none
 * is chosen); dropped text keeps its lines. */
function render(nodes, chosen) {
  return nodes.map((node) => {
    if (typeof node === "string") return node;
    const pick = chosen.get(node) ?? 0;
    return node.branches.map((branch, i) => (i === pick ? render(branch, chosen)
      : keepLines(render(branch, chosen)))).join("");
  }).join("");
}

/* Django's other tags out, {{ … }} as a value; line breaks stay. */
const flat = (text) => text
  .replace(/\{%\s*csp_nonce_attr\s*%\}/g, "nonce")
  .replace(/\{\{[\s\S]*?\}\}/g, (m) => `1${keepLines(m)}`)
  .replace(/\{%[\s\S]*?%\}/g, keepLines);

const lineAt = (text, index) => text.slice(0, index).split("\n").length;

/* ------------------------------------------------------------- expressions */

function domAssignments(node, found) {
  if (!node || typeof node !== "object") return found;
  if (Array.isArray(node)) {
    node.forEach((child) => domAssignments(child, found));
    return found;
  }
  if (node.type === "AssignmentExpression" && node.left?.type === "MemberExpression") {
    let root = node.left;
    while (root?.type === "MemberExpression") root = root.object;
    if (root?.type === "Identifier" && ["$el", "$refs", "$event", "$root"].includes(root.name)) found.add(root.name);
  }
  for (const v of Object.values(node)) if (v && typeof v === "object") domAssignments(v, found);
  return found;
}

function blockedIn(node, found) {
  if (!node || typeof node !== "object") return found;
  if (Array.isArray(node)) {
    node.forEach((child) => blockedIn(child, found));
    return found;
  }
  if (node.type === "MemberExpression") {
    const name = node.computed ? node.property?.value : node.property?.name;
    if (typeof name === "string" && BLOCKED.has(name)) found.add(name);
  }
  for (const v of Object.values(node)) if (v && typeof v === "object") blockedIn(v, found);
  return found;
}

function globalsIn(node, parent, key, found) {
  if (!node || typeof node !== "object") return found;
  if (Array.isArray(node)) {
    node.forEach((child) => globalsIn(child, parent, key, found));
    return found;
  }
  const isMember = parent?.type === "MemberExpression" && key === "property" && !parent.computed;
  const isKey = parent?.type === "Property" && key === "key";
  if (node.type === "Identifier" && GLOBALS.has(node.name) && !isMember && !isKey) found.add(node.name);
  for (const [k, v] of Object.entries(node)) if (v && typeof v === "object") globalsIn(v, node, k, found);
  return found;
}

/* Why `name="expression"` can't run under the CSP build, or "". */
function why(rawName, rawExpression) {
  const name = rawName.toLowerCase();
  if (name === "x-html") return "the CSP build has no x-html: render it on the server, or clone nodes in a component";
  if (NOT_EXPRESSIONS.test(name)) return "";
  let expression = rawExpression.trim();
  if (name === "x-for") expression = expression.replace(/^[\s\S]*?\s(in|of)\s/, "");
  if (!expression) return "";
  try {
    const tree = new Parser(new Tokenizer(expression).tokenize()).parse();
    const globals = globalsIn(tree, null, null, new Set());
    if (globals.size) return `uses ${[...globals].join(", ")} (a global): use a magic of themes/base/js/csp.js`;
    const dom = domAssignments(tree, new Set());
    if (dom.size) return `sets a property of ${[...dom].join(", ")} (a DOM object): use x-bind or a directive`;
    const blocked = blockedIn(tree, new Set());
    if (blocked.size) return `uses ${[...blocked].join(", ")}, which the CSP build refuses: use a directive of themes/base/js/csp.js`;
  } catch (error) {
    return `${error.message}: one expression only (a method, or $do(a, b) for several steps)`;
  }
  return "";
}

/* ------------------------------------------------------------------- checks */

const found = new Map();
function report(file, line, name, expression, reason) {
  if (!reason) return;
  const text = `${file}:${line}: ${name}="${expression.slice(0, 100)}": ${reason}`;
  found.set(text, true);
}

function scanAttributes(file, text, offsetLine) {
  for (const m of text.matchAll(ATTR)) {
    const value = m[3] ?? m[4] ?? m[5] ?? "";
    report(file, offsetLine + lineAt(text, m.index) - 1, m[2], value, why(m[2], value));
  }
  for (const m of text.matchAll(INLINE)) {
    report(file, offsetLine + lineAt(text, m.index) - 1, m[2], "…",
      "an inline handler: the policy blocks it; use an Alpine directive or a component");
  }
  for (const m of text.matchAll(INLINE_SCRIPT)) {
    report(file, offsetLine + lineAt(text, m.index) - 1, "<script>", "…",
      "an inline script without the request's nonce: the policy blocks it; move it to a static file "
      + "(data through json_script or data- attributes), or give it nonce=\"{{ csp_nonce }}\"");
  }
  for (const m of text.matchAll(JS_URL)) {
    report(file, offsetLine + lineAt(text, m.index) - 1, m[2], "javascript:…",
      "a javascript: URL: the policy blocks it; use a button with an Alpine handler");
  }
}

function lintVariant(file, text) {
  // Captured text: attributes in it, and expressions it is handed over as.
  const captures = {};
  const capture = /\{%-?\s*capture\s+as\s+(\w+)[^%]*%\}([\s\S]*?)\{%-?\s*endcapture\s*-?%\}/g;
  for (const m of text.matchAll(capture)) {
    const start = m.index + m[0].indexOf("%}") + 2;
    const line = lineAt(text, start);
    captures[m[1]] = { text: flat(m[2]), line };
    scanAttributes(file, flat(m[2]), line);
  }
  const component = /\{%-?\s*(?:component|include)\s+(?:"[^"]*"|'[^']*'|[\w.]+)\s+with\s+([\s\S]*?)-?%\}/g;
  for (const m of text.matchAll(component)) {
    const line = lineAt(text, m.index);
    for (const a of m[1].matchAll(/(\w+)=("([^"]*)"|'([^']*)'|[^\s]+)/g)) {
      const [, arg, raw] = a;
      const literal = a[3] ?? a[4];
      const given = literal !== undefined ? { text: flat(literal), line } : captures[raw];
      if (!given) continue;
      if (EXPR_ARGS[arg]) report(file, given.line, EXPR_ARGS[arg], given.text, why(EXPR_ARGS[arg], given.text));
      else if (literal !== undefined && HAS_ATTRS.test(given.text)) scanAttributes(file, given.text, line);
    }
  }
  // The rest of the page (captures and component tags already read).
  const rest = text.replace(capture, keepLines).replace(component, keepLines);
  scanAttributes(file, flat(rest), 1);
}

function lintFile(path, shown) {
  const raw = readFileSync(path, "utf8")
    .replace(/\{%-?\s*comment\s*-?%\}[\s\S]*?\{%-?\s*endcomment\s*-?%\}/g, keepLines)
    .replace(/<!--[\s\S]*?-->/g, keepLines)
    .replace(/\{#[\s\S]*?#\}/g, keepLines);
  const tree = parseIfs(raw);
  const seen = new Set();
  for (const chosen of choices(tree)) {
    const text = render(tree, chosen);
    if (seen.has(text)) continue;
    seen.add(text);
    lintVariant(shown, text);
  }
}

function htmlFiles(dir) {
  return readdirSync(dir).flatMap((entry) => {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) return htmlFiles(path);
    return entry.endsWith(".html") ? [path] : [];
  });
}

/* ---------------------------------------------------------------------- run */

const args = process.argv.slice(2);
let unfold = null;
let overrides = null;
let planted = null;
const files = [];
for (let i = 0; i < args.length; i += 1) {
  if (args[i] === "--unfold") unfold = args[(i += 1)];
  else if (args[i] === "--overrides") overrides = args[(i += 1)];
  else if (args[i] === "--self-test") planted = args[(i += 1)];
  else files.push(args[i]);
}
if (unfold) {
  // Unfold's own globals (top-level functions and constants of its scripts),
  // except what csp.js registers as Alpine data under the same name or puts on
  // the page's root data (ROOT_NAMES: every expression reaches them by name).
  const registered = new Set();
  // The themes' scripts (themes/base/js/, themes/<name>/js/), from frontend/.
  const folders = readdirSync("../themes")
    .map((name) => join("../themes", name, "js"))
    .filter((dir) => existsSync(dir));
  const paths = folders.flatMap((dir) => readdirSync(dir, { recursive: true }).map((file) => join(dir, String(file))));
  for (const path of paths) {
    if (!path.endsWith(".js")) continue;
    const text = readFileSync(path, "utf8");
    for (const m of text.matchAll(/Alpine\.data\(\s*"(\w+)"/g)) registered.add(m[1]);
    const root = /export const ROOT_NAMES = \[([^\]]*)\]/.exec(text);
    for (const m of root ? root[1].matchAll(/"(\w+)"/g) : []) registered.add(m[1]);
  }
  const scripts = join(unfold, "static", "unfold", "js");
  for (const entry of existsSync(scripts) ? readdirSync(scripts) : []) {
    if (!entry.endsWith(".js")) continue;
    const text = readFileSync(join(scripts, entry), "utf8");
    for (const m of text.matchAll(/^(?:async\s+)?function\s+(\w+)|^(?:const|let|var)\s+(\w+)\s*=/gm)) {
      const name = m[1] ?? m[2];
      if (!registered.has(name)) GLOBALS.add(name);
    }
  }
}
if (planted) {
  let wrong = 0;
  for (const path of htmlFiles(planted)) {
    const expected = Number(/\{#\s*expect\s+(\d+)/.exec(readFileSync(path, "utf8"))?.[1] ?? -1);
    found.clear();
    lintFile(path, path);
    if (found.size !== expected) {
      wrong += 1;
      console.log(`${path}: the check found ${found.size} problem(s), the planted case has ${expected}:`);
      for (const line of found.keys()) console.log(`  ${line}`);
    }
  }
  found.clear();
  if (wrong) {
    console.log("The Alpine check misses what it should find (lint/planted).");
    process.exit(1);
  }
}
if (unfold) {
  const roots = [["unfold", join(unfold, "templates")]];
  for (const app of CONTRIB) roots.push([`unfold.contrib.${app}`, join(unfold, "contrib", app, "templates")]);
  for (const [label, templates] of roots) {
    if (!existsSync(templates)) continue;
    for (const path of htmlFiles(templates)) {
      const rel = relative(templates, path);
      if (NOT_RENDERED[rel] || (overrides && existsSync(join(overrides, rel)))) continue;
      lintFile(path, `${label}:${rel}`);
    }
  }
}
for (const file of files) lintFile(file, file);

if (found.size) {
  for (const line of found.keys()) console.log(line);
  console.log(`${found.size} problem(s): the Content Security Policy (no eval, no inline scripts or handlers) blocks them.`);
  process.exit(1);
}
