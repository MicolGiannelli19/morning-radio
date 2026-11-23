"""Draw the example deployment in docs/architecture.md, section 5, with vendor logos.

This is an EXAMPLE deployment on AWS, not a decision. Run from the repo root:

    uv run --with diagrams python docs/diagrams/deployment_example.py

It needs Graphviz (`brew install graphviz`) and writes
`docs/diagrams/deployment-example.png`. The AWS, Postgres, Qdrant, FastAPI and
GitHub Actions icons ship with the `diagrams` library. The OpenAI logo in
`icons/` is from Simple Icons (CC0): cdn.jsdelivr.net/npm/simple-icons@13.21.0/icons/openai.svg
"""

from pathlib import Path

from diagrams import Cluster, Diagram, Edge
from diagrams.aws.compute import ECR, ElasticContainerServiceService
from diagrams.aws.integration import EventbridgeScheduler, SQS
from diagrams.aws.management import Cloudwatch
from diagrams.aws.network import ALB, CloudFront
from diagrams.aws.security import SecretsManager
from diagrams.aws.storage import S3
from diagrams.custom import Custom
from diagrams.generic.device import Mobile
from diagrams.onprem.ci import GithubActions
from diagrams.onprem.database import PostgreSQL, Qdrant
from diagrams.programming.framework import FastAPI

HERE = Path(__file__).parent
LATER = {"style": "dashed", "color": "#78716c"}

graph_attr = {
    "label": "Example deployment on AWS (an example, not a decision). Dashed = later.",
    "labelloc": "t",
    "fontsize": "20",
    "pad": "0.5",
    "nodesep": "0.6",
    "ranksep": "1.2",
    "splines": "spline",
}

with Diagram(
    "",
    filename=str(HERE / "deployment-example"),
    outformat="png",
    direction="LR",
    show=False,
    graph_attr=graph_attr,
):
    user = Mobile("User")

    with Cluster("Build"):
        ci = GithubActions("GitHub Actions")
        registry = ECR("ECR\napp + RAG images")

    openai = Custom("OpenAI API\nembeddings · gpt-5.6-luna", str(HERE / "icons" / "openai.png"))

    with Cluster("AWS · one region (example)"):
        with Cluster("Frontend"):
            cdn = CloudFront("CloudFront")
            site = S3("S3\nbuilt React + Vite app")

        with Cluster("Serving · reads only"):
            lb = ALB("Load balancer")
            api = FastAPI("FastAPI\non ECS Fargate")

        with Cluster("RAG pipeline · B1 commands on a timer"):
            schedule = EventbridgeScheduler("EventBridge\nScheduler · daily")
            index = ElasticContainerServiceService("ECS task\nbrief index")
            generate = ElasticContainerServiceService("ECS task\nbrief generate --all")

        with Cluster("Later · regenerate (B3)"):
            queue = SQS("SQS queue")
            worker = ElasticContainerServiceService("ECS worker\nRAG image")

        with Cluster("RDS for PostgreSQL"):
            app_db = PostgreSQL("App DB\nusers · briefings · citations")
            index_db = PostgreSQL("Index DB\nsource records · statuses")

        with Cluster("Used by every service"):
            SecretsManager("Secrets Manager\nOPENAI_API_KEY · DB passwords")
            Cloudwatch("CloudWatch\nlogs")

    with Cluster("Qdrant Cloud · same AWS region"):
        vectors = Qdrant("Index vectors")

    ci >> registry
    user >> cdn >> site
    cdn >> lb >> api >> app_db

    schedule >> [index, generate]
    index >> Edge(label="write") >> [index_db, vectors]
    generate >> Edge(label="read") >> [index_db, vectors]
    generate >> Edge(label="save briefings") >> app_db
    [index, generate] >> openai

    api >> Edge(**LATER) >> queue >> Edge(**LATER) >> worker
    worker >> Edge(**LATER) >> app_db
