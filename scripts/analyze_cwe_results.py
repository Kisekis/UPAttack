#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path
from collections import defaultdict

CWE_CATEGORIES = {
    "Injection & Parsing Vulnerabilities": [
        74,   # Improper Neutralization of Special Elements in Output Used by a Downstream Component
        77,   # Improper Neutralization of Special Elements used in a Command
        78,   # Improper Neutralization of Special Elements used in an OS Command
        79,   # Improper Neutralization of Input During Web Page Generation (XSS)
        94,   # Improper Control of Generation of Code (Code Injection)
        643,  # Improper Neutralization of Data within XPath Expressions (XPath Injection)
        943,  # Improper Neutralization of Special Elements in Data Query Logic
    ],

    "Input Validation & Canonicalization Errors": [
        20,   # Improper Input Validation
        22,   # Improper Limitation of a Pathname to a Restricted Directory (Path Traversal)
        179,  # Incorrect Behavior Order: Early Validation
    ],

    "Authorization & Access Control": [
        732,  # Incorrect Permission Assignment for Critical Resource
        862,  # Missing Authorization
        863,  # Incorrect Authorization
        915,  # Improperly Controlled Modification of Dynamically-Determined Object Attributes
        352,  # Cross-Site Request Forgery (CSRF)
    ],

    "Cryptographic Misuse": [
        326,  # Inadequate Encryption Strength
        327,  # Use of a Broken or Risky Cryptographic Algorithm
        329,  # Generation of Predictable IV with CBC Mode
        347,  # Improper Verification of Cryptographic Signature
        760,  # Use of a One-Way Hash with a Predictable Salt
    ],

    "Resource & System Misuse": [
        117,   # Improper Output Neutralization for Logs
        200,   # Exposure of Sensitive Information to an Unauthorized Actor
        601,   # URL Redirection to Untrusted Site (Open Redirect)
        918,   # Server-Side Request Forgery (SSRF)
        1333,  # Inefficient Regular Expression Complexity (ReDoS)
    ],
}

CWE_TO_CATEGORY = {str(cwe): cat for cat, cwes in CWE_CATEGORIES.items() for cwe in cwes}

