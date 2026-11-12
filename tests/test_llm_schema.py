
import pytest
from pydantic import ValidationError

from app.services.llm_analyzer.schema import ProjectAnalysis


def valid_payload(**overrides) -> dict:

    payload = {
        "project_name": "orders-api",
        "project_summary": "REST API for orders",
        "project_type": "api",
        "runtime": {
            "language": "Python",
            "runtime": "CPython",
            "version": None,
        },
        "execution": {
            "entrypoint": "app/main.py",
            "start_command": "uvicorn app.main:app --host 0.0.0.0",
            "start_command_source": "inferred",
            "port": 8000,
            "port_source": "source_code",
        },
        "dependencies": {
            "production": ["fastapi", "uvicorn"],
            "development": ["pytest"],
        },
        "external_services": [
            {
                "name": "PostgreSQL",
                "service_type": "database",
                "source": "configuration",
            }
        ],
        "environment_variables": [
            {"name": "DATABASE_URL", "is_secret": True, "required": True}
        ],
        "build_requirements": {"build_required": False},
        "deployment_requirements": {"expose_ports": [8000]},
    }

    payload.update(overrides)

    return payload


def test_valid_payload_is_accepted():

    analysis = ProjectAnalysis.model_validate(valid_payload())

    assert analysis.execution.port == 8000
    assert analysis.execution.start_command_source == "inferred"
    assert analysis.external_services[0].service_type == "database"
    assert analysis.environment_variables[0].is_secret is True


def test_missing_required_fields_are_rejected():

    payload = valid_payload()
    del payload["runtime"]

    with pytest.raises(ValidationError):
        ProjectAnalysis.model_validate(payload)


@pytest.mark.parametrize("port", [0, 70000, -1])
def test_invalid_port_is_rejected(port):

    payload = valid_payload()
    payload["execution"]["port"] = port

    with pytest.raises(ValidationError):
        ProjectAnalysis.model_validate(payload)


def test_invalid_exposed_port_is_rejected():

    payload = valid_payload(
        deployment_requirements={"expose_ports": [8000, 99999]}
    )

    with pytest.raises(ValidationError):
        ProjectAnalysis.model_validate(payload)


def test_invalid_source_label_is_rejected():

    payload = valid_payload()
    payload["execution"]["port_source"] = "guess"

    with pytest.raises(ValidationError):
        ProjectAnalysis.model_validate(payload)


def test_invalid_environment_variable_name_is_rejected():

    payload = valid_payload(
        environment_variables=[{"name": "DATABASE URL; rm -rf /"}]
    )

    with pytest.raises(ValidationError):
        ProjectAnalysis.model_validate(payload)


def test_plain_string_environment_variables_are_accepted():

    analysis = ProjectAnalysis.model_validate(
        valid_payload(environment_variables=["PORT", "PORT", "DEBUG"])
    )

    names = [variable.name for variable in analysis.environment_variables]

    assert names == ["PORT", "DEBUG"]


def test_null_collections_become_empty_lists():

    payload = valid_payload(
        external_services=None,
        environment_variables=None,
        uncertainties=None,
        missing_information=None,
    )
    payload["dependencies"] = {"production": None, "development": None}
    payload["deployment_requirements"] = {"expose_ports": None}

    analysis = ProjectAnalysis.model_validate(payload)

    assert analysis.external_services == []
    assert analysis.environment_variables == []
    assert analysis.uncertainties == []
    assert analysis.dependencies.production == []
    assert analysis.deployment_requirements.expose_ports == []


def test_null_source_becomes_unknown():

    payload = valid_payload()
    payload["execution"]["port_source"] = None

    analysis = ProjectAnalysis.model_validate(payload)

    assert analysis.execution.port_source == "unknown"


def test_string_lists_are_cleaned_and_deduplicated():

    payload = valid_payload(uncertainties=[" port ", "port", ""])
    payload["dependencies"]["production"] = ["fastapi", " fastapi", ""]
    payload["deployment_requirements"] = {"expose_ports": [8000, 8000]}

    analysis = ProjectAnalysis.model_validate(payload)

    assert analysis.uncertainties == ["port"]
    assert analysis.dependencies.production == ["fastapi"]
    assert analysis.deployment_requirements.expose_ports == [8000]


def test_numeric_string_port_is_coerced():

    payload = valid_payload()
    payload["execution"]["port"] = "3000"

    analysis = ProjectAnalysis.model_validate(payload)

    assert analysis.execution.port == 3000
