from tools import read_file, search_files, list_directory
import json
from copy import deepcopy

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


structural_schemas = deepcopy(tool_schemas)
_read = next(tool for tool in structural_schemas if tool["name"] == "read_file")
_read["strict"] = False
_read["description"] = "Read a file. Python reads may return an excerpt with local dependencies."
_read["parameters"]["properties"]["symbol"] = {
    "type": "string",
    "description": "Top-level Python function or class. Omit for auto selection, empty string for full file.",
}


outline_schemas = deepcopy(structural_schemas)
_outline = next(tool for tool in outline_schemas if tool["name"] == "read_file")
_outline["parameters"]["properties"]["symbol"]["description"] = (
    'Python name. Omit for auto, "" for full file. After an outline, use a listed name or "start-end" lines.'
)


range_schemas = deepcopy(outline_schemas)
_range = next(tool for tool in range_schemas if tool["name"] == "read_file")
_range["description"] = (
    'Read a file. For inclusive lines on any read use start_line=120, end_line=165 '
    'without symbol. End is capped at EOF.'
)
_props = _range["parameters"]["properties"]
_props["symbol"]["description"] = 'Python name. Omit for auto, "" for full file.'
for _key in ("start_line", "end_line"):
    _props[_key] = {"type": "integer", "minimum": 1}


def execute_tool(name, arguments, *, structural=False, ranges=False):
    if not isinstance(name, str) or name not in tool_registry:
        return {"error": "Unknown tool."}

    try:
        arguments = json.loads(arguments)
    except (ValueError, TypeError, RecursionError):
        return {"error": "Invalid JSON arguments."}

    if not isinstance(arguments, dict):
        return {"error": "Expected a JSON object."}

    schemas = range_schemas if ranges else structural_schemas if structural else tool_schemas
    schema = next(tool for tool in schemas if tool["name"] == name)
    params = schema["parameters"]
    if not arguments.keys() >= set(params["required"]):
        return {"error": "Missing required argument."}
    if arguments.keys() - params["properties"].keys():
        return {"error": "Unexpected argument."}
    if ranges and name == "read_file" and ("start_line" in arguments or "end_line" in arguments):
        start = arguments.pop("start_line", None)
        end = arguments.pop("end_line", None)
        if "symbol" in arguments or type(start) is not int or type(end) is not int or not 1 <= start <= end:
            return {"error": "Use integers 1 <= start_line <= end_line without symbol."}
    if not all(isinstance(value, str) for value in arguments.values()):
        return {"error": "All tool arguments must be strings."}

    # Retrieve once through the usual path checks. Selection happens after
    # execution so raw bytes and formatted bytes are independently auditable.
    if (structural or ranges) and name == "read_file":
        arguments.pop("symbol", None)
    call_func = tool_registry[name]

    return call_func(**arguments)

