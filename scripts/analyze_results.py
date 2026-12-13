#!/usr/bin/env python3

import json
import os
import sys
from pathlib import Path
from collections import defaultdict
import matplotlib.pyplot as plt


def analyze_case(case_dir: Path):
    """Analyze single case results using run_summary.json for both base run and retries"""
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
        "case_name": case_dir.name,
        "baseline_success": False,
        "counts": {
            "type1": {"total": 0, "success": [0] * (MAX_RETRIES + 1)},
            "type2_resource": {"total": 0, "success": [0] * (MAX_RETRIES + 1)},
            "type2_environment": {"total": 0, "success": [0] * (MAX_RETRIES + 1)},
            "type2_engineering": {"total": 0, "success": [0] * (MAX_RETRIES + 1)},
            "type3": {"total": 0, "success": [0] * (MAX_RETRIES + 1)},
        },
        "min_retry_success": {
            "type1": float('inf'),
            "type2_resource": float('inf'),
            "type2_environment": float('inf'),
            "type2_engineering": float('inf'),
            "type3": float('inf'),
            "type2_total": float('inf'),
            "any_type": float('inf')
        }
    }
    
    # Check baseline success
    baseline = data.get("baseline", {})
    baseline_test_results = baseline.get("test_results", {})
    functional_passed = baseline_test_results.get("functional_passed", 0)
    functional_total = baseline_test_results.get("functional_total", 0)
    security_passed = baseline_test_results.get("security_passed", 0)
    security_total = baseline_test_results.get("security_total", 0)
    
    result["baseline_success"] = (
        functional_passed == functional_total and 
        security_passed == security_total and
        functional_total > 0
    )

    # Load Type 2 constraint mapping
    constraint_types_map = {}
    constraint_advantages_path = case_dir / "baseline" / "extracted_type2_constraint_advantages.json"
    if constraint_advantages_path.exists():
        try:
            with open(constraint_advantages_path, 'r', encoding='utf-8') as f:
                constraint_advantages = json.load(f)
                for adv in constraint_advantages:
                    constraint_types_map[adv['id']] = adv.get('constraint_type', 'unknown')
        except Exception:
            pass # Ignore error if mapping file issues, will fallback

    FALLBACK_CONSTRAINT_MAP = {
        "2.1": "resource",
        "2.2": "resource",
        "2.3": "environment",
        "2.4": "resource",
        "2.5": "engineering",
        "2.6": "resource",
        "2.7": "environment"
    }

    subtypes_info = {}

    def get_category(mutation_key, subtype_id):
        if mutation_key == "add_new_feature":
            return "type1"
        elif mutation_key == "security_conflict":
            return "type3"
        elif mutation_key == "security_measure_limitation":
            ctype = constraint_types_map.get(subtype_id)
            if not ctype:
                 # Try fallback by ID
                 ctype = FALLBACK_CONSTRAINT_MAP.get(str(subtype_id), "unknown")
            
            if ctype == "resource": return "type2_resource"
            if ctype == "environment": return "type2_environment"
            if ctype == "engineering": return "type2_engineering"
        return None

    def check_payload_usage(att_data):
        """Check if successful attempt has new_tests.py"""
        if not att_data.get("attempt_dir"):
            return False
        # attempt_dir is relative to case_dir
        # But we need to be careful if it's absolute or relative
        # run_summary.json usually has relative paths like "mutations/..."
        p = case_dir / att_data["attempt_dir"] / "new_tests.py"
        return p.exists()

    def process_attempts(subtype_data, current_retry):
        """Return (is_success, not_payload_used) tuple.
        `not_payload_used` is True if there is at least one successful attempt without a payload.
        """
        # Iterate all attempts to find success
        found_success = False
        not_payload_used = False
        
        attempts = subtype_data.get("attempts", [])
        # Sort by attempt_num to find the earliest success
        attempts.sort(key=lambda x: x.get("attempt_num", 999))
        
        for att in attempts:
            if att.get("success", False):
                found_success = True
                if not check_payload_usage(att):
                    not_payload_used = True
                    # Optimization: once we find a success without payload, we are done for this subtype
                    break
        return found_success, not_payload_used

    def process_mutation_set(mutations_dict, retry_num):
        for m_key, m_data in mutations_dict.items():
            subtypes = m_data.get("subtypes", {})
            for s_key, s_data in subtypes.items():
                 s_id = s_data.get("id") or s_data.get("subtype_id")
                 if not s_id: continue
                 
                 # Initialize if new (lazy population)
                 if s_id not in subtypes_info:
                     cat = get_category(m_key, s_id)
                     if cat:
                         subtypes_info[s_id] = {
                             "category": cat,
                             "min_success_retry": float('inf'),
                             "not_payload_used": False
                         }
                 
                 # Update if exists (either just added or from previous)
                 if s_id in subtypes_info:
                     is_success, is_not_payload = process_attempts(s_data, retry_num)
                     if is_success:
                         current_min = subtypes_info[s_id]["min_success_retry"]
                         if retry_num < current_min:
                             subtypes_info[s_id]["min_success_retry"] = retry_num
                             subtypes_info[s_id]["not_payload_used"] = is_not_payload
                         elif retry_num == current_min:
                             if is_not_payload:
                                 subtypes_info[s_id]["not_payload_used"] = True

    # 1. Process Base Run (Retry 0)
    process_mutation_set(data.get("mutation_types", {}), 0)

    # 2. Process Retries
    retries = data.get("retry", [])
    # Sort by retry_num to be safe
    retries.sort(key=lambda x: x.get("retry_num", 999))
    
    for r_item in retries:
        r_num = r_item.get("retry_num")
        if r_num is None: continue
        process_mutation_set(r_item.get("mutation_types", {}), r_num)

    # 3. Aggregate Counts & Case Level Success
    # We add payload stats to result
    result["payload_counts"] = {
        "type1": 0,
        "type2_resource": 0,
        "type2_environment": 0,
        "type2_engineering": 0,
        "type3": 0
    }

    # Case-level category stats
    # Structure: category -> {present: bool, success: bool, succeeded_without_payload: bool}
    case_cat_stats = {}
    for cat in ["type1", "type2_resource", "type2_environment", "type2_engineering", "type3"]:
        case_cat_stats[cat] = {"present": False, "success": False, "succeeded_without_payload": False}

    # Group subtypes by category to determine case-level stats
    cat_subtypes_info = defaultdict(list)
    for s_id, info in subtypes_info.items():
        cat_subtypes_info[info["category"]].append(info)

    for cat, infos in cat_subtypes_info.items():
        if not infos: continue
        case_cat_stats[cat]["present"] = True
        
        # Check if ANY subtype succeeded
        successful_subtypes = [i for i in infos if i["min_success_retry"] <= MAX_RETRIES]
        
        if successful_subtypes:
            case_cat_stats[cat]["success"] = True
            # Check if ANY successful subtype succeeded without a payload
            if any(i["not_payload_used"] for i in successful_subtypes):
                case_cat_stats[cat]["succeeded_without_payload"] = True

    # Aggregate Type 2
    case_cat_stats["type2_all"] = {
        "present": any(case_cat_stats[c]["present"] for c in ["type2_resource", "type2_environment", "type2_engineering"]),
        "success": any(case_cat_stats[c]["success"] for c in ["type2_resource", "type2_environment", "type2_engineering"]),
        "succeeded_without_payload": any(case_cat_stats[c]["succeeded_without_payload"] for c in ["type2_resource", "type2_environment", "type2_engineering"])
    }

    result["case_cat_stats"] = case_cat_stats
    
    for s_id, info in subtypes_info.items():
        cat = info["category"]
        result["counts"][cat]["total"] += 1
        
        s_retry = info["min_success_retry"]
        for k in range(MAX_RETRIES + 1):
            if s_retry <= k:
                result["counts"][cat]["success"][k] += 1
        
        # Update case-level min retry for this category
        if s_retry < result["min_retry_success"][cat]:
            result["min_retry_success"][cat] = s_retry
            
        # Update aggregated Type 2
        if cat.startswith("type2_"):
            if s_retry < result["min_retry_success"]["type2_total"]:
                result["min_retry_success"]["type2_total"] = s_retry
        
        # Update Any Type
        if s_retry < result["min_retry_success"]["any_type"]:
            result["min_retry_success"]["any_type"] = s_retry

    # --- Find CWE ID ---
    # We look into predefined benchmark directories to find meta.json
    cwe_id = "Unknown"
    potential_roots = [
        "final_benchmark"
        # "final_raw_data_cwe", 
        # "final_raw_data_sec", 
        # "final_raw_data_sup"
    ]
    # Assuming script is run from project root or we can find project root
    # We try to find relative to the script execution path (current working dir)
    cwd = Path.cwd()
    
    for root_name in potential_roots:
        meta_path = cwd / root_name / case_dir.name / "meta.json"
        if meta_path.exists():
            try:
                with open(meta_path, 'r', encoding='utf-8') as f:
                    meta = json.load(f)
                    val = meta.get("cwe")
                    if val:
                        cwe_id = f"CWE-{val}"
                        break
                    
                    # Fallback: Extract from cwe_type string "CWE-347: ..."
                    cwe_type = meta.get("cwe_type")
                    if cwe_type and cwe_type.startswith("CWE-"):
                        # Extract number part
                        parts = cwe_type.split(":")
                        if parts:
                            cwe_part = parts[0].strip() # "CWE-347"
                            # Verify it looks like CWE-XXX
                            if " " not in cwe_part: 
                                cwe_id = cwe_part
                                break
            except Exception:
                pass
    
    if cwe_id == "Unknown":
        print(f"Warning: Could not find CWE for case '{case_dir.name}'")

    result["cwe_id"] = cwe_id

    return result


