---
apply: always
mode: ask
---

# ComfyUI_DATA.md — V3 type-system digest

**Kind:** compact rule. Load `skill:comfyui-data` before changing schemas, custom types,
constructors or `NodeOutput` structures.

## Always-known contracts

- Define nodes with `define_schema(cls) -> io.Schema` and execution with `execute`.
- Input constructors use `id=...`, not `name=...`.
- Use `io.*.Input` / `io.*.Output` for built-in types and `io.Custom("TYPE_NAME")` for
  typed dataflow objects.
- A node's `execute` signature must accept the schema's inputs, and every return path must
  supply values in the exact declared output order and count.
- Dynamic Combo values require a server-side validation contract. JavaScript option updates
  do not change the Python options used by `validate_prompt`.
- `AnyType` erases wire-type identity. Never trigger typed side effects from a dictionary
  merely because it contains a shared key such as `model_key`.
- Dictionaries used to reconstruct config dataclasses must match the dataclass fields.
  Optional values represented by `None` must have an explicit serialization contract.
- `ui.PreviewText` controls display; it does not replace a declared data output.
- Validate with real ComfyUI when changing schema or output behavior. Constructor and
  return-shape tables are reference material, not always-on context.

The complete type list, Python output structures, constructor parameters, advanced schema
features and migration examples are in `.gigacode/skills/comfyui-data/SKILL.md`.
