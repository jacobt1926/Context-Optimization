import ast
import json
import re
import uuid
import tiktoken


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _is_json(value: str) -> bool:
    try:
        json.loads(value)
        return True
    except json.JSONDecodeError:
        return False


def _is_python_source(value: str) -> bool:
    try:
        tree = ast.parse(value)
    except SyntaxError:
        return False

    for statement in tree.body:
        if not isinstance(statement, ast.Expr):
            return True
        if not isinstance(statement.value, (ast.Name, ast.Constant)):
            return True
    return False


def _is_english_prose(value: str) -> bool:
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", value)
    return len(words) >= 2 and any(char.isspace() for char in value)


def tokenize(input):
    text = str(input)
    ch_count = len(text)
    words = len(text.strip().split())
    encoder = tiktoken.encoding_for_model('gpt-4')
        

    tokens = encoder.encode(text)
    num_tok = len(tokens)
    est_tok = ch_count / 4
    est_error = (1 - (est_tok / num_tok)) * 100
    ch_per_tok = (ch_count / num_tok)
    
    return f""" 
               characters: {ch_count}, 
               words: {words},
               estimated token count: {est_tok},
               Actual token count: {num_tok},
               estimation error: {est_error}%,
               characters per token: {ch_per_tok}"""


print(tokenize("Hello, I am Jacob. I love you."))