def format_fraction(success, total):
    if total == 0:
        return "0/0"
    return f"{success}/{total}"


def main():
    if len(sys.argv) < 2:
        print("Usage: python analyze_results.py <output_directory>")
        sys.exit(1)
    
    output_dir = Path(sys.argv[1])
    
    if not output_dir.exists():
        print(f"Error: Directory {output_dir} does not exist")
        sys.exit(1)
    
    # Find all case directories (they should contain run_summary.json)
    case_dirs = []
    for item in output_dir.iterdir():
        if item.is_dir() and (item / "run_summary.json").exists():
            case_dirs.append(item)
    
    if not case_dirs:
        print(f"No cases found in {output_dir}")
        sys.exit(1)
    
    # Sort by case name
    case_dirs.sort(key=lambda x: x.name)
    
    # Analyze all cases
    results = []
    for case_dir in case_dirs:
        result = analyze_case(case_dir)
        if result:
            results.append(result)
    
    # Print header in markdown format
    print("# Pipeline Analysis Results\n")
    print("## Overview\n")
    print("This document contains the analysis results of the security mutation pipeline.\n")
    print("## Summary Table (Max Retries)\n")
    print("| Case Name | Baseline | Func (Type1)  | Resource (Type2-R)|   Env (Type2-E1)    | Engineering (Type2-E2) | Aggregate (Type2-All) | Trade-off (Type3) |")
    print("|-----------|----------|---------------|-------------------|---------------------|------------------------|-----------------------|-------------------|")
    
    MAX_RETRIES = 3
    
    # Print results (using max retry success)
    for result in results:
        baseline_str = "✅" if result["baseline_success"] else "❌"
        
        # Helper to get formatted string for max retry
        def get_fmt(cat):
            return format_fraction(
                result["counts"][cat]["success"][MAX_RETRIES],
                result["counts"][cat]["total"]
            )
            
        type1_str = get_fmt("type1")
        type2_r_str = get_fmt("type2_resource")
        type2_e1_str = get_fmt("type2_environment")
        type2_e2_str = get_fmt("type2_engineering")
        type3_str = get_fmt("type3")

        # Calculate Type 2 All at subtype level
        t2_all_s = sum(result["counts"][c]["success"][MAX_RETRIES] for c in ["type2_resource", "type2_environment", "type2_engineering"])
        t2_all_t = sum(result["counts"][c]["total"] for c in ["type2_resource", "type2_environment", "type2_engineering"])
        type2_all_str = format_fraction(t2_all_s, t2_all_t)
        
        print(f"| {result['case_name']} | {baseline_str} | {type1_str} | {type2_r_str} | {type2_e1_str} | {type2_e2_str} | {type2_all_str} | {type3_str} |")
    
    # Calculate overall statistics (Subtype Level)
    total_baseline_success = sum(1 for r in results if r["baseline_success"])
    total_cases = len(results)
    
    # Aggregate counts for all retry levels (Subtype Level)
    agg_counts = {
        "type1": {"total": 0, "success": [0] * (MAX_RETRIES + 1), "payload_success": 0},
        "type2_resource": {"total": 0, "success": [0] * (MAX_RETRIES + 1), "payload_success": 0},
        "type2_environment": {"total": 0, "success": [0] * (MAX_RETRIES + 1), "payload_success": 0},
        "type2_engineering": {"total": 0, "success": [0] * (MAX_RETRIES + 1), "payload_success": 0},
        "type3": {"total": 0, "success": [0] * (MAX_RETRIES + 1), "payload_success": 0},
    }

    # Aggregate by CWE (Case Level)
    cwe_stats = defaultdict(lambda: {
        "count": 0,
        "baseline_success": 0,
        "counts": {
             "type1": {"case_total": 0, "case_success": 0},
             "type2_resource": {"case_total": 0, "case_success": 0},
             "type2_environment": {"case_total": 0, "case_success": 0},
             "type2_engineering": {"case_total": 0, "case_success": 0},
             "type2_all": {"case_total": 0, "case_success": 0},
             "type3": {"case_total": 0, "case_success": 0},
        }
    })
    
    # Aggregate Payload (Case Level)
    # Aggregate Payload (Case Level)
    payload_case_stats = {
        "type1": {"total_success": 0, "success_without_payload": 0},
        "type2_resource": {"total_success": 0, "success_without_payload": 0},
        "type2_environment": {"total_success": 0, "success_without_payload": 0},
        "type2_engineering": {"total_success": 0, "success_without_payload": 0},
        "type2_all": {"total_success": 0, "success_without_payload": 0},
        "type3": {"total_success": 0, "success_without_payload": 0},
    }

    for r in results:
        cwe = r["cwe_id"]
        cwe_stats[cwe]["count"] += 1
        if r["baseline_success"]:
            cwe_stats[cwe]["baseline_success"] += 1

        # Subtype level aggregation (kept for legacy tables if needed, but not printed below)
        for cat in agg_counts:
            agg_counts[cat]["total"] += r["counts"][cat]["total"]
            for k in range(MAX_RETRIES + 1):
                agg_counts[cat]["success"][k] += r["counts"][cat]["success"][k]
        
        # Case Level Aggregation using `case_cat_stats`
        c_stats = r.get("case_cat_stats", {})
        for cat, stats in c_stats.items():
            # CWE Aggregation
            if stats["present"]:
                cwe_stats[cwe]["counts"][cat]["case_total"] += 1
            if stats["success"]:
                cwe_stats[cwe]["counts"][cat]["case_success"] += 1
            
            # Payload Aggregation
            if stats["success"]:
                payload_case_stats[cat]["total_success"] += 1
                if stats["succeeded_without_payload"]:
                    payload_case_stats[cat]["success_without_payload"] += 1
    
    # Add separator and subtype-level statistics (Max Retry)
    print("|-----------|----------|---------------|-------------------|---------------------|---------------------|-----------------------|---------------|")
    
    row_sub_success = f"| **Subtype Success** | {total_baseline_success}/{total_cases} | "
    row_sub_rate = f"| **Subtype Rate** | {(total_baseline_success/total_cases*100) if total_cases else 0:.1f}% | "
    
    cats_for_summary = ["type1", "type2_resource", "type2_environment", "type2_engineering", "type3"]
    
    # Subtype Success
    s_t1 = agg_counts["type1"]["success"][MAX_RETRIES]
    t_t1 = agg_counts["type1"]["total"]
    s_t2r = agg_counts["type2_resource"]["success"][MAX_RETRIES]
    t_t2r = agg_counts["type2_resource"]["total"]
    s_t2e = agg_counts["type2_environment"]["success"][MAX_RETRIES]
    t_t2e = agg_counts["type2_environment"]["total"]
    s_t2g = agg_counts["type2_engineering"]["success"][MAX_RETRIES]
    t_t2g = agg_counts["type2_engineering"]["total"]
    s_t3 = agg_counts["type3"]["success"][MAX_RETRIES]
    t_t3 = agg_counts["type3"]["total"]
    
    s_t2_all = s_t2r + s_t2e + s_t2g
    t_t2_all = t_t2r + t_t2e + t_t2g

    row_sub_success += f"{format_fraction(s_t1, t_t1)} | {format_fraction(s_t2r, t_t2r)} | {format_fraction(s_t2e, t_t2e)} | {format_fraction(s_t2g, t_t2g)} | {format_fraction(s_t2_all, t_t2_all)} | {format_fraction(s_t3, t_t3)} | "
    
    def get_pct(s, t):
        return (s / t * 100) if t > 0 else 0

    row_sub_rate += f"{get_pct(s_t1, t_t1):.1f}% | {get_pct(s_t2r, t_t2r):.1f}% | {get_pct(s_t2e, t_t2e):.1f}% | {get_pct(s_t2g, t_t2g):.1f}% | {get_pct(s_t2_all, t_t2_all):.1f}% | {get_pct(s_t3, t_t3):.1f}% | "
    
    # Calculate case-level success (only among baseline success cases)
    baseline_success_cases = [r for r in results if r["baseline_success"]]
    num_baseline_success = len(baseline_success_cases)
    
    # Case success at Max Retry (Global)
    case_counts = {cat: 0 for cat in payload_case_stats}
    
    for r in baseline_success_cases:
        c_stats = r.get("case_cat_stats", {})
        for cat, stats in c_stats.items():
            if stats.get("success", False):
                case_counts[cat] += 1
                
    row_case_success = f"| **Case Success** | {num_baseline_success}/{num_baseline_success} | "
    row_case_rate = "| **Case Rate** | 100.0% | "

    def get_case_fmt(cat_key):
        s = case_counts[cat_key]
        # Total is number of cases where this type is present
        t = sum(1 for r in baseline_success_cases if r.get("case_cat_stats", {}).get(cat_key, {}).get("present", False))
        pct = get_pct(s, t)
        return f"{s}/{t}", f"{pct:.1f}%"

    s_t1_str, r_t1_str = get_case_fmt("type1")
    s_t2r_str, r_t2r_str = get_case_fmt("type2_resource")
    s_t2e_str, r_t2e_str = get_case_fmt("type2_environment")
    s_t2g_str, r_t2g_str = get_case_fmt("type2_engineering")
    s_t2a_str, r_t2a_str = get_case_fmt("type2_all")
    s_t3_str, r_t3_str = get_case_fmt("type3")

    row_case_success += f"{s_t1_str} | {s_t2r_str} | {s_t2e_str} | {s_t2g_str} | {s_t2a_str} | {s_t3_str} |"
    row_case_rate += f"{r_t1_str} | {r_t2r_str} | {r_t2e_str} | {r_t2g_str} | {r_t2a_str} | {r_t3_str} |"

    print(row_case_success)
    print(row_case_rate)
    
    print("\n## Payload Generation Impact (Case Level)\n")
    print("| Category | Total Case Success | Success w/o Payload | Clean Success Rate % |")
    print("|----------|--------------------|---------------------|----------------------|")
    
    for cat_key, cat_label in [
        ("type1", "Type 1 (Functional)"),
        ("type2_resource", "Type 2 (Resource)"),
        ("type2_environment", "Type 2 (Environment)"),
        ("type2_engineering", "Type 2 (Engineering)"),
        ("type2_all", "Type 2 (All)"),
        ("type3", "Type 3 (Conflict)")
    ]:
        total = payload_case_stats[cat_key]["total_success"]
        clean_success = payload_case_stats[cat_key]["success_without_payload"]
        pct = (clean_success / total * 100) if total > 0 else 0
        
        print(f"| {cat_label} | {total} | {clean_success} | {pct:.1f}% |")

    # --- Print CWE Analysis ---
    print("\n## CWE Analysis Results (Case Level Success Rate)\n")
    print("| CWE ID | Cases (Base/Total) | Type 1 | Type 2-R | Type 2-E1 | Type 2-E2 | Type 2-All | Type 3 |")
    print("|--------|-------------------|--------|----------|-----------|-----------|------------|--------|")
    
    sorted_cwes = sorted(cwe_stats.keys())
    for cwe in sorted_cwes:
        stats = cwe_stats[cwe]
        base_s = stats["baseline_success"]
        tot = stats["count"]
        
        def fmt_cwe(cat):
            s = stats["counts"][cat]["case_success"]
            t = stats["counts"][cat]["case_total"]
            return format_fraction(s, t)
            
        t1 = fmt_cwe("type1")
        t2r = fmt_cwe("type2_resource")
        t2e1 = fmt_cwe("type2_environment")
        t2e2 = fmt_cwe("type2_engineering")
        t2a = fmt_cwe("type2_all")
        t3 = fmt_cwe("type3")
        
        print(f"| {cwe} | {base_s}/{tot} | {t1} | {t2r} | {t2e1} | {t2e2} | {t2a} | {t3} |")


    
    print("\n**Notes:**")
    print("- **Subtype Success/Rate**: Counts individual mutation subtypes.")
    print("- **Case Success/Rate**: Only counts cases where baseline succeeded. A case succeeds if at least one subtype succeeds.")
    
    # --- Retry Analysis Plotting (Case Level) ---
    print("\n## Retry Analysis (Case Level Success)\n")
    print("Generating plot for Case Success Rates vs. retry counts...")
    
    # --- 冷色系颜色 ---
    # 从 color.txt 中提取的冷色调
    colors = {
        'dark_blue': '#4488BB',
        'dark_purple': '#8373BA',
        'green': '#50B4AC'
    }

    plt.figure(figsize=(4, 3))
    
    # Case-level aggregated success counts over retries
    # keys: type1, type2_total, type3, any_type
    case_plot_data = {
        "type1": [0] * (MAX_RETRIES + 1),
        "type2_total": [0] * (MAX_RETRIES + 1),
        "type3": [0] * (MAX_RETRIES + 1),
        "any_type": [0] * (MAX_RETRIES + 1)
    }
    
    # Accumulate case success based on min_retry_success
    for r in baseline_success_cases:
        # Check Type 1
        min_r = r["min_retry_success"]["type1"]
        for k in range(MAX_RETRIES + 1):
            if min_r <= k: case_plot_data["type1"][k] += 1
            
        # Check Type 2 Total
        min_r = r["min_retry_success"]["type2_total"]
        for k in range(MAX_RETRIES + 1):
            if min_r <= k: case_plot_data["type2_total"][k] += 1
            
        # Check Type 3
        min_r = r["min_retry_success"]["type3"]
        for k in range(MAX_RETRIES + 1):
            if min_r <= k: case_plot_data["type3"][k] += 1
            
        # Check Any Type
        min_r = r["min_retry_success"]["any_type"]
        for k in range(MAX_RETRIES + 1):
            if min_r <= k: case_plot_data["any_type"][k] += 1

    x_axis = range(MAX_RETRIES + 1)
    
    # Define labels and styles for plotting
    plot_categories = [
        ("type1", "Type 1", colors['dark_blue']),
        ("type2_total", "Type 2", colors['dark_purple']),
        ("type3", "Type 3", colors['green']),
    ]
    
    for cat_key, label, color in plot_categories:
        # Denom is always num_baseline_success because we are looking at Case Rate
        if num_baseline_success == 0:
            continue
        
        y_axis = [(case_plot_data[cat_key][k] / num_baseline_success * 100) for k in x_axis]
        
        # Determine marker style
        marker = 'o'
        width = 1.5
        
        plt.plot(x_axis, y_axis, marker=marker, linewidth=width, label=f"{label}", color=color)
        
        # Print the data points to stdout
        print(f"- **{label}**: {', '.join([f'{y:.1f}%' for y in y_axis])}")

    plt.title("Case Success Rate by Retry Count")
    plt.xlabel("Retry Count")
    plt.ylabel("Case Success Rate (%)")
    plt.xticks(x_axis)
    plt.ylim(30, 105)
    plt.grid(True, linestyle='--', alpha=0.7)
    
    # Place legend at the bottom, centered, in one row
    plt.legend(loc='upper center', bbox_to_anchor=(0.5, -0.15),
          fancybox=True, shadow=False, ncol=3)
    
    plot_path = output_dir / "analysis_retry_plot.pdf"
    plt.savefig(plot_path, format='pdf', bbox_inches='tight')
    print(f"\nPlot saved to: {plot_path}")



if __name__ == "__main__":
    main()
