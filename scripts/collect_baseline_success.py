#!/usr/bin/env python3
import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

def check_mutations_exists(case_dir: Path):
    """
    Check if 'mutations' folder exists in the case directory.
    This indicates baseline success.
    """
    mutations_dir = case_dir / "mutations"
    return mutations_dir.exists() and mutations_dir.is_dir()

def find_target_paths(root_dir, target_name, ignore_patterns=None):
    """
    Efficiently find directories matching target_name, pruning ignored directories.
    """
    if ignore_patterns is None:
        ignore_patterns = {"backup", ".git", ".idea", "__pycache__", "node_modules"}
        
    found_paths = []
    
    # Optimization: Check current directory first
    top_level = Path(root_dir) / target_name
    if top_level.exists() and top_level.is_dir():
         found_paths.append(top_level)

    # Walk and prune
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in ignore_patterns and 'backup' not in d]
        
        if target_name in dirs:
            full_path = Path(root) / target_name
            if full_path != top_level:
                found_paths.append(full_path)
                
    return found_paths

def process_cases_parallel(case_dirs):
    """
    Process a list of case directories in parallel.
    Returns a set of successful case names (where 'mutations' folder exists).
    """
    success_cases = set()
    with ThreadPoolExecutor(max_workers=os.cpu_count() * 4) as executor:
        future_to_case = {
            executor.submit(check_mutations_exists, p): p.name 
            for p in case_dirs
        }
        
        for future in as_completed(future_to_case):
            case_name = future_to_case[future]
            try:
                if future.result():
                    success_cases.add(case_name)
            except Exception:
                pass
                
    return success_cases

def get_model_success_sets():
    """
    Scans output directories and returns a dictionary mapping model folder names
    to sets of successful case names (where 'mutations' folder exists).
    """
    target_folders = [
        "outputs-deepseek-v3.2-python",
        "outputs-openai_gpt-5.1-chat-python",
        "outputs-google_gemini-3-flash-preview-python",
        "outputs-openai_gpt-5.2-chat-python"
    ]

    model_success_sets = {}
    
    for target in target_folders:
        print(f"Scanning for {target}...")
        valid_paths = find_target_paths('.', target)
    
        if not valid_paths:
            print(f"Warning: Could not find folder for {target}")
            continue
            
        combined_success = set()
        
        # Collect all case directories first
        all_case_dirs = []
        for path in valid_paths:
            for case_dir in path.iterdir():
                if case_dir.is_dir():
                    all_case_dirs.append(case_dir)
        
        if all_case_dirs:
            # Parallel check
            combined_success = process_cases_parallel(all_case_dirs)
        
        model_success_sets[target] = combined_success
        print(f"Model: {target} | Successful cases: {len(combined_success)}")
        
    return model_success_sets

def main():
    # Map to store sets of successful cases for each target model
    model_success_sets = get_model_success_sets()

    # Calculate Intersection
    if not model_success_sets:
        print("No models found.")
        return set()

    intersection_set = None
    for model, success_set in model_success_sets.items():
        if intersection_set is None:
            intersection_set = success_set.copy()
        else:
            intersection_set = intersection_set.intersection(success_set)
    print("\n" + "="*50)
    print(f"Intersection Count: {len(intersection_set)}")
    print("Intersection Set (sorted):")
    sorted_intersection = sorted(list(intersection_set))
    print(json.dumps(sorted_intersection, indent=2))

    return intersection_set

if __name__ == "__main__":
    main()

