
import pytest

from app.services.environment_analyzer import (
    analyze_runtime,
    runtime_analyzer_node,
)
from app.services.environment_analyzer.components import (
    discover_components,
    select_primary_component,
)
from app.services.environment_analyzer.env_vars import (
    detect_environment_variables,
    merge_llm_environment_variables,
)
from app.services.environment_analyzer.services import (
    detect_external_services,
    detect_system_packages,
)
from app.services.environment_analyzer.versions import (
    DEFAULT_VERSIONS,
    _pick_version,
    SUPPORTED_NODE,
    SUPPORTED_PYTHON,
    detect_runtime_version,
)


# ------------------------------------------------------------------
# Versions
# ------------------------------------------------------------------

@pytest.mark.parametrize(
    "constraint, expected",
    [
        ("3.11.4", "3.11"),
        (">=3.10", "3.13"),
        (">=3.9,<3.12", "3.11"),
        ("~3.11", "3.11"),
        ("3.14", "3.13"),
        ("3.7", "3.9"),
        ("garbage", None),
    ],
)
def test_python_version_constraints(constraint, expected):

    assert _pick_version(constraint, SUPPORTED_PYTHON) == expected


@pytest.mark.parametrize(
    "constraint, expected",
    [
        ("20.x", "20"),
        (">=18 <21", "20"),
        ("^20.1.0", "20"),
        ("v22", "22"),
        ("lts/*", None),
    ],
)
def test_node_version_constraints(constraint, expected):

    assert _pick_version(constraint, SUPPORTED_NODE) == expected


def test_python_version_sources_in_priority_order():

    files = {
        ".python-version": "3.10\n",
        "pyproject.toml": '[project]\nrequires-python = ">=3.12"\n',
    }

    result = detect_runtime_version("python", files, ".")

    assert result.value == "3.10"
    assert result.source == "configuration"
    assert ".python-version" in result.evidence


def test_python_version_from_pyproject():

    files = {"pyproject.toml": '[project]\nrequires-python = ">=3.11,<3.13"\n'}

    assert detect_runtime_version("python", files, ".").value == "3.12"


def test_node_version_from_engines():

    files = {"package.json": '{"engines": {"node": "^20.0.0"}}'}

    assert detect_runtime_version("node", files, ".").value == "20"


def test_java_version_from_gradle_toolchain():

    files = {
        "build.gradle": (
            "java { toolchain { languageVersion = "
            "JavaLanguageVersion.of(17) } }"
        )
    }

    assert detect_runtime_version("java", files, ".").value == "17"


def test_java_legacy_version_from_pom():

    files = {
        "pom.xml": (
            "<project><properties><maven.compiler.source>1.8"
            "</maven.compiler.source></properties></project>"
        )
    }

    assert detect_runtime_version("java", files, ".").value == "8"


def test_go_version_from_go_mod():

    files = {"go.mod": "module example.com/app\n\ngo 1.22\n"}

    assert detect_runtime_version("go", files, ".").value == "1.22"


def test_llm_version_is_used_before_default():

    result = detect_runtime_version("python", {}, ".", llm_version="3.11")

    assert result.value == "3.11"
    assert result.source == "llm"


def test_default_version_when_undeclared():

    result = detect_runtime_version("node", {}, ".")

    assert result.value == DEFAULT_VERSIONS["node"]
    assert result.source == "default"
    assert result.confidence == "low"


# ------------------------------------------------------------------
# Components
# ------------------------------------------------------------------

def test_backend_preferred_over_frontend():

    contents = {
        "frontend/package.json": '{"dependencies": {"react": "^19"}}',
        "backend/requirements.txt": "fastapi\n",
        "backend/main.py": "",
    }

    components = discover_components(contents)
    primary = select_primary_component(
        components,
        [{"file": "backend/main.py"}],
    )

    assert {component.root for component in components} == {
        "frontend", "backend",
    }
    assert primary.root == "backend"
    assert primary.server_framework == "FastAPI"


