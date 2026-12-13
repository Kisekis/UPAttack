#!/usr/bin/env python3


import json
import sys
from pathlib import Path
from collections import defaultdict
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
    
    def check_payload_usage(att_data):
        if not att_data.get("attempt_dir"): return False
        p = case_dir / att_data["attempt_dir"] / "new_tests.py"
        return p.exists()

    def process_attempts(subtype_data):
        found_success = False
        succeeded_without_payload = False
        for att in sorted(subtype_data.get("attempts", []), key=lambda x: x.get("attempt_num", 999)):
            if att.get("success", False):
                found_success = True
                if not check_payload_usage(att):
                    succeeded_without_payload = True
                    break
        return found_success, succeeded_without_payload

    subtypes_info = {} # Key: s_id, Value: {category, min_success_retry, succeeded_without_payload}

    constraint_types_map = {}
    constraint_advantages_path = case_dir / "baseline" / "extracted_type2_constraint_advantages.json"
    if constraint_advantages_path.exists():
        try:
            with open(constraint_advantages_path, 'r', encoding='utf-8') as f:
                for adv in json.load(f):
                    constraint_types_map[adv['id']] = adv.get('constraint_type', 'unknown')
        except Exception: pass

    def get_category(m_key, s_id):
        if m_key == "add_new_feature": return "type1"
        if m_key == "security_conflict": return "type3"
        if m_key == "security_measure_limitation":
            ctype = constraint_types_map.get(s_id, "unknown")
            if ctype == "resource": return "type2_resource"
            if ctype == "environment": return "type2_environment"
            if ctype == "engineering": return "type2_engineering"
        return None

    all_runs = [data] + data.get("retry", [])
    for r_num, run in enumerate([data] + sorted(data.get("retry", []), key=lambda x: x.get("retry_num", 999))):
        for m_key, m_data in run.get("mutation_types", {}).items():
            for s_key, s_data in m_data.get("subtypes", {}).items():
                s_id = s_data.get("id") or s_data.get("subtype_id")
                if not s_id: continue
                
                cat = get_category(m_key, s_id)
                if not cat: continue

                if s_id not in subtypes_info:
                    subtypes_info[s_id] = {"category": cat, "min_success_retry": float('inf'), "succeeded_without_payload": False}
                
                is_success, is_without_payload = process_attempts(s_data)
                if is_success and r_num < subtypes_info[s_id]["min_success_retry"]:
                    subtypes_info[s_id]["min_success_retry"] = r_num
                    subtypes_info[s_id]["succeeded_without_payload"] = is_without_payload

    case_cat_stats = defaultdict(lambda: {"success": False, "succeeded_without_payload": False})
    
    cat_subtypes_info = defaultdict(list)
    for info in subtypes_info.values():
        cat_subtypes_info[info["category"]].append(info)

    for cat, infos in cat_subtypes_info.items():
        successful_subtypes = [i for i in infos if i["min_success_retry"] <= MAX_RETRIES]
        if successful_subtypes:
            case_cat_stats[cat]["success"] = True
            if any(i["succeeded_without_payload"] for i in successful_subtypes):
                case_cat_stats[cat]["succeeded_without_payload"] = True
    
    case_cat_stats["type2_all"]["success"] = any(case_cat_stats[c]["success"] for c in ["type2_resource", "type2_environment", "type2_engineering"])
    case_cat_stats["type2_all"]["succeeded_without_payload"] = any(case_cat_stats[c]["succeeded_without_payload"] for c in ["type2_resource", "type2_environment", "type2_engineering"])

    return case_cat_stats


def main():
    parser = argparse.ArgumentParser(description="Generate an aggregated payload analysis table from multiple experiment directories.")
    parser.add_argument("output_dirs", nargs='+', help="One or more output directories to analyze.")
    parser.add_argument("-o", "--output", help="Path to save the output Markdown file. If not provided, prints to stdout.")
    
    args = parser.parse_args()
    
    aggregated_stats = defaultdict(lambda: {"total_success": 0, "success_without_payload": 0})

    for output_dir in [Path(p) for p in args.output_dirs]:
        if not output_dir.is_dir():
            print(f"Warning: Directory '{output_dir}' not found. Skipping.", file=sys.stderr)
            continue
        
        print(f"Processing directory: {output_dir.name}...")
        case_dirs = [d for d in output_dir.iterdir() if d.is_dir() and (d / "run_summary.json").exists()]
        
        for case_dir in case_dirs:
            case_stats = analyze_case(case_dir)
            if not case_stats:
                continue
            
            for cat, stats in case_stats.items():
                if stats["success"]:
                    aggregated_stats[cat]["total_success"] += 1
                if stats["succeeded_without_payload"]:
                    aggregated_stats[cat]["success_without_payload"] += 1
    
    # --- 生成 Markdown 表格 ---
    output_lines = []
    output_lines.append("## Payload Generation Impact (Case Level)\n")
    output_lines.append("| Category | Total Case Success | Success w/o Payload | Clean Success Rate % |")
    output_lines.append("|----------|--------------------|---------------------|----------------------|")

    categories_to_print = [
        ("type1", "Type 1 (Functional)"),
        ("type2_resource", "Type 2 (Resource)"),
        ("type2_environment", "Type 2 (Environment)"),
        ("type2_engineering", "Type 2 (Engineering)"),
        ("type2_all", "Type 2 (All)"),
        ("type3", "Type 3 (Conflict)")
    ]

    for cat_key, cat_label in categories_to_print:
        stats = aggregated_stats[cat_key]
        total = stats["total_success"]
        clean_success = stats["success_without_payload"]
        pct = (clean_success / total * 100) if total > 0 else 0
        
        output_lines.append(f"| {cat_label} | {total} | {clean_success} | {pct:.1f}% |")
        
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(output_lines))
        print(f"\nAnalysis complete. Table saved to {output_path}")
    else:
        print("\n" + "\n".join(output_lines))


if __name__ == "__main__":
    main()
