#!/usr/bin/env python3
"""Small local bridge: Codex Responses requests -> Gemini OpenAI Chat Completions."""
import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

UPSTREAM = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


def format_content(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content or "")
    parts = []
    has_image = False
    for part in content:
        if isinstance(part, str):
            parts.append({"type": "text", "text": part})
        elif isinstance(part, dict):
            ptype = part.get("type")
            if ptype in ("input_text", "text", "output_text"):
                parts.append({"type": "text", "text": str(part.get("text", ""))})
            elif ptype in ("input_image", "image_url"):
                has_image = True
                img = part.get("image_url")
                if isinstance(img, dict):
                    url = img.get("url", "")
                    detail = img.get("detail") or part.get("detail")
                elif isinstance(img, str):
                    url = img
                    detail = part.get("detail")
                else:
                    url = part.get("url") or part.get("data") or ""
                    detail = part.get("detail")
                img_obj = {"url": url}
                if detail:
                    img_obj["detail"] = detail
                parts.append({"type": "image_url", "image_url": img_obj})
    if has_image:
        return parts
    return "\n".join(p["text"] for p in parts if p.get("type") == "text")


def text_content(content):
    res = format_content(content)
    if isinstance(res, list):
        return "\n".join(p["text"] for p in res if p.get("type") == "text")
    return str(res)


def to_chat(body):
    msgs=[]
    instructions=body.get("instructions")
    if instructions:
        msgs.append({"role":"system", "content":str(instructions)})
    items=body.get("input", [])
    if isinstance(items, str):
        items=[{"type":"message", "role":"user", "content":items}]
    for item in items:
        if not isinstance(item, dict):
            continue
        typ=item.get("type", "message")
        if typ == "message":
            role=item.get("role", "user")
            if role not in ("system", "developer", "user", "assistant"):
                role="user"
            msg={"role":role, "content":format_content(item.get("content", ""))}
            msgs.append(msg)
        elif typ == "function_call_output":
            msgs.append({"role":"tool", "name": item.get("name", "exec") or "exec", "tool_call_id":item.get("call_id", "") or "call_default", "content":text_content(item.get("output", ""))})
        elif typ == "function_call":
            args=item.get("arguments", "{}")
            if not isinstance(args, str): args=json.dumps(args)
            msgs.append({"role":"assistant", "content":None, "tool_calls":[{"id":item.get("call_id", "call_"+uuid.uuid4().hex[:12]), "type":"function", "function":{"name":item.get("name", ""), "arguments":args}}]})
    if not msgs:
        msgs=[{"role":"user", "content":""}]
    req_model = body.get("model") or "gemini-3.8-flash"
    upstream_model = "gemini-3.8-flash" if not req_model.startswith("gemini-") else req_model
    payload = {"model": upstream_model, "messages": msgs}
    tools=body.get("tools") or []
    fns=[]
    for tool in tools:
        if tool.get("type") == "function":
            fn=tool.get("function", tool)
            # Responses function tools use top-level name/description/parameters;
            # Chat Completions nests these under function and does not accept `type` there.
            fn={k:fn[k] for k in ("name", "description", "parameters") if k in fn}
            if fn.get("name"):
                fns.append({"type":"function", "function":fn})
    if fns: payload["tools"]=fns
    if body.get("tool_choice") is not None: payload["tool_choice"]=body["tool_choice"]
    for key in ("temperature", "top_p", "max_output_tokens", "stop"):
        if key in body:
            payload["max_tokens" if key == "max_output_tokens" else key]=body[key]
    payload["stream"]=False
    return payload


def response_object(chat, requested_model="gemini-3.8-flash"):
    choice=(chat.get("choices") or [{}])[0]
    msg=choice.get("message") or {}
    out=[]
    text=msg.get("content")
    if text:
        out.append({"id":"msg_"+uuid.uuid4().hex[:20], "type":"message", "status":"completed", "role":"assistant", "content":[{"type":"output_text", "text":text, "annotations":[]}]})
    for call in msg.get("tool_calls") or []:
        fn=call.get("function") or {}
        out.append({"id":call.get("id", "fc_"+uuid.uuid4().hex[:16]), "type":"function_call", "status":"completed", "call_id":call.get("id", "call_"+uuid.uuid4().hex[:12]), "name":fn.get("name", ""), "arguments":fn.get("arguments", "{}")})
    if not out:
        out.append({"id":"msg_"+uuid.uuid4().hex[:20], "type":"message", "status":"completed", "role":"assistant", "content":[{"type":"output_text", "text":"", "annotations":[]}]})
    usage=chat.get("usage") or {}
    return {"id":"resp_"+uuid.uuid4().hex[:24], "object":"response", "created_at":int(time.time()), "status":"completed", "error":None, "incomplete_details":None, "model":requested_model, "output":out, "output_text":text or "", "parallel_tool_calls":True, "tools":[], "tool_choice":"auto", "usage":{"input_tokens":usage.get("prompt_tokens",0), "output_tokens":usage.get("completion_tokens",0), "total_tokens":usage.get("total_tokens",0)}}