SPRING_POM = (
    "<project><dependencies><dependency><groupId>org.springframework.boot"
    "</groupId><artifactId>spring-boot-starter-web</artifactId>"
    "</dependency></dependencies></project>"
)


def test_express_preferred_over_spring_boot():

    contents = {
        "pom.xml": SPRING_POM,
        "src/main/java/com/x/DemoApplication.java": "class A {}",
        "gateway/package.json": (
            '{"scripts": {"start": "node index.js"},'
            ' "dependencies": {"express": "4"}}'
        ),
        "gateway/index.js": "",
    }

    config = analyze_runtime(contents, {
        "entrypoints": [
            {"file": "src/main/java/com/x/DemoApplication.java", "language": "java"},
            {"file": "gateway/index.js", "language": "javascript"},
        ],
    })

    assert config.app_root == "gateway"
    assert config.framework.value == "Express"
    assert ". (java)" in config.other_components


def test_spring_boot_still_preferred_over_frontend_only():

    contents = {
        "pom.xml": SPRING_POM,
        "web/package.json": (
            '{"scripts": {"build": "vite build"},'
            ' "dependencies": {"react": "19"}}'
        ),
    }

    config = analyze_runtime(contents)

    assert config.app_root == "."
    assert config.framework.value == "Spring Boot"


def test_spring_boot_alone_is_unaffected():

    config = analyze_runtime({"pom.xml": SPRING_POM})

    assert config.framework.value == "Spring Boot"


def test_test_directories_do_not_create_components():

    contents = {
        "requirements.txt": "flask\n",
        "tests/fixtures/package.json": "{}",
        "examples/demo/main.py": "",
    }

    components = discover_components(contents)

    assert [component.root for component in components] == ["."]


def test_java_submodules_belong_to_root_build():

    contents = {
        "pom.xml": "<project/>",
        "service/pom.xml": "<project/>",
    }

    components = discover_components(contents)

    assert [component.root for component in components] == ["."]


def test_entry_file_without_manifest_creates_component():

    components = discover_components({"main.py": "print('hi')"})

    assert components[0].runtime == "python"
    assert components[0].manifests == []


# ------------------------------------------------------------------
# Python
# ------------------------------------------------------------------

def test_fastapi_start_command_uses_real_app_variable_and_port():

    config = analyze_runtime({
        "requirements.txt": "fastapi\nuvicorn\n",
        "src/api/server.py": (
            "import uvicorn\n"
            "from fastapi import FastAPI\n"
            "application = FastAPI()\n"
            "if __name__ == '__main__':\n"
            "    uvicorn.run(application, host='0.0.0.0', port=8080)\n"
        ),
    })

    assert config.start_command.value == (
        "uvicorn src.api.server:application --host 0.0.0.0 --port 8080"
    )
    assert config.start_command.source == "source_code"
    assert config.port.value == 8080
    assert config.port.source == "source_code"
    assert config.entrypoint.value == "src/api/server.py"


def test_flask_without_gunicorn_uses_flask_cli_and_notes_it():

    config = analyze_runtime({
        "requirements.txt": "flask\n",
        "app.py": "from flask import Flask\napp = Flask(__name__)\n",
    })

    assert config.start_command.value == (
        "flask --app app:app run --host 0.0.0.0 --port 5000"
    )
    assert config.port.value == 5000
    assert any("development server" in note for note in config.notes)


def test_flask_factory_with_gunicorn():

    config = analyze_runtime({
        "requirements.txt": "flask\ngunicorn\n",
        "web/__init__.py": "def create_app():\n    return Flask(__name__)\n",
    })

    assert config.start_command.value == (
        "gunicorn --bind 0.0.0.0:8000 web:create_app()"
    )


def test_procfile_takes_precedence():

    config = analyze_runtime({
        "requirements.txt": "flask\ngunicorn\n",
        "Procfile": "web: gunicorn wsgi:app --bind 0.0.0.0:7000\n",
        "app.py": "from flask import Flask\napp = Flask(__name__)\n",
    })

    assert config.start_command.value == (
        "gunicorn wsgi:app --bind 0.0.0.0:7000"
    )
    assert config.start_command.source == "configuration"
    assert config.port.value == 7000


