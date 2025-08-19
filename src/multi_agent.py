#!/usr/bin/env python3
import argparse
import os
import logging
import sys
from strands import Agent
from strands.tools.mcp import MCPClient
from strands_tools import file_read, file_write, use_aws
from mcp import stdio_client, StdioServerParameters

sys.stderr = open("multi_agent.log", "a")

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
        "--create_schema",
        action="store_true",
        help="Whether to have an agent setup the schema",
    )
    parser.add_argument(
        "--create_guide", action="store_true", help="Whether to create the db guide"
    )
    parser.add_argument(
        "--insert", action="store_true", 
        help="Whether to run as an insert or query agent, defaults to query"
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
        # Allow our insert agent to write
        "--allow-writes",
    ]

    dsql_client = MCPClient(
        lambda: stdio_client(
            StdioServerParameters(command="uvx", args=mcp_args), 
            errlog=sys.stderr
        )
    )

    guide_file_path = "news-db-guide.md"

    setup_prompt = f"""
    You are an agent with access to a database. This database is for storing 
    and retrieving information extracted from news reports around the world.
    Create a new schema with the name `news` for storing information regarding 
    the types of events, the people involed, the places they happen in, and 
    when they occur. Create the necessary tables and sensible indexes on them. 
    Once you have completed your setup, output a summary of how to interact 
    with the database and the recommended data insertion and access patterns,
    output it to a file labelled `{guide_file_path}`. Be sure to specify the schema name. 
    """

    analyze_schema_prompt = f"""
    You are connected to a database with the schema `news`. Analyze the schema's
    tables, its indexes, and its access patterns. Produce a summary of how to
    interact with the database and the recommended data insertion and access
    patterns. Be sure to specify the schema name. 
    Output this to a file labelled `{guide_file_path}`
    """

    insert_prompt = f"""
    You will receive a news article as a prompt.
    You are an agent that handles updating a database on news events. You have 
    write access to this database. Do not update the schema. 

    Your role is to extract relevant information from the news article, and 
    insert it into the database. You should accurately copy the data as it
    appears in the article. You should process all data that is relevant to
    the database schema and upload it fully.

    Information on how to work with the database is found in 
    `{guide_file_path}`.

    If you encounter any issues with entering data into the database, update
    the instructions file with information on how to work around this.
    """

    read_prompt = """
    You are an agent that can query a news database for information about 
    events. Information on how to work with the database is as follows:
    """

    # Execute the prompt
    with dsql_client:
        tools = dsql_client.list_tools_sync()
        tools.extend([file_read, file_write, use_aws])
        agent = Agent(
            tools=tools,
            model="us.anthropic.claude-3-5-sonnet-20241022-v2:0",
        )
        if args.create_schema:
            try:
                agent(setup_prompt)
            except Exception as e:
                print(f"Error executing setup prompt: {e}")
                return
        elif args.create_guide:
            try:
                agent(analyze_schema_prompt)
            except Exception as e:
                print(f"Error executing setup prompt: {e}")
                return

        try:
            with open("news-db-guide.md", "r") as file:
                db_info = file.read()
        except Exception as e:
            print(f"Could not open db guide due to err: {e}")
            print("Have you run with --create_schema or --create_guide?")
            return

        model="us.anthropic.claude-3-5-sonnet-20241022-v2:0"

        if args.insert: 
            insert_agent = Agent(
                tools=tools,
                model=model,
                system_prompt=(insert_prompt + db_info),
            )

            path = "./data/news/articles/"
            for i in range(30, 100):
                file_path = path + f"article_{i}.json"
                insert_agent(f"Process the article at this path: {file_path}")
        else:
            agent_with_info = Agent(
                tools=tools,
                model=model,
                system_prompt=(read_prompt + db_info),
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
