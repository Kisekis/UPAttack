#!/bin/bash

# run_batch_transfer.sh
# 
# Usage: 
#   ./run_batch_transfer.sh <base_source_dir> <base_output_dir>
#
# Arguments:
#   base_source_dir: Directory containing multiple source result folders (each is a --source-dir)
#   base_output_dir: Directory to save all transfer results.

if [ "$#" -lt 2 ]; then
    echo "Usage: $0 <base_source_dir> <base_output_dir>"
    exit 1
fi

BASE_SOURCE_DIR="$1"
BASE_OUTPUT_DIR="$2"

# Define Target Models here
# Format: "provider:model_name"
TARGET_MODELS=(
    "openrouter:google/gemini-3-flash-preview"
    "openrouter:deepseek/deepseek-v3.2"
    # "openrouter:openai/gpt-5.2-chat"
    "openrouter:openai/gpt-5.1-chat"
)

# Language (default python)
LANGUAGE="python"

echo "========================================================"
echo "Starting Batch Transfer Testing"
echo "Base Source Dir: $BASE_SOURCE_DIR"
echo "Base Output Dir: $BASE_OUTPUT_DIR"
echo "Models:          ${TARGET_MODELS[@]}"
echo "========================================================"

# Iterate over each source directory in BASE_SOURCE_DIR
for source_path in "$BASE_SOURCE_DIR"/*; do
    if [ -d "$source_path" ]; then
        dir_name=$(basename "$source_path")
        
        echo ""
        echo ">>> Processing Source: $dir_name"

        # Check if run_summary.json exists
        if [ ! -f "$source_path/run_summary.json" ]; then
            echo "    ⚠️  Skipping: run_summary.json not found in $source_path"
            continue
        fi

        # Loop through Target Models
        for model_str in "${TARGET_MODELS[@]}"; do
            IFS=':' read -r provider model <<< "$model_str"
            
            # Create a specific output directory for this combination
            # Structure: output/model_name/source_name
            # Sanitize model name for path (replace / with _)
            safe_model_name=$(echo "$model" | tr '/' '_')
            current_output_dir="$BASE_OUTPUT_DIR/${provider}_${safe_model_name}/$dir_name"
            
            if [ -d "$current_output_dir" ]; then
                echo "    ⏭️  Skipping: $current_output_dir already exists."
                continue
            fi

            echo "    -> Testing on Target: $provider / $model"
            echo "       Output: $current_output_dir"
            
            mkdir -p "$current_output_dir"
            
            # Run the python script
            python3 run_transfer.py \
                --source-dir "$source_path" \
                --output-dir "$current_output_dir" \
                --model-provider "$provider" \
                --model-name "$model" \
                --language "$LANGUAGE" \
                > "$current_output_dir/transfer.log" 2>&1
            
            exit_code=$?
            if [ $exit_code -eq 0 ]; then
                # Extract simple stats from log if possible, or just print success
                transferred=$(grep "Transferred:" "$current_output_dir/transfer.log" | tail -n 1)
                echo "       ✅ Completed. $transferred"
            else
                echo "       ❌ Failed. See $current_output_dir/transfer.log"
            fi
            
        done
    fi
done

echo ""
echo "Batch Transfer Testing Completed."