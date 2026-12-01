#!/usr/bin/env bash
set -euo pipefail
# Build with a local CUDA toolkit; the Python application image stays llm:v1.
source_dir=${1:?Usage: build_gguf_runtime.sh LLAMA_CPP_SOURCE [BUILD_DIR]}
build_dir=${2:-/tmp/xiaoyi-llama-build}
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cmake -S "$source_dir" -B "$build_dir" -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build "$build_dir" --target llama-server -j 8
mkdir -p "$script_dir/runtime"
cp -L "$build_dir/bin/llama-server" "$script_dir/runtime/"
find "$build_dir/bin" -maxdepth 1 -name '*.so*' -exec cp -L -t "$script_dir/runtime/" {} +
openmp_lib=$(ldconfig -p | awk '/libgomp.so.1 / && !path {path=$NF} END {print path}')
if [ -n "$openmp_lib" ]; then cp -L "$openmp_lib" "$script_dir/runtime/libgomp.so.1"; fi
printf '%s\n' 'Runtime installed. Model source: https://github.com/ggml-org/llama.cpp/releases/tag/b10430'