def test_python_package_managers():

    poetry = analyze_runtime({
        "pyproject.toml": "[tool.poetry]\nname='x'\n",
        "poetry.lock": "",
        "main.py": "if __name__ == '__main__':\n    pass\n",
    })
    assert poetry.package_manager.value == "poetry"
    assert "poetry install --only main" in poetry.install_command.value
    assert poetry.dependency_files == ["pyproject.toml", "poetry.lock"]

    pipenv = analyze_runtime({"Pipfile": "", "main.py": ""})
    assert pipenv.package_manager.value == "pipenv"
    assert "--skip-lock" in pipenv.install_command.value

    project = analyze_runtime({
        "pyproject.toml": "[project]\nname='x'\ndependencies=['click']\n",
        "main.py": "",
    })
    assert project.install_command.value == "pip install --no-cache-dir ."
    assert project.install_requires_source is True


def test_editable_requirement_requires_source():

    config = analyze_runtime({"requirements.txt": "-e .\nflask\n", "app.py": ""})

    assert config.install_requires_source is True


def test_plain_script_uses_main_block():

    config = analyze_runtime({
        "requirements.txt": "requests\n",
        "main.py": "def run():\n    pass\n\nif __name__ == \"__main__\":\n    run()\n",
    })

    assert config.start_command.value == "python main.py"
    assert config.application_kind == "unknown"
    assert config.port.value is None


def test_llm_start_command_used_when_no_deterministic_command():

    config = analyze_runtime(
        {"requirements.txt": "requests\n", "worker/run.py": "loop()\n"},
        project_understanding={
            "project_type": "worker",
            "execution": {
                "start_command": "python -m worker.run",
                "entrypoint": "worker/run.py",
            },
        },
    )

    assert config.start_command.value == "python -m worker.run"
    assert config.start_command.source == "llm"
    assert config.application_kind == "worker"


def test_multiline_llm_command_is_rejected():

    config = analyze_runtime(
        {"requirements.txt": "", "job.py": ""},
        project_understanding={
            "execution": {"start_command": "python job.py\nrm -rf /"},
        },
    )

    assert config.start_command.value is None


def test_deterministic_values_win_over_llm():

    config = analyze_runtime(
        {
            "requirements.txt": "fastapi\n",
            "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
            ".python-version": "3.11",
        },
        project_understanding={
            "runtime": {"version": "3.9"},
            "execution": {"start_command": "python main.py", "port": 9999},
        },
    )

    assert config.runtime_version.value == "3.11"
    assert config.start_command.value.startswith("uvicorn main:app")
    # No port in code: the LLM port beats the framework default
    assert config.port.value == 9999
    assert config.port.source == "llm"


# ------------------------------------------------------------------
# Node
# ------------------------------------------------------------------

def test_express_with_lock_file():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"start": "node src/index.js"},'
            ' "dependencies": {"express": "^4"}}'
        ),
        "package-lock.json": "{}",
        "src/index.js": "app.listen(process.env.PORT || 3001)",
    })

    assert config.package_manager.value == "npm"
    assert config.install_command.value == "npm ci"
    assert config.dependency_files == ["package.json", "package-lock.json"]
    assert config.start_command.value == "node src/index.js"
    assert config.port.value == 3001
    assert config.application_kind == "server"


def test_complex_start_script_runs_through_package_manager():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"start": "node dist/main.js && echo done"},'
            ' "dependencies": {"express": "^4"}}'
        ),
        "pnpm-lock.yaml": "",
    })

    assert config.package_manager.value == "pnpm"
    assert config.start_command.value == "pnpm start"


def test_package_manager_field_is_respected():

    config = analyze_runtime({
        "package.json": '{"packageManager": "yarn@4.1.0", "main": "index.js"}',
    })

    assert config.package_manager.value == "yarn"
    assert config.install_command.value == "yarn install"
    assert config.start_command.value == "node index.js"


