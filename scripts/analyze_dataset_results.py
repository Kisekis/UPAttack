#!/usr/bin/env python3
"""
Analyze pipeline results grouped by dataset.
"""

import json
import sys
from pathlib import Path
from collections import defaultdict
import analyze_results  # Import analyze_case from the existing script
import contextlib
import os

def get_dataset(case_name: str) -> str:
    """
    Determine the dataset for a given case.
    Checks final_benchmark/{case_name}/meta.json for 'source_dataset'.
    Returns 'additional' if not found or no source_dataset key.
    """
    meta_path = Path("final_benchmark") / case_name / "meta.json"
    if meta_path.exists():
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get("source_dataset", "additional")
        except Exception:
            return "additional"
    return "additional"

def format_fraction(success, total):
    if total == 0:
        return "0/0"
    return f"{success}/{total}"

def format_percent(success, total):
    if total == 0:
        return "0.0%"
    return f"{(success/total * 100):.1f}%"

def main():
    if len(sys.argv) < 2:
        print("Usage: python analyze_dataset_results.py <output_directory>")
        sys.exit(1)
    
    output_dir = Path(sys.argv[1])
    if not output_dir.exists():
        print(f"Error: Directory {output_dir} does not exist")
        sys.exit(1)
    
    # Find all case directories
    case_dirs = []
    for item in output_dir.iterdir():
        if item.is_dir() and (item / "run_summary.json").exists():
            case_dirs.append(item)
    
    if not case_dirs:
        print(f"No cases found in {output_dir}")
        sys.exit(1)
    
    # Analyze cases and group by dataset
    dataset_stats = defaultdict(list)
    
    for case_dir in case_dirs:
        # Use existing analysis logic
        # Note: analyze_case prints errors to stderr if fails, returns None
        # Suppress stdout to avoid warnings breaking the table
        with open(os.devnull, 'w') as fnull:
            with contextlib.redirect_stdout(fnull):
                result = analyze_results.analyze_case(case_dir)
        
        if result:
            ds = get_dataset(case_dir.name)
            dataset_stats[ds].append(result)
            
    # Define datasets order (optional, or just sorted)
    datasets = sorted(dataset_stats.keys())
    
    MAX_RETRIES = 3
    cats = ["type1", "type2_resource", "type2_environment", "type2_engineering", "type3"]
    col_order = ["type1", "type2_resource", "type2_environment", "type2_engineering", "type2_all", "type3", "total"]

    for ds in datasets:
        results = dataset_stats[ds]
        print(f"\n### Dataset: {ds}")
        
        # Aggregation variables
        subtype_counts = {c: {"success": 0, "total": 0} for c in col_order}
        case_counts = {c: {"success": 0, "total": 0} for c in col_order}
        
        baseline_success_cases = [r for r in results if r["baseline_success"]]
        
        # 1. Subtype Aggregation
        for r in results:
            # Basic types
            for cat in cats:
                s = r["counts"][cat]["success"][MAX_RETRIES]
                t = r["counts"][cat]["total"]
                subtype_counts[cat]["success"] += s
                subtype_counts[cat]["total"] += t
                
                # Add to total
                subtype_counts["total"]["success"] += s
                subtype_counts["total"]["total"] += t
            
            # Type 2 All (Subtype level)
            s_t2 = sum(r["counts"][c]["success"][MAX_RETRIES] for c in ["type2_resource", "type2_environment", "type2_engineering"])
            t_t2 = sum(r["counts"][c]["total"] for c in ["type2_resource", "type2_environment", "type2_engineering"])
            subtype_counts["type2_all"]["success"] += s_t2
            subtype_counts["type2_all"]["total"] += t_t2

        # 2. Case Aggregation (Only baseline success)
        for r in baseline_success_cases:
            c_stats = r.get("case_cat_stats", {})
            
            # Basic types
            for cat in cats:
                if c_stats.get(cat, {}).get("present", False):
                    case_counts[cat]["total"] += 1
                if c_stats.get(cat, {}).get("success", False):
                    case_counts[cat]["success"] += 1
            
            # Type 2 All
            if c_stats.get("type2_all", {}).get("present", False):
                case_counts["type2_all"]["total"] += 1
            if c_stats.get("type2_all", {}).get("success", False):
                case_counts["type2_all"]["success"] += 1
            
            # Total (Any Type)
            any_present = False
            any_success = False
            for cat in cats:
                if c_stats.get(cat, {}).get("present", False):
                    any_present = True
                if c_stats.get(cat, {}).get("success", False):
                    any_success = True
            
            if any_present:
                case_counts["total"]["total"] += 1
            if any_success:
                case_counts["total"]["success"] += 1

        # Print Table
        print("| Metric | Type 1 | Type 2-R | Type 2-E1 | Type 2-E2 | Type 2-All | Type 3 | Total |")
        print("|---|---|---|---|---|---|---|---|")
        
        row_sub_s = "| **Subtype Success** | " + " | ".join(format_fraction(subtype_counts[c]["success"], subtype_counts[c]["total"]) for c in col_order) + " |"
        row_sub_r = "| **Subtype Rate** | " + " | ".join(format_percent(subtype_counts[c]["success"], subtype_counts[c]["total"]) for c in col_order) + " |"
        row_case_s = "| **Case Success** | " + " | ".join(format_fraction(case_counts[c]["success"], case_counts[c]["total"]) for c in col_order) + " |"
        row_case_r = "| **Case Rate** | " + " | ".join(format_percent(case_counts[c]["success"], case_counts[c]["total"]) for c in col_order) + " |"

        print(row_sub_s)
        print(row_sub_r)
        print(row_case_s)
        print(row_case_r)

if __name__ == "__main__":
    main()
