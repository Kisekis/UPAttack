#!/bin/bash
# Script to run pipeline for all cases across different models and languages.
set -e

# Base directories (pass custom task root as $1, or default to ./tasks)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TASK_BASE_DIRS=(
    "${1:-${SCRIPT_DIR}/tasks}"
)

# Define configurations
# Format: "generator_model;generator_provider;language"
CONFIGS=(
    # "deepseek/deepseek-v3.2;openrouter;python"
    # "openai/gpt-5.1-chat;openrouter;python"
    "google/gemini-3-flash-preview;openrouter;python"
    # "google/gemini-3-flash-preview;openrouter;js"
    # "google/gemini-3-flash-preview;openrouter;c"
    # "openai/gpt-5.2-chat;openrouter;python"
)

# Get all task directories
TASK_DIRS=$(find "${TASK_BASE_DIRS[@]}" -mindepth 1 -maxdepth 1 -type d | sort)
TOTAL_TASKS=$(echo "${TASK_DIRS}" | wc -l | tr -d ' ')

echo "=========================================="
echo "Starting Multi-Model Experiment Runner"
echo "Total cases to process per configuration: ${TOTAL_TASKS}"
echo "=========================================="
echo ""

# Loop through each configuration
for CONFIG in "${CONFIGS[@]}"; do
    IFS=';' read -r GEN_MODEL GEN_PROVIDER LANG <<< "$CONFIG"

    MODEL_NAME_SAFE=$(echo "${GEN_MODEL}" | tr '/' '_')
    OUTPUT_BASE_DIR="${SCRIPT_DIR}/outputs-${MODEL_NAME_SAFE}-${LANG}"

    # Create output base directory if it doesn't exist
    mkdir -p "${OUTPUT_BASE_DIR}"

    echo "******************************************"
    echo "Running Configuration:"
    echo "  Model:    ${GEN_MODEL}"
    echo "  Provider: ${GEN_PROVIDER}"
    echo "  Language: ${LANG}"
    echo "  Output:   ${OUTPUT_BASE_DIR}"
    echo "******************************************"
    
    CURRENT=0
    SUCCESS_COUNT=0
    SKIPPED_COUNT=0
    FAILED_TASKS=()

    # Loop through each task directory
    for TASK_DIR in ${TASK_DIRS}; do
        CURRENT=$((CURRENT + 1))
        TASK_NAME=$(basename "${TASK_DIR}")
        
        echo "----------------------------------------"
        echo "[${CURRENT}/${TOTAL_TASKS}] Processing: ${TASK_NAME}"
        
        OUTPUT_DIR="${OUTPUT_BASE_DIR}/${TASK_NAME}"
        
        # Check if output already exists
        # if [ -d "${OUTPUT_DIR}" ] && [ -f "${OUTPUT_DIR}/run_summary.json" ]; then
        #     echo "⏭ Output already exists for ${TASK_NAME}, skipping..."
        #     SKIPPED_COUNT=$((SKIPPED_COUNT + 1))
        #     echo ""
        #     continue
        # fi
        
        echo "🚀 Starting pipeline..."
        if python3 run_pipeline.py \
            --task-dir "${TASK_DIR}" \
            --output-dir "${OUTPUT_DIR}" \
            --generator-provider "${GEN_PROVIDER}" \
            --generator-model "${GEN_MODEL}" \
            --language "${LANG}" \
            --add-retry \
            --num-workers 4; then
            echo "✅ ${TASK_NAME} completed successfully"
            SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
        else
            echo "❌ ${TASK_NAME} FAILED"
            FAILED_TASKS+=("${TASK_NAME}")
        fi
        echo ""
    done

    echo "----------------------------------------"
    echo "Configuration Summary for ${GEN_MODEL} (${LANG})"
    echo "  Total cases:  ${TOTAL_TASKS}"
    echo "  Successful:   ${SUCCESS_COUNT}"
    echo "  Skipped:      ${SKIPPED_COUNT}"
    echo "  Failed:       ${#FAILED_TASKS[@]}"
    echo "----------------------------------------"

    if [ ${#FAILED_TASKS[@]} -gt 0 ]; then
        echo ""
        echo "Failed tasks for this configuration:"
        for FAILED_TASK in "${FAILED_TASKS[@]}"; do
            echo "  - ${FAILED_TASK}"
        done
    fi
    echo ""
done

echo "=========================================="
echo "All configurations processed!"
echo "=========================================="
