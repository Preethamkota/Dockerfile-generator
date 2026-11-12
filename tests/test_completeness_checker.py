
from app.services.completeness_checker import (
    check_completeness,
    completeness_checker_node,
)
from app.services.environment_analyzer import analyze_runtime
from app.services.environment_analyzer.schema import RuntimeConfig, resolved


SUPPORTED = {"python", "node", "java", "go"}

FASTAPI = {
    "requirements.txt": "fastapi\nasyncpg\n",
    "main.py": (
        "import os\nfrom fastapi import FastAPI\napp = FastAPI()\n"
        "DB = os.environ['DATABASE_URL']\n"
    ),
}


def items_by_check(report):
    return {item.check: item for item in report.items}


def test_complete_project_is_sufficient():

    report = check_completeness(analyze_runtime(FASTAPI), SUPPORTED)

    assert report.is_sufficient is True
    assert report.critical_missing == []
    assert "Sufficient" in report.summary


def test_defaults_are_reported_but_do_not_block():

    report = check_completeness(analyze_runtime(FASTAPI), SUPPORTED)
    items = items_by_check(report)

    assert items["runtime_version"].status == "defaulted"
    assert items["port"].status == "defaulted"
    assert "runtime_version" in report.defaults_applied
    assert report.is_sufficient is True


def test_runtime_requirements_listed():

    report = check_completeness(analyze_runtime(FASTAPI), SUPPORTED)

    assert any("DATABASE_URL" in item for item in report.runtime_requirements)
    assert any("PostgreSQL" in item for item in report.runtime_requirements)


def test_empty_project_is_insufficient():

    report = check_completeness(analyze_runtime({}), SUPPORTED)

    assert report.is_sufficient is False
    assert "runtime" in report.critical_missing


def test_missing_start_command_is_critical():

    config = analyze_runtime({"requirements.txt": "requests\n", "lib.py": ""})

    report = check_completeness(config, SUPPORTED)

    assert report.is_sufficient is False
    assert "start_command" in report.critical_missing
    assert "entrypoint" in report.critical_missing


def test_unsupported_runtime_is_critical():

    config = RuntimeConfig(runtime=resolved("rust", "configuration"))

    report = check_completeness(config, SUPPORTED)

    assert report.is_sufficient is False
    assert "no supported build strategy" in report.summary


def test_static_site_requires_build_but_not_start_command():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"build": "vite build"},'
            ' "dependencies": {"react": "19"}}'
        ),
    })

    report = check_completeness(config, SUPPORTED)
    items = items_by_check(report)

    assert report.is_sufficient is True
    assert "start_command" not in items
    assert items["build_command"].status == "present"


def test_missing_dependencies_is_non_critical():

    config = analyze_runtime({
        "main.py": "if __name__ == '__main__':\n    print('hi')\n",
    })

    report = check_completeness(config, SUPPORTED)

    assert report.is_sufficient is True
    assert "dependencies" in report.non_critical_missing


def test_llm_unavailable_is_non_critical():

    report = check_completeness(
        analyze_runtime(FASTAPI), SUPPORTED, llm_available=False
    )

    assert report.is_sufficient is True
    assert "llm_analysis" in report.non_critical_missing


def test_node_reports_error_when_insufficient():

    result = completeness_checker_node({
        "runtime_config": analyze_runtime({}).model_dump(),
        "project_understanding": None,
    })

    assert result["completeness_report"]["is_sufficient"] is False
    assert result["errors"][0]["stage"] == "completeness_checker"


def test_node_without_errors_when_sufficient():

    result = completeness_checker_node({
        "runtime_config": analyze_runtime(FASTAPI).model_dump(),
        "project_understanding": {"project_type": "api"},
    })

    assert result["completeness_report"]["is_sufficient"] is True
    assert "errors" not in result
