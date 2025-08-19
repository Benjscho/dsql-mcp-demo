#!/usr/bin/env python3
import argparse
import os
import logging
import sys
from strands import Agent
from strands.tools.mcp import MCPClient
from strands_tools import file_read, file_write, use_aws
from mcp import stdio_client, StdioServerParameters

sys.stderr = open("dynamic_prompt.log", "a")

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stderr
)

def get_environment_variables():
    """Get environment variables with defaults and error handling."""
    # Get cluster endpoint (required)
    cluster_endpoint = os.environ.get("DSQL_CLUSTER")
    if not cluster_endpoint:
        raise ValueError(
            "Error: DSQL_CLUSTER environment variable is not set.\n"
            "Please set it using: export DSQL_CLUSTER=<your_cluster_name>"
        )

    # Get region (optional, defaults to us-east-1)
    region = os.environ.get("DSQL_CLUSTER_REGION", "us-east-1")

    # Get database user (optional, defaults to admin)
    database_user = os.environ.get("DSQL_DATABASE_USER", "admin")

    return {
        "cluster_endpoint": cluster_endpoint,
        "region": region,
        "database_user": database_user,
    }


def main():
    # Set up argument parser
    parser = argparse.ArgumentParser(description="DSQL client using strands Agent")
    parser.add_argument(
        "--ro", action="store_true", help="Run in read-only mode (no writes allowed)"
    )

    # Parse arguments
    args = parser.parse_args()

    # Get environment variables with defaults and error handling
    env_vars = get_environment_variables()

    # Prepare arguments for the MCP server
    mcp_args = [
        "awslabs.aurora-dsql-mcp-server@latest",
        "--cluster_endpoint",
        env_vars["cluster_endpoint"],
        "--region",
        env_vars["region"],
        "--database_user",
        env_vars["database_user"],
    ]

    # Add --allow-writes flag if not in read-only mode
    if not args.ro:
        mcp_args.append("--allow-writes")

    dsql_client = MCPClient(
        lambda: stdio_client(
            StdioServerParameters(command="uvx", args=mcp_args),
            errlog=sys.stderr
        )
    )

    initial_prompt = """
    You have access to the IMDB database in the `imdb` schema. Create a 
    summary of the schema and indexes of these tables to guide a user on 
    how they can be queried. Make sure to mention the name of the schema
    in your summary.
    """

    model = "us.anthropic.claude-3-5-sonnet-20241022-v2:0"

    # Execute the prompt
    with dsql_client:
        tools = dsql_client.list_tools_sync()
        tools.extend([file_read, file_write, use_aws])
        agent = Agent(
            tools=tools,
            model=model,
        )
        try:
            db_info_prompt = agent(initial_prompt)
        except Exception as e:
            print(f"Error executing prompt: {e}")
            return

        agent_with_info = Agent(
            tools=tools,
            model=model,
            system_prompt=db_info_prompt.message.__str__(),
        )

        print("\n\nAgent setup complete.\n")

        while True:
            try:
                prompt = input("Query: ")
                if prompt.lower() == "q":
                    break

                response = agent_with_info(prompt)
                print("\n")
            except Exception as e:
                print(f"Error executing prompt: {e}")
                return


if __name__ == "__main__":
    main()
