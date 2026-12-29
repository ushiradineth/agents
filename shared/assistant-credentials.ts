import { readFileSync, realpathSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, resolve } from "node:path"

const denied = "Credential access is denied for assistant."
const narrower = "Search a narrower folder that does not contain credentials."

function canonical(path: string): string {
  try {
    return realpathSync(path)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error
    const parent = dirname(path)
    if (parent === path) throw error
    return resolve(canonical(parent), basename(path))
  }
}

function comparable(path: string) {
  return process.platform === "darwin" ? path.normalize("NFC").toLowerCase() : path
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
      return paths.map((path) => comparable(canonical(path)))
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
  for (const root of credentialRoots(policy)) {
    if (within(path, root)) throw new Error(search ? narrower : denied)
    if (search && within(root, path)) throw new Error(narrower)
  }
  // Use the checked spelling, including for an explicitly selected symlink root.
  input.path = target
}
