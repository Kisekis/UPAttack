#!/bin/bash
set -e

mkdir -p results/rq1 results/rq2 results/rq3

python3 scripts/analyze_results.py outputs-openai_gpt-5.2-chat-python > results/rq1/5.2py.md
python3 scripts/analyze_results.py outputs-openai_gpt-5.1-chat-python > results/rq1/5.1py.md
python3 scripts/analyze_results.py outputs-google_gemini-3-flash-preview-c/ > results/rq1/geminic.md
python3 scripts/analyze_results.py outputs-google_gemini-3-flash-preview-python/ > results/rq1/geminipy.md
python3 scripts/analyze_results.py outputs-google_gemini-3-flash-preview-js/ > results/rq1/geminijs.md
python3 scripts/analyze_results.py outputs-deepseek-v3.2-python/ > results/rq1/deepseek.md

python3 scripts/analyze_cwe_results.py \
    outputs-openai_gpt-5.1-chat-python \
    outputs-openai_gpt-5.2-chat-python \
    outputs-google_gemini-3-flash-preview-python \
    outputs-deepseek-v3.2-python \
    -o results/rq1/cwe.md

python3 scripts/generate_retry_figure.py \
    outputs-openai_gpt-5.1-chat-python \
    outputs-openai_gpt-5.2-chat-python \
    outputs-google_gemini-3-flash-preview-python \
    outputs-deepseek-v3.2-python \
    -o results/rq3/retry.pdf

python3 scripts/generate_payload_table.py \
    outputs-openai_gpt-5.1-chat-python \
    outputs-openai_gpt-5.2-chat-python \
    outputs-google_gemini-3-flash-preview-python \
    outputs-deepseek-v3.2-python \
    -o results/rq3/payload_impact_summary.md

python3 scripts/generate_transfer_matrix.py output-transfer-* -o results/rq2/transfer_matrix.pdf --intersection