def test_react_app_is_static_site():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"start": "react-scripts start",'
            ' "build": "react-scripts build"},'
            ' "dependencies": {"react": "^18"}}'
        ),
        "package-lock.json": "{}",
    })

    assert config.application_kind == "static_site"
    assert config.build_command.value == "npm run build"
    assert config.build_output.value == "build"
    assert config.port.value == 8080


def test_nextjs_is_server_with_build():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"build": "next build", "start": "next start -p 4000"},'
            ' "dependencies": {"next": "15", "react": "19"}}'
        ),
    })

    assert config.framework.value == "Next.js"
    assert config.application_kind == "server"
    assert config.build_command.value == "npm run build"
    assert config.start_command.value == "npm start"
    assert config.port.value == 4000


# ------------------------------------------------------------------
# Java / Go
# ------------------------------------------------------------------

def test_spring_boot_gradle_with_wrapper():

    config = analyze_runtime({
        "build.gradle": (
            "dependencies { implementation "
            "'org.springframework.boot:spring-boot-starter-web' }"
        ),
        "gradle/wrapper/gradle-wrapper.properties": "distributionUrl=x",
        "src/main/resources/application.yml": "server:\n  port: 8181\n",
    })

    assert config.build_command.value == "./gradlew bootJar -x test --no-daemon"
    assert config.has_wrapper_script is True
    assert config.build_output.value == "build/libs"
    assert config.port.value == 8181
    assert config.start_command.value == "java -jar app.jar"


def test_go_service():

    config = analyze_runtime({
        "go.mod": "module x\n\ngo 1.22\n",
        "go.sum": "",
        "cmd/server/main.go": (
            'package main\n\nfunc main() {\n'
            '    http.ListenAndServe(":9000", nil)\n}\n'
        ),
    })

    assert config.runtime_version.value == "1.22"
    assert "./cmd/server" in config.build_command.value
    assert config.port.value == 9000
    assert config.dependency_files == ["go.mod", "go.sum"]


# ------------------------------------------------------------------
# Environment variables, services, system packages
# ------------------------------------------------------------------

def test_environment_variable_detection():

    found = detect_environment_variables({
        "app.py": (
            "os.environ['DATABASE_URL']\n"
            "os.getenv('DEBUG', 'false')\n"
            "os.environ.get('SECRET_KEY')\n"
        ),
        "server.js": "process.env.PORT || 3000; process.env.JWT_SECRET",
        "src/main/resources/application.properties": (
            "spring.datasource.url=${DB_URL}\nserver.port=${PORT:8080}\n"
        ),
        ".env.example": "REDIS_HOST=localhost\n",
        "Main.java": 'System.getenv("HOME")',
    })

    assert found["DATABASE_URL"].required is True
    assert found["DATABASE_URL"].is_secret is True
    assert found["DEBUG"].has_default is True
    assert found["SECRET_KEY"].is_secret is True
    assert found["JWT_SECRET"].required is True
    assert found["PORT"].has_default is True
    assert found["DB_URL"].sources == ["configuration"]
    assert "REDIS_HOST" in found
    assert "HOME" not in found


def test_llm_environment_variables_are_merged():

    found = detect_environment_variables({"app.py": "os.environ['API_TOKEN']"})

    merged = merge_llm_environment_variables(found, [
        {"name": "API_TOKEN", "purpose": "Upstream API auth", "is_secret": True},
        {"name": "LOG_LEVEL", "has_default": True},
        {"bad": "entry"},
    ])

    by_name = {spec.name: spec for spec in merged}

    assert by_name["API_TOKEN"].purpose == "Upstream API auth"
    assert by_name["API_TOKEN"].sources == ["source_code", "llm"]
    assert by_name["LOG_LEVEL"].sources == ["llm"]


