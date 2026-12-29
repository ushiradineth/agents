import { fileURLToPath } from "node:url"
import { protectCredentials } from "../../assistant-credentials.ts"

interface BeforeTool {
  agent: string
  tool: string
  input: Record<string, unknown>
}

interface PluginContext {
  location: { directory: string }
  tool: {
    hook(name: "execute.before", callback: (event: BeforeTool) => void): Promise<unknown>
  }
}

export default {
  id: "local.assistant-credentials",
  async setup(ctx: PluginContext) {
    const policy = fileURLToPath(new URL("../../policy.json", import.meta.url))
    await ctx.tool.hook("execute.before", (event) => {
      if (event.agent === "assistant")
        protectCredentials(policy, event.tool, event.input, ctx.location.directory)
    })
  },
}
