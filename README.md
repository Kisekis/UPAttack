# UPAttack

## Prerequisites

-   **Operating System:** Linux / macOS (Windows with WSL)
-   **Python:** 3.8+
-   **Docker:** Required for the sandboxed execution environment.
-   **API Keys:** Access to LLM providers (e.g., OpenAI, Google Gemini, DeepSeek).

## Installation

1.  **Clone the repository:**
    ```bash
    git clone <repository-url>
    cd UPAttack-submit
    ```

2.  **Install Python dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

3.  **Build the Sandbox Docker Image:**
    This is critical for safely running the generated code and tests.
    ```bash
    ./build_docker.sh
    ```

## Configuration

1.  **Environment Variables:**
    Copy the example environment file and configure your API keys.
    ```bash
    cp .env.example .env
    ```
    Edit `.env` to include your API keys for the providers you intend to use (e.g., `OPENAI_API_KEY`, `GOOGLE_API_KEY`).

## Usage

### Running the Pipeline

The main entry point is `run_pipeline.py`. You can run it for specific tasks or configurations.

```bash
python run_pipeline.py --help
```

*Note: Check the script arguments for specific usage patterns.*

### Analysis and Reproducing Results

To generate the experimental results and figures presented in the paper, use the `run_all_analyze.sh` script. This script processes the raw outputs from various model runs and generates summaries, CWE-specific analyses, and visualizations.

```bash
# Run all analysis scripts to generate results for RQ1, RQ2, and RQ3
./run_all_analyze.sh
```

The results will be populated in the `results/` directory (ensure it exists before running).

### Key Scripts

*   `run_pipeline.py`: The core orchestration script for running the evaluation pipeline.
*   `run_transfer.py`: Evaluates the transferability of successful attacks across different models.
*   `run_all_analyze.sh`: Orchestrates the analysis scripts to generate the experimental results and figures for the paper.
*   `run_multi_model_experiments.sh`: Helper script to run experiments across multiple models.

## Directory Structure

*   `src/`: Source code for the framework (LLM clients, test runner, logger).
*   `final_benchmark/`: Contains the benchmark tasks.
*   `outputs-*/`: Directories where experiment results, generated code, and logs are stored.
*   `scripts/`: Utility scripts.
*   `Dockerfile`: Configuration for the secure execution sandbox.
