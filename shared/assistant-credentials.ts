import { readFileSync, realpathSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"

const refused = "Credential access is denied for assistant."
const narrower = "Search a narrower folder that does not contain credentials."
const dataVolume = "/System/Volumes/Data"
const xdgHomes: [string, string][] = [
  ["XDG_CONFIG_HOME", ".config"],
  ["XDG_DATA_HOME", ".local/share"],
  ["XDG_STATE_HOME", ".local/state"],
  ["XDG_CACHE_HOME", ".cache"],
]

function canonical(path: string): string {
  try {
    return realpathSync.native(path)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error
    const parent = dirname(path)
    if (parent === path) throw error
    return resolve(canonical(parent), basename(path))
  }
}

function comparable(path: string) {
  if (process.platform !== "darwin") return path
  const normalized = path.normalize("NFC").toLowerCase()
  return onDataVolume(normalized) ? normalized.slice(dataVolume.length) || "/" : normalized
}

function onDataVolume(path: string) {
  const lower = path.toLowerCase()
  const volume = dataVolume.toLowerCase()
  return lower === volume || lower.startsWith(volume + "/")
}

function identity(path: string) {
  try {
    const info = statSync(path, { bigint: true })
    return `${info.dev}:${info.ino}`
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error
    return undefined
  }
}

// The path itself, then every folder above it.
function lineage(path: string): string[] {
  const parent = dirname(path)
  return parent === path ? [path] : [path, ...lineage(parent)]
}

function same(a: string, b: string) {
  if (comparable(a) === comparable(b)) return true
  const id = identity(a)
  return id !== undefined && id === identity(b)
}

function within(path: string, root: string) {
  return lineage(path).some((part) => same(part, root))
}

function expand(path: string, home: string) {
  return path === "~" ? home : path.startsWith("~/") ? home + path.slice(1) : path
}

// The assistant's `read` rules from policy.json, in order. The last match wins, as in OpenCode.
function credentialRules(policy: string, home: string) {
  const rules: { action: string; resource: string; effect: string }[] = JSON.parse(
    readFileSync(policy, "utf8")
  ).agents.assistant.permissions
  return rules
    .filter((rule) => rule.action === "read" && rule.resource !== "*")
    .flatMap(({ resource, effect }) => {
      const pattern = expand(resource, home)
      // `dir/name*` covers every entry of dir that starts with name, and everything below it.
      const wildcard = pattern.endsWith("*")
      const dir = wildcard ? pattern.slice(0, pattern.lastIndexOf("/")) || "/" : pattern
      if (dir.includes("*")) throw new Error("Unsupported credential rule.")
      const prefix = wildcard ? basename(pattern).slice(0, -1) : undefined
      const allow = effect === "allow"
      // An exception that is itself a link must not open the folder it points to.
      if (allow && comparable(canonical(dir)) !== comparable(dir)) return []
      return [{ allow, dir: canonical(dir), prefix }]
    })
}

function xdgOverrides() {
  return xdgHomes.flatMap(([variable, fallback]) => {
    const value = process.env[variable]
    return value && isAbsolute(value) ? [{ root: canonical(resolve(value)), fallback }] : []
  })
}

// Spell a path inside an XDG home as if that home were in its default place.
function spelled(path: string, home: string) {
  const overrides = xdgOverrides()
  for (const part of lineage(path)) {
    const match = overrides.find(({ root }) => same(part, root))
    if (match) return join(home, match.fallback, relative(part, path))
  }
  return path
}

function denied(path: string, rules: ReturnType<typeof credentialRules>) {
  const parts = lineage(path)
  let result = false
  for (const { allow, dir, prefix } of rules) {
    const matches =
      prefix === undefined
        ? same(path, dir)
        : parts.some(
            (part) =>
              part !== dirname(part) &&
              comparable(basename(part)).startsWith(comparable(prefix)) &&
              same(dirname(part), dir)
          )
    if (matches) result = !allow
  }
  return result
}

export function protectCredentials(
  policy: string,
  tool: string,
  input: Record<string, unknown>,
  cwd: string
) {
  if (!["read", "list", "ls", "grep", "glob", "find"].includes(tool)) return
  const search = ["grep", "glob", "find"].includes(tool)
  if (search) {
    // Ripgrep patterns filter the selected tree; they must not select a different root.
    const pattern = tool === "grep" ? (input.include ?? input.glob) : input.pattern
    if (
      typeof pattern === "string" &&
      (pattern.startsWith("/") || pattern.startsWith("~") || pattern.split(/[\\/]/).includes(".."))
    )
      throw new Error(narrower)
  }
  const raw = input.path ?? "."
  if (typeof raw !== "string") throw new Error("Cannot verify the file path.")
  const home = canonical(homedir())
  const target = canonical(resolve(cwd, expand(raw, homedir())))
  // The Data-volume mount is not an inode alias of /, but exposes its files.
  if (
    search &&
    process.platform === "darwin" &&
    (onDataVolume(target) || within(dataVolume, target))
  )
    throw new Error(narrower)
  const rules = credentialRules(policy, home)
  if (denied(spelled(target, home), rules)) throw new Error(search ? narrower : refused)
  // A search must not start above anything that is denied.
  const roots = [
    ...rules.filter((rule) => !rule.allow).map((rule) => rule.dir),
    ...xdgOverrides().map(({ root }) => root),
  ]
  if (search && roots.some((root) => within(root, target))) throw new Error(narrower)
  // Use the checked spelling, including for an explicitly selected symlink root.
  input.path = target
}
