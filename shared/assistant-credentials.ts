import { readFileSync, realpathSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, resolve } from "node:path"

const denied = "Credential access is denied for assistant."
const narrower = "Search a narrower folder that does not contain credentials."
const dataVolume = "/System/Volumes/Data"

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
  const prefix = dataVolume.toLowerCase()
  return within(normalized, prefix) ? normalized.slice(prefix.length) || "/" : normalized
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

function ancestors(path: string) {
  const ids = new Set<string>()
  for (;;) {
    const id = identity(path)
    if (id !== undefined) ids.add(id)
    const parent = dirname(path)
    if (parent === path) return ids
    path = parent
  }
}

function within(path: string, root: string) {
  return path === root || path.startsWith(root.endsWith("/") ? root : root + "/")
}

function expand(path: string, home: string) {
  return path === "~" ? home : path.startsWith("~/") ? home + path.slice(1) : path
}

export function credentialRoots(policy: string) {
  const rules: { action: string; resource: string; effect: string }[] = JSON.parse(
    readFileSync(policy, "utf8")
  ).agents.assistant.permissions
  const home = homedir()
  const xdg: [string, string | undefined][] = [
    ["~/.config/", process.env.XDG_CONFIG_HOME],
    ["~/.local/share/", process.env.XDG_DATA_HOME],
  ]
  return rules
    .filter(
      (rule) => rule.action === "read" && rule.effect === "deny" && !rule.resource.includes("*")
    )
    .flatMap(({ resource }) => {
      const paths = [expand(resource, home)]
      for (const [prefix, value] of xdg) {
        if (value && resource.startsWith(prefix))
          paths.push(resolve(value, resource.slice(prefix.length)))
      }
      return paths.map(canonical)
    })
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
  const target = canonical(resolve(cwd, expand(raw, homedir())))
  const path = comparable(target)
  const targetID = identity(target)
  const parents = ancestors(target)
  // The Data-volume mount is not an inode alias of /, but exposes its files.
  if (
    search &&
    process.platform === "darwin" &&
    (within(dataVolume.toLowerCase(), path) ||
      (targetID !== undefined && ancestors(dataVolume).has(targetID)))
  )
    throw new Error(narrower)
  for (const root of credentialRoots(policy)) {
    const rootID = identity(root)
    if (within(path, comparable(root)) || (rootID !== undefined && parents.has(rootID)))
      throw new Error(search ? narrower : denied)
    if (
      search &&
      (within(comparable(root), path) || (targetID !== undefined && ancestors(root).has(targetID)))
    )
      throw new Error(narrower)
  }
  // Use the checked spelling, including for an explicitly selected symlink root.
  input.path = target
}