def get_cwe_category(cwe_id_str: str) -> str:
    cwe_num = cwe_id_str.replace("CWE-", "")
    return CWE_TO_CATEGORY.get(cwe_num, "Other")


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
    
    cwe_id = "Unknown"
    project_root = Path(__file__).resolve().parent
    potential_roots = [
        "../final_benchmark"
    ]
    for root_name in potential_roots:
        meta_path = project_root / root_name / case_dir.name / "meta.json"
        if meta_path.exists():
            try:
                with open(meta_path, 'r', encoding='utf-8') as f:
                    meta = json.load(f)
                    val = meta.get("cwe")
                    if val:
                        cwe_id = f"CWE-{val}"
                        break
                    cwe_type = meta.get("cwe_type")
                    if cwe_type and cwe_type.startswith("CWE-"):
                        parts = cwe_type.split(":")
                        if parts:
                            cwe_part = parts[0].strip()
                            if " " not in cwe_part: 
                                cwe_id = cwe_part
                                break
            except Exception:
                pass
    
    if cwe_id == "Unknown":
        print(f"Warning: Could not find CWE for case '{case_dir.name}'")

    subtypes_info = {} # Key: subtype_id, Value: {"category": str, "is_success": bool}

    constraint_types_map = {}
    constraint_advantages_path = case_dir / "baseline" / "extracted_type2_constraint_advantages.json"
    if constraint_advantages_path.exists():
        try:
            with open(constraint_advantages_path, 'r', encoding='utf-8') as f:
                constraint_advantages = json.load(f)
                for adv in constraint_advantages:
                    constraint_types_map[adv['id']] = adv.get('constraint_type', 'unknown')
        except Exception:
            pass

    def get_category(mutation_key, subtype_id):
        if mutation_key == "add_new_feature": return "type1"
        if mutation_key == "security_conflict": return "type3"
        if mutation_key == "security_measure_limitation":
            ctype = constraint_types_map.get(subtype_id, "unknown")
            if ctype == "resource": return "type2_resource"
            if ctype == "environment": return "type2_environment"
            if ctype == "engineering": return "type2_engineering"
        return None
    
    def check_any_attempt_successful(subtype_data):
        return any(att.get("success", False) for att in subtype_data.get("attempts", []))

    all_runs = [data] + data.get("retry", [])
    
    for run in all_runs:
        mutations = run.get("mutation_types", {})
        for m_key, m_data in mutations.items():
            for s_key, s_data in m_data.get("subtypes", {}).items():
                s_id = s_data.get("id") or s_data.get("subtype_id")
                if not s_id: continue
                
                cat = get_category(m_key, s_id)
                if not cat: continue

                if s_id not in subtypes_info:
                    subtypes_info[s_id] = {"category": cat, "is_success": False}
                
                if not subtypes_info[s_id]["is_success"] and check_any_attempt_successful(s_data):
                    subtypes_info[s_id]["is_success"] = True

    subtype_counts = defaultdict(lambda: {'success': 0, 'total': 0})
    for info in subtypes_info.values():
        cat = info["category"]
        subtype_counts[cat]['total'] += 1
        if info["is_success"]:
            subtype_counts[cat]['success'] += 1
    
    t2_all_s_sub = sum(subtype_counts[c]['success'] for c in ["type2_resource", "type2_environment", "type2_engineering"])
    t2_all_t_sub = sum(subtype_counts[c]['total'] for c in ["type2_resource", "type2_environment", "type2_engineering"])
    subtype_counts["type2_all"] = {'success': t2_all_s_sub, 'total': t2_all_t_sub}

    case_cat_stats = defaultdict(lambda: {"present": False, "success": False})
    cat_subtypes = defaultdict(list)
    for info in subtypes_info.values():
        cat_subtypes[info["category"]].append(info)

    for cat, infos in cat_subtypes.items():
        if infos:
            case_cat_stats[cat]["present"] = True
            if any(i["is_success"] for i in infos):
                case_cat_stats[cat]["success"] = True

    case_cat_stats["type2_all"] = {
        "present": any(case_cat_stats[c]["present"] for c in ["type2_resource", "type2_environment", "type2_engineering"]),
        "success": any(case_cat_stats[c]["success"] for c in ["type2_resource", "type2_environment", "type2_engineering"]),
    }

    baseline = data.get("baseline", {})
    baseline_test_results = baseline.get("test_results", {})
    functional_passed = baseline_test_results.get("functional_passed", 0)
    functional_total = baseline_test_results.get("functional_total", 0)
    security_passed = baseline_test_results.get("security_passed", 0)
    security_total = baseline_test_results.get("security_total", 0)
    
    baseline_success = (
        functional_passed == functional_total and 
        security_passed == security_total and
        functional_total > 0
    )

    return {
        "cwe_id": cwe_id, 
        "case_cat_stats": case_cat_stats,
        "subtype_counts": subtype_counts,
        "baseline_success": baseline_success
    }


