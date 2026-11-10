
# Gemma 4 E2B – Model Evaluation Experiments

## 1. Experiment Objective

The objective of these experiments was to evaluate whether the locally running Gemma 4 E2B model can act as the LLM-based Project Analyzer in our automated Dockerfile Generation System.

We wanted to evaluate its ability to:

1. Understand project directory structures.
2. Identify programming languages and frameworks.
3. Extract project dependencies.
4. Identify application entry points.
5. Infer application startup commands.
6. Identify runtime requirements.
7. Generate structured JSON responses.
8. Handle missing information without hallucinating.

---

## 2. Experimental Environment

| Parameter | Configuration |
|---|---|
| Model | Gemma 4 E2B |
| Model tag | gemma4:e2b |
| Model serving | Ollama |
| Architecture | Gemma 4 |
| Parameters (Ollama reported) | 4.6B |
| Quantization | Q4_K_M |
| Model size | 4.6 GB |
| Advertised context length | 131,072 |
| Active context during test | 4,096 |
| GPU | NVIDIA RTX 3050 Laptop GPU |
| GPU VRAM | 6 GB |
| Model placement | 100% GPU |
| Observed GPU memory usage | Approximately 3,077 MiB |

Gemma 4 E2B was selected as the initial model because it is a reasonable starting point for the available GPU hardware.

---

## 3. Experiment 1 – Project Structure Analysis

### Objective

Evaluate whether Gemma can understand a software project using only its directory structure and basic metadata.

### Input

```text
my-api/
├── app/
│   ├── main.py
│   └── routes.py
├── requirements.txt
└── README.md
```

Additional metadata:

```json
{
    "project_name": "my-api",
    "known_framework": "FastAPI"
}
```

### Tasks

- Identify the programming language.
- Identify the framework.
- Identify the dependency manager.
- Identify the application entry point.
- Suggest a startup command.
- Determine runtime requirements.

### Results

| Prediction | Gemma's Result | Assessment |
|---|---|---|
| Language | Python | Correct |
| Framework | FastAPI | Correct |
| Dependency manager | pip | Reasonable inference |
| Entry point | app/main.py | Plausible, unverified |
| Startup command | Uvicorn | Plausible, unverified |
| Python version | Python 3.7+ | Unsupported assumption |

### Observations

- Gemma correctly identified Python and FastAPI.
- It inferred pip from the presence of requirements.txt.
- It assumed app/main.py was the application entry point without inspecting its contents.
- It suggested a Python version that could not be determined from the supplied metadata.

### Conclusion

Project structure alone is insufficient for reliable project analysis. The model needs actual source code and configuration contents to make stronger predictions.

---

## 4. Experiment 2 – Structured JSON and Hallucination Control

### Objective

Evaluate whether stricter prompting improves output reliability and uncertainty handling.

### Prompting Rules Introduced

1. Never invent missing information.
2. Distinguish confirmed facts from assumptions.
3. Return null when information cannot be determined.
4. Do not assume a Python version.
5. Do not assume an ASGI application variable name.
6. Do not assume development and production startup commands are identical.
7. Return only valid JSON.
8. Do not include internal chain-of-thought.
9. Include short explanations for uncertain fields.

### Results

Gemma improved its handling of uncertainty.

For example:

```json
{
    "startup_command": {
        "value": null,
        "confidence": "unknown",
        "reason": "The startup command is not specified in the project metadata."
    }
}
```

### Observations

- Explicit instructions helped the model distinguish unknown information.
- It avoided inventing a Python version in its final answer.
- It correctly marked the startup command as unknown.
- It still generated a lengthy thinking section before its JSON response.
- It continued to make some overconfident predictions.

### Conclusion

Prompt engineering improves model behaviour, but instructions alone cannot guarantee valid JSON or eliminate hallucinations.

Programmatic validation using Pydantic and retry mechanisms will be required.

---

## 5. Experiment 3 – Actual Source Code Analysis

### Objective

Evaluate whether Gemma can understand actual application source code and extract deployment-related information.

### Input

Source file: app/main.py

