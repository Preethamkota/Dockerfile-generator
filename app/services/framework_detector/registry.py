
# Python ecosystem
PYTHON_REGISTRY = {
    "fastapi": {
        "name": "FastAPI",
        "category": "framework"
    },
    "django": {
        "name": "Django",
        "category": "framework"
    },
    "flask": {
        "name": "Flask",
        "category": "framework"
    },
    "streamlit": {
        "name": "Streamlit",
        "category": "framework"
    },
    "gradio": {
        "name": "Gradio",
        "category": "framework"
    },
    "sqlalchemy": {
        "name": "SQLAlchemy",
        "category": "library"
    },
    "pydantic": {
        "name": "Pydantic",
        "category": "library"
    },
    "uvicorn": {
        "name": "Uvicorn",
        "category": "server"
    },
    "gunicorn": {
        "name": "Gunicorn",
        "category": "server"
    }
}


# JavaScript / TypeScript ecosystem
JAVASCRIPT_REGISTRY = {
    "express": {
        "name": "Express",
        "category": "framework"
    },
    "nestjs": {
        "name": "NestJS",
        "category": "framework"
    },
    "@nestjs/core": {
        "name": "NestJS",
        "category": "framework"
    },
    "next": {
        "name": "Next.js",
        "category": "framework"
    },
    "react": {
        "name": "React",
        "category": "ui_library"
    },
    "vue": {
        "name": "Vue",
        "category": "framework"
    },
    "angular": {
        "name": "Angular",
        "category": "framework"
    },
    "fastify": {
        "name": "Fastify",
        "category": "framework"
    },
    "koa": {
        "name": "Koa",
        "category": "framework"
    },
    "mongoose": {
        "name": "Mongoose",
        "category": "library"
    },
    "prisma": {
        "name": "Prisma",
        "category": "library"
    },
    "typescript": {
        "name": "TypeScript",
        "category": "language_tooling"
    },
    "vite": {
        "name": "Vite",
        "category": "build_tool"
    }
}


# Java ecosystem
JAVA_REGISTRY = {
    "org.springframework.boot:spring-boot-starter-web": {
        "name": "Spring Boot",
        "category": "framework"
    },
    "org.springframework.boot:spring-boot-starter-data-jpa": {
        "name": "Spring Boot",
        "category": "framework"
    },
    "org.springframework.boot:spring-boot-starter": {
        "name": "Spring Boot",
        "category": "framework"
    },
    "org.springframework.boot:spring-boot-starter-security": {
        "name": "Spring Boot",
        "category": "framework"
    },
    "org.springframework:spring-context": {
        "name": "Spring Framework",
        "category": "framework"
    },
    "org.hibernate.orm:hibernate-core": {
        "name": "Hibernate",
        "category": "library"
    },
    "org.postgresql:postgresql": {
        "name": "PostgreSQL JDBC",
        "category": "library"
    },
    "org.junit.jupiter:junit-jupiter": {
        "name": "JUnit",
        "category": "testing"
    }
}


# Combined registry
FRAMEWORK_REGISTRY = {
    **PYTHON_REGISTRY,
    **JAVASCRIPT_REGISTRY,
    **JAVA_REGISTRY
}