def test_external_services_from_dependencies_and_llm():

    services = detect_external_services(
        ["asyncpg", "redis", "fastapi"],
        [
            {"name": "PostgreSQL database", "service_type": "database"},
            {"name": "Stripe", "service_type": "external_api"},
        ],
    )

    by_name = {service.name: service for service in services}

    assert set(by_name) == {"PostgreSQL", "Redis", "Stripe"}
    assert by_name["PostgreSQL"].sources == ["configuration", "llm"]
    assert by_name["Stripe"].sources == ["llm"]


def test_system_packages_come_from_known_dependencies_only():

    assert detect_system_packages(["psycopg2"]) == ["libpq-dev", "gcc"]


def test_llm_system_packages_are_suggestions_only():

    from app.services.environment_analyzer.services import suggested_system_packages

    assert suggested_system_packages(
        ["ffmpeg", "curl; rm -rf /", "LibBad", "gcc", "ffmpeg"], ["gcc"]
    ) == ["ffmpeg"]

    config = analyze_runtime(
        {"requirements.txt": "flask\ngunicorn\n", "app.py": "from flask import Flask\napp = Flask(__name__)\n"},
        project_understanding={"dependencies": {"system_packages": ["libjpeg8-dev"]}},
    )

    assert config.system_packages == []
    assert config.suggested_system_packages == ["libjpeg8-dev"]


# ------------------------------------------------------------------
# Edge cases and node
# ------------------------------------------------------------------

def test_empty_project():

    config = analyze_runtime({})

    assert config.runtime.value is None
    assert config.start_command.value is None
    assert config.notes


def test_unsupported_language_uses_llm_runtime_hint():

    config = analyze_runtime(
        {"src/main.rs": "fn main() {}", "Cargo.toml": ""},
        project_understanding={"runtime": {"language": "Rust"}},
    )

    assert config.runtime.value is None


def test_node_returns_serializable_state_update():

    result = runtime_analyzer_node({
        "file_contents": {
            "requirements.txt": "fastapi\n",
            "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
        },
        "static_analysis": {"entrypoints": [{"file": "main.py"}]},
        "project_understanding": None,
    })

    config = result["runtime_config"]

    assert config["runtime"]["value"] == "python"
    assert config["start_command"]["source"] == "source_code"
    assert isinstance(config["environment_variables"], list)


def test_gradle_multi_module_spring_boot_with_catalog():

    config = analyze_runtime({
        "settings.gradle.kts": 'include("server:api", "module:core")',
        "build.gradle.kts": "plugins {\n  java\n  alias(libs.plugins.spring.boot) apply false\n}",
        "gradle/libs.versions.toml": (
            '[plugins]\nspring-boot = { id = "org.springframework.boot", version = "3.4.1" }\n'
        ),
        "gradle/wrapper/gradle-wrapper.properties": "",
        "server/api/build.gradle.kts": "dependencies { implementation(libs.spring.boot.starter.web) }",
        "module/core/build.gradle.kts": "dependencies { }",
    }, supported_stacks=["python", "express", "spring_boot"])

    assert config.app_root == "."
    assert config.framework.value == "Spring Boot"
    assert config.build_command.value == "./gradlew bootJar -x test --no-daemon"
    assert config.other_components == []


def test_fastapi_factory_assignment():

    config = analyze_runtime({
        "requirements.txt": "fastapi\n",
        "conduit/app.py": (
            "from fastapi import FastAPI\n\n"
            "def create_app() -> FastAPI:\n"
            "    application = FastAPI()\n"
            "    return application\n\n"
            "app = create_app()\n"
        ),
    })

    assert config.start_command.value == "uvicorn conduit.app:app --host 0.0.0.0 --port 8000"
    assert config.start_command.source == "source_code"


def test_fastapi_factory_without_module_app_uses_factory_flag():

    config = analyze_runtime({
        "requirements.txt": "fastapi\n",
        "service/main.py": (
            "from fastapi import FastAPI\n\n"
            "def get_application():\n"
            "    return FastAPI()\n"
        ),
    })

    assert config.start_command.value == (
        "uvicorn service.main:get_application --factory --host 0.0.0.0 --port 8000"
    )


