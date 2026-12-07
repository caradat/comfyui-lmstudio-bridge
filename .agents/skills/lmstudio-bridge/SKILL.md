---
name: lmstudio-bridge
description: "LM Studio Bridge implementation contracts: eight nodes, typed configs, caching, model lifecycle, chat state, images, errors, security, frontend integration and known gaps."
type: prompt
whenToUse: When changing Bridge behavior, core/**, nodes/**, typed configs, model lifecycle, chat state, image processing, security or frontend integration.
---

# LM Studio Bridge skill loader

Read and follow the canonical `.gigacode/skills/lmstudio-bridge/SKILL.md` in the repository
root for this task. Also read `.gigacode/rules/LMBridge_Notes.md` if it is not already loaded.
For native endpoint protocol questions, load `skill:lmstudio-api` as well. This file is only
the Kimi discovery entry point. Do not reread a canonical body already present in the current
session.
