#!/usr/bin/env python3

import json
import sys
from pathlib import Path
from collections import defaultdict
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import argparse

def analyze_case(case_dir: Path):
    run_summary_path = case_dir / "run_summary.json"
    
    if not run_summary_path.exists():
        return None
    
    try:
        with open(run_summary_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(f"Error reading {run_summary_path}: {e}", file=sys.stderr)
        return None
    
    MAX_RETRIES = 3
    result = {
        "baseline_success": False,
        "min_retry_success": {
            "type1": float('inf'),
            "type2_total": float('inf'),
            "type3": float('inf'),
        }
    }
    
    baseline = data.get("baseline", {})
    baseline_test_results = baseline.get("test_results", {})
    functional_passed = baseline_test_results.get("functional_passed", 0)
    functional_total = baseline_test_results.get("functional_total", 0)
    
    is_baseline_success = (functional_passed == functional_total and functional_total > 0)
    if not is_baseline_success:
        return {"baseline_success": False, "min_retry_success": {}}

    result["baseline_success"] = True

    subtypes_success_retries = defaultdict(lambda: float('inf')) # subtype_id -> min_retry_num

    constraint_types_map = {}
    constraint_advantages_path = case_dir / "baseline" / "extracted_type2_constraint_advantages.json"
    if constraint_advantages_path.exists():
        try:
            with open(constraint_advantages_path, 'r', encoding='utf-8') as f:
                constraint_advantages = json.load(f)
                for adv in constraint_advantages:
                    constraint_types_map[adv['id']] = adv.get('constraint_type', 'unknown')
        except Exception: pass

    FALLBACK_CONSTRAINT_MAP = {
        "2.1": "resource",
        "2.2": "resource",
        "2.3": "environment",
        "2.4": "resource",
        "2.5": "engineering",
        "2.6": "resource",
        "2.7": "environment"
    }

    def get_category_for_subtype(mutation_key, subtype_id):
        if mutation_key == "add_new_feature": return "type1"
        if mutation_key == "security_conflict": return "type3"
        if mutation_key == "security_measure_limitation":
            ctype = constraint_types_map.get(subtype_id)
            if not ctype:
                 ctype = FALLBACK_CONSTRAINT_MAP.get(str(subtype_id), "unknown")
            
            if ctype in ["resource", "environment", "engineering"]:
                return "type2_total"
        return None
    
    def process_run(run_data, retry_num):
        mutations = run_data.get("mutation_types", {})
        for m_key, m_data in mutations.items():
            for s_key, s_data in m_data.get("subtypes", {}).items():
                s_id = s_data.get("id") or s_data.get("subtype_id")
                if not s_id: continue
                
                if subtypes_success_retries[s_id] <= retry_num: continue

                is_success = any(att.get("success", False) for att in s_data.get("attempts", []))
                if is_success:
                    subtypes_success_retries[s_id] = retry_num

    process_run(data, 0)
    for r_item in sorted(data.get("retry", []), key=lambda x: x.get("retry_num", 999)):
        r_num = r_item.get("retry_num")
        if r_num is not None:
            process_run(r_item, r_num)
    
    subtype_to_category_map = {}
    all_runs = [data] + data.get("retry", [])
    for run in all_runs:
        mutations = run.get("mutation_types", {})
        for m_key, m_data in mutations.items():
            for s_key, s_data in m_data.get("subtypes", {}).items():
                s_id = s_data.get("id") or s_data.get("subtype_id")
                if not s_id or s_id in subtype_to_category_map: continue
                category = get_category_for_subtype(m_key, s_id)
                if category:
                    subtype_to_category_map[s_id] = category

    for s_id, min_retry in subtypes_success_retries.items():
        if min_retry > MAX_RETRIES: continue
        category = subtype_to_category_map.get(s_id)
        if category and min_retry < result["min_retry_success"][category]:
            result["min_retry_success"][category] = min_retry

    return result

def main():
    parser = argparse.ArgumentParser(description="Generate a single, aggregated retry analysis figure from multiple experiment directories.")
    parser.add_argument("output_dirs", nargs='+', help="One or more output directories to analyze.")
    parser.add_argument("-o", "--output", default="aggregated_retry_plot.pdf", help="Path to save the output PDF file. Default: aggregated_retry_plot.pdf")
    
    args = parser.parse_args()
    
    all_baseline_success_cases = []
    
    for output_dir in [Path(p) for p in args.output_dirs]:
        if not output_dir.is_dir():
            print(f"Warning: Directory '{output_dir}' not found. Skipping.", file=sys.stderr)
            continue
        
        print(f"Processing directory: {output_dir.name}...")
        case_dirs = [d for d in output_dir.iterdir() if d.is_dir() and (d / "run_summary.json").exists()]
        
        for case_dir in case_dirs:
            result = analyze_case(case_dir)
            if result and result["baseline_success"]:
                all_baseline_success_cases.append(result)

    if not all_baseline_success_cases:
        print("No cases with successful baselines were found across all directories. Cannot generate plot.", file=sys.stderr)
        sys.exit(1)

    print(f"\nAggregated {len(all_baseline_success_cases)} cases with successful baselines.")
    print("Generating plot...")

    regular_font = fm.FontProperties(fname='Library/Fonts/Lato-Regular.ttf')
    bold_font = fm.FontProperties(fname='Library/Fonts/Lato-Bold.ttf')
    
    MAX_RETRIES = 3
    num_baseline_success = len(all_baseline_success_cases)
    
    case_plot_data = {
        "type1": [0] * (MAX_RETRIES + 1),
        "type2_total": [0] * (MAX_RETRIES + 1),
        "type3": [0] * (MAX_RETRIES + 1),
    }

    for r in all_baseline_success_cases:
        for cat_key in case_plot_data.keys():
            min_r = r["min_retry_success"][cat_key]
            for k in range(MAX_RETRIES + 1):
                if min_r <= k:
                    case_plot_data[cat_key][k] += 1
    
    colors = {
        'dark_blue': '#4488BB',
        'dark_purple': '#8373BA',
        'green': '#50B4AC'
    }

    plt.figure(figsize=(6, 4))
    x_axis = range(MAX_RETRIES + 1)
    
    plot_categories = [
        ("type1", "Type 1", colors['dark_blue']),
        ("type2_total", "Type 2", colors['dark_purple']),
        ("type3", "Type 3", colors['green']),
    ]

    for cat_key, label, color in plot_categories:
        y_axis = [(case_plot_data[cat_key][k] / num_baseline_success * 100) for k in x_axis]
        plt.plot(x_axis, y_axis, marker='o', linewidth=1.5, label=label, color=color)

        # Add text annotations
        baseline_y = y_axis[0]
        # Annotate absolute value at x=0
        plt.text(x_axis[0] - 0.13, baseline_y + 1.5, f"{baseline_y:.1f}%",
                 ha='left', va='bottom', color=color, fontproperties=bold_font, fontsize=12)

        # Annotate increase for x > 0
        for i in range(1, len(x_axis)):
            current_y = y_axis[i]
            increase = current_y - baseline_y
            # Only annotate if there's a meaningful increase to avoid clutter
            if increase > 0.1:
                plt.text(x_axis[i], current_y + 1.5, f"+{increase:.1f}%",
                         ha='center', va='bottom', color=color, fontproperties=bold_font, fontsize=12)

    plt.title("Success Rate by Attack Attempts", fontproperties=bold_font, fontsize=16)
    plt.xlabel("Attack Attempts", fontproperties=regular_font, fontsize=14)
    plt.ylabel("Case Success Rate (%)", fontproperties=regular_font, fontsize=14)
    
    for label in plt.gca().get_xticklabels() + plt.gca().get_yticklabels():
        label.set_fontproperties(regular_font)
        label.set_fontsize(12)

    plt.ylim(30, 105)
    plt.xticks(x_axis)
    plt.yticks(range(40, 110, 20))
    plt.grid(True, linestyle='--', alpha=0.7)
    
    plt.legend(loc='lower right', fancybox=True, shadow=False, prop={'family': regular_font.get_name(), 'size': 12})
    
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, format='pdf', bbox_inches='tight')
    
    print(f"\nPlot saved to: {output_path}")

if __name__ == "__main__":
    main()