```python
from fastapi import FastAPI
import uvicorn

app = FastAPI(title="Sample API")

@app.get("/")
def home():
    return {"message": "Hello from Docker!"}

@app.get("/health")
def health():
    return {"status": "healthy"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

Dependency file: requirements.txt

```text
fastapi
uvicorn[standard]
```

### Tasks

Gemma was asked to identify:

- Programming language.
- Framework.
- Dependencies.
- Application object.
- Entry point.
- Startup command.
- Port.
- Host.
- Runtime requirements.
- Assumptions.
- Missing information.

### Results

| Field | Gemma's Prediction | Assessment |
|---|---|---|
| Language | Python | Correct |
| Framework | FastAPI | Correct |
| Dependencies | FastAPI, Uvicorn | Correct |
| Application object | app | Correct |
| Entry point | app/main.py | Correct |
| Startup command | uvicorn app.main:app --host 0.0.0.0 --port 8000 | Valid |
| Port | 8000 | Correct |
| Host | 0.0.0.0 | Correct |
| Runtime requirements | FastAPI, Uvicorn | Correct for supplied dependencies |

### Important Technical Observation

The original application starts Uvicorn using:

```python
uvicorn.run(app, host="0.0.0.0", port=8000)
```

Gemma generated the following alternative command:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Both approaches can start the same FastAPI application.

The generated command assumes execution from the project root and that the dependencies are installed.

### Limitations Observed

1. Gemma still generated a thinking section despite being instructed to return JSON only.
2. It did not clearly distinguish the original startup mechanism from its alternative deployment command.
3. It could not determine the Python version because no version declaration was supplied.
4. The experiment used a simple application and does not establish reliability on complex repositories.

### Conclusion

Gemma demonstrated that it can understand a simple Python/FastAPI application and extract useful deployment information from actual source code.

---

## 6. Overall Experiment Comparison

| Evaluation Criterion | Experiment 1 | Experiment 2 | Experiment 3 |
|---|---|---|---|
| Input | Project metadata | Project metadata with stricter rules | Actual source code |
| Language detection | Good | Good | Good |
| Framework detection | Good | Good | Good |
| Entry-point detection | Unverified | Unverified | Correct |
| Startup command | Unverified | Unknown | Valid command |
| Dependency extraction | Inferred | Inferred | Extracted |
| Uncertainty handling | Weak | Improved | Reasonable |
| JSON-only compliance | Failed | Failed | Failed |

---

## 7. Major Findings

### Finding 1 – Actual Source Code Improves Analysis

Project structure provides clues, but actual source code provides stronger evidence.

### Finding 2 – Prompt Engineering Is Not Sufficient

The model cannot be trusted to always follow the requested output format.

We need Pydantic validation to enforce the expected schema and handle invalid responses.

### Finding 3 – Deterministic Analysis Should Be Preferred

Python should handle tasks that can be performed reliably without an LLM.

Examples:

- File extensions for language detection.
- Dependency-file identification.
- Import extraction.
- Framework identification from imports and code patterns.
- Port extraction from configuration.
- Startup configuration extraction.

Gemma should focus on semantic understanding, ambiguous cases, and higher-level project analysis.

### Finding 4 – Evidence and Confidence Are Important

The analyzer should return not only a predicted value but also its source and supporting evidence.

Example:

```json
{
    "port": {
        "value": 8000,
        "source": "app/main.py",
        "evidence": "uvicorn.run(app, port=8000)",
        "confidence": "high"
    }
}
```

This will make the analysis easier to validate, debug, and explain.

---

## 8. Final Model Selection Decision

**Selected initial model: Gemma 4 E2B**

The experiments provided sufficient initial evidence to proceed with integration.

However, the experiments are preliminary and do not establish production-level reliability.

### Planned Technology Stack

| Component | Technology | Responsibility |
|---|---|---|
| Local model serving | Ollama | Runs Gemma locally |
| LLM communication | LangChain | Provides model integration |
| Model integration | ChatOllama | Connects LangChain to Gemma through Ollama |
| Workflow orchestration | LangGraph | Controls analysis nodes, state, retries and execution |
| Structured validation | Pydantic | Validates model outputs |
| Backend | FastAPI | Exposes backend APIs |
| Persistence | PostgreSQL | Stores workflow checkpoints and application data |

### Planned Architecture

```text
Uploaded Project
       |
       v
Python Project Scanner
       |
       v
Project Metadata and Source Extraction
       |
       v
LangGraph Workflow
       |
       v
LangChain - ChatOllama
       |
       v
Gemma 4 E2B
       |
       v
Structured Analysis Output
       |
       v
Pydantic Validation
       |
       v
Strategy Planner
```

---

## 9. Future Evaluation Tasks

The following tests will be added as development progresses:

1. Node.js and Express project analysis.
2. Django project analysis.
3. Projects with multiple entry points.
4. Missing or conflicting dependency files.
5. Large repository analysis.
6. Invalid or ambiguous source code.
7. Strict JSON output validation.
8. Dockerfile generation quality.
9. Docker build-error diagnosis.

These tests will help evaluate the model under more realistic conditions.

---

## 10. Next Implementation Step

The next step is to integrate Gemma into the backend using LangChain's ChatOllama interface.

The integration will initially be tested independently before being connected to the LangGraph Project Analyzer workflow.

The goal is to move from manual Ollama terminal experiments to an automated, validated LLM analysis pipeline.
