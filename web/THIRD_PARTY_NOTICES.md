# Third-party software and model notices

The web application bundles or loads the following open-source components:

| Component | Pinned version | License | Use |
| --- | --- | --- | --- |
| Next.js | 16.5.0 | MIT | Static site generation and routing |
| React / React DOM | 19.3.1 | MIT | UI runtime |
| WebLLM (`@mlc-ai/web-llm`) | 0.2.89 | Apache-2.0 | On-device WebGPU inference |
| PDF.js (`pdfjs-dist`) | 6.5.438 | Apache-2.0 | In-browser PDF parsing |
| pdf-lib | 1.17.1 | MIT | Direct browser PDF report export |
| esbuild | 0.28.2 | MIT | Build-time browser bundling |

The build copies the PDF.js license notice beside its generated worker. The
complete notices for bundled dependencies remain available in their package
metadata and installed package license files during the build.

## Model weights

The application offers MLC-quantized variants of Qwen2.5 Instruct:

- `Qwen2.5-0.5B-Instruct-q4f16_1-MLC`
- `Qwen2.5-1.5B-Instruct-q4f16_1-MLC`
- `Qwen2.5-3B-Instruct-q4f16_1-MLC`

The upstream Qwen2.5 Instruct model cards declare Apache-2.0. Model artifacts
are downloaded by the visitor's browser from the public model host when the
visitor chooses to load a model; they are not included in the Vercel build and
are cached separately from research data. See the upstream model cards:

- https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct
- https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct
- https://huggingface.co/Qwen/Qwen2.5-3B-Instruct

The WebLLM runtime itself is Apache-2.0. See https://github.com/mlc-ai/web-llm.
