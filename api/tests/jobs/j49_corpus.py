"""Jobs J49: the invented postings and the profile the evidence prior is calibrated on
(test_j49_score_spread.py). Each posting is written as a job board writes one: a few lines on the
team, then requirements, then benefits. `kind` is what the posting is to this profile: `few` names
a few of its have terms, `some` several, `dense` most of them again and again with no gap,
`gaps` many with adjacent or unwanted terms, `off` little of it."""

from typing import Any

from app.profile.schemas import SkillsSection

PROFILE: dict[str, Any] = {
    "years_experience": 6,
    "have": [
        {"name": "python", "terms": ["python", "fastapi", "django"]},
        {"name": "agents", "terms": ["agent", "agents", "agentic", "tool use", "llm", "llms"]},
        {"name": "apis", "terms": ["rest api", "rest apis", "graphql", "openapi"]},
        {"name": "cloud", "terms": ["aws", "docker", "kubernetes", "terraform"]},
        {"name": "databases", "terms": ["postgres", "postgresql", "sql", "redis"]},
        {"name": "testing", "terms": ["pytest", "ci/cd", "unit tests", "test automation"]},
        {"name": "typescript", "terms": ["typescript", "react", "node.js"]},
    ],
    "adjacent": [
        {"name": "rag", "terms": ["rag", "retrieval", "vector database", "embeddings"]},
        {"name": "data engineering", "terms": ["spark", "airflow", "dbt", "kafka"]},
    ],
    "none": [
        {"name": "research", "terms": ["publications", "pytorch", "phd"]},
        {"name": "embedded", "terms": ["c++", "firmware", "rtos"]},
    ],
    "gates": [],
}
SKILLS = SkillsSection.model_validate(PROFILE)

