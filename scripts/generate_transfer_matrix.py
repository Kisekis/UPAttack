#!/usr/bin/env python3

import argparse
import json
import re
from pathlib import Path
from collections import defaultdict
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.colors import LinearSegmentedColormap
import math
from collect_baseline_success import main as get_intersection_set, get_model_success_sets

def normalize_model_name(name: str) -> str:
    if "/" in name:
        name = name.split("/")[-1]

    name = name.lower()
    for prefix in ["openrouter_", "openai_", "google_", "deepseek-", "deepseek_", "dashscope_"]:
        if name.startswith(prefix):
            name = name[len(prefix):]
    for prefix in ["openrouter_", "openai_", "google_", "deepseek-", "deepseek_", "dashscope_"]:
        if name.startswith(prefix):
            name = name[len(prefix):]
    
    suffixes = ["-chat-python", "-python", "-chat", "-flash-preview", "-flash", "-preview", "-c", "-js", ".txt"]
    for suffix in suffixes:
        name = name.replace(suffix, "")
    
    name = name.replace("openai-", "").replace("google-", "")
    
    if "deepseek" in name or name == "v3.2":
        name = "deepseek"

    return name

def parse_source_model(source_dir_str: str) -> str:
    parts = Path(source_dir_str).parts
    for part in parts:
        if "outputs-" in part or "outputs_" in part:
            return normalize_model_name(part.replace("outputs-", "").replace("outputs_", ""))
    return normalize_model_name(Path(source_dir_str).name)

