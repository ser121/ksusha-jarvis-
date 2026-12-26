"""Explicit offline text statistics; not part of any executable AGENT registry."""
import json
import sys
import unicodedata

TOOL="text.stats"
MAX_TEXT_CODEPOINTS=8192
MAX_TEXT_UTF8_BYTES=32768
# Allows a maximum-size request even if every non-BMP character is escaped
# as a surrogate pair (12 ASCII bytes), while bounding the JSON parser.
MAX_REQUEST_BYTES=100*1024


class InvalidTextStats(ValueError):
    """Fixed refusal code; never includes provided text."""


def catalog():
    """Standalone descriptive contract, no AGENT registration or permission."""
    return {"name":TOOL,"risk":"read_only","execution":"explicit_local_stdin_only",
            "ordinary_agent_enabled":False,"staged_agent_enabled":False,
            "arguments":{"text":{"type":"string","max_codepoints":MAX_TEXT_CODEPOINTS,
                                "max_utf8_bytes":MAX_TEXT_UTF8_BYTES}},
            "max_request_bytes":MAX_REQUEST_BYTES,
            "result_fields":["characters","utf8_bytes","non_whitespace_characters",
                             "words","lines","blank_lines","longest_line_characters"]}


def analyze_text(text):
    """Count bounded Unicode scalar values; no normalization or I/O.

    Words are runs of Unicode letters/numbers plus attached marks, a simple
    deterministic metric rather than language-specific tokenization.
    """
    if type(text) is not str or len(text)>MAX_TEXT_CODEPOINTS:
        raise InvalidTextStats("invalid_text")
    try:
        byte_count=len(text.encode("utf-8",errors="strict"))
    except UnicodeError:
        raise InvalidTextStats("invalid_text") from None
    if byte_count>MAX_TEXT_UTF8_BYTES:
        raise InvalidTextStats("invalid_text")
    words=non_whitespace=0
    in_word=False
    for char in text:
        if not char.isspace():
            non_whitespace+=1
        category=unicodedata.category(char)
        if category[0] in ("L","N"):
            if not in_word:words+=1
            in_word=True
        elif category[0]!="M":
            in_word=False
    lines=text.splitlines()
    return {"characters":len(text),"utf8_bytes":byte_count,
            "non_whitespace_characters":non_whitespace,"words":words,
            "lines":len(lines),"blank_lines":sum(not line.strip() for line in lines),
            "longest_line_characters":max(map(len,lines),default=0)}


def _pairs(pairs):
    value={}
    for name,item in pairs:
        if name in value:
            raise InvalidTextStats("invalid_body")
        value[name]=item
    return value


def _reject_number(_):
    # The sole accepted request field is a string; numbers and nonfinite
    # constants are never valid in any position.
    raise InvalidTextStats("invalid_body")


def parse_request(raw):
    if type(raw) is not bytes or len(raw)>MAX_REQUEST_BYTES:
        raise InvalidTextStats("invalid_body")
    try:
        value=json.loads(raw.decode("utf-8",errors="strict"),object_pairs_hook=_pairs,
                         parse_constant=_reject_number,parse_int=_reject_number,parse_float=_reject_number)
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise InvalidTextStats("invalid_body") from None
    if type(value) is not dict or set(value)!={"text"} or type(value["text"]) is not str:
        raise InvalidTextStats("invalid_request")
    return {"tool":TOOL,"stats":analyze_text(value["text"]),"persisted":False,
            "agent_execution_enabled":False}


def main():
    args=sys.argv[1:]
    if args==["--catalog"]:
        result=catalog()
    elif not args:
        try:
            result=parse_request(sys.stdin.buffer.read(MAX_REQUEST_BYTES+1))
        except InvalidTextStats as error:
            sys.stderr.write("Text statistics refused: "+error.args[0]+"\n")
            return 2
    else:
        sys.stderr.write("Text statistics refused: invalid_cli_arguments\n")
        return 2
    sys.stdout.write(json.dumps(result,ensure_ascii=True,sort_keys=True,separators=(",",":"))+"\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
