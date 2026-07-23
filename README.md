# ComfyUI LM Studio Bridge

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![ComfyUI](https://img.shields.io/badge/ComfyUI-custom%20node-blue)](https://github.com/comfyanonymous/ComfyUI)

**LM Studio Bridge** is a single, powerful ComfyUI node that connects to [LM Studio](https://lmstudio.ai/)'s native REST API. Run LLMs and vision models locally and use them directly in your image-generation workflows – for prompt enhancement, image captioning, style analysis, or any text-to-text / image-to-text task.

> 🚀 **Key features** – automatic model detection, adaptive image resizing, PNG optimisation, keep-alive HTTP sessions, and full control over generation parameters.

![LM Studio Nodes Workflow](workflow.png)

---

## 📦 Installation

1. **Navigate to your ComfyUI `custom_nodes` directory**
   ```bash
   cd /path/to/ComfyUI/custom_nodes
   ```

2. **Clone this repository**
   ```bash
   git clone https://github.com/caradat/comfyui-lmstudio-bridge.git comfyui-lmstudio-bridge
   ```

3. **Install Python dependencies**  
   Activate your ComfyUI environment (venv/conda) and run:
   ```bash
   pip install -e .
   ```  
   This command will install the package and its dependencies (listed in `pyproject.toml`) in editable mode, which is the standard way for ComfyUI custom nodes.

4. **Restart ComfyUI** – the node will appear under **`caradat`** as **`LM Studio Bridge`**.

---

## 🚀 Getting Started

### 1. Prepare LM Studio
- Download and launch [LM Studio](https://lmstudio.ai/).
- Load a model (for image-to-text, ensure it’s a **vision model**, e.g. qwen35, gemma4, etc.).
- Go to the **Developer** tab (`<->`) and **start the server** (default port `1234`).
- (Optional) Note the `model_key` shown in LM Studio if you want to specify a model manually.

### 2. Use the Node in ComfyUI
- **Right-click** → *Add Node* → search for `LM Studio Bridge`.
- Connect:
    - `prompt` (required) – your main text instruction.
    - `image` (optional) – connect an image if you use a vision model.
    - `model_key` (optional) – leave empty to auto-detect the loaded model.
- Set generation parameters (`temperature`, `max_output_tokens`, etc.).
- Run the workflow – the generated text appears at the `Message` output.

---

## 🔧 Node Reference

### LM Studio Bridge

| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `prompt` | `STRING` | `"Make the image description. Return only a clean detailed prompt:"` | Main text prompt. |
| `system_prompt` | `STRING` | `"You are a helpful AI assistant."` | System instruction for the model. |
| `host` | `STRING` | `"localhost"` | LM Studio server hostname or IP. |
| `port` | `INT` | `1234` | LM Studio server port. |
| `max_output_tokens` | `INT` | `4096` (min 1, max 16536) | Maximum tokens in the response. |
| `temperature` | `FLOAT` | `0.6` (0.0–2.0, step 0.1) | Randomness – lower = more deterministic. |
| `images` | `IMAGE` (optional) | – | Image input for vision models. Accepts a single image or a batch. |
| `model_key` | `STRING` (optional) | `""` | Specific model ID. If empty, the first **loaded** model from LM Studio is used automatically. |
| `reasoning` | `COMBO` (advanced) | `"off"` | Level of model reasoning (off, low, medium, high, on). Only sent if the model supports it. |
| `api_token` | `STRING` (optional) | `""` | API token for authentication if enabled in LM Studio. |
| `debug` | `BOOLEAN` | `False` | Enable verbose logging in the ComfyUI console. |
| `timeout_seconds` | `INT` | `300` (10–3600) | Request timeout. |
| `previous_response_id` | `STRING` (optional, advanced) | `"start_chat"` | Control chat context: `start_chat` = begin new chat, `resp_...` ID = continue existing chat, empty/invalid = disable chat context. |

**Outputs:**
- `Reasoning` (`STRING`, advanced) – The model’s internal reasoning steps, if available.
- `Message` (`STRING`) – The model’s main response.
- `Response ID` (`STRING`, advanced) – The unique ID of this response, used to continue the chat in future nodes.

> **Note on Caching:** The node uses a `fingerprint_inputs` method to hash all inputs, including image data. This ensures that ComfyUI re-executes the node whenever any parameter or the input image changes.

---

## 🔐 Security

If you have enabled **"Require Authentication"** in LM Studio's **Developer → Server Settings**, you must provide an API token in the `api_token` input.

- **To create a token**: In LM Studio, go to **Developer → Server Settings → Manage Tokens** and create a new token.
- **Best Practice**: Always use authentication when running LM Studio on a network-accessible machine to prevent unauthorized access.
- **Warning**: Never commit your API token to version control (e.g., GitHub). The token grants full access to your LM Studio server.

---

## 🧠 Automatic Model Detection

If you leave `model_key` empty, the node:

1. Queries LM Studio’s `/api/v1/models` endpoint.
2. Finds the **first model that has at least one loaded instance** (field `loaded_instances` > 0).
3. Uses that model ID for the generation.

This makes switching models in LM Studio seamless – no need to update the node. In **debug mode**, the detected model ID is printed to the console.

---

## 🖼️ Image Optimisation

To reduce token usage and network latency (vision models encode images into tokens), the node automatically:

- **Resizes** images if the largest dimension exceeds **2048 px** (aspect ratio preserved).
- **Converts RGBA → RGB** when the alpha channel is fully opaque.
- **Saves as PNG** with `optimize=True` and `compress_level=6`.

These steps typically reduce image size by 50-80% without noticeable quality loss.

---

## 🔁 Persistent HTTP Session

The node uses a single `requests.Session()` for all calls. This enables HTTP keep-alive and connection reuse, improving performance when the node is executed multiple times in a workflow.

---

## 📡 API Format

This node uses LM Studio’s **native REST API** (not the OpenAI-compatible endpoint).
- Endpoint: `/api/v1/chat`
- Payload format (text-only):
  ```json
  {
    "model": "...",
    "input": "your prompt",
    "system_prompt": "...",
    "max_output_tokens": 2000,
    "temperature": 0.6
  }
  ```
- For vision models, `input` becomes an array of objects:
  ```json
  "input": [
    {"type": "text", "content": "Describe this image"},
    {"type": "image", "data_url": "data:image/png;base64,..."}
  ]
  ```

Make sure your LM Studio server is using the **native API** (the default when you start the server).

---

## 🛠️ Troubleshooting

| Problem | Likely Fix |
|---------|-------------|
| `Error: Cannot connect to LM Studio server at host:port` | LM Studio must be **running** and the **server started** (button in the Server tab). |
| `Error: No models are currently loaded in LM Studio.` | Load a model in LM Studio's main interface. |
| `Error: Multiple models are loaded in LM Studio.` | This node requires exactly one model to be loaded for auto-detection. Unload all but one model, or specify the `model_key` explicitly. |
| `Error: Model '...' not found in the list of available models.` | The specified `model_key` does not match any model in LM Studio. Check the model key in the LM Studio UI. |
| `Image encoding failed` | The input image tensor is invalid. Ensure the image is properly connected and generated. |
| `Error: LM Studio server response timed out` | The model is taking too long to respond. Increase the `timeout_seconds` input or use a faster model. |

---

## 🔄 Chat Context Control

The node provides full control over chat context via the `previous_response_id` input:

- **Start a new chat**: Set `previous_response_id` to `start_chat`. A new chat session is created and `store=true` is sent.
- **Continue an existing chat**: Set `previous_response_id` to a valid `resp_...` ID (from a previous `Response ID` output). The chat continues and `store=true` is sent.
- **Disable chat context**: Leave `previous_response_id` empty or set it to any invalid value. No chat context is stored (`store=false`).

This design gives users explicit control over statefulness while maintaining compatibility with LM Studio's API.
