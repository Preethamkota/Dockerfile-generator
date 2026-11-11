
from pathlib import Path

from app.services.project_scanner.scanner import scan_project

from app.services.project_scanner.extractor import extract_file_contents

from app.services.language_detector.detector import detect_languages
def test_complete_project_analysis_pipeline(tmp_path):

    # Create a sample project
    (tmp_path / "main.py").write_text(
        "print('Hello World')",
        encoding="utf-8"
    )

    (tmp_path / "requirements.txt").write_text(
        "fastapi\nuvicorn",
        encoding="utf-8"
    )

    frontend = tmp_path / "frontend"
    frontend.mkdir()

    (frontend / "App.tsx").write_text(
        "export default function App() {}",
        encoding="utf-8"
    )

    (frontend / "package.json").write_text(
        '{"dependencies": {"react": "^19.0.0"}}',
        encoding="utf-8"
    )

    # Create an ignored directory
    node_modules = frontend / "node_modules"
    node_modules.mkdir()

    (node_modules / "ignored.js").write_text(
        "console.log('ignored')",
        encoding="utf-8"
    )

    # Step 1: Scan project
    selected_files = scan_project(tmp_path)

    assert "main.py" in selected_files
    assert "requirements.txt" in selected_files
    assert "frontend/App.tsx" in selected_files

    # Ignored directories must not be scanned
    assert not any("node_modules" in path for path in selected_files)

    # Step 2: Extract contents
    extractor_output = extract_file_contents(
        tmp_path,
        selected_files
    )

    assert "main.py" in extractor_output["contents"]

    # Step 3: Detect languages
    result = detect_languages(extractor_output)

    assert "Python" in result["languages"]
    assert "TypeScript" in result["languages"]
    assert "JavaScript" in result["languages"]

    assert result["skipped_files"] == {}
