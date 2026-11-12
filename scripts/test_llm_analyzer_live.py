
"""
Run the LLM analyzer against the real Groq API.

Usage:
    python scripts/test_llm_analyzer_live.py [PROJECT_DIR]

Without PROJECT_DIR a small sample Express project is analyzed.
Requires GROQ_API_KEY and GROQ_MODEL in .env.
"""

import json
import sys
import tempfile
from pathlib import Path

# Add project root to Python path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.core.logging import configure_logging
from app.services.framework_detector import analyze_dependencies
from app.services.language_detector import detect_languages
from app.services.llm_analyzer.analyzer import llm_analyzer_node
from app.services.project_scanner.extractor import extract_file_contents
from app.services.project_scanner.scanner import scan_project
from app.services.static_analyzer import analyze_static_project


SAMPLE_PROJECT = {
    "package.json": """
{
    "name": "test-api",
    "engines": {"node": ">=20"},
    "scripts": {
        "start": "node src/server.js",
        "dev": "nodemon src/server.js"
    },
    "dependencies": {
        "express": "^4.18.0",
        "mongoose": "^8.0.0",
        "dotenv": "^16.0.0"
    },
    "devDependencies": {
        "nodemon": "^3.0.0"
    }
}
""",
    "src/server.js": """
const express = require('express');
const mongoose = require('mongoose');
require('dotenv').config();

const app = express();
const PORT = process.env.PORT || 3000;

mongoose.connect(process.env.MONGO_URI);

app.get('/', (req, res) => {
    res.send('Hello World');
});

app.listen(PORT, () => {
    console.log(`Server running on ${PORT}`);
});
""",
}


def build_state(project_root: Path) -> dict:
    """Run the deterministic stages to produce analyzer input."""

    selected_files = scan_project(project_root)
    extractor_output = extract_file_contents(project_root, selected_files)
    language_output = detect_languages(extractor_output)
    framework_output = analyze_dependencies(extractor_output)
    static_output = analyze_static_project(
        extractor_output,
        framework_output,
    )

    return {
        "project_name": project_root.name,
        "file_contents": extractor_output["contents"],
        "language_analysis": language_output,
        "framework_analysis": framework_output,
        "static_analysis": static_output,
    }


def main():

    configure_logging("INFO")

    if len(sys.argv) > 1:
        state = build_state(Path(sys.argv[1]).resolve())

    else:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "test-api"

            for relative_path, content in SAMPLE_PROJECT.items():
                file_path = root / relative_path
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_text(content, encoding="utf-8")

            state = build_state(root)

    result = llm_analyzer_node(state)

    print("\n========== PROJECT UNDERSTANDING ==========\n")

    print(json.dumps(result, indent=4))

    if result.get("errors"):
        sys.exit(1)


if __name__ == "__main__":
    main()
