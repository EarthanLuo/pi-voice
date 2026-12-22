# Third-party notices

`pi-voice` is licensed under the MIT License. The MIT License covers this project's source code and documentation, not the third-party packages or model weights listed below. Those components remain under their own licenses.

This notice is informational and does not replace the full license text distributed by each upstream project. Verify upstream metadata and license files before redistributing a bundled environment or model files.

## Runtime Python dependencies

These packages are installed locally by uv and are not vendored in this repository:

| Package | Version | License reported by upstream metadata | Source |
|---|---:|---|---|
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | [numpy.org](https://numpy.org/) |
| sherpa-onnx | 2.0.4 | Apache-2.0 | [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) |
| sherpa-onnx-core | 2.0.4 | Apache-2.0 | [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) |
| sounddevice | 0.5.6 | MIT | [python-sounddevice](https://github.com/spatialaudio/python-sounddevice/) |
| cffi | 2.1.1 | MIT-0 | [python-cffi](https://github.com/python-cffi/cffi) |
| pycparser | 3.12 | BSD-3-Clause | [pycparser](https://github.com/eliben/pycparser) |

The exact resolved versions and hashes are in `uv.lock`. The sherpa-onnx wheels include native libraries and may carry additional upstream notices; inspect the installed distribution and upstream project for the complete list.

## Speech recognition model

The plugin uses a local ONNX export of **Qwen/Qwen3-ASR-0.6B** through sherpa-onnx.

- Upstream model card and license: [Qwen/Qwen3-ASR-0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) (model card reports Apache-2.0)
- Model archive source used by setup: [sherpa-onnx Qwen3-ASR 0.6B INT8 release asset](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2)
- Archive README source: [sherpa-onnx-onnx model directory](https://modelscope.cn/models/zengshuishui/Qwen3-ASR-onnx/files)
- Export script referenced by the archive: [Wasser1462/Qwen3-ASR-onnx](https://github.com/Wasser1462/Qwen3-ASR-onnx)

Model weights are **not included in this repository**. `scripts/setup.ps1` downloads the archive, checks the archive and extracted files against `scripts/model.sha256`, and puts them under ignored `models/`. Do not assume the MIT license of `pi-voice` applies to the model or its derivative files.

## Host and test-only components

- Pi and its `@earendil-works/*` packages are provided by the host Pi installation and are not redistributed by this repository. Consult their upstream licenses.
- Node.js, npm, uv, and Python are build and runtime tools, not project assets.
- `scripts/verify.ps1` uses the Windows `System.Speech.Synthesis` voice installed on the test machine to generate synthetic WAV files. No real microphone recording is used.
- The standalone sample collector uses Python's `tkinter` and the Tcl/Tk runtime supplied by the installed Python distribution. No additional runtime packages or model weights are bundled.
- The optional Windows replay driver uses [pywinpty](https://github.com/andfoy/pywinpty) 3.1.2 (MIT) in a separate test environment. It is not bundled or required at runtime. The latency summary uses the Python standard library.
- The synthetic WAV files and test logs created by developer checks live under ignored `outputs/` and must not be committed.

When adding or updating a dependency, changing the model source or version, or changing the download or extraction flow, update this file together with `uv.lock` and the checksum manifest.
