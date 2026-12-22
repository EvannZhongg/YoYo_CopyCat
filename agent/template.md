# YoYo CopyCat {version}

The installed CLI is `{cli}`. Use that exact program and argument list, including paths containing spaces. The default workspace is `{workspace}`. The private configuration directory is `{config}`. No separate CLI install, PATH edit, port discovery, credentials or confirmation is needed. Do not read or print service.json.

1. Run `{cli} --version` and `{cli} status`. Check version {version}, config and modelValid. If the model check fails, report the installation problem.
2. Run exactly one command for this agent. The CLI creates the workspace and installs a matching Skill. For a custom Skill root append `--skills-dir "<absolute skills directory>"`. If an unmanaged Skill already exists, use local instead.
   - Codex — `{cli} configure --agent codex`
   - Claude Code — `{cli} configure --agent claude`
   - Other agents — `{cli} configure --agent local`
3. Check ready and modelValid in the result. Read the returned skill file directly now, even if the agent discovers new skills only on restart. Use the returned workspace as the working directory. After an upgrade repeat these steps.