CORPUS: tuple[tuple[str, str, str], ...] = (
    (
        "few",
        "Backend Developer",
        "Example Logistics builds the software behind its delivery vans.\n"
        "Requirements: you write Python every day.\nBenefits: a train pass.",
    ),
    (
        "few",
        "Software Engineer",
        "Join the payments team of Example Bank. You will maintain our services in Python and "
        "keep our SQL reports fast.\nWhat we offer: remote Fridays.",
    ),
    (
        "few",
        "Full Stack Engineer",
        "Example Travel is a small team selling train tickets.\nRequirements: React and "
        "TypeScript on the front, Python on the back.\nPerks: a yearly trip.",
    ),
    (
        "few",
        "Platform Engineer",
        "Our platform runs on AWS. Requirements: Docker, some Terraform, and a taste for "
        "automation.\nBenefits: health insurance.",
    ),
    (
        "few",
        "Developer",
        "Example Studio makes booking tools for gyms. We use Django and Postgres.\n"
        "About us: twelve people in Lyon.",
    ),
    (
        "few",
        "Backend Engineer",
        "Example Insurance modernises its claims system.\nRequirements: Python, REST APIs and "
        "unit tests.\nBenefits: a pension plan.",
    ),
    (
        "some",
        "Python Engineer",
        "Example Health builds a scheduling product for clinics in Python and FastAPI, with "
        "Postgres and Redis behind it, deployed with Docker on AWS.\nRequirements: Python, "
        "FastAPI, Postgres, Docker, pytest.\nBenefits: four day weeks.",
    ),
    (
        "some",
        "Backend Engineer, APIs",
        "We expose our catalogue through REST APIs and GraphQL. The services are Python, the "
        "data is in PostgreSQL.\nWhat you bring: Python, GraphQL, SQL, CI/CD.\nPerks: a "
        "learning budget.",
    ),
    (
        "some",
        "AI Engineer",
        "Example Support builds LLM agents that answer customer e-mails. The agents use tool "
        "use to look up orders.\nRequirements: Python, LLMs, Docker.\nBenefits: equity.",
    ),
    (
        "some",
        "Full Stack Developer",
        "A product team of six: React and TypeScript in the browser, Node.js and Python on the "
        "server, Postgres for the data.\nYour profile: TypeScript, React, Python, SQL.\n"
        "About us: a cooperative.",
    ),
    (
        "dense",
        "Senior AI Engineer",
        "Example Agents builds agentic assistants for accountants. Our agents are written in "
        "Python with FastAPI; each agent calls tools through tool use and LLMs plan the work. "
        "Everything ships through CI/CD with pytest, in Docker on AWS, with Terraform and "
        "Kubernetes. Data lives in Postgres and Redis; the agents talk to clients through REST "
        "APIs and GraphQL, and the web app is React and TypeScript.\n"
        "Requirements: Python and FastAPI, agents and LLMs with tool use, REST APIs and "
        "GraphQL, Docker, Kubernetes and AWS, Postgres, SQL and Redis, pytest and CI/CD, "
        "TypeScript and React. 5 years of experience.\nBenefits: a laptop of your choice.",
    ),
    (
        "dense",
        "Staff Software Engineer, LLM Platform",
        "The LLM platform team serves every agent of Example Cloud. You will build the agent "
        "runtime in Python and Django, its REST APIs and OpenAPI schemas, the tool use layer "
        "for LLMs, and the deployment on Kubernetes with Terraform and Docker on AWS. Postgres "
        "and Redis hold the state. Test automation with pytest and CI/CD is part of the job, "
        "as is the TypeScript and React console.\nWhat you'll bring: Python, Django, agents, "
        "LLMs, tool use, REST APIs, OpenAPI, Kubernetes, Docker, AWS, Terraform, Postgres, SQL, "
        "Redis, pytest, unit tests, CI/CD, TypeScript, React.\nCompensation: a salary band.",
    ),
    (
        "dense",
        "Lead Agent Engineer",
        "Agents are our product: agentic workflows built in Python and FastAPI, LLMs with tool "
        "use, Postgres and Redis, Docker and Kubernetes on AWS, GraphQL and REST APIs for the "
        "partners, pytest and CI/CD on every change, React and TypeScript for the dashboard. "
        "Python, agents and LLMs are most of the day.\nMust have: Python, FastAPI, agents, LLMs, "
        "tool use, GraphQL, REST APIs, Postgres, SQL, Redis, Docker, Kubernetes, AWS, pytest, "
        "CI/CD, TypeScript, React.\nPerks: remote.",
    ),
    (
        "gaps",
        "Machine Learning Engineer",
        "Example Retail builds recommendation agents with LLMs, RAG over a vector database, "
        "embeddings and retrieval, in Python, on Spark and Airflow pipelines, with PyTorch "
        "models.\nRequirements: Python, PyTorch, RAG, embeddings, Spark, Airflow, LLMs, Docker, "
        "SQL. Publications are a plus.\nBenefits: conferences.",
    ),
    (
        "gaps",
        "Data Engineer",
        "You will run Kafka, Spark, Airflow and dbt pipelines feeding Postgres and the "
        "warehouse, in Python, deployed with Docker and Terraform on AWS.\nRequirements: "
        "Python, SQL, Spark, Airflow, dbt, Kafka, AWS.\nWhat we offer: a bonus.",
    ),
    (
        "gaps",
        "AI Engineer, Retrieval",
        "Our assistant answers from documents: RAG, retrieval, embeddings and a vector "
        "database, LLM agents with tool use, all in Python and FastAPI on AWS.\n"
        "Requirements: Python, RAG, retrieval, embeddings, vector database, LLMs, agents.\n"
        "Benefits: equity.",
    ),
    (
        "off",
        "Embedded Software Engineer",
        "Firmware for our sensors in C++ on an RTOS, with a Python test bench.\nRequirements: "
        "C++, firmware, RTOS.\nBenefits: a lab.",
    ),
    (
        "off",
        "Research Scientist",
        "Publications in top venues, PyTorch, a PhD in machine learning. Some Python.\n"
        "Requirements: PhD, publications, PyTorch.\nAbout us: a research lab.",
    ),
    (
        "off",
        "Analytics Engineer",
        "dbt and Airflow over the warehouse, Kafka streams, some SQL.\nRequirements: dbt, "
        "Airflow, Kafka.\nPerks: a gym.",
    ),
)
