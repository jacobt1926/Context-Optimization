from tools import read_file, search_files, list_directory
import json

tool_registry = {
    "read_file": read_file,
    "search_files": search_files,
    "list_directory": list_directory,
}

tool_schemas = [
    {
        "type": "function",
        "strict": True,
        "name": "read_file",
        "description": "Read a specific file's contents.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "filepath of file you want to read",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "strict": False,
        "name": "search_files",
        "description": "Search all files within a specified path for a specific query",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "what you want to search the selected files for",
                },
                "path": {
                    "type": "string",
                    "description": "The path that defines your search area. All files and subfolders within this path will be searched. Defaults to \".\""
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        }, 
    },
    {
        "type": "function",
        "strict": True,
        "name": "list_directory",
        "description": "list all files and subfolders within a specified path.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "filepath where you want to list files and subfolders",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    }
]


def execute_tool(name, arguments):
    if not isinstance(name, str) or name not in tool_registry:
        return {"error": "Unknown tool."}

    try:
        arguments = json.loads(arguments)
    except (ValueError, TypeError, RecursionError):
        return {"error": "Invalid JSON arguments."}

    if not isinstance(arguments, dict):
        return {"error": "Expected a JSON object."}

    schema = next(tool for tool in tool_schemas if tool["name"] == name)
    params = schema["parameters"]
    if not arguments.keys() >= set(params["required"]):
        return {"error": "Missing required argument."}
    if arguments.keys() - params["properties"].keys():
        return {"error": "Unexpected argument."}
    if not all(isinstance(value, str) for value in arguments.values()):
        return {"error": "All tool arguments must be strings."}

    call_func = tool_registry[name]

    return call_func(**arguments)

