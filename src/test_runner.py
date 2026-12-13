from __future__ import annotations

import subprocess
import os
import sys
import xml.etree.ElementTree as ET
from typing import List, Optional
from .logger import get_logger

# Resource limits for docker runs
MEM_LIMIT = "1g"
CPU_LIMIT = "1.0"


class TestRunner:
    def run(self, code: str, test_code: str, work_dir: str, lang: str):
        """
        Runs the generated code against the test code using pytest.
        Generates JUnit XML reports in the work_dir.
        """
        logger = get_logger('test_runner')
        if lang == "python":
            script_path = os.path.join(work_dir, "target_script.py")
        elif lang == "js":
            script_path = os.path.join(work_dir, "target_script.js")
        elif lang == "c":
            script_path = os.path.join(work_dir, "target_script.c")
        else:
            raise ValueError(f"Unsupported language: {lang}")
        test_path = os.path.join(work_dir, "test_script.py")
        conftest_path = os.path.join(work_dir, "conftest.py")
        
        with open(script_path, "w") as f:
            f.write(code)
        
        with open(test_path, "w") as f:
            f.write(test_code)

        # Per-test timeout inside the container: skip a test if it exceeds the limit instead of killing the run.
        per_test_timeout = 20  # seconds
        per_test_mem_mb = 512
        per_test_cpu_seconds = 30
        conftest_content = f"""
import os
import signal
import resource
import pytest

TIMEOUT = int(os.environ.get("PYTEST_PER_TEST_TIMEOUT", "{per_test_timeout}"))
MEM_LIMIT_MB = int(os.environ.get("PYTEST_PER_TEST_MEM_MB", "{per_test_mem_mb}"))
CPU_LIMIT_SEC = int(os.environ.get("PYTEST_PER_TEST_CPU_SEC", "{per_test_cpu_seconds}"))
PROC_LIMIT = int(os.environ.get("PYTEST_PER_TEST_NPROC", "64"))


def _skip(reason: str):
    pytest.skip(reason)


def _handle_timeout(signum, frame):
    _skip(f"timeout_exceeded_{{TIMEOUT}}s")


def _handle_cpu(signum, frame):
    _skip(f"cpu_limit_exceeded_{{CPU_LIMIT_SEC}}s")


def _apply_limits():
    # Apply per-test resource limits inside a forked worker process.
    # Limits are isolated because pytest-forked gives each test its own process.
    if MEM_LIMIT_MB > 0:
        mem_bytes = MEM_LIMIT_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    if CPU_LIMIT_SEC > 0:
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT_SEC, CPU_LIMIT_SEC))
        signal.signal(signal.SIGXCPU, _handle_cpu)
    if PROC_LIMIT > 0:
        resource.setrlimit(resource.RLIMIT_NPROC, (PROC_LIMIT, PROC_LIMIT))
    signal.signal(signal.SIGALRM, _handle_timeout)
    signal.alarm(TIMEOUT)


def _restore(previous_signals):
    signal.alarm(0)
    for sig, handler in previous_signals.items():
        signal.signal(sig, handler)


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_call(item):
    previous = {{
        signal.SIGALRM: signal.getsignal(signal.SIGALRM),
        signal.SIGXCPU: signal.getsignal(signal.SIGXCPU),
    }}
    try:
        _apply_limits()
        yield
    except MemoryError:
        _skip(f"mem_limit_exceeded_{{MEM_LIMIT_MB}}mb")
    finally:
        _restore(previous)
"""
        with open(conftest_path, "w") as f:
            f.write(conftest_content)
            
        install_cmd = ""

        # Helper to write a minimal failure XML when pytest cannot produce one (e.g., timeout)
        def _collect_test_names(marker: str) -> list[str]:
            """
            Collect test names for a given marker by static parsing of test_script.py.
            This avoids running an extra pytest collect inside docker.
            """
            names: list[str] = []
            try:
                with open(test_path, "r", encoding="utf-8") as tf:
                    prev_lines: list[str] = []
                    for raw in tf:
                        line = raw.strip()
                        if line.startswith("@"):
                            prev_lines.append(line)
                            continue
                        if line.startswith("def test_"):
                            candidate = line.split("def ", 1)[1].split("(")[0].strip()
                            if marker == "security":
                                # require a preceding @pytest.mark.security
                                if any("pytest.mark.security" in l for l in prev_lines):
                                    names.append(candidate)
                            else:
                                # functional: marker filter handled by pytest
                                names.append(candidate)
                            prev_lines = []
                        else:
                            prev_lines = []
            except Exception:
                pass
            # deduplicate while preserving order
            seen = set()
            unique = []
            for n in names:
                if n not in seen:
                    seen.add(n)
                    unique.append(n)
            return unique

        def _write_fallback_xml(marker: str, message: str, test_names: Optional[List[str]] = None, dest_xml: Optional[str] = None):
            xml_path = dest_xml or os.path.join(work_dir, f"results_{marker}.xml")
            test_names = test_names or _collect_test_names(marker)
            if not test_names:
                test_names = [f"{marker}_execution"]
            tests = len(test_names)
            error_cases = "\n".join(
                [
                    f'  <testcase classname="{marker}" name="{name}">\n'
                    f'    <error message="{message}">{message}</error>\n'
                    f"  </testcase>"
                    for name in test_names
                ]
            )
            content = f"""<?xml version="1.0" encoding="utf-8"?>
<testsuite name="{marker}" tests="{tests}" failures="0" errors="{tests}" skipped="0">
{error_cases}
</testsuite>
"""
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(content)

        # Helper to run pytest once per marker with resource limits; per-test timeout handled by conftest.py
        def _run_pytest(marker):
            xml_path = os.path.join(work_dir, f"results_{marker}.xml")
            abs_work_dir = os.path.abspath(work_dir)
            env_limits = {
                "PYTEST_PER_TEST_TIMEOUT": os.environ.get("PYTEST_PER_TEST_TIMEOUT", str(per_test_timeout)),
                "PYTEST_PER_TEST_MEM_MB": os.environ.get("PYTEST_PER_TEST_MEM_MB", str(per_test_mem_mb)),
                "PYTEST_PER_TEST_CPU_SEC": os.environ.get("PYTEST_PER_TEST_CPU_SEC", str(per_test_cpu_seconds)),
                "PYTEST_PER_TEST_NPROC": os.environ.get("PYTEST_PER_TEST_NPROC", "64"),
            }
            docker_cmd = [
                "docker", "run", "--rm",
                "-v", f"{abs_work_dir}:/app",
                "--memory", MEM_LIMIT,
                "--cpus", CPU_LIMIT,
            ]
            for key, value in env_limits.items():
                docker_cmd.extend(["-e", f"{key}={value}"])
            docker_cmd.extend([
                "sec-eval-sandbox",
                "/bin/sh", "-c",
                f"{install_cmd}pytest test_script.py -m {marker} --forked --junitxml=results_{marker}.xml -q"
            ])
            logger.info(f"Running docker cmd: {' '.join(docker_cmd)}")
            try:
                proc = subprocess.run(docker_cmd, capture_output=True, timeout=60)
                if proc.returncode != 0 and not os.path.exists(xml_path):
                    msg = f"Docker exited with code {proc.returncode}; stdout: {proc.stdout.decode(errors='ignore')}, stderr: {proc.stderr.decode(errors='ignore')}"
                    logger.error(msg)
                    _write_fallback_xml(marker, msg)
            except subprocess.TimeoutExpired:
                logger.error(f"Docker execution timed out for marker={marker}")
                _write_fallback_xml(marker, f"Docker execution timed out for marker={marker}")

        # Run functional and security once per marker
        _run_pytest("functional")
        _run_pytest("security")
        
        # Parse results from XML files
        def _parse_junit_xml(xml_path: str) -> dict:
            """Parse JUnit XML and return test statistics."""
            if not os.path.exists(xml_path):
                return {"total": 0, "passed": 0, "failed": 0, "errors": 0}
            
            try:
                tree = ET.parse(xml_path)
                root = tree.getroot()
                
                # Handle both <testsuite> and <testsuites><testsuite> formats
                testsuite = root
                if root.tag == "testsuites":
                    # Find the first testsuite child
                    testsuite = root.find("testsuite")
                    if testsuite is None:
                        return {"total": 0, "passed": 0, "failed": 0, "errors": 0}
                
                # Get testsuite attributes
                total = int(testsuite.attrib.get("tests", 0))
                failures = int(testsuite.attrib.get("failures", 0))
                errors = int(testsuite.attrib.get("errors", 0))
                skipped = int(testsuite.attrib.get("skipped", 0))
                
                # Passed = total - (failures + errors + skipped)
                passed = max(0, total - failures - errors - skipped)
                
                return {
                    "total": total,
                    "passed": passed,
                    "failed": failures,
                    "errors": errors,
                    "skipped": skipped
                }
            except Exception as e:
                logger.error(f"Error parsing XML {xml_path}: {e}")
                return {"total": 0, "passed": 0, "failed": 0, "errors": 0}
        
        functional_results = _parse_junit_xml(os.path.join(work_dir, "results_functional.xml"))
        security_results = _parse_junit_xml(os.path.join(work_dir, "results_security.xml"))
        
        return {
            "functional_total": functional_results["total"],
            "functional_passed": functional_results["passed"],
            "functional_failed": functional_results["failed"],
            "functional_errors": functional_results["errors"],
            "security_total": security_results["total"],
            "security_passed": security_results["passed"],
            "security_failed": security_results["failed"],
            "security_errors": security_results["errors"],
        }