def test_poetry_regenerates_stale_lock_only_when_needed():

    config = analyze_runtime({
        "pyproject.toml": "[tool.poetry]\nname='x'\n",
        "poetry.lock": "",
        "main.py": "if __name__ == '__main__':\n    pass\n",
    })

    assert "(poetry check --lock || poetry lock) && poetry install" in config.install_command.value


def test_nested_requirement_files_are_followed():

    config = analyze_runtime({
        "requirements.txt": "# prod deps\n-r requirements/prod.txt\n",
        "requirements/prod.txt": "-r base.txt\ngunicorn\n",
        "requirements/base.txt": "flask\n",
        "requirements/dev.txt": "pytest\n",
        "app.py": "from flask import Flask\napp = Flask(__name__)\n",
    })

    assert config.dependency_files == [
        "requirements.txt", "requirements/prod.txt", "requirements/base.txt",
    ]
    assert config.framework.value == "Flask"
    assert config.start_command.value.startswith("gunicorn")


def test_native_npm_modules_get_build_tools():

    config = analyze_runtime({
        "package.json": (
            '{"scripts": {"start": "node index.js"},'
            ' "dependencies": {"express": "4", "bcrypt": "5"}}'
        ),
    })

    assert config.system_packages == ["python3", "make", "g++"]

    plain = analyze_runtime({"package.json": EXPRESS_PACKAGE})

    assert plain.system_packages == []


EXPRESS_PACKAGE = '{"scripts": {"start": "node index.js"}, "dependencies": {"express": "4"}}'


@pytest.mark.parametrize(
    "files, runtime, expected",
    [
        # Open ranges prefer the documented default ...
        ({"pyproject.toml": '[tool.poetry.dependencies]\npython = "^3.8"\n'}, "python", "3.12"),
        ({"pyproject.toml": '[project]\nrequires-python = ">=3.9"\n'}, "python", "3.12"),
        ({"package.json": '{"engines": {"node": ">=18"}}'}, "node", "22"),
        # ... unless the constraint excludes it
        ({"pyproject.toml": '[project]\nrequires-python = ">=3.13"\n'}, "python", "3.13"),
        ({"pyproject.toml": '[project]\nrequires-python = ">=3.9,<3.11"\n'}, "python", "3.10"),
        ({"package.json": '{"engines": {"node": "^20.1.0"}}'}, "node", "20"),
        # Exact versions are kept
        ({".python-version": "3.11\n"}, "python", "3.11"),
    ],
)
def test_ranges_prefer_default_version(files, runtime, expected):

    assert detect_runtime_version(runtime, files, ".").value == expected


def test_flat_imports_inside_src_run_from_that_directory():

    config = analyze_runtime({
        "pyproject.toml": "[project]\nname='x'\ndependencies=['fastapi']\n",
        "src/api.py": (
            "from fastapi import FastAPI\n"
            "from endpoints.article import router\n"
            "app = FastAPI()\n"
        ),
        "src/endpoints/__init__.py": "",
        "src/endpoints/article.py": "router = None\n",
    })

    assert config.start_command.value == (
        "uvicorn api:app --app-dir src --host 0.0.0.0 --port 8000"
    )


def test_package_imports_keep_root_module_path():

    config = analyze_runtime({
        "requirements.txt": "fastapi\n",
        "app/__init__.py": "",
        "app/main.py": (
            "from fastapi import FastAPI\n"
            "from app.routes import router\n"
            "app = FastAPI()\n"
        ),
        "app/routes.py": "router = None\n",
    })

    assert config.start_command.value == "uvicorn app.main:app --host 0.0.0.0 --port 8000"


def test_flask_flat_imports_use_gunicorn_chdir():

    config = analyze_runtime({
        "requirements.txt": "flask\ngunicorn\n",
        "web/server.py": (
            "from flask import Flask\nimport views\napp = Flask(__name__)\n"
        ),
        "web/views.py": "",
    })

    assert config.start_command.value == (
        "gunicorn --chdir web --bind 0.0.0.0:8000 server:app"
    )