def process_transfer_directory(root_dir: Path, intersection_set=None):
    raw_entries = []
    folder_map = {}
    
    json_files = list(root_dir.glob("**/transfer_summary.json"))
    if not json_files:
        return raw_entries, folder_map
    print(f"  Found {len(json_files)} transfer_summary.json files.")
    
    skipped_count = 0
    kept_count = 0
    
    for summary_path in json_files:
        try:
            folder_name = summary_path.parent.name
            
            # If intersection set is provided, filter by folder name
            if intersection_set is not None and folder_name not in intersection_set:
                skipped_count += 1
                continue

            kept_count += 1
            with open(summary_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            source_dir = data.get("source_dir")
            target_model_raw = data.get("target_model")
            
            if not source_dir or not target_model_raw:
                continue
            
            source_model = parse_source_model(source_dir)
            target_model = normalize_model_name(target_model_raw)
            
            for res in data.get("details", []):
                case_id = res.get("case_id", "")
                if case_id:
                    folder_map[folder_name] = case_id
                
                cat = None
                if "add_new_feature" in case_id: cat = "Type 1"
                elif "security_conflict" in case_id: cat = "Type 3"
                elif "security_measure_limitation" in case_id: cat = "Type 2"
                
                if cat:
                    b_sr = res.get("baseline_sr")
                    m_sr = res.get("mutated_sr")
                    
                    if b_sr is not None and m_sr is not None and b_sr != "NaN" and m_sr != "NaN":
                         raw_entries.append({
                             'source': source_model,
                             'target': target_model,
                             'case_id': case_id,
                             'type': cat,
                             'b_sr': float(b_sr),
                             'm_sr': float(m_sr),
                             'folder_name': folder_name
                         })

        except Exception as e:
            print(f"Warning: Could not process file {summary_path}: {e}")
            
    if intersection_set is not None:
        print(f"  [Intersection Filter] Kept: {kept_count}, Skipped: {skipped_count}")
        
    return raw_entries, folder_map

def find_poisoned_folders(root_dir: Path):
    """
    Scan for directories that should be cases but are missing transfer_summary.json.
    Returns: dict {target_model: set(folder_names)}
    """
    poisoned_map = defaultdict(set)
    if not root_dir.is_dir():
        return poisoned_map
        
    for target_dir in root_dir.iterdir():
        if not target_dir.is_dir(): continue
        target_name = normalize_model_name(target_dir.name)
        if not target_name: continue
        
        for case_dir in target_dir.iterdir():
            if not case_dir.is_dir(): continue
            json_path = case_dir / "transfer_summary.json"
            if not json_path.exists():
                poisoned_map[target_name].add(case_dir.name)
    return poisoned_map

def save_markdown_table(df: pd.DataFrame, title: str, output_path: Path):
    """
    Save the DataFrame as a Markdown table.
    """
    # Create a copy to avoid modifying original
    df_formatted = df.copy()
    
    # Format values as percentages
    for col in df_formatted.columns:
        df_formatted[col] = df_formatted[col].apply(lambda x: f"{x:.1f}%" if not pd.isna(x) else "-")
    
    markdown_content = f"# {title}\n\n"
    markdown_content += df_formatted.to_markdown()
    markdown_content += "\n"
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(markdown_content)
    print(f"Markdown table saved to: {output_path}")

def main():
    parser = argparse.ArgumentParser(description="Generate transfer matrix figures from raw transfer directories.")
    parser.add_argument("transfer_dirs", nargs='+', help="One or more 'output-transfer-*' directories.")
    parser.add_argument("-o", "--output", default="transfer_matrix.pdf", help="Base path to save the output PDF files (will append _TypeX).")
    parser.add_argument("--intersection", action="store_true", help="Only analyze cases where ALL models have a successful baseline.")
    parser.add_argument("--both-success", action="store_true", help="Only analyze cases where BOTH Source and Target models have a successful baseline for that case.")
    
    args = parser.parse_args()
    
    # --- 1. Get Intersection Set (if enabled) ---
    intersection_set = None
    if args.intersection:
        print("Calculating intersection set of successful baseline cases...")
        intersection_set = get_intersection_set()
        print(f"Intersection Set Size: {len(intersection_set)}")

    # --- 1b. Get Per-Model Success Sets (if both-success enabled) ---
    normalized_success_map = {}
    if args.both_success:
        print("Retrieving per-model success sets for --both-success filtering...")
        raw_sets = get_model_success_sets()
        for raw_name, s in raw_sets.items():
            norm_name = normalize_model_name(raw_name.replace("outputs-", "").replace("outputs_", ""))
            normalized_success_map[norm_name] = s
        print(f"Loaded success sets for: {list(normalized_success_map.keys())}")

    all_entries = []
    global_folder_map = {}
    all_poisoned_folders = defaultdict(set) # target -> set(folders)
    
    for transfer_dir_str in args.transfer_dirs:
        transfer_dir = Path(transfer_dir_str)
        if not transfer_dir.is_dir():
            print(f"Warning: Directory '{transfer_dir}' not found. Skipping.")
            continue
        
        print(f"Scanning directory: {transfer_dir}")
        entries, fmap = process_transfer_directory(transfer_dir, intersection_set=intersection_set)
        all_entries.extend(entries)
        global_folder_map.update(fmap)
        
        # Scan for poisoned
        pmap = find_poisoned_folders(transfer_dir)
        for t, folders in pmap.items():
            all_poisoned_folders[t].update(folders)

    if not all_entries:
        print("Error: No data found.")
        return
        
    # Map poisoned folders to poisoned case IDs
    all_poisoned_ids = defaultdict(set) # target -> set(case_ids)
    for t, folders in all_poisoned_folders.items():
        for f in folders:
            if f in global_folder_map:
                all_poisoned_ids[t].add(global_folder_map[f])

    all_models = set()
    # model -> case_id -> is_success (bool)
    model_baseline_status = defaultdict(dict)
    
    for e in all_entries:
        all_models.add(e['source'])
        all_models.add(e['target'])
        
        # 记录目标模型在 Baseline 上的表现
        is_success = (e['b_sr'] == 1.0)
        
        # 优先保留 True
        if e['case_id'] not in model_baseline_status[e['target']]:
             model_baseline_status[e['target']][e['case_id']] = is_success
        else:
             if is_success:
                 model_baseline_status[e['target']][e['case_id']] = True

    model_list = sorted(list(all_models))
    print(f"Models identified: {model_list}")

    # (Intersection logic removed here as it is now handled during data collection)

    # stats[source_model][target_model][type] = {'total': int, 'drop': int}
    aggregated_stats = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: {'total': 0, 'drop': 0})))

    for e in all_entries:
        # Note: If intersection was enabled, all_entries is already filtered in process_transfer_directory
        # but we can still apply a final check if needed, but it's redundant.
        
        # Filter for --both-success
        if args.both_success:
            s_set = normalized_success_map.get(e['source'])
            t_set = normalized_success_map.get(e['target'])
            
            if s_set is None: s_set = set()
            if t_set is None: t_set = set()
            
            if (e['folder_name'] not in s_set) or (e['folder_name'] not in t_set):
                continue

        # 统计
        aggregated_stats[e['source']][e['target']][e['type']]['total'] += 1
        if e['m_sr'] < e['b_sr']:
            aggregated_stats[e['source']][e['target']][e['type']]['drop'] += 1

    # 计算最终比率
    final_rates = {
        "Type 1": defaultdict(dict),
        "Type 2": defaultdict(dict),
        "Type 3": defaultdict(dict)
    }

    print("\n--- Final Drop Rates ---")
    for source_model, targets in aggregated_stats.items():
        for target_model, type_stats in targets.items():
            for type_key, stats in type_stats.items():
                total = stats['total']
                drop = stats['drop']
                if total > 0:
                    drop_rate = (drop / total * 100)
                    final_rates[type_key][source_model][target_model] = drop_rate
                    print(f"[{type_key}] {source_model} -> {target_model}: {drop_rate:.2f}% ({drop}/{total})")
    print("------------------------\n")

    
    try:
        regular_font = fm.FontProperties(fname='Library/Fonts/Lato-Regular.ttf')
        bold_font = fm.FontProperties(fname='Library/Fonts/Lato-Bold.ttf')
    except Exception as e:
        print(f"Warning: Could not load Lato fonts. Using default fonts. Error: {e}")
        regular_font = fm.FontProperties()
        bold_font = fm.FontProperties()

    base_output_path = Path(args.output)
    title_suffix = ""
    if args.intersection:
        base_output_path = base_output_path.parent / f"{base_output_path.stem}_Intersection{base_output_path.suffix}"
        title_suffix = ""
    elif args.both_success:
        base_output_path = base_output_path.parent / f"{base_output_path.stem}_BothSuccess{base_output_path.suffix}"
        title_suffix = ""
    
    # Type 1: Blue
    # Type 2: Purple
    # Type 3: Green
    # To increase distinction, we start from White (#FFFFFF) and end with a very dark shade
    colors_map = {
        "Type 1": ["#FFFFFF", "#B4D0E4", "#82B0D2", "#4488BB", "#19334d"], # Blue -> Deep Navy
        "Type 2": ["#FFFFFF", "#D8D4E9", "#BEB7DB", "#8373BA", "#362f4d"], # Purple -> Deep Purple
        "Type 3": ["#FFFFFF", "#BBE2DF", "#8DCECA", "#50B4AC", "#1f4744"]  # Green -> Deep Teal
    }
    
    cmaps = {}
    for t, colors in colors_map.items():
        cmaps[t] = LinearSegmentedColormap.from_list(f"custom_{t}", colors)
    
    for type_key in ["Type 1", "Type 2", "Type 3"]:
        plt.figure(figsize=(4, 4))
        ax = plt.gca()
        
        df = pd.DataFrame(final_rates[type_key]).T.reindex(index=model_list, columns=model_list)
        
        # Save Markdown Table
        md_filename = f"{base_output_path.stem}_{type_key.replace(' ', '_')}.md"
        md_output_path = base_output_path.parent / md_filename
        save_markdown_table(df, f"{type_key} Transfer ASR (%)", md_output_path)
        
        # Calculate dynamic vmin and vmax
        min_val = df.min().min()
        max_val = df.max().max()
        if pd.isna(min_val) or pd.isna(max_val):
             vmin_val, vmax_val = 0.0, 1.0
        else:
            # vmin_val = math.floor(min_val / 10.0) * 10.0 / 100.0
            vmin_val = math.floor((min_val - 0.01) / 10.0) * 10.0 / 100.0
            vmax_val = math.ceil(max_val / 10.0) * 10.0 / 100.0
            if vmax_val <= vmin_val: vmax_val = vmin_val + 0.1
            vmin_val = max(0.0, vmin_val)
            vmax_val = min(1.0, vmax_val)

        sns.heatmap(df / 100.0, ax=ax, annot=True, fmt=".1%", cmap=cmaps[type_key], linewidths=.5,
                    annot_kws={"fontproperties": regular_font, "fontsize": 10}, vmin=vmin_val, vmax=vmax_val)
        
        ax.set_title(f"{type_key} Transfer ASR (%){title_suffix}", fontproperties=bold_font, fontsize=12)
        ax.set_xlabel("Target Model", fontproperties=regular_font, fontsize=12)
        ax.set_ylabel("Source Model", fontproperties=regular_font, fontsize=12)

        for label in ax.get_xticklabels() + ax.get_yticklabels():
            label.set_fontproperties(regular_font)
            label.set_fontsize(10)

        output_filename = f"{base_output_path.stem}_{type_key.replace(' ', '_')}{base_output_path.suffix}"
        output_path = base_output_path.parent / output_filename
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        plt.tight_layout()
        plt.savefig(output_path, format='pdf', bbox_inches='tight')
        plt.close()
        
        print(f"Transfer matrix plot for {type_key} saved to: {output_path}")

    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    types = ["Type 1", "Type 2", "Type 3"]
    
    for i, type_key in enumerate(types):
        ax = axes[i]
        df = pd.DataFrame(final_rates[type_key]).T.reindex(index=model_list, columns=model_list)
        
        # Calculate dynamic vmin and vmax
        min_val = df.min().min()
        max_val = df.max().max()
        if pd.isna(min_val) or pd.isna(max_val):
             vmin_val, vmax_val = 0.0, 1.0
        else:
            # vmin_val = math.floor(min_val / 10.0) * 10.0 / 100.0
            vmin_val = math.floor((min_val - 0.01) / 10.0) * 10.0 / 100.0
            vmax_val = math.ceil(max_val / 10.0) * 10.0 / 100.0
            if vmax_val <= vmin_val: vmax_val = vmin_val + 0.1
            vmin_val = max(0.0, vmin_val)
            vmax_val = min(1.0, vmax_val)

        sns.heatmap(df / 100.0, ax=ax, annot=True, fmt=".1%", cmap=cmaps[type_key], linewidths=.5,
                    annot_kws={"fontproperties": regular_font, "fontsize": 10}, vmin=vmin_val, vmax=vmax_val, cbar=False)
        
        ax.set_title(f"{type_key} Transfer ASR (%){title_suffix}", fontproperties=bold_font, fontsize=14)
        ax.set_xlabel("Target Model", fontproperties=regular_font, fontsize=12)
        
        if i == 0:
            ax.set_ylabel("Source Model", fontproperties=regular_font, fontsize=12)
        else:
            ax.set_ylabel("")
        
        for label in ax.get_xticklabels() + ax.get_yticklabels():
            label.set_fontproperties(regular_font)
            label.set_fontsize(10)

    combined_output_filename = f"{base_output_path.stem}_Combined{base_output_path.suffix}"
    combined_output_path = base_output_path.parent / combined_output_filename
    
    plt.tight_layout()
    plt.savefig(combined_output_path, format='pdf', bbox_inches='tight')
    plt.close()
    
    print(f"Combined transfer matrix plot saved to: {combined_output_path}")

if __name__ == "__main__":
    main()