class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self, fmt, *args):
        print("bridge:", fmt % args, flush=True)
    def send_json(self, status, obj):
        data=json.dumps(obj).encode()
        self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        print(f"do_POST path: {self.path}", flush=True)
        if self.path.split("?")[0].rstrip("/") != "/responses":
            print(f"Path mismatch: {self.path}", flush=True)
            self.send_json(404,{"error":{"message":"Expected /responses"}}); return
        try:
            size=int(self.headers.get("Content-Length","0")); body=json.loads(self.rfile.read(size))
            print(f"Request model: {body.get('model')}", flush=True)
            key=os.environ.get("GEMINI_API_KEY")
            if not key: raise RuntimeError("GEMINI_API_KEY is not set in bridge process")
            upstream_payload=to_chat(body)
            print(f"Upstream model: {upstream_payload.get('model')}", flush=True)
            req=Request(UPSTREAM,data=json.dumps(upstream_payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
            with urlopen(req,timeout=180) as resp:
                chat=json.loads(resp.read())
            result=response_object(chat, requested_model=body.get("model") or "gemini-3.8-flash")
            # Codex requests streaming Responses. Emit the text item lifecycle it expects.
            if body.get("stream", False):
                events=[]
                base={k:v for k,v in result.items() if k not in ("output", "output_text")}
                events.append(("response.created", {"type":"response.created", "response":{**base,"status":"in_progress","output":[]}}))
                events.append(("response.in_progress", {"type":"response.in_progress", "response":{**base,"status":"in_progress","output":[]}}))
                for index,item in enumerate(result["output"]):
                    events.append(("response.output_item.added", {"type":"response.output_item.added","output_index":index,"item":{**item,"status":"in_progress"}}))
                    if item.get("type") == "message":
                        part=item["content"][0]
                        events.append(("response.content_part.added", {"type":"response.content_part.added","item_id":item["id"],"output_index":index,"content_index":0,"part":{"type":"output_text","text":"","annotations":[]}}))
                        if part.get("text"):
                            events.append(("response.output_text.delta", {"type":"response.output_text.delta","item_id":item["id"],"output_index":index,"content_index":0,"delta":part["text"]}))
                        events.append(("response.output_text.done", {"type":"response.output_text.done","item_id":item["id"],"output_index":index,"content_index":0,"text":part.get("text","")}))
                        events.append(("response.content_part.done", {"type":"response.content_part.done","item_id":item["id"],"output_index":index,"content_index":0,"part":part}))
                    events.append(("response.output_item.done", {"type":"response.output_item.done","output_index":index,"item":item}))
                events.append(("response.completed", {"type":"response.completed","response":result}))
                lines=[]
                for event_name,event_data in events:
                    lines.append("event: "+event_name+"\ndata: "+json.dumps(event_data)+"\n\n")
                encoded="".join(lines).encode()
                self.send_response(200); self.send_header("Content-Type","text/event-stream"); self.send_header("Cache-Control","no-cache"); self.send_header("Connection","close"); self.send_header("Content-Length",str(len(encoded))); self.end_headers(); self.wfile.write(encoded)
            else:
                self.send_json(200,result)
        except HTTPError as e:
            raw=e.read().decode("utf-8","replace")
            print(f"HTTPError {e.code} from upstream: {raw}", flush=True)
            self.send_json(e.code,{"error":{"message":raw[:3000]}})
        except (ValueError, RuntimeError, URLError, TimeoutError) as e:
            self.send_json(502,{"error":{"message":str(e)}})
        except Exception as e:
            self.send_json(500,{"error":{"message":type(e).__name__+": "+str(e)}})

if __name__ == "__main__":
    server=ThreadingHTTPServer(("127.0.0.1",8787),Handler)
    print("Listening on http://127.0.0.1:8787",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