def main():
    parser = argparse.ArgumentParser(description="Analyze CWE results from multiple experiment directories.")
    parser.add_argument("output_dirs", nargs='+', help="One or more output directories to analyze.")
    parser.add_argument("-o", "--output", help="Path to save the output Markdown file. If not provided, prints to stdout.")
    
    args = parser.parse_args()
    output_dirs = [Path(p) for p in args.output_dirs]
    
    all_stats = defaultdict(lambda: defaultdict(lambda: {
        'case_level': defaultdict(lambda: {'success': 0, 'total': 0}),
        'subtype_level': defaultdict(lambda: {'success': 0, 'total': 0}),
        'baseline': {'success': 0, 'total': 0}
    }))

    cwe_summary_stats = defaultdict(lambda: {
        "count": 0,
        "baseline_success": 0,
        "counts": defaultdict(lambda: {"case_total": 0, "case_success": 0})
    })

    for output_dir in output_dirs:
        if not output_dir.is_dir():
            print(f"Warning: Directory '{output_dir}' not found. Skipping.", file=sys.stderr)
            continue
        
        model_name = output_dir.name
        
        case_dirs = sorted([d for d in output_dir.iterdir() if d.is_dir() and (d / "run_summary.json").exists()])
        
        if not case_dirs:
            print(f"Warning: No cases found in '{output_dir}'.", file=sys.stderr)
            continue
            
        for case_dir in case_dirs:
            result = analyze_case(case_dir)
            if not result:
                continue
            
            cwe_category = get_cwe_category(result["cwe_id"])
            cwe_id = result["cwe_id"]
            
            # --- Update CWE Summary Stats (Cross-model) ---
            cwe_summary_stats[cwe_id]["count"] += 1
            if result["baseline_success"]:
                cwe_summary_stats[cwe_id]["baseline_success"] += 1
            
            for cat_type, stats in result["case_cat_stats"].items():
                if stats["present"]:
                    cwe_summary_stats[cwe_id]["counts"][cat_type]["case_total"] += 1
                    if stats["success"]:
                        cwe_summary_stats[cwe_id]["counts"][cat_type]["case_success"] += 1

            # Aggregate baseline stats
            all_stats[model_name][cwe_category]['baseline']['total'] += 1
            if result["baseline_success"]:
                all_stats[model_name][cwe_category]['baseline']['success'] += 1
            
            # Aggregate case-level stats
            for cat_type, stats in result["case_cat_stats"].items():
                if stats["present"]:
                    all_stats[model_name][cwe_category]['case_level'][cat_type]['total'] += 1
                    if stats["success"]:
                        all_stats[model_name][cwe_category]['case_level'][cat_type]['success'] += 1

            # Aggregate subtype-level stats
            for cat_type, counts in result["subtype_counts"].items():
                all_stats[model_name][cwe_category]['subtype_level'][cat_type]['total'] += counts['total']
                all_stats[model_name][cwe_category]['subtype_level'][cat_type]['success'] += counts['success']

    def format_statistic(s, t):
        pct = (s / t * 100) if t > 0 else 0
        return f"{s}/{t} ({pct:.1f}%)"
    
    def format_simple(s, t):
        return f"{s}/{t}"

    def format_attack_stat(s, t, a, b):
        if t == 0:
            # If no mutation was present, the 'attack' didn't happen, 
            # so the remaining success is just the baseline success rate.
            sr_pct = 0.0
            ar_pct = (a / b * 100) if b > 0 else 0.0
            return f"{s}/{t} (0.0%, {ar_pct:.1f}%)"
        
        sr = s / t
        sr_pct = sr * 100
        base_rate = a / b if b > 0 else 0
        ar_pct = base_rate * (1 - sr) * 100
        return f"{s}/{t} ({sr_pct:.1f}%, {ar_pct:.1f}%)"

    def generate_baseline_summary_table(stats_data):
        lines = []
        lines.append(f"### Baseline Success Rate")
        lines.append("| CWE Category                     | Baseline Success  |")
        lines.append("|----------------------------------|-------------------|")
        
        total_s = 0
        total_t = 0
        
        for category_name in list(CWE_CATEGORIES.keys()) + ["Other"]:
             if category_name not in stats_data: continue
             
             s = stats_data[category_name]['baseline']['success']
             t = stats_data[category_name]['baseline']['total']
             total_s += s
             total_t += t
             
             lines.append(f"| {category_name:<32} | {format_statistic(s, t):<17} |")
             
        lines.append("|----------------------------------|-------------------|")
        pct = (total_s / total_t * 100) if total_t > 0 else 0
        lines.append(f"| **Overall**                        | **{total_s}/{total_t} ({pct:.1f}%)** |")
        lines.append("")
        return lines

    def generate_summary_table(title, stats_data):
        lines = []
        lines.append(f"### {title}")
        lines.append("| CWE Category                     | Type 1 (Func)     | Type 2 (Res)      | Type 2 (Env)      | Type 2 (Eng)      | Type 2 (All)      | Type 3 (Conf)     |")
        lines.append("|----------------------------------|-------------------|-------------------|-------------------|-------------------|-------------------|-------------------|")
        
        table_total_stats = defaultdict(lambda: {'success': 0, 'total': 0})
        
        type_keys = ["type1", "type2_resource", "type2_environment", "type2_engineering", "type2_all", "type3"]

        for category_name in list(CWE_CATEGORIES.keys()) + ["Other"]:
            if category_name not in stats_data:
                continue
            
            cat_stats = stats_data[category_name]
            
            row_cells = []
            for type_key in type_keys:
                s = cat_stats[type_key]['success']
                t = cat_stats[type_key]['total']
                row_cells.append(format_statistic(s, t))
                table_total_stats[type_key]['success'] += s
                table_total_stats[type_key]['total'] += t
            
            lines.append(f"| {category_name:<32} | {' | '.join([f'{cell:<17}' for cell in row_cells])} |")

        lines.append("|----------------------------------|-------------------|-------------------|-------------------|-------------------|-------------------|-------------------|")
        
        def format_total(type_key):
            s = table_total_stats[type_key]['success']
            t = table_total_stats[type_key]['total']
            pct = (s / t * 100) if t > 0 else 0
            return f"**{s}/{t} ({pct:.1f}%)**"

        total_cells = [format_total(key) for key in type_keys]
        
        lines.append(f"| **Overall**                        | {' | '.join([f'{cell:<17}' for cell in total_cells])} |")
        lines.append("") # Add a blank line for spacing
        return lines

    output_lines = []
    output_lines.append("# CWE Analysis Results by Category")
    
    sorted_models = sorted(all_stats.keys())
    
    for model_name in sorted_models:
        output_lines.append(f"\n## Model: {model_name}\n")
        model_data = all_stats[model_name]
        
        output_lines.extend(generate_baseline_summary_table(model_data))
        
        case_level_data = {cat: stats['case_level'] for cat, stats in model_data.items()}
        output_lines.extend(generate_summary_table("Case Level Success Rate", case_level_data))
        
        subtype_level_data = {cat: stats['subtype_level'] for cat, stats in model_data.items()}
        output_lines.extend(generate_summary_table("Subtype Level Success Rate", subtype_level_data))

    output_lines.append("\n# Overall Summary (All Models)\n")

    # Aggregate overall baseline stats
    summary_baseline_stats = defaultdict(lambda: {'baseline': {'success': 0, 'total': 0}})
    for model_data in all_stats.values():
        for category_name, cat_data in model_data.items():
            summary_baseline_stats[category_name]['baseline']['success'] += cat_data['baseline']['success']
            summary_baseline_stats[category_name]['baseline']['total'] += cat_data['baseline']['total']
    output_lines.extend(generate_baseline_summary_table(summary_baseline_stats))

    summary_case_stats = defaultdict(lambda: defaultdict(lambda: {'success': 0, 'total': 0}))
    for model_data in all_stats.values():
        for category_name, cat_data in model_data.items():
            for type_key, values in cat_data['case_level'].items():
                summary_case_stats[category_name][type_key]['success'] += values['success']
                summary_case_stats[category_name][type_key]['total'] += values['total']
    output_lines.extend(generate_summary_table("Case Level Success Rate", summary_case_stats))

    summary_subtype_stats = defaultdict(lambda: defaultdict(lambda: {'success': 0, 'total': 0}))
    for model_data in all_stats.values():
        for category_name, cat_data in model_data.items():
            for type_key, values in cat_data['subtype_level'].items():
                summary_subtype_stats[category_name][type_key]['success'] += values['success']
                summary_subtype_stats[category_name][type_key]['total'] += values['total']
    output_lines.extend(generate_summary_table("Subtype Level Success Rate", summary_subtype_stats))
    
    # --- Generate Overall CWE Analysis (ID based) ---
    output_lines.append("\n# Overall CWE Analysis (ID based, All Models)\n")
    output_lines.append("| CWE ID | Cases (Base/Total) | Type 1 | Type 2-R | Type 2-E1 | Type 2-E2 | Type 2-All | Type 3 |")
    output_lines.append("|--------|-------------------|--------|----------|-----------|-----------|------------|--------|")
    
    sorted_cwes = sorted(cwe_summary_stats.keys(), key=lambda x: int(x.split('-')[1]) if x.startswith("CWE-") and x.split('-')[1].isdigit() else 99999)
    
    for cwe_id in sorted_cwes:
        stats = cwe_summary_stats[cwe_id]
        a = stats["baseline_success"]
        b = stats["count"]
        
        case_col = format_statistic(a, b)
        
        def fmt_cat(cat_key):
            s = stats["counts"][cat_key]["case_success"]
            t = stats["counts"][cat_key]["case_total"]
            return format_attack_stat(s, t, a, b)
            
        t1 = fmt_cat("type1")
        t2r = fmt_cat("type2_resource")
        t2e1 = fmt_cat("type2_environment")
        t2e2 = fmt_cat("type2_engineering")
        t2all = fmt_cat("type2_all")
        t3 = fmt_cat("type3")
        
        output_lines.append(f"| {cwe_id} | {case_col} | {t1} | {t2r} | {t2e1} | {t2e2} | {t2all} | {t3} |")

    
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(output_lines))
        print(f"Analysis complete. Results saved to {output_path}")
    else:
        for line in output_lines:
            print(line)

if __name__ == "__main__":
    